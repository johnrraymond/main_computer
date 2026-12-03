"""Unit and small actual torch-operator end-to-end lifecycle tests; never load NanoJev weights."""
import copy, math, os
from pathlib import Path
from types import SimpleNamespace
from concurrent.futures import ProcessPoolExecutor
import multiprocessing as mp
import numpy as np
import pytest
from tools import nanojev_surface_diagnostic_math_0142 as N
from tools import nanojev_surface_diagnostic_live_0142 as L
from tools import nanojev_gamer_v1_surface_diagnostic_0142 as CLI


def kernel():
    rng=np.random.default_rng(142);J=rng.normal(size=(15,6));K=J@J.T;U,_=np.linalg.qr(rng.normal(size=(15,10)));return J,K,U,K@U,rng.normal(size=15)


def test_whitened_weight_norm_and_reconstruction():
    J,K,U,Y,r=kernel();W,A,geo=N.basis(U,Y)
    assert geo['rank']==6
    np.testing.assert_allclose(W.T@K@W,np.eye(6),atol=1e-9)
    np.testing.assert_allclose(A@A.T,K,atol=1e-8)
    u,p,_=N.solve(U,Y,r,.01)
    assert np.linalg.norm(J.T@u)<=.010000001
    np.testing.assert_allclose(K@u,p,atol=1e-9)


def test_bad_basis_rejected():
    _,K,U,Y,_=kernel()
    with pytest.raises(ValueError,match='NON_PSD'):N.basis(U,-Y)


def test_secant_exact_response_and_nullspace():
    J,K,U,Y,r=kernel();u,p,_=N.solve(U,Y,r,.03);Z=N.secant_response(Y,U,u,p)
    assert N.rel(Z,Y)<1e-8
    assert N.basis(U,Z)[2]['rank']==6


def test_secant_corrects_measured_perturbation():
    _,K,U,Y,r=kernel();u,p,_=N.solve(U,Y,r,.03);delta=1.03*p;Z=N.secant_response(Y,U,u,delta)
    coeff=np.linalg.lstsq(U,u,rcond=1e-10)[0]
    assert N.rel(Z@coeff,delta)<N.rel(Y@coeff,delta)


def test_group_matrix_matches_exact():
    _,K,U,Y,_=kernel();labels=[f'kind:{i//3}' for i in range(15)];q=N.response_features(U,Y,labels);P=np.zeros((15,5))
    for i in range(5):P[3*i:3*i+3,i]=1/math.sqrt(3)
    np.testing.assert_allclose(q['projected_gram'],P.T@K@P,atol=1e-8)
    for i in range(5):
        for j in range(5):assert q['block_frobenius'][i,j]==pytest.approx(np.linalg.norm(K[3*i:3*i+3,3*j:3*j+3]))


def test_subset_validation_excluded_from_fit():
    _,_,U,Y,r=kernel();lab=[f'{i%2}:{i//2}' for i in range(15)];v=N.subset_bakeoff(U,Y,r,lab,142)
    assert len(v['rows'])>0
    for x in v['rows']:assert not set(x['groups'])&set(v['validation_groups'])


def test_held_derivative_excluded_from_basis():
    _,_,U,Y,r=kernel();v=N.sketch_bakeoff(U,Y,r,[str(i) for i in range(15)],142)
    assert v['rows']
    for x in v['rows']:assert x['held_column'] not in x['columns']


def test_deck_determinism_and_split_disjointness():
    a=L.deck(142);assert a==L.deck(142);assert len({x['id'] for x in a})==len(a);assert all(x['answer']!=x['wrong'] for x in a)
    assert {x['split'] for x in a}=={'fit','dev','test'}
    assert not {x['question'] for x in a if x['split']=='fit'}&{x['question'] for x in a if x['split']=='test'}


def test_guard_distinguishes_accuracy_and_kl():
    a={'x':{'kind':'preserve','choice_correct':True,'free_correct':True},'y':{'kind':'math','choice_correct':False}}
    b={'x':{'kind':'preserve','choice_correct':True,'free_correct':True,'kl':.01},'y':{'kind':'math','choice_correct':True}}
    assert L.guard(a,b,.1)['passed'];b['x']['free_correct']=False;assert not L.guard(a,b,.1)['passed'];b['x']['free_correct']=True;b['x']['kl']=.2;assert not L.guard(a,b,.1)['passed']


def test_head_test_labels_do_not_change_predictions():
    rng=np.random.default_rng(142);x=rng.normal(size=(30,3));y=x@np.array([1.,2.,-3.]);a=N.ridge_head(x[:18],y[:18],x[18:24],y[18:24],x[24:],y[24:]);b=N.ridge_head(x[:18],y[:18],x[18:24],y[18:24],x[24:],y[24:]+123)
    assert a['alpha']==b['alpha'];assert a['predictions']==b['predictions'];assert a['test_rmse']<.1;assert b['test_rmse']>100


