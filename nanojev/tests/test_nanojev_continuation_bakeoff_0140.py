from types import SimpleNamespace
import hashlib
import numpy as np
import pytest
import torch
from tools import nanojev_gamer_v1_continuation_bakeoff_0140 as B


def test_reduced_functional_bound_and_null_space():
    # Two output channels, third parameter is an exact null direction of F.
    mat=torch.tensor([[30.,0.,0.],[0.,15.,0.],[1000.,1000.,0.],[0.,0.,1000.]],dtype=torch.double)
    r=torch.tensor([0.,0.,1.,.5],dtype=torch.double)
    for name in ('null_space','constrained','hierarchical','layer_selective'):
        z,info=B.reduced(name,mat,r,2,.0005,np.array([True,False]))
        assert z is not None
        assert (mat@z)[:2].norm()<=B.PREDICTED_DRIFT*1.000001
        assert z.norm()<=.000500001
        assert info['predicted_axis_gain']>0
        if name=='null_space':assert (mat@z)[:2].norm()<1e-10
    z,info=B.reduced('null_space',torch.eye(2,dtype=torch.double),torch.ones(2,dtype=torch.double),2,.0005)
    assert z is None and info['status']=='NO_REDUCED_NULL_SPACE'


def test_screen_real_adjoint_and_rollback(tmp_path,monkeypatch):
    class Toy(torch.nn.Module):
        def __init__(self):super().__init__();self.p=torch.nn.Parameter(torch.tensor([1.,2.,3.]))
        def forward(self,input_ids,**kw):
            x=input_ids.float().unsqueeze(-1)*self.p
            return SimpleNamespace(hidden_states=(x,x.square()))
    model=Toy();d=SimpleNamespace(model=model,device='cpu',ps=tuple(model.parameters()));x=torch.tensor([[1,2,3,4],[3,2,1,0]]);b=SimpleNamespace(x=x,mask=torch.tensor([[1,1,1,1],[1,1,1,0]]),length=torch.tensor([4,3]));banks={'preservation':[b,b]};refs={'preservation':B.W.PolarReference(B.W.anchors(d,banks['preservation']))}
    common=B.L.Operator(model,[lambda call:call(input_ids=x).hidden_states[0][0,0,:1].flatten()]);ct=common.values().double()+.1
    with torch.no_grad():model.p[1].add_(.02);model.p[2].add_(.02)
    def state_hash(ps):return hashlib.sha256(b''.join(p.detach().cpu().numpy().tobytes() for p in ps)).hexdigest()
    before=state_hash(d.ps);s=SimpleNamespace(c=SimpleNamespace(A=SimpleNamespace(state_hash=state_hash)));pa=SimpleNamespace(device='cpu',max_kl=.1);fit={'historical':{'preservation':{'mean_kl':.001}}}
    monkeypatch.setattr(B.R,'fit_eval',lambda *a,**k:fit);monkeypatch.setattr(B.H,'gate',lambda *a:(True,{'kl':.001}));monkeypatch.setattr(B.A,'loss_sets',lambda *a:{'choice':[]});monkeypatch.setattr(B.H,'accuracy',lambda *a:(1.,{'choice':1}))
    result=B.screen(d,s,pa,common,ct,banks,refs,fit,fit,tmp_path,{'state_sha256':before})
    assert result['selected'] is not None
    assert result['selected']['functional_vector_drift']<=.001000001
    assert max(result['derivative_calls'].values())<=14
    assert state_hash(d.ps)==before
    assert B.L.sha(tmp_path/'student.pt')==result['checkpoint_sha256']
    B.R.load_checkpoint(tmp_path/'student.pt',d.ps,result['checkpoint_sha256']);assert state_hash(d.ps)==result['selected']['state_sha256']


def test_extension_refuses_stalled_or_unproductive_branch():
    def q(odd,even,ratio,acc):
        rows=[{'step':i,'accepted':True,'weight_l2':odd if i%2 else even,'reduction':.01,'targeted_residual':1.,'kl':.001} for i in range(101,111)]
        return {'phase':B.A.polarity(rows),'common_ratio':ratio,'optimizer_seconds':1.,'trajectory':[{'common_residual':ratio}], 'guard_pass':True,'final_accuracy':acc}
    c=q(3,1,.9,1.);assert B.eligible_extension(c,q(1,1.1,.8,1.))
    assert not B.eligible_extension(c,q(1,3,.8,1.))
    assert not B.eligible_extension(c,q(1,1.1,.95,1.))
    assert not B.eligible_extension(c,q(1,1.1,.8,.9))


def test_result_reuse_rejects_tampered_assets(tmp_path):
    p=tmp_path/'test.txt';p.write_text('x');B.L.atomic(tmp_path/'result.json',{'identity':'i','assets':{'test.txt':B.L.sha(p)}})
    assert B.verify_result(tmp_path,'i')['identity']=='i'
    p.write_text('y')
    with pytest.raises(RuntimeError,match='RESULT_DRIFT'):B.verify_result(tmp_path,'i')


def test_cost_comparator_counts_rejected_attempts_and_spills_into_next_block():
    def q(start):
        return {'history':[{'step':start+1,'spent_pairs':5,'accepted':False},{'step':start+2,'spent_pairs':10,'accepted':True}], 'trajectory':[{'common_residual':1.,'accuracy':1.,'kl':0.},{'common_residual':.9,'accuracy':1.,'kl':0.}], 'derivative_pairs':10}
    blocks={'110':(None,{'start':100},q(100)),'120':(None,{'start':110},q(110))}
    row=B.cost_comparator(blocks,100,12);assert row['pairs']==15 and row['step']==111 and row['status']=='MATCHED_OR_EXCEEDED'
    assert B.cost_comparator(blocks,100,21)['status']=='CONTROL_HORIZON_EXHAUSTED'
