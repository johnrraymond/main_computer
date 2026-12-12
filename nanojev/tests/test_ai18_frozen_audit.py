import collections
import contextlib
import json
from fractions import Fraction
from types import SimpleNamespace
import pytest
from tools import nanojev_ai18 as Q
from tools import nanojev_ai18_native as N


def args(**kw):
    return SimpleNamespace(**dict(dict(seed=1812026,screen=12,confirm=20,game_screen=2,game_confirm=3,finalists=2),**kw))


def test_deck_unique_independent_splits():
    a=args();d,c=Q.generate(a,set());assert len(d)==(12+20)*16;assert c==[]
    assert len({r['id'] for r in d})==len(d)
    assert {r['group'] for r in d if r['split']=='screen'}.isdisjoint({r['group'] for r in d if r['split']=='confirm'})
    assert Q.digest(d)==Q.digest(Q.generate(a,set())[0]);assert not set(d[0])&set() # deterministic serialization
    assert all('expected' not in Q.public(r) and 'operands' not in Q.public(r) for r in d)


def test_bayes_exact_oracle():
    c=Q.bayes_case(25,123);p,a,b=(Fraction(str(c['operands'][k])) for k in ('prior','l_true','l_false'))
    assert Fraction(c['expected'])==p*a/(p*a+(1-p)*b)
    assert Q.score(c,c['expected'],'wide')['correct']
    assert not Q.score(c,'1.01','wide')['valid'];assert not Q.score(c,'NaN','wide')['valid']


def test_discrete_not_five_percent():
    c=Q.math_case('literal_recognition',1,91);gold=int(c['expected']);assert Q.score(c,str(gold),'vocabulary')['correct']
    assert not Q.score(c,str(gold+1),'vocabulary')['correct']


def graph_pred(c):
    nodes={n['id']:n for n in c['expected']['nodes']};return {'objects':[n['span']+[n['kind']] for n in nodes.values()],'edges':[[nodes[e['src']]['kind'],nodes[e['src']]['span'],nodes[e['dst']]['kind'],nodes[e['dst']]['span'],e['type']] for e in c['expected']['edges']]}


def test_graph_reversal_uses_independent_group():
    a,b=Q.binding_pair(3,9);assert a['group']==b['group'];assert a['expected']['nodes']==b['expected']['nodes'];assert a['expected']['edges']!=b['expected']['edges']
    assert Q.summarize([(a,graph_pred(a)),(b,graph_pred(b))],'graph-reader')['passGate']
    r=Q.summarize([(a,graph_pred(a)),(b,graph_pred(a))],'graph-reader');assert not r['passGate'] and r['pairs']==1 and r['completePairAccuracy']==0


def test_shim_effect_exact_reversed_and_invalid():
    rows=[Q.bayes_case(i,1) for i in range(32)];rows=[dict(c,id=c['prompt_sha256']) for c in rows];base={c['id']:Q.number(c['expected']) for c in rows};plus={k:v+N.shim_delta(v,1) for k,v in base.items()};minus={k:v+N.shim_delta(v,-1) for k,v in base.items()}
    assert N.shim_metrics(rows,base,plus,1)['passGate'];assert not N.shim_metrics(rows,base,minus,1)['passGate'];assert not N.shim_metrics(rows,base,base,1)['passGate'];assert not N.shim_metrics(rows,base,{},1)['passGate']


def test_resume_cache_and_tamper(tmp_path):
    key=['identity','prompt','address'];c=Q.Cache(tmp_path/'c.sqlite3');r=c.get(key,lambda:{'result':0});assert r['key']==key;assert c.calls==1;c.close()
    c=Q.Cache(tmp_path/'c.sqlite3');assert c.get(key,lambda:pytest.fail('cache recomputed'))==r and c.hits==1;c.db.execute('update cells set body=?',('bad',));c.db.commit()
    with pytest.raises(ValueError,match='CACHE_TAMPER'):c.get(key,lambda:0)
    c.close()


def test_probability_control_and_invalid_gate():
    r=[dict(Q.bayes_case(i,7),group=str(i)) for i in range(40)];exact=[(c,c['expected']) for c in r];assert Q.summarize(exact,'wide',.5)['passGate'];assert not Q.summarize([(c,.5) for c in r],'wide',.5)['passGate'];assert not Q.summarize(exact[:-1]+[(r[-1],None)],'wide',.5)['passGate']