def test_worker_partial_column_rejected():
    _,_,U,Y,_=kernel()
    with pytest.raises(ValueError,match='UNPUBLISHED'):N.streamed_analysis('s',U.shape[1]+1,U,Y)


def test_spawn_worker_and_receipt():
    _,_,U,Y,_=kernel()
    with ProcessPoolExecutor(max_workers=1,mp_context=mp.get_context('spawn')) as ex:r=ex.submit(N.streamed_analysis,'snapshot',U.shape[1],U,Y).result(timeout=30)
    assert r['state']=='snapshot' and r['column_sha256']==N.digest([U.tolist(),Y.tolist()]);assert r['geometry']['rank']==6


class MatrixSurface:
    def __init__(self,K):self.K=K;self.count=0
    def product(self,q):self.count+=1;return self.K@q


def test_actual_probe_strategies_and_resume(tmp_path):
    rng=np.random.default_rng(1);J=rng.normal(size=(18,12));K=J@J.T;r=rng.normal(size=18);s=MatrixSurface(K);a=SimpleNamespace(seed=142,max_probes=10,probe_tolerance=.05);labels=[f'{i%3}:{i}' for i in range(18)];p=tmp_path/'p.json';version='1'*64
    with ProcessPoolExecutor(max_workers=1,mp_context=mp.get_context('spawn')) as pool:U,Y,rec=L.probe_surface(a,s,r,labels,version,p,executor=pool)
    assert s.count>=9;assert rec['streaming']['equivalent'];assert {x['method'] for x in rec['columns']}>=set(['random_groups','stratified_groups','coupling_diverse','uncertainty_priority','held_random'])
    prev=s.count;u,y,z=L.probe_surface(a,s,r,labels,version,p);assert s.count==prev and z['streaming']['product_cache_reused'];np.testing.assert_array_equal(u,U);np.testing.assert_array_equal(y,Y)
    saved=N.read(p);saved['Y'][0][0]+=1;N.atomic(p,saved)
    with pytest.raises(ValueError,match='JOURNAL_DRIFT'):L.probe_surface(a,s,r,labels,version,p)


def test_probe_resume_partial_preserves_prefix(tmp_path):
    rng=np.random.default_rng(31);J=rng.normal(size=(18,11));K=J@J.T;r=rng.normal(size=18);s=MatrixSurface(K);a=SimpleNamespace(seed=142,max_probes=10,probe_tolerance=.05);labels=[f'{i%3}:{i}' for i in range(18)];p=tmp_path/'p.json';version='a'*64
    U,Y,rec=L.probe_surface(a,s,r,labels,version,p);n=s.count;v=N.read(p);v['U']=U[:,:4].tolist();v['Y']=Y[:,:4].tolist();v['columns']=v['columns'][:4];v['data_sha256']=N.digest([v['U'],v['Y'],v['columns']]);v['complete']=False;N.atomic(p,v)
    u,y,z=L.probe_surface(a,s,r,labels,version,p);assert s.count-n==U.shape[1]-4;np.testing.assert_allclose(u,U);np.testing.assert_allclose(y,Y)


def test_hash_parent_and_restore(tmp_path):
    torch=pytest.importorskip('torch');m=torch.nn.Linear(2,3);p=tmp_path/'toy.pt';torch.save(tuple(x.detach().cpu() for x in m.parameters()),p);state=L.state_hash(m.parameters());info={'path':str(p),'expected_sha256':N.sha(p),'expected_state_sha256':state};s=L.load_parent(m,info)
    with torch.no_grad():next(m.parameters()).add_(2.)
    L.restore(tuple(m.parameters()),s);assert L.state_hash(m.parameters())==state
    with pytest.raises(ValueError,match='HASH_MISMATCH'):L.load_parent(m,{**info,'expected_sha256':'0'*64})


def test_real_torch_matrix_free_surface_matches_jacobian():
    torch=pytest.importorskip('torch');pytest.importorskip('tools.nanojev_gamer_v1_live_inverse_rewrite_0129');m=torch.nn.Linear(3,4,bias=False);torch.manual_seed(3);x=torch.randn(6,3)
    blocks=[lambda call,i=i:call(x[i]).reshape(-1) for i in range(6)]
    s=L.Surface(m,blocks,'cpu');J=torch.func.jacrev(lambda w:(x@w.T).flatten())(m.weight.detach()).reshape(24,-1).numpy();K=J@J.T;r=np.random.default_rng(2).normal(size=24);y=s.product(r);np.testing.assert_allclose(y,K@r,rtol=2e-6,atol=1e-5);assert s.stats['jvp']==1 and s.stats['vjp']==1
    z=np.zeros(24);z[0]=1;previous=s.stats['backward_blocks'];s.product(z);assert s.stats['backward_blocks']-previous==1


