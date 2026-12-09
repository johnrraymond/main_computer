import copy
import numpy as np
import pytest
from tools import nanojev_sc08b_gs03p2 as Q
from tools import nanojev_sc08b_gs03p as P
from tools import nanojev_sc08b_gs03a as A
from test_sc08b_gs03 import state,D
from test_sc08b_gs03p import fixture


def test_pair_and_checkpoint_probability():
    v,c,w=fixture();v['horizon']=4
    for a in (c,w):a['forecasts']['one']=copy.deepcopy(a['forecasts']['responsive'])
    assert Q.pair_prompt(v,c,w)[1]==0
    assert Q.pair_prompt(v,w,c)[1]==1
    assert Q.pair_prompt(v,w,w)[1]==.5
    assert Q.trajectory_prompt(v,c,w)[1]==pytest.approx(.65)
    c['forecasts']['one']=copy.deepcopy(w['forecasts']['one'])
    assert Q.trajectory_prompt(v,c,w)[1]==pytest.approx((.5+.65)/2)
    a=Q.pair_prompt(v,c,w);b=Q.trajectory_prompt(v,c,w)
    c['truth']={'DO_NOT_EXPOSE':1234};w['truth']={'DO_NOT_EXPOSE':5678}
    assert a==Q.pair_prompt(v,c,w) and b==Q.trajectory_prompt(v,c,w)


def make_fixture(tmp_path):
    view=D.rpc(state(tmp_path),0,4,tmp_path);cs=view['candidates'];wait=next(c for c in cs if c['key'].startswith('wait:'))
    cases=[];old=[];views={}
    # Use the real game forecast structures and clone solely for CPU unit testing.
    for split,n in [('train',3),('exam',4),('regression',2)]:
        for i in range(n):
            cid=f'{split}{i}';v=copy.deepcopy(view)
            # Distinct inputs between positions; no target-dependent sampling.
            for c in v['candidates']:
                for k in ('one','responsive'):
                    for f in c['forecasts'][k]:f['vector']=[z+len(cases)*.1 for z in f['vector']]
            cases.append({'id':cid,'split':split,'keys':[c['key'] for c in v['candidates']]});views[cid]=v;w=next(c for c in v['candidates'] if c['key'].startswith('wait:'))
            for c in v['candidates']:
                for mode in P.MODES:
                    p,t=P.formulation(v,c,w,mode);m=c['truth']['responsive']['metrics'];old.append({'split':split,'group':'strategic:'+cid,'mode':mode,'key':c['key'],'prompt':p,'target':t,'truth':D.truth(c,'responsive',v['weights']),'minCapitals':m['minCapitals'],'minTerritory':m['minTerritory']})
    return cases,old,views


def test_whole_legal_sets_and_exact_reversal(tmp_path):
    cases,old,views=make_fixture(tmp_path);deck,sc=Q.make_deck(cases,old,views);plan={'schedules':sc};y=np.array([r['target'] for r in deck]);pair,diag=Q.pair_scores(deck,plan,y)
    assert all(v['meanReversalError']==0 and v['ternaryAccuracy']==1 for v in diag.values())
    for case in cases:
        g='strategic:'+case['id'];j=P.groups(deck,'original',case['split'])[g];f=P.groups(deck,'pairwise',case['split'])[g]
        assert len(j)==len(case['keys']) and len(f)==len(j)-1
        assert sc[g]['anchor'] in case['keys'] and not sc[g]['anchor'].startswith('wait:')
        assert len(P.groups(deck,'reverse',case['split'])[g])==1
    cached={r['prompt'] for r in old};new={r['prompt'] for r in deck}-cached
    assert len(new)<=2*sum(len(c['keys']) for c in cases)
    assert all(r['mode'] in ('pairwise','reverse','trajectory') for r in deck if r['prompt'] in new)
    assert np.isfinite(Q.combine(deck,pair,{m:y for m in ('component_probability','trajectory')})).all()


def test_cache_preflight_blocks_missing_or_corrupted_receipt(tmp_path):
    old=[{'prompt':'a'},{'prompt':'b'}];pp={'headIdentity':{'x':1},'sources':{'foo':'bar'}};ident={'head':pp['headIdentity'],'source':pp['sources'],'deck':A.digest(old)};A.write(tmp_path/'capture-identity.json',ident);A.write(tmp_path/'capture-report.json',{'status':'COMPLETE','identity':ident})
    for mode in ('base','lora'):
        p=tmp_path/'features'/mode/'000000.npz';A.atomic_npz(p,x=np.zeros((2,4,3)),scores=np.zeros(2));A.write(p.with_suffix('.json'),{'key':A.digest([ident,mode,0,['a','b']]),'sha256':A.sha(p),'conditioningTokens':0,'inputHashes':['a','b']})
    assert Q.verify_cache(tmp_path,pp,old)=={'a','b'}
    (tmp_path/'features/base/000000.npz').write_bytes(b'bad')
    with pytest.raises(ValueError,match='PARENT_CHUNK_DRIFT'):Q.verify_cache(tmp_path,pp,old)


def test_fit_overlap_exclusion():
    rows=[{'mode':'pairwise','split':'train','group':'a','prompt':'shared'},{'mode':'pairwise','split':'train','group':'a','prompt':'new'},{'mode':'pairwise','split':'exam','group':'b','prompt':'shared'}]
    assert Q.fit_groups(rows,'pairwise')==([[1]],1)


def test_report_all_arms(tmp_path,monkeypatch):
    cases,old,views=make_fixture(tmp_path);deck,sc=Q.make_deck(cases,old,views);n=len(deck);x=np.random.default_rng(4).normal(size=(n,4,6)).astype(np.float32);y=np.array([r['target'] for r in deck]);plan={'schedules':sc,'qualification':'test'};sr={'representations':{m:{'selectedByDev':'layer9_final'} for m in ('base','lora')}}
    monkeypatch.setattr(Q,'frozen_heads',lambda *args:{'lora-native-wide':y,'lora-joint':y,'base-geometric':y,'lora-geometric':y})
    r=Q.evaluate(plan,deck,{'base':x,'lora':x},y,tmp_path,sr,None)
    assert len(r['controls'])==7 and r['controls']['original']['exam']['positions']==4
    assert r['pairDiagnostics']['pairwise']['regression']['reversalPairs']==2
    assert r['pairDiagnostics']['pairwise']['exam']['meanReversalError']==0
    assert len(r['arms'])==52
    assert r['arms']['base-centered-ridge/trajectory']['exam']['numericMAE'] is None
    assert r['arms']['base-matched-ridge/pairwise']['exam']['positions']==4
    assert not r['skipped']
    # Fitting never uses examination labels, even if changed after capture.
    deck2=[dict(d,target=d['target']+999) if d['split']=='exam' else d for d in deck]
    r2=Q.evaluate(plan,deck2,{'base':x,'lora':x},y,tmp_path,sr,None)
    for arm in r['arms']:
        if 'ridge' in arm:
            assert r['arms'][arm]['exam']['meanRegret']==r2['arms'][arm]['exam']['meanRegret']