def test_screen_confirm_real_orchestration_test_double(tmp_path,monkeypatch):
    a=args(root=tmp_path);d,_=Q.generate(a,set());d=[c for c in d if c['family']=='bayes_posterior'];lookup={c['prompt']:c['expected'] for c in d};spec={'type':'fixture','id':'fixture'};bank={'status':'BLOCKED','bank':[{'ids':[],'side':0,'address':'neutral'}],'probes':{}};identity={'testDouble':True};calls=[]
    class Mock:
        heads=('wide',);identity={'testDouble':True}
        def eligible(self,c):return c['population']=='game'
        def predict(self,c,body,side):
            assert 'expected' not in c and 'operands' not in c;calls.append(c['prompt']);return {'wide':lookup[c['prompt']]}
    @contextlib.contextmanager
    def loader(*_):yield Mock()
    monkeypatch.setattr(N,'open_adapter',loader);cache=Q.Cache(tmp_path/'pred.sqlite3');s=N.run_phase(a,[spec],d,bank,cache,'p',{},'screen');assert s[0]['status']=='COMPLETE';pick=Q.select_finalists(s[0]['metrics'],2);assert len(pick)==1 and pick[0]['screenPass'];c=N.run_phase(a,[spec],d,bank,cache,'p',{},'confirm',pick);assert c[0]['status']=='COMPLETE' and c[0]['metrics'][0]['metrics']['passGate'];assert len(calls)==len(d);assert N.run_phase(a,[spec],d,bank,cache,'p',{},'confirm',pick)==c and len(calls)==len(d);cache.close()


def test_phase_missing_backend_is_not_failed_measurement(tmp_path,monkeypatch):
    a=args(root=tmp_path);cache=Q.Cache(tmp_path/'p.sqlite3')
    @contextlib.contextmanager
    def loader(*_):raise FileNotFoundError('weights missing');yield
    monkeypatch.setattr(N,'open_adapter',loader);s=N.run_phase(a,[{'id':'missing'}],[],{},cache,'p',{},'screen');assert s[0]['status']=='BLOCKED_OR_EXECUTION_ERROR' and s[0]['metrics']==[] and cache.calls==0;cache.close()


def test_seals_cannot_be_changed(tmp_path):
    p=tmp_path/'p.json';Q.seal(p,{'x':1});Q.seal(p,{'x':1})
    with pytest.raises(ValueError,match='SEAL_DRIFT'):Q.seal(p,{'x':2})


def test_stored_shim_metrics_and_gate():
    from tools import nanojev_ai18_shims as J
    keys=('single','oa','holdout','singleReversal','strengthIncrement','oppositeContext')
    met={k:{'informative':5,'correct':5,'wrong':0,'abstain':0,'invalid':0,'neutral':0,'neutralCorrect':0,'positive':3,'positiveCorrect':3,'negative':2,'negativeCorrect':2} for k in keys}
    v=J.sum_metrics([met,met]);assert v['single']['informative']==10 and J.gate(v)
    v['oppositeContext']['directionAccuracy']=0.;assert not J.gate(v)


def test_cell_budget_preserves_cache_and_counts_attempts(tmp_path):
    p=tmp_path/'budget.sqlite3';c=Q.Cache(p,limit=1)
    assert c.get(['a'],lambda:1)['result']==1
    assert c.get(['a'],lambda:pytest.fail('cache hit'))['result']==1
    with pytest.raises(Q.BudgetStop):c.get(['b'],lambda:pytest.fail('budget bypass'))
    assert c.attempts==1 and c.calls==1 and c.hits==1;c.close()
    c=Q.Cache(p,limit=1);assert c.get(['a'],lambda:pytest.fail('cache hit'))['result']==1;assert c.get(['b'],lambda:2)['result']==2;c.close()


def test_failed_only_family_does_not_confirm():
    m={'family':'game/bayes_posterior','method':'legacy/neutral','head':'wide','condition':'neutral','adapter':'legacy','baseline':.5,'metrics':{'passGate':False,'accuracy':.1,'normalizedMAE':.2}}
    assert Q.select_finalists([m],2)==[]
    winner=dict(m,method='legacy/bank:1',condition='bank:1',metrics={'passGate':True,'accuracy':1.,'normalizedMAE':0.})
    assert len(Q.select_finalists([m,winner],2))==2


def test_neutral_pilot_no_conditioning_and_budget_pause(tmp_path,monkeypatch):
    a=args(root=tmp_path,neutral_pilot=True,pilot_cases=12);d,_=Q.generate(a,set());d=[c for c in d if c['family']=='bayes_posterior'];lookup={c['prompt']:c['expected'] for c in d};spec={'id':'fixture','type':'wide'};bank={'bank':[{'ids':[],'side':0,'address':'neutral'}]}
    class Mock:
        heads=('wide',);identity={'testDouble':True}
        def eligible(self,c):return True
        def predict(self,c,body,side):assert body==[];return {'wide':lookup[c['prompt']]}
    @contextlib.contextmanager
    def loader(*_):yield Mock()
    monkeypatch.setattr(N,'open_adapter',loader)
    monkeypatch.setattr(N,'address_conditions',lambda *_:pytest.fail('pilot must not address'))
    monkeypatch.setattr(N,'donor_conditions',lambda *_:pytest.fail('pilot must not load donors'))
    c=Q.Cache(tmp_path/'p.sqlite3',limit=1)
    with pytest.raises(Q.BudgetStop):N.run_phase(a,[spec],d,bank,c,'p',{},'screen')
    assert not (tmp_path/'screen/fixture.json').exists();c.close()
    c=Q.Cache(tmp_path/'p.sqlite3',limit=100)
    r=N.run_phase(a,[spec],d,bank,c,'p',{},'screen');assert r[0]['status']=='COMPLETE';assert c.calls==a.screen-1 and c.hits==1;assert r[0]['metrics'][0]['condition']=='neutral';c.close()


