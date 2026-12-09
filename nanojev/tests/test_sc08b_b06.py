import sqlite3
from types import SimpleNamespace
import pytest
from tools import sc08b_exact_cache as E
from tools import nanojev_sc08b_b06 as P
from tools import nanojev_sc08_set1_honest_smoke as H

class Head:
    sc08_batch=1
    max_length=5
    tok=None
    def __init__(self):self.calls=0;self.offset=0
    def predict(self,c,body,side):
        self.calls+=1;v=float(sum(body)+int(c['prompt'])+side)+self.offset
        self.last_activation=[v,v/2];return {'wide':v/10}

@pytest.fixture
def fake_ids(monkeypatch):
    def native(tok,p,body,side,*,special,max_length):
        ids=[*body,int(p),side];assert special
        if len(ids)>max_length:raise ValueError('NATIVE_CONTEXT_LIMIT_NO_TRUNCATION')
        return ids
    monkeypatch.setattr(E,'native_ids',native)

def test_exact_token_dedup_and_persistent_reopen(tmp_path,fake_ids):
    h=Head();c={'prompt':'7','id':'one'};body=[1,2];ids=[1,2,7,0]
    with E.ExactCache(tmp_path,{'model':'m','execution':'sequential'}) as db:
        original=h.predict
        with E.bind(h,db,require_qualified=False):
            first=h.predict(c,body,0);activation=h.last_activation.copy()
            assert h.predict({'prompt':'07','id':'two'},body,0)==first # same actual IDs
            assert h.predict(c,body,0)==first
            assert h.last_activation==activation and h.calls==2 # miss + first hit canary
            assert db.stats['savedForwardCalls']==1
            assert h.predict(c,[1,3],0)!=first
            with pytest.raises(ValueError,match='CONTEXT_LIMIT'):h.predict(c,[1,2,3,4,5],0)
        assert h.predict==original
        db.qualify([ids],[(first['wide'],activation)])
    with E.ExactCache(tmp_path,{'model':'m','execution':'sequential'}) as db:
        h2=Head()
        with E.bind(h2,db):
            assert h2.predict(c,body,0)==first
            assert h2.predict(c,body,0)==first and h2.calls==1
            assert h2.last_activation==activation
    with E.ExactCache(tmp_path,{'model':'different','execution':'sequential'}) as db:
        assert db.get(ids) is None
        with pytest.raises(H.Blocked,match='NOT_QUALIFIED'):
            with E.bind(h,db):pass

def test_cache_conflict_and_corruption(tmp_path):
    with E.ExactCache(tmp_path,{'x':1}) as db:
        db.put([1],(.2,[.3]));db.put([1],(.2,[.3]));assert db.stats['writes']==1
        with pytest.raises(H.Blocked,match='CONFLICT'):db.put([1],(.21,[.3]))
        with db.db:db.db.execute('UPDATE results SET sha=?',('corrupt',))
        with pytest.raises(H.Blocked,match='CORRUPTION'):db.get([1])

def test_canary_fails_closed_and_restores_original(tmp_path,fake_ids):
    h=Head();ids=[1,7,0]
    with E.ExactCache(tmp_path,{'x':1}) as db:
        db.put(ids,(0.8,[8.,4.]));db.qualify([ids],[(0.8,[8.,4.])]);h.offset=1
        original=h.predict
        with pytest.raises(H.Blocked,match='CANARY_MISMATCH'):
            with E.bind(h,db):h.predict({'prompt':'7'},[1],0)
        assert h.predict==original
        assert db.get(ids)==(.8,[8.,4.])
        h.sc08_batch=2
        with pytest.raises(H.Blocked,match='BATCH_FORBIDDEN'):
            with E.bind(h,db):pass

def test_nonfinite_and_invalid_entries(tmp_path):
    with E.ExactCache(tmp_path,{'x':1}) as db:
        for bad in [(float('nan'),[1.]),(.1,[]),(.1,[float('inf')])]:
            with pytest.raises(ValueError):db.put([1],bad)
        assert db.get([1]) is None

