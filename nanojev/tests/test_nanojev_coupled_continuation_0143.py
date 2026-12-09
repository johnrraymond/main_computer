from types import SimpleNamespace as NS
import math
import pytest
import torch
from tools import nanojev_gamer_v1_coupled_continuation_0143 as X


def fit_fixture(monkeypatch):
    class Toy(torch.nn.Module):
        def __init__(self):super().__init__();self.w=torch.nn.Parameter(torch.tensor([1.,2.,3.,4.]))
        def forward(self):return self.w.square()
    model=Toy();d=NS(ps=tuple(model.parameters()),device='cpu');s=NS(c=NS(A=NS(state_hash=lambda ps:str([p.detach().tolist() for p in ps]))));pa=NS(krylov=4,max_kl=.1,device='cpu')
    op=X.L.Operator(model,[lambda call:call()]);target=op.values().double()+torch.tensor([.1,.2,.3,.4],dtype=torch.double)
    fit={'historical':{'preservation':{'mean_kl':.001}}};counts={'choice':{'missing':[],'other_gains':[]}}
    monkeypatch.setattr(X.R,'fit_eval',lambda *a,**k:fit);monkeypatch.setattr(X.H,'gate',lambda *a:(True,{'kl':.001}));monkeypatch.setattr(X.H,'accuracy',lambda *a:(1.,counts));monkeypatch.setattr(X.A,'loss_sets',lambda *a:{'choice':[]})
    return model,d,s,pa,op,target,fit


def test_real_toy_inverse_relinearizes_and_searches(monkeypatch):
    m,d,s,pa,op,target,fit=fit_fixture(monkeypatch);before=m.w.detach().clone();at=[];propose=X.O.propose
    def witness(*a,**k):
        at.append(m.w.detach().clone());return propose(*a,**k)
    monkeypatch.setattr(X.O,'propose',witness)
    rec=X.pair(d,s,pa,op,target,op,target,fit,fit,'paired_preparation')
    assert rec['status']=='MEASURED' and rec['end']<rec['start'] and rec['pairs']<=10
    assert len(at)==2 and torch.equal(at[0],before) and not torch.equal(at[0],at[1])
    assert rec['moves'][1]['before']==pytest.approx(rec['moves'][0]['after'])
    assert rec['moves'][0]['actual_l2']<=X.RADIUS*1.01 and rec['moves'][1]['actual_l2']<=X.RADIUS*1.01
    assert rec['path_l2']==pytest.approx(sum(v['actual_l2'] for v in rec['moves']))
    assert sum(v['guard_tested'] for v in rec['moves'][1]['trials'])==1
    assert not torch.equal(before,m.w)


def test_second_guard_failure_restores_full_pair(monkeypatch):
    m,d,s,pa,op,target,fit=fit_fixture(monkeypatch);before=m.w.detach().clone();calls=[];p=X.O.propose
    def witness(*a,**k):calls.append(1);return p(*a,**k)
    monkeypatch.setattr(X.O,'propose',witness);monkeypatch.setattr(X.H,'gate',lambda *a:(len(calls)==1,{'kl':.001}))
    rec=X.pair(d,s,pa,op,target,op,target,fit,fit,'paired_preparation')
    assert rec['status']=='INCOMPLETE' and rec['moves'][0]['status']=='MEASURED' and rec['moves'][1]['status']=='NO_GUARDED_MOVE'
    assert torch.equal(before,m.w)


def test_exception_rolls_back(monkeypatch):
    m,d,s,pa,op,target,fit=fit_fixture(monkeypatch);before=m.w.detach().clone()
    def fail(*a,**k):raise RuntimeError('fixture')
    monkeypatch.setattr(X.R,'fit_eval',fail)
    with pytest.raises(RuntimeError,match='fixture'):X.pair(d,s,pa,op,target,op,target,fit,fit,'paired_expanded')
    assert torch.equal(before,m.w)


def test_nomination_requires_equal_derivatives_and_no_lost_control_capabilities():
    counts={'choice':{'missing':['x'],'other_gains':['z']}};ctrl={'pairs':10,'accuracy':.8,'counts':counts,'kl':.001,'common_residual':.1}
    rec={'status':'MEASURED','pairs':10,'derivatives':{'jvp':10,'vjp':10},'accuracy':.8,'counts':counts,'kl':.001,'end':.09}
    assert X.nominate(rec,ctrl)
    for change in ({'pairs':9},{'derivatives':{'jvp':9,'vjp':10}},{'end':.1001},{'kl':.0011},{'counts':{'choice':{'missing':['x','y'],'other_gains':['z']}}},{'counts':{'choice':{'missing':['x'],'other_gains':[]}}},{'status':'INCOMPLETE'}):assert not X.nominate({**rec,**change},ctrl)