def test_pilot_sample_stratified_and_bounded():
    d,_=Q.generate(args(),set());cases=[c for c in d if c['split']=='screen'];sample=N.pilot_sample(cases,4)
    assert len(sample)==4 and len({c['population'] for c in sample})>=2
    assert len({(c['population'],c['family']) for c in sample})==3  # one intact reversal pair
    assert sample==N.pilot_sample(cases,4)
    groups=collections.Counter(c['group'] for c in cases)
    assert all(v==groups[k] for k,v in collections.Counter(c['group'] for c in sample).items())
    pairs=[c for c in cases if groups[c['group']]==2]
    assert len(N.pilot_sample(pairs,3))==2 and len(N.pilot_sample(pairs,1))==0


def test_pilot_cap_and_no_qualification(tmp_path,monkeypatch):
    a=args(root=tmp_path,neutral_pilot=True,pilot_cases=4);d,_=Q.generate(a,set());d=[c for c in d if c['family']=='bayes_posterior'];lookup={c['prompt']:c['expected'] for c in d};bank={'bank':[{'ids':[],'side':0,'address':'neutral'}]}
    class Mock:
        heads=('wide',);identity={'testDouble':True}
        def eligible(self,c):return True
        def predict(self,c,body,side):return {'wide':lookup[c['prompt']]}
    @contextlib.contextmanager
    def loader(*_):yield Mock()
    monkeypatch.setattr(N,'open_adapter',loader)
    cache=Q.Cache(tmp_path/'p.sqlite3');r=N.run_phase(a,[{'id':'fixture','type':'wide'}],d,bank,cache,'p',{},'screen')[0];cache.close()
    assert r['status']=='COMPLETE' and r['availableCases']==12 and r['sampledCases']==4 and cache.calls==4
    assert r['metrics'][0]['metrics']['pilotOnly'] and not r['metrics'][0]['metrics']['passGate']


def test_gpu_cleanup_after_adapter_scope_exits(tmp_path,monkeypatch):
    import sys, weakref
    a=args(root=tmp_path,device='cuda',neutral_pilot=True,pilot_cases=1)
    deck,_=Q.generate(a,set());deck=[c for c in deck if c['family']=='bayes_posterior'];refs=[];clears=[]
    class Mock:
        heads=('wide',);identity={'testDouble':True}
        def eligible(self,c):return True
        def predict(self,c,body,side):return {'wide':.5}
    @contextlib.contextmanager
    def loader(*_):
        obj=Mock();refs.append(weakref.ref(obj))
        yield obj
        # Context exit is too early: caller still owns the adapter.
        assert refs[-1]() is obj
    def empty_cache():
        assert refs and all(r() is None for r in refs)
        clears.append(True)
    cuda=SimpleNamespace(is_initialized=lambda:True,mem_get_info=lambda:(100,200),memory_allocated=lambda:0,memory_reserved=lambda:100,empty_cache=empty_cache)
    monkeypatch.setitem(sys.modules,'torch',SimpleNamespace(cuda=cuda));monkeypatch.setattr(N,'open_adapter',loader)
    cache=Q.Cache(tmp_path/'p.sqlite3');specs=[{'id':x,'type':'fixture'} for x in ('first','second')];bank={'bank':[{'ids':[],'side':0,'address':'neutral'}]}
    try:assert all(r['status']=='COMPLETE' for r in N.run_phase(a,specs,deck,bank,cache,'p',{},'screen'))
    finally:cache.close()
    assert len(clears)==2


def test_gpu_cleanup_on_blocked_adapter(tmp_path,monkeypatch):
    import sys, weakref
    a=args(root=tmp_path,device='cuda');refs=[];clears=[]
    class Mock:pass
    @contextlib.contextmanager
    def loader(*_):
        obj=Mock();refs.append(weakref.ref(obj));raise ValueError('blocked');yield obj
    def empty_cache():
        assert refs[0]() is None
        clears.append(True)
    cuda=SimpleNamespace(is_initialized=lambda:True,mem_get_info=lambda:(100,200),memory_allocated=lambda:0,memory_reserved=lambda:100,empty_cache=empty_cache)
    monkeypatch.setitem(sys.modules,'torch',SimpleNamespace(cuda=cuda));monkeypatch.setattr(N,'open_adapter',loader)
    cache=Q.Cache(tmp_path/'p.sqlite3')
    try:r=N.run_phase(a,[{'id':'blocked'}],[],{},cache,'p',{},'screen')
    finally:cache.close()
    assert r[0]['status']=='BLOCKED_OR_EXECUTION_ERROR' and len(clears)==1
