import collections
import json
import numpy as np
import pytest
from tools import nanojev_ai17_strategic_bakeoff as M


def canonical(c):
    return M.digest([c['outcomes'][c['order'].index(i)] for i in range(3)])


def test_deck_disjoint_and_balanced():
    d=M.deck(17,[4,4,4]);assert d==M.deck(17,[4,4,4]); assert [len(d[s]) for s in M.SPLITS]==[160]*3
    keys=[{canonical(c) for c in d[s]} for s in M.SPLITS]
    assert not any(keys[i]&keys[j] for i in range(3) for j in range(i))
    assert {c['surface'] for c in d['test']}=={2}
    assert {c['surface'] for c in d['train']}=={0,1}
    for s in M.SPLITS:
        groups=collections.defaultdict(list)
        for c in d[s]:groups[c['group']].append(c)
        for group,cs in groups.items():
            a,b,c,d1=cs
            assert len({canonical(r) for r in cs})==1
            assert a['order'][M.target(a)]==b['order'][M.target(b)]
            assert c['order'][M.target(c)]==d1['order'][M.target(d1)]
            assert (a['order'][M.target(a)]!=c['order'][M.target(c)])==(int(group.rsplit('-',1)[1])%2==0)
            assert all('target' not in r and 'answer' not in r for r in cs)
            if a['family']=='boarding':
                for r in cs:assert r['outcomes'][r['order'].index(2)][0][2]==r['outcomes'][r['order'].index(2)][1][2]==0


def test_evidence_posterior_and_raw_not_gold():
    c={'belief':50,'likelihoods':[90,10],'weights':[1]*5,'rule':'expected','outcomes':[[[100]*5,[0]*5],[[60]*5,[60]*5],[[0]*5,[100]*5]]}
    assert M.probability(c)==pytest.approx(.9)
    assert M.utilities(c)==pytest.approx([90,60,10]);assert M.target(c)==0
    x=M.raw(c);assert x.shape==(3,19);assert x[0,5]==.5;assert x[0,7]==pytest.approx(.9)
    c['rule']='worst-case';assert M.target(c)==1


def test_measurement_and_gates():
    rows=M.deck(42,[2,2,2])['test'];r=[{'choice':M.target(c),'ms':10} for c in rows]
    s=M.summary(rows,r,100);assert s['ALL']['accuracy']==1 and s['ALL']['counterfactual_group_exact']==1
    assert s['ALL']['orientation_consistency']==1 and M.gate(s,100)
    bad=[{'choice':(M.target(c)+1)%3,'ms':200} for c in rows];b=M.summary(rows,bad,100)
    assert b['ALL']['accuracy']==0 and b['ALL']['deadline_misses']==len(rows) and not M.gate(b,100)
    assert M.paired_ci(rows,r,bad,17)['ci95']==[1.,1.]


def test_cache_integrity(tmp_path):
    p=tmp_path/'x.json';assert M.checked(p,{'a':1},lambda:42)==42
    assert M.checked(p,{'a':1},lambda:99)==42
    with pytest.raises(ValueError,match='CACHE_DRIFT'):M.checked(p,{'a':2},lambda:42)
    j=M.read(p);j['data']=43;M.write(p,j)
    with pytest.raises(ValueError,match='CACHE_DRIFT'):M.checked(p,{'a':1},lambda:42)


def test_structured_train_and_resume(tmp_path):
    args=['--structured-only','--groups','2','2','2','--epochs','2','--grounded-groups','2','--seed','19','--output',str(tmp_path)]
    assert M.main(args)==0;r=M.read(tmp_path/'report.json');assert r['status']=='COMPLETE'
    assert r['test']['exact_teacher']['ALL']['accuracy']==1
    assert 'structured_expanded' in r['test'] and r['counts']['test']==80
    assert (tmp_path/'selection-lock.json').is_file() and (tmp_path/'test-predictions.json').is_file()
    assert M.main(args)==0 and M.read(tmp_path/'report.json')==r


def test_mock_full_pipeline(tmp_path,monkeypatch):
    class MockQwen:
        def __init__(self,a):self.identity={'model':'MOCK'}
        def close(self):pass
        def observation(self,c,b,feature=False):
            k=int(M.digest(c['prompt']+b['address'])[:8],16)%3
            return {'choice':k,'feature':M.raw(c).ravel().tolist() if feature else None,'ms':1.,'logits':[int(k==i) for i in range(3)]}
    monkeypatch.setattr(M,'Qwen',MockQwen)
    monkeypatch.setattr(M,'bank_load',lambda a,q:[{'ids':[],'side':0,'address':'0'},{'ids':[1],'side':1,'address':'1'}])
    monkeypatch.setattr(M,'prefunk_fit',lambda x,y:{'mean':np.mean(y,axis=0).tolist()})
    monkeypatch.setattr(M,'prefunk_resolve',lambda p,x,seed:{k:[int(np.argmax(p['mean']))]*len(x) for k in ('random','global','nearest','ridge')})
    args=['--groups','2','2','2','--epochs','2','--grounded-groups','0','--seed','18','--output',str(tmp_path)]
    assert M.main(args)==0;r=M.read(tmp_path/'report.json');assert r['status']=='COMPLETE';assert 'prefunk_ridge' in r['test'] and r['bank_oracle']['n']==80
    assert (tmp_path/'test-address-lock.json').is_file();assert 'text' in r['test'] and 'hybrid' in r['test']


def test_blocked_model_does_not_open_holdout(tmp_path,monkeypatch):
    def bad(a):raise RuntimeError('MOCK_MODEL_UNAVAILABLE')
    monkeypatch.setattr(M,'Qwen',bad)
    assert M.main(['--groups','2','2','2','--epochs','1','--grounded-groups','0','--output',str(tmp_path)])==1
    assert M.read(tmp_path/'report.json')['status']=='BLOCKED_PREHOLDOUT'
    assert not (tmp_path/'selection-lock.json').exists() and not (tmp_path/'test-predictions.json').exists()