def test_prefix_counts_rejected_work_and_actual_path():
    q={'trajectory':[{'common_residual':1.},{'common_residual':.9},{'common_residual':.8}], 'history':[{'accepted':False,'trials':[],'spent_pairs':5,'seconds':2.},{'accepted':True,'trials':[{'endpoint_selected':True,'movement':{'l2':.001}}],'spent_pairs':10,'seconds':4.},{'accepted':True,'trials':[{'endpoint_selected':True,'movement':{'l2':.002}}],'spent_pairs':15,'seconds':6.}]}
    r=X.control_prefix(q,2);assert r['common_residual']==.9 and r['pairs']==10 and r['path_l2']==.001 and r['accepted']==1 and r['gain_per_second']==pytest.approx(.025)


def test_independent_continuous_metrics_detect_change_without_accuracy_change():
    base=[{'id':'x','kind':'math','margin':.2},{'id':'y','kind':'math','margin':.4}];rows=[{**r,'margin':r['margin']+.1,'kl':.01,'choice_correct':True,'free_correct':False} for r in base]
    result=X.independent_metrics(base,rows)['math'];assert result['margin_rms_from_reference']==pytest.approx(.1) and result['mean_reference_kl']==pytest.approx(.01) and result['choice_correct']==2
    with pytest.raises(RuntimeError,match='INDEPENDENT_ALIGNMENT'):X.independent_metrics(base,rows[::-1])


def test_context_accepts_sealed_0140_without_failed_bakeoff_result(tmp_path,monkeypatch):
    source=tmp_path/'g1-g2-continuation-bakeoff-0140';old={'control':True};X.L.atomic(source/'identity.json',old)
    p0={'checkpoint_sha256':'parent'};q0={'trajectory':[{'common_residual':1.}],'final_counts':{'x':1}}
    s=NS(out139=source,id139=old,blocks={100:(tmp_path,p0,q0)})
    monkeypatch.setattr(X.B,'context',lambda a:s);allq={}
    for end in range(110,201,10):
        folder=X.B.block_folder(source,'control',end);folder.mkdir(parents=True);(folder/'receipt.json').write_text('{}');(folder/'student.pt').write_bytes(b'checkpoint');rr={'end':end,'checkpoint_sha256':str(end)};q={'trajectory':[{'common_residual':1.-(end-110)*.001,'counts':{'x':1}},{'common_residual':1.-(end-100)*.001,'counts':{'x':1}}],'final_counts':{'x':1},'stop':'STEP_LIMIT'};allq[end]=(rr,q)
    monkeypatch.setattr(X.H,'verify_block',lambda f,i,p,start,end:allq[end])
    args=NS(root=str(tmp_path),device='cuda',output=None,no_extension=False);x=X.context(args)
    assert x.parent[0]==source/'control'/'step-200'/'student.pt' and len(x.identity['parent_chain'])==10 and not x.out.exists() and not (source/'result.json').exists()
    (source/'control'/'step-200'/'receipt.json').unlink();s.out139=source;s.id139=old
    with pytest.raises(RuntimeError,match='MISSING_0140_CONTROL_200'):X.context(args)


def test_screen_reuses_receipt_and_rejects_tamper(tmp_path,monkeypatch):
    p=torch.nn.Parameter(torch.tensor([1.]));d=NS(ps=(p,));s=NS(c=NS(A=NS(state_hash=lambda ps:str(float(p.detach())))),out139=tmp_path,id139={'test':True});pa=NS(device='cpu');counts={'choice':{'missing':[],'other_gains':[]}};pr={'checkpoint_sha256':'parent','state_sha256':'1.0'};ctrl={'pairs':10,'common_residual':.1,'accuracy':1.,'counts':counts,'kl':.001};calls=[]
    def run(*a,**k):
        arm=a[-1];calls.append(arm);end={'paired_line_search':.09,'paired_preparation':.08,'paired_expanded':.11}[arm]
        with torch.no_grad():p.fill_(end)
        return {'arm':arm,'status':'MEASURED','end':end,'pairs':10,'derivatives':{'jvp':10,'vjp':10},'counts':counts,'accuracy':1.,'kl':.001,'path_l2':.0001,'state_sha256':str(float(p.detach()))}
    monkeypatch.setattr(X,'pair',run);folder=tmp_path/'window';args=(d,s,pa,None,None,None,None,None,None,pr,ctrl,folder)
    rr,q=X.screen(*args);assert q['winner']['arm']=='paired_preparation' and q['screen_pairs']==30 and float(p.detach())==1. and len(calls)==3
    assert X.screen(*args)==(rr,q) and len(calls)==3
    (folder/'student.pt').write_bytes(b'bad')
    with pytest.raises(RuntimeError,match='SCREEN_CHECKPOINT_DRIFT'):X.screen(*args)