def test_two_connections_atomic_conflict(tmp_path):
    with E.ExactCache(tmp_path,{'x':1}) as a,E.ExactCache(tmp_path,{'x':1}) as b:
        a.put([1],(.2,[.3]));assert b.get([1])==(.2,[.3])
        b.put([1],(.2,[.3]));assert b.stats['writes']==0
        with pytest.raises(H.Blocked,match='CONFLICT'):b.put([1],(.3,[.3]))

def test_tensor_fingerprint_detects_weight_and_buffer_changes():
    torch=pytest.importorskip('torch');m=torch.nn.Linear(2,2);m.register_buffer('nonpersistent',torch.ones(2),persistent=False)
    x=E.tensor_digest(m);assert x==E.tensor_digest(m)
    with torch.no_grad():m.weight[0,0]+=1
    y=E.tensor_digest(m);assert y!=x
    m.nonpersistent[0]+=1;assert E.tensor_digest(m)!=y

def test_precision_restored_after_error():
    t=pytest.importorskip('torch');h=SimpleNamespace(torch=t,a=SimpleNamespace(device='cpu'));old=t.get_float32_matmul_precision()
    with pytest.raises(RuntimeError):
        with P.precision(h,'highest-matmul'):
            assert t.get_float32_matmul_precision()=='highest';raise RuntimeError('intentional')
    assert t.get_float32_matmul_precision()==old

def test_measurements_do_not_conflate_exact_and_tolerance():
    ref=[(.1,[1.]),(.2,[2.])];near=[(.100000001,[1.]),(.2,[2.])]
    r=P.measurements(ref,near,1.,2.);assert r['status']=='PASS_SAMPLED' and not r['exactScoresAndActivations'] and r['speedup']==2

def test_campaign_adapter_restored_on_interruption(tmp_path,monkeypatch):
    def orig(*args):raise KeyboardInterrupt
    monkeypatch.setattr(P.B,'campaign',orig)
    with pytest.raises(KeyboardInterrupt):
        with P.cached_campaigns(tmp_path):
            assert P.B.campaign is not orig
            raise KeyboardInterrupt
    assert P.B.campaign is orig

def test_cached_scores_preserve_actual_game_receipt(tmp_path,monkeypatch):
    import sys,tools
    B=P.B
    stub=SimpleNamespace(tok_ids=lambda tok,text:list(text.encode()),native_ids=lambda tok,p,body,side,**kw:body+list(p.encode()))
    monkeypatch.setitem(sys.modules,'tools.nanojev_ai15_native',stub)
    monkeypatch.setattr(tools,'nanojev_ai15_native',stub,raising=False)
    class Injected:
        tok=None;max_length=4096;sc08_batch=1
        def __init__(self):self.calls=0
        def predict(self,c,body,side):
            self.calls+=1;self.last_activation=[float(sum(body)),float(len(c['prompt']))]
            return {'wide':float("'k': 'recruit'" in c['prompt'])}
    s=B.game({'op':'start','seed':123},tmp_path)['state'];v=B.game({'op':'inspect','state':s,'actor':2},tmp_path)
    h=Injected();expected,r=B.execute_decision(h,s,2,'raw words',tmp_path,'reference',v);calls=h.calls
    with E.ExactCache(tmp_path/'cache',{'mock':'injected-not-live'}) as db:
        with E.bind(h,db,require_qualified=False):
            first,a=B.execute_decision(h,s,2,'raw words',tmp_path,'cold',v)
            second,b=B.execute_decision(h,s,2,'raw words',tmp_path,'warm',v)
        assert expected==first==second and r['receipt']==a['receipt']==b['receipt']
        for k in ('scores','key','keys','inputs','activations','margin'):
            assert r['decision'][k]==a['decision'][k]==b['decision'][k]
        assert h.calls==2*calls+1 and db.stats['savedForwardCalls']==calls-1
