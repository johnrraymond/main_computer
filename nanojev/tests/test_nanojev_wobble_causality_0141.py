from types import SimpleNamespace as NS
import math
import pytest
import torch
from tools import nanojev_gamer_v1_wobble_causality_0141 as X


def test_schedules_are_equal_path_and_control_phase():
    a,b=.00050017889565,.000026351851
    for arm in X.ARMS:
        p,q=X.schedule(a,b,arm)
        assert math.isclose(p+q,a+b,rel_tol=1e-12)
        assert 0<min(p,q)<=max(p,q)<X.RESEARCH_CAP
    assert X.schedule(a,b,'reversed')==pytest.approx((b,a))
    assert X.amp(*X.schedule(a,b,'suppressed'))==pytest.approx(X.amp(a,b)/2)
    assert X.amp(*X.schedule(a,b,'amplified'))>X.amp(a,b)
    assert X.amp(*X.schedule(a,b,'equal'))==0


def test_live_derivatives_relinearize_and_rejected_guard_restores(monkeypatch):
    class Toy(torch.nn.Module):
        def __init__(self):super().__init__();self.w=torch.nn.Parameter(torch.tensor([1.,2.,3.,4.]))
        def forward(self):return self.w.square()
    model=Toy();d=NS(ps=tuple(model.parameters()),device='cpu');s=NS(c=NS());pa=NS(krylov=4,max_kl=.1,device='cpu')
    op=X.L.Operator(model,[lambda call:call()]);ct=op.values().double()+torch.tensor([.1,.2,.3,.4],dtype=torch.double);tt=ct.clone();fit={'historical':{'preservation':{'mean_kl':.001}}}
    monkeypatch.setattr(X.R,'fit_eval',lambda *a,**k:fit)
    monkeypatch.setattr(X.H,'gate',lambda *a:(True,{'kl':.001}))
    monkeypatch.setattr(X.H,'accuracy',lambda *a:(1.,{'choice':1}))
    monkeypatch.setattr(X.A,'loss_sets',lambda *a:{'choice':[]})
    init=model.w.detach().clone();before=op.values().double();goal=.0003
    q,prior,delta=X.one(d,s,pa,op,ct,op,tt,fit,fit,goal)
    assert q['status']=='MEASURED' and q['movement_matched'] and X.relmatch(q['actual_l2'],goal)
    assert q['common_after']<q['common_before'] and torch.equal(delta,op.values().double()-before)
    assert not torch.equal(init,model.w)
    mid=model.w.detach().clone();q2,_,_=X.one(d,s,pa,op,ct,op,tt,fit,prior,.0001)
    assert q2['status']=='MEASURED' and q2['common_before']==pytest.approx(q['common_after'])
    assert not torch.equal(mid,model.w)
    old=model.w.detach().clone();monkeypatch.setattr(X.H,'gate',lambda *a:(False,{'kl':.2}))
    q3,_,delta=X.one(d,s,pa,op,ct,op,tt,fit,prior,.0001)
    assert q3['status']=='FIT_GUARD_REJECTED' and delta is None and torch.equal(old,model.w)


def test_unreachable_budget_restores(monkeypatch):
    p=torch.nn.Parameter(torch.tensor([1e9]));d=NS(ps=(p,));pa=NS(krylov=4,device='cpu');op=NS(values=lambda:p.detach().double(),calls={'jvp':0,'vjp':0});target=op.values()+1.
    monkeypatch.setattr(X.O,'propose',lambda *a:((torch.ones_like(p),),1.,torch.ones(1),{}))
    q,_,delta=X.one(d,NS(),pa,op,target,op,target,{}, {},1e-5)
    assert q['status']=='MOVEMENT_BUDGET_UNREACHABLE' and delta is None and float(p.detach())==1e9


def test_replay_mismatch_rejected():
    row={'weight_l2':.0001};point={'common_residual':.1,'targeted_residual':8.,'kl':.0003,'counts':{'a':1}}
    rec={'guard_pass':True,'pairs':5,'actual_l2':.0001,'common_after':.1,'targeted_after':8.,'kl':.0003,'counts':{'a':1}}
    assert X.replay_match(rec,row,point)
    assert not X.replay_match({**rec,'actual_l2':.0002},row,point)
    assert not X.replay_match({**rec,'counts':{'a':0}},row,point)