def test_full_toy_campaign_lifecycle(tmp_path,monkeypatch):
    torch=pytest.importorskip('torch');pytest.importorskip('tools.nanojev_gamer_v1_live_inverse_rewrite_0129')
    rows=L.deck(142,(2,2,2));fit=[r for r in rows if r['split']=='fit'];rng=np.random.default_rng(42);mat=torch.tensor(rng.normal(size=(len(fit),14)),dtype=torch.float32)
    class Model(torch.nn.Module):
        def __init__(self):super().__init__();self.w=torch.nn.Parameter(torch.full((14,),.01));self.config=SimpleNamespace(hidden_size=14)
        def forward(self,x):return x@(self.w+.1*self.w.square())
    model=Model();checkpoint=tmp_path/'student.pt';torch.save(tuple(p.detach().cpu() for p in model.parameters()),checkpoint);state=L.state_hash(model.parameters());info={'path':str(checkpoint),'expected_sha256':N.sha(checkpoint),'expected_state_sha256':state}
    class FakeFresh:
        def __init__(self,a,model,tok,rows):
            self.model=model;self.rows=rows;self.fit=fit;self.fit_blocks=[lambda call,i=i:call(mat[i]).reshape(1) for i in range(len(fit))];self.coordinate_labels=[('math' if r['kind']=='math' else 'preserve')+':'+r['id'] for r in fit];self.families=['new_math' if r['kind']=='math' else 'new_pres' for r in fit]
        def target(self):
            with torch.no_grad():z=model(mat).numpy().copy()
            return z+np.array([.02 if r['kind']=='math' else 0. for r in fit])
        def observe(self,rows,ref=None,generate=False):
            # Controlled fixture: no functional regression by construction; production guards tested separately.
            return {r['id']:{'kind':r['kind'],'family':r['family'],'choice_correct':True,'free_correct':False,'margin':1.,'kl':0.} for r in rows}, {r['id']:None for r in rows}
        def features(self,projection):
            w=model.w.detach().numpy();return {r['id']:((np.arange(14)*.01+int(r['id'][:4],16)/65536+w)@projection).tolist() for r in self.rows if r['kind']=='math'}
        def thinking(self,inv,projection):
            f=self.features(projection);return [{'id':r['id'],'mode':mode,'feature':(np.array(f[r['id']])*mult).tolist()} for r in self.rows if r['kind']=='math' and r['split']=='test' for mode,mult in [('empty',1.),('ordered',2.),('shuffled',.5)]]
        def thinking_generate(self,inv):return [{'id':r['id'],'mode':m,'correct':False} for r in self.rows if r['kind']=='math' and r['split']=='test' for m in ('empty','ordered','shuffled')]
    monkeypatch.setattr(L,'Fresh',FakeFresh)
    a=CLI.parse(['run','--device','cpu','--max-probes','9','--transport-probes','4','--head-width','16','--fit-per-family','2','--test-per-family','2'])
    source={'parents':{'112':{'arms':{k:{'steps':[{'common_after':0.}], 'planned_l2':[.0005]} for k in N.ARMS}}}}
    # Fresh-only fixture doesn't read the historical metrics. Actual matrix-free derivative operator and live
    # state mutations, guards, transport, feedback, fresh holdout lock, restoration and independent CPU worker.
    with ProcessPoolExecutor(max_workers=1,mp_context=mp.get_context('spawn')) as ex:
        result=L.parent_campaign(a,model,None,rows,source,'112',info,None,({'fixture':True},{'status':'FIXTURE'}),tmp_path/'run',ex)
    assert result['status']=='DIAGNOSTIC_COMPLETE';assert set(result['stages'])==set(N.STAGES);assert all(x['status'].startswith('MEASURED') for x in result['stages'].values());assert result['parent_restored'];assert L.state_hash(model.parameters())==state
    assert N.sha(checkpoint)==info['expected_sha256'];assert (tmp_path/'run'/'endpoint-lock.json').exists();assert result['derivatives_and_cost']['jvp']>=13


def test_real_report_if_available():
    path=os.environ.get('G12_0141_TEST_REPORT')
    if not path:pytest.skip('Set G12_0141_TEST_REPORT to validate exact historical evidence')
    r=N.read(path);out=N.offline(r);s=out['summary'];assert s['moves']==30 and s['pairs']==150 and s['qualified_arms']==15 and s['sign_prediction_correct']==29 and s['threshold_correct']==14 and s['potential_duplicate_pairs']==60
    bad=copy.deepcopy(r);bad['parents']['112']['arms']['natural']['steps'][0]['common_after']+=1
    with pytest.raises(ValueError,match='DIGEST_MISMATCH'):N.validate_report(bad)


def test_cli_audit_and_missing_parent_if_report_available(tmp_path):
    path=os.environ.get('G12_0141_TEST_REPORT')
    if not path:pytest.skip('Set G12_0141_TEST_REPORT for exact report CLI')
    args=['--source-report',path,'--root',str(tmp_path),'--device','cpu'];assert CLI.main(['audit',*args])==0;assert CLI.main(['run',*args])==2
    out=next((tmp_path/CLI.NAME).iterdir());r=N.read(out/'report.json');assert r['status']=='BLOCKED_NO_LIVE_DIAGNOSTICS' and len(r['coverage'])==12 and not r['production_modified'];assert not (out/'run.lock').exists()
