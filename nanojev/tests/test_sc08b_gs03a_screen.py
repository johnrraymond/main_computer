"""Screen selection, safe reuse, and training schedule tests."""
import numpy as np
import pytest
from tools import nanojev_sc08b_gs03a as A
from tools import nanojev_sc08b_gs03a_screen as S
from tools import nanojev_qwen_c0_compressive_train as C


def deck():
    rows=A.synthetic(20261210,(60,20,34))
    for split in S.CAPS:
        for f in range(146):
            for source,size in [('historical_certified',12 if split=='train' else 3),('new_certified_game',2)]:
                if split=='regression' and source!='historical_certified' or split=='exam' and source=='historical_certified':continue
                g=f'{split}:{source}:{f}'
                for i in range(size):rows.append(A.row(split,'game:'+str(f),g,g+':'+str(i),i,source=source,case=str(i)))
        if split!='regression':
            for f in range(9):
                for level in range(2):
                    g=f'{split}:ai15:{f}:{level}'
                    for i in range(8):rows.append(A.row(split,'AI15:'+str(f),g,g+':'+str(i),i,source='AI15_native_scalar',case=str(i)))
        for n in range({'train':18,'dev':6,'exam':12,'regression':9}[split]):
            role=(('ruler','military','commerce') if split=='regression' else ('ruler','industry','military','civic','intelligence','commerce'))[n%(3 if split=='regression' else 6)];g=f'{split}:strategic:{n}';size={'ruler':14,'military':9,'industry':5,'civic':5,'intelligence':13,'commerce':67}[role]
            for i in range(size):rows.append(A.row(split,'strategic:'+role,g,g+':'+str(i),i,source='authoritative_counterfactual',case=str(i),truth=float(i),metrics={k:i for k in A.METRICS},world=f'{split}:world:{n//3}'))
    return rows


def test_bounded_whole_group_screen():
    old=deck();rows=S.select_screen(old,20261210);audit=A.deck_audit(rows)
    assert all(.8*n<=audit['counts'][s]<=n for s,n in S.CAPS.items()) and audit['uniquePrompts']<=1140
    for split in S.CAPS:
        oldg=A.groups(old,split);newg=A.groups(rows,split)
        assert all([old[i] for i in oldg[g]]==[rows[i] for i in j] for g,j in newg.items())
    assert len([g for g,j in A.groups(rows,'regression').items() if rows[j[0]]['family'] in ('strategic:ruler','strategic:military')])==6
    mutated=[dict(r,target=-r['target']) for r in old]
    assert [r['prompt'] for r in S.select_screen(mutated,20261210)]==[r['prompt'] for r in rows]
    assert S.select_screen(old,20261210)==rows


def test_parent_cache_verified_partial(tmp_path):
    prompts=[f'q{i}' for i in range(70)];ident={'deck':'test'};folder=tmp_path/'features/lora';folder.mkdir(parents=True);p=folder/'000000.npz';x=np.arange(32*4*2).reshape(32,4,2).astype(np.float32);scores=np.arange(32,dtype=float)
    S.atomic_npz(p,x=x,scores=scores);receipt={'key':S.digest([ident,'lora',0,prompts[:32]]),'sha256':S.sha(p),'conditioningTokens':0,'inputHashes':[S.digest(q) for q in prompts[:32]]};S.write(p.with_suffix('.json'),receipt)
    result=S.import_parent_chunks(tmp_path,prompts,['q2','q31','q38'],'lora',ident,S.digest)
    assert set(result)=={'q2','q31'} and np.array_equal(result['q2'][0],x[2]) and result['q31'][1]==31
    assert S.sha(p)==receipt['sha256']
    receipt['inputHashes'][2]='bad';S.write(p.with_suffix('.json'),receipt)
    with pytest.raises(ValueError,match='PARENT_INPUT_TOKEN_DRIFT'):S.import_parent_chunks(tmp_path,prompts,['q2'],'lora',ident,S.digest)
    with pytest.raises(ValueError,match='PARENT_FEATURE_CACHE_DRIFT'):S.import_parent_chunks(tmp_path,prompts,['q2'],'lora',{'deck':'other'},S.digest)