def test_comparison_rejects_cost_mismatch_or_guard_failure():
    def arm(gain,path=.0002,pairs=10,qualified=True):
        return {'qualified':qualified,'derivatives':{'jvp':pairs,'vjp':pairs},'summary':{'path_l2':path,'functional_gain':gain,'gain_per_pair':gain/pairs,'normalized_amplitude':.5,'signed_amplitude':.5,'targeted_change':0.,'second_gain_per_weight':4.,'functional_increment_cosine':-.9},'independent_sets':{'x':['a']}}
    data={'natural':arm(.01),'amplified':arm(.02),'equal':arm(.03,path=.0003),'reversed':arm(.04,pairs=9),'suppressed':arm(.05,qualified=False)}
    q=X.compare(data);assert q['amplified']['matched'] and q['amplified']['gain_difference_vs_natural']==pytest.approx(.01)
    for name in ('equal','reversed','suppressed'):assert not q[name]['matched'] and q[name]['gain_difference_vs_natural'] is None


def test_receipt_tamper_guard(tmp_path):
    fit=tmp_path/'fit-before-independent.json';report=tmp_path/'report.json';X.L.atomic(fit,{'fit':1});X.L.atomic(report,{'report':1});X.L.atomic(tmp_path/'receipt.json',{'identity':'i','parent_state_sha256':'p','parent_fresh_sha256':'f','report_sha256':X.L.sha(report),'fit_sha256':X.L.sha(fit),'endpoint_sha256':None})
    assert X.asset_report(tmp_path,'i','p','f')=={'report':1}
    with pytest.raises(RuntimeError,match='ARM_RECEIPT_DRIFT'):X.asset_report(tmp_path,'i','p','other')
    X.L.atomic(report,{'report':2})
    with pytest.raises(RuntimeError,match='ARM_RECEIPT_DRIFT'):X.asset_report(tmp_path,'i','p','f')


def test_context_uses_sealed_control_coordinates_and_never_writes_source(tmp_path,monkeypatch):
    import numpy as np
    source=tmp_path/'g1-g2-continuation-bakeoff-0140';identity={'control':'test'};X.L.atomic(source/'identity.json',identity)
    p0={'checkpoint_sha256':'parent','state_sha256':'parent_state'};q0={'trajectory':[{'common_residual':1.}],'final_counts':{'x':1}}
    s=NS(out139=source,id139=identity,blocks={100:(tmp_path,p0,q0)})
    monkeypatch.setattr(X.B,'context',lambda a:s)
    allq={}
    for end in (110,120):
        folder=X.B.block_folder(source,'control',end);folder.mkdir(parents=True)
        points=[{'common_residual':1.-(i-100)*.001,'counts':{'x':1},'targeted_residual':8.,'kl':.001} for i in range(end-10,end+1)]
        rr={'end':end,'checkpoint_sha256':str(end)};q={'stop':'STEP_LIMIT','history':[{'accepted':True}]*10,'trajectory':points,'final_counts':{'x':1},'diagnostic_assets':{}}
        for step in range(end-10,end+1):
            name=f'replay-{step:04d}.npz';np.savez(folder/name,functional=np.array([step]),targeted=np.array([8.]));q['diagnostic_assets'][name]=X.L.sha(folder/name)
        X.L.atomic(folder/'receipt.json',rr);allq[end]=(rr,q)
    monkeypatch.setattr(X.H,'verify_block',lambda f,i,p,start,end:allq[end]);monkeypatch.setattr(X.W,'fit_rows',lambda q:[{'step':step,'weight_l2':.0001 if step%2 else .00002} for step in range(101,121)])
    monkeypatch.setattr(X.L,'sha',X.L.sha)
    args=NS(root=str(tmp_path),device='cuda',output=None,parents=[100,112,118],retain_endpoints=False)
    before={p.relative_to(source).as_posix():X.L.sha(p) for p in source.rglob('*') if p.is_file()};x=X.context(args)
    assert x.parents==(100,112,118) and x.coordinates[112][0][0]==112 and not x.out.exists()
    assert before=={p.relative_to(source).as_posix():X.L.sha(p) for p in source.rglob('*') if p.is_file()}
    (source/'control'/'step-120'/'replay-0112.npz').write_bytes(b'tamper')
    with pytest.raises(RuntimeError,match='SEALED_COORDINATE_DRIFT'):X.context(args)