def test_campaign_control_first_screen_extensions_and_fit_lock(tmp_path,monkeypatch):
    # Exercise orchestration with sealed fake checkpoints; real solver covered
    # independently above. Two windows prove cross-window cost comparison.
    monkeypatch.setattr(X,'END',220);monkeypatch.setattr(X.B,'reserve',lambda *a:None)
    p=tmp_path/'parent.pt';p.write_bytes(b'parent');counts={'choice':{'missing':[],'other_gains':[]}};states={p:1.};current=[1.];events=[]
    def point(v):return {'common_residual':v,'targeted_residual':8.,'accuracy':1.,'counts':counts,'kl':.001}
    q0={'trajectory':[point(1.)],'final_counts':counts,'stale':0};r0={'checkpoint_sha256':'parent','state_sha256':'parent'}
    s=NS(c=NS(),out139=tmp_path,id139={'test':1});x=NS(s=s,out=tmp_path,identity=s.id139,parent=(p,r0,q0));a=NS(no_extension=False);op=NS(values=lambda:torch.tensor([current[0]],dtype=torch.double));target=torch.zeros(1,dtype=torch.double)
    monkeypatch.setattr(X.H,'replay_checkpoint',lambda c,d,path,rr:current.__setitem__(0,states[path]));monkeypatch.setattr(X.R,'fit_eval',lambda *a,**k:{});monkeypatch.setattr(X.H,'accuracy',lambda *a:(1.,counts))
    def run(arm,offset,length,previous,stale):
        events.append((arm,offset));start=current[0];points=[point(start-i*.001) for i in range(length+1)];hist=[{'step':offset+i,'accepted':True,'spent_pairs':5*i,'seconds':float(i),'trials':[{'endpoint_selected':True,'movement':{'l2':.0001}}]} for i in range(1,length+1)];q={'trajectory':points,'history':hist,'final_counts':counts,'stop':'STEP_LIMIT','stale':0,'derivative_pairs':length*5,'seconds':float(length)};path=tmp_path/arm/f'{offset+length}.pt';path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'checkpoint');rr={'start':offset,'end':offset+length,'checkpoint_sha256':str(path),'state_sha256':str(path)};states[path]=points[-1]['common_residual'];current[0]=states[path];return path,rr,q
    def screen(d,s,pa,common,ct,targetop,tt,base,parent,pr,ctrl,folder):
        events.append(('screen',folder.name));assert (tmp_path/'control-complete.json').is_file();assert not (tmp_path/'fit-lock.json').exists();folder.mkdir(parents=True,exist_ok=True);path=folder/'student.pt';path.write_bytes(b'winner');states[path]=current[0]-.003;rr={'checkpoint_sha256':str(path),'state_sha256':str(path)};return rr,{'winner':{'arm':'paired_expanded','end':states[path],'counts':counts},'screen_pairs':30}
    monkeypatch.setattr(X,'screen',screen)
    controls,windows,endpoints,seal=X.campaign(a,x,None,None,op,target,None,None,None,run)
    assert events==[('control',200),('control',210),('screen','from-200'),('branch-200',202),('screen','from-210'),('branch-210',212)]
    assert seal['final_step']==220 and seal['pairs']==100 and set(controls)=={200,210,220}
    assert windows['200']['extension']['total_pairs_including_screen_and_reference']==80
    assert windows['200']['extension']['cost_matched_control']['step']==216
    assert windows['210']['extension']['cost_matched_control']['status']=='CONTROL_HORIZON_EXHAUSTED'
    assert set(endpoints)=={'control-200','control-210','control-220','winner-202','winner-212','branch-200-end-210','branch-210-end-220'}
    assert X.L.read(tmp_path/'fit-lock.json')['fresh_accessed_during_fit'] is False


def test_phase_independent_detector_handles_reverse():
    phase={'qualified':True,'phase_agreement_either':1.,'wobble':{'odd_even_weight_ratio':.4,'observed_wobble':False}}
    p=X.phase_description(phase);assert p['large_phase']=='even' and p['observed_either_phase']
    assert not X.phase_description({**phase,'phase_agreement_either':.7})['observed_either_phase']
