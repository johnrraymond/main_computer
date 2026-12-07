import sys
from types import SimpleNamespace
import numpy as np
import pytest
from tools import nanojev_sc08b_b06c as C
from tools import sc08b_exact_cache as E
from tools import nanojev_sc08_set1_honest_smoke as H


def test_feature_geometry_and_reproducible_sampling():
    candidates=[{'outcomes':[[i,1],[i+1,2]]} for i in range(12)]
    ids=[[2,3,i,9] for i in range(12)]
    x=C.feature_matrix(candidates,ids)
    assert set(x)=={'game','tokens','joint'}
    assert all(np.isfinite(v).all() and len(v)==12 for v in x.values())
    for method in ('random','farthest'):
        a=C.sample_indices(x['joint'],4,77,method)
        assert a==C.sample_indices(x['joint'],4,77,method) and len(set(a))==4
    with pytest.raises(ValueError):C.sample_indices(x['game'],12,77,'random')


def test_no_held_out_label_leakage():
    x=np.arange(20,dtype=float).reshape(-1,1);y=np.linspace(0,1,20)
    r=C.trial(x,y,4,2,77,'farthest','ridge')
    z=y.copy();held=set(range(20))-set(r['sample'])
    for i in held:z[i]=100-i
    s=C.trial(x,z,4,2,77,'farthest','ridge')
    assert r['sample']==s['sample'] and r['exactRechecks']==s['exactRechecks']
    assert r['predictedArgmax']==s['predictedArgmax'] and r['heldOutMAE']!=s['heldOutMAE']
    assert r['exactCalls']==6 and r['heldOutCount']==16 and r['regret']>=0
    assert not set(r['sample'])&set(r['exactRechecks'])


def test_bakeoff_controls_and_aggregate():
    x={'game':np.arange(12,dtype=float).reshape(-1,1)};y=list(range(12))
    rows=C.bakeoff(x,y,77,2);assert len(rows)==3*2*4*2
    assert all(0<=r['regret'] and r['exactCalls']<12 for r in rows)
    agg=C.aggregate(rows);assert len(agg)==3*2*4 and all(r['trials']==2 for r in agg)
    assert C.bakeoff({'game':np.zeros((3,1))},[0,1,2],1,2)==[]


def test_real_fixture_features(tmp_path):
    s=C.B.game({'op':'start','seed':77,'fixture':{'stockAdd':{'ore':4}}},tmp_path)['state']
    view=C.B.game({'op':'inspect','state':s,'actor':4},tmp_path)
    x=C.feature_matrix(view['candidates'],[list(C.B.prompt(view,c).encode()) for c in view['candidates']])
    assert len(x['joint'])==len(view['candidates']) and len(x['joint'])>10


def test_overhead_wrapper_restored(monkeypatch):
    def stub(*args):raise ValueError('test')
    monkeypatch.setattr(C.B,'game',stub);orig=C.B.append
    with pytest.raises(ValueError):
        with C.game_overhead() as counts:C.B.game(None)
    assert counts['gameCalls']==1 and C.B.game is stub and C.B.append is orig


def test_matched_prefix_cache_with_actual_authority(tmp_path,monkeypatch):
    import tools
    def ids(tok,p,body,side,**kw):return body+list(p.encode())
    stub=SimpleNamespace(tok_ids=lambda tok,text:list(text.encode()),native_ids=ids)
    monkeypatch.setitem(sys.modules,'tools.nanojev_ai15_native',stub)
    monkeypatch.setattr(tools,'nanojev_ai15_native',stub,raising=False)
    monkeypatch.setattr(E,'native_ids',ids)
    monkeypatch.setattr(E,'namespace',lambda head:{'mock':'not-live'})
    monkeypatch.setattr(C.P,'synchronize',lambda head:None)
    class Head:
        tok=None;max_length=4096;sc08_batch=1
        def predict(self,c,body,side):
            v=float(sum(body)+sum(c['prompt'].encode()));self.last_activation=[v];return {'wide':-v}
    d,_,_=H.read_fixture();design=C.B.make_design(d,77,10,True)
    with E.ExactCache(tmp_path/'cache',{'mock':'not-live'}) as cache:cache.qualify([[1]],[(1.,[1.])])
    r=C.reuse_prefix(Head(),design,{},tmp_path,tmp_path/'cache',1)
    assert len(r['branches'])==4 and r['inputCalls']>0 and r['withinExperimentRepeatedInputs']>0
    assert r['cacheStats']['savedForwardCalls']>0
    assert r['qualification'].endswith('NOT_COMPLETE_ROUND_OR_FITNESS')
    assert all(x['overhead']['gameCalls']==2 and x['overhead']['appendCalls']>0 for x in r['branches'])


def test_last_logits_hook_preserves_other_arguments():
    torch=pytest.importorskip('torch')
    class Model(torch.nn.Module):
        def forward(self, x, **kwargs):return kwargs
    h=SimpleNamespace(model=Model());x=torch.tensor([1])
    with C.last_logits_only(h):assert h.model(x,keep=True)=={'keep':True,'logits_to_keep':1}
    assert h.model(x,keep=True)=={'keep':True}


def test_audit_committed_receipts_only(tmp_path):
    study=tmp_path/'study';plan={'tasks':[{'id':'one'}]};identity={'head':'same'}
    H.write(study/'plan.json',plan);H.write(study/'manifest.json',{'planHash':H.digest(plan),'sources':{'s':'x'}});H.write(study/'head-identity.json',identity)
    t=study/'transitions/one';H.write(t/'research-report.json',{'headIdentity':identity,'execution':{'batchSize':1}})
    for camp in ('base','mutant'):
        f=t/'campaigns'/camp;s={'a':1};ck={'binding':camp,'step':1,'state':s,'stateDigest':H.digest(s),'previousHash':'initial','kind':'action','receipt':{'decision':{'inputs':['a'*64,'b'*64],'keys':['a','b'],'scores':[1,2]}}};H.write(f/'step-00000001.json',ck)
        tick={'binding':camp,'step':2,'state':{'a':2},'stateDigest':H.digest({'a':2}),'previousHash':ck['stateDigest'],'kind':'tick'};H.write(f/'step-00000002.json',tick)
    (t/'head-observations.jsonl').write_text('abandoned',encoding='utf-8')
    r=C.audit_study(study);assert len(r['campaigns'])==2 and r['groups'][0]['candidateCalls']==4 and r['groups'][0]['repeatedInputs']==2
    tick['previousHash']='drift';H.write(f/'step-00000002.json',tick)
    with pytest.raises(H.Blocked,match='CHECKPOINT_CHAIN_DRIFT'):C.audit_study(study)