def test_short_schedule_and_resume(tmp_path,monkeypatch):
    import torch
    torch.set_num_threads(1);rows=A.synthetic(1,(2,1,1));rows += [dict(r,split='regression',group='reg:'+r['group']) for r in rows if r['split']=='exam'];x=np.random.default_rng(7).normal(size=(len(rows),8)).astype(np.float32)
    monkeypatch.setattr(S,'STEPS',(0,1,2,3,4));plan={'seed':1,'steps':4,'batch_groups':2};report=S.train_arm(torch,C,x,rows,'pairwise',None,tmp_path,plan,'cpu');assert [v['step'] for v in report['history']]==[0,1,2,3,4]
    assert S.train_arm(torch,C,x,rows,'pairwise',None,tmp_path,plan,'cpu')['history']==report['history']


def test_mixed_capture_and_local_resume(tmp_path,monkeypatch):
    import torch
    from types import SimpleNamespace
    from contextlib import nullcontext
    from tools import nanojev_ai15_native as N
    class Model(torch.nn.Module):
        def __init__(self):super().__init__();self.w=torch.nn.Parameter(torch.ones(2));self.config=SimpleNamespace(hidden_size=2)
        def disable_adapter(self):return nullcontext()
    model=Model();head=SimpleNamespace(torch=torch,model=model,tok=object(),a=SimpleNamespace(device='cpu'),identity={'model':'test'},net=None)
    old=[{'prompt':f'q{i}'} for i in range(70)];rows=[old[i] for i in (2,31,32,38,69)];parent=tmp_path/'parent';root=tmp_path/'screen';root.mkdir();parent.mkdir()
    pp={'sources':{'original':'a'},'headIdentity':head.identity,'context':1024};plan={**pp,'sources':{'screen':'b'}}
    monkeypatch.setattr(N,'tok_signature',lambda tok:'tok');monkeypatch.setattr(N,'native_ids',lambda tok,p,*a,**k:[int(p[1:])]);
    def features(torch,model,tok,p,*args):
        i=int(p[1:]);return np.full((4,2),i,np.float32),A.digest([i])
    class Interrupted(Exception):pass
    def interrupted(torch,model,tok,p,*args):
        if p=='q32':raise Interrupted()
        return features(torch,model,tok,p,*args)
    monkeypatch.setattr(A,'capture_features',interrupted);monkeypatch.setattr(S,'capture_features',features);monkeypatch.setattr(C,'eval_heads',lambda torch,net,x,*args:(x[:,0]*2,))
    with pytest.raises(Interrupted):A.cache_capture(head,old,parent,pp)
    saved=A.sha(parent/'features/lora/000000.npz');x,n=S.cache_capture(head,rows,root,plan,parent,old,pp);report=A.read(root/'capture-report.json')['modes']
    assert report['lora']['importedParentThisInvocation']==2 and report['lora']['liveCallsThisInvocation']==3 and report['base']['liveCallsThisInvocation']==5
    assert n.tolist()==[4,62,64,76,138] and np.all(x['lora']==x['base']) and A.sha(parent/'features/lora/000000.npz')==saved
    x2,n2=S.cache_capture(head,rows,root,plan,parent,old,pp);report=A.read(root/'capture-report.json')['modes'];assert all(v['liveCallsThisInvocation']==0 and v['reusedLocalThisInvocation']==5 for v in report.values()) and np.array_equal(n,n2)
    model.w.data.add_(1)
    another=tmp_path/'another';another.mkdir()
    with pytest.raises(ValueError,match='PARENT_CAPTURE_IDENTITY_DRIFT'):S.cache_capture(head,rows,another,plan,parent,old,pp)
