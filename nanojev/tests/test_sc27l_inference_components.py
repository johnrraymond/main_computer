import math
from types import SimpleNamespace
import pytest
from tools import sc27l_inference_components as L
from tools import nanojev_sc27k_neural_ladder as N
from test_sc27h_inference_bakeoff import tensor_fixture


def test_multitriplet_branch_reuses_prefix_and_preserves_rows(monkeypatch):
    r,items,encoded=tensor_fixture(monkeypatch);before=r.calls;invocations=r.model.model.invocations
    ex=L.Executor(r,L.Spec(engine='branch'));groups=L.branch_groups(items,encoded,2);assert [len(g) for g in groups]==[6,3]
    out={}
    for g in groups:
        vals,_=ex.read(g,encoded);out.update((i['index'],v) for i,v in zip(g,vals))
    assert r.calls-before==9 and r.model.model.invocations-invocations==2
    assert ex.backboneForwards==ex.suffixReplays==2
    for i in items:
        v=out[i['index']];ref=i['expected'];assert max(abs(x-y) for x,y in zip(v['logits'],ref['logits']))<1e-5
        assert abs(v['choiceProbabilityMass']-ref['choiceProbabilityMass'])<1e-6
    assert not any(m._forward_hooks or m._forward_pre_hooks for m in r.model.model.layers)


def test_eager_vector_and_bucket_tensor_paths(monkeypatch):
    r,items,enc=tensor_fixture(monkeypatch)
    for engine in ('eager','vector','bucket','gather','legacy'):
        ex=L.Executor(r,L.Spec(engine=engine));before=r.calls;out={}
        for g in L.groups_for(items,enc,ex.spec,1 if engine=='legacy' else 4):
            v,_=ex.read(g,enc);out.update(zip([i['index'] for i in g],v))
        assert r.calls-before==len(items)
        for i in items:
            v=out[i['index']];assert max(abs(x-y) for x,y in zip(v['logits'],i['expected']['logits']))<1e-5


def test_persistent_kv_reuses_exact_prefix_with_distinct_suffixes():
    torch=pytest.importorskip('torch');torch.manual_seed(7)
    class Cache:
        def __init__(self,x):self.x=x
        def get_seq_length(self):return self.x.shape[1]
        def batch_repeat_interleave(self,n):self.x=self.x.repeat_interleave(n,dim=0)
    class Layer(torch.nn.Module):
        def forward(self,x):return x
    class Backbone(torch.nn.Module):
        def __init__(self):super().__init__();self.layers=torch.nn.ModuleList([Layer()])
        def forward(self,input_ids,attention_mask,use_cache,return_dict,past_key_values=None):
            full=torch.cat((past_key_values.x,input_ids),dim=1) if past_key_values is not None else input_ids
            # Actual causal tensor computation; same prefix and changed suffix.
            z=torch.nn.functional.one_hot(full,num_classes=8).float().cumsum(1)[:,-input_ids.shape[1]:];z=self.layers[0](z)
            if past_key_values is not None:past_key_values.x=full
            return SimpleNamespace(last_hidden_state=z,past_key_values=Cache(full) if use_cache else None)
    class Model(torch.nn.Module):
        def __init__(self):super().__init__();self.model=Backbone();self.lm_head=torch.nn.Linear(8,11,bias=False)
    model=Model().eval().requires_grad_(False);r=SimpleNamespace(torch=torch,model=model,layer=model.model.layers[0],tok=SimpleNamespace(pad_token_id=0),device='cpu',delta=torch.arange(8).float()/20,calls=0)
    items=[dict(index=i,request=('q'+str(i),d)) for i,d in enumerate((0,1,-1))];enc={0:([1,2,3,4],[1,2]),1:([1,2,5],[1,2]),2:([1,2,6,7],[1,2])}
    kv=L.Executor(r,L.Spec(engine='kv'));kv.prepare(enc);assert kv.prefixWidth==2
    a,_=kv.read(items[:1],enc);b,_=kv.read(items[1:],enc)
    eager=L.Executor(r,L.Spec(engine='eager'));ref,_=eager.read(items,enc)
    assert kv.prefixHits==1 and kv.prefixMisses==1 and kv.crossPromptHits==2 and kv.reusedTokens==4 and kv.backboneForwards==3
    assert all(c.get_seq_length()==2 for c in kv.cache.values())
    for v,z in zip(a+b,ref):assert max(abs(x-y) for x,y in zip(v['logits'],z['logits']))<1e-6


def test_component_inventory_and_ladder_unchanged():
    specs=list(L.component_specs(L.Spec('fp16-weights')))
    assert {'legacy','vector','bucket','eager','kv','kv64','graph','compile','triton'}<={s.engine for s in specs}
    assert {'MATH','FLASH_ATTENTION','EFFICIENT_ATTENTION','CUDNN_ATTENTION'}<={s.kernel for s in specs}
    assert {'original','prose','records'}=={s.form for s in specs}
    assert {'bf16-prefix','bf16-suffix','fp16-prefix','fp16-suffix','tf32-prefix','tf32-suffix'}<={s.precision for s in specs}
    assert [p.requests for p in N.PROFILES]==[1,1,2,6,6,18,30,60,90,90]


def test_triton_readout_gpu_optional():
    torch=pytest.importorskip('torch')
    if not torch.cuda.is_available():pytest.skip('GPU required for native Triton test')
    tr=pytest.importorskip('tools.sc27l_triton_readout');z=torch.randn(3,151937,device='cuda');lab=torch.tensor([[5,6],[7,8],[9,10]],device='cuda')
    v=tr.readout(z,lab);ab=z.gather(1,lab);mass=(ab.logsumexp(1)-z.logsumexp(1)).exp();ref=torch.cat((ab,mass[:,None]),1).cpu().tolist()
    assert max(abs(x-y) for a,b in zip(v,ref) for x,y in zip(a,b))<1e-5


def test_screen_orchestration_selects_global_batch_and_branch(tmp_path,monkeypatch):
    from test_sc27_bounded_bakeoff import fixture_precheck
    _,_,folder,row=fixture_precheck(tmp_path,monkeypatch);items,ctx=N.K.B.precheck_workload(folder,row)
    import torch
    class R:
        def __init__(self):self.torch=torch;self.calls=0
        def assert_frozen(self):pass
    monkeypatch.setattr(N,'load',lambda *a:R())
    monkeypatch.setattr(N.I,'encode',lambda r,rows,ctx,form:({i['index']:([1,2],[1,2]) for i in rows},0.))
    monkeypatch.setattr(L.Executor,'read',lambda self,g,enc:([None]*len(g),1.))
    calls=[]
    def cell(r,spec,rows,encoded,width,repeats,root):
        calls.append((spec,width,len(rows)));v=1.
        if spec.engine=='gather' and spec.precision=='fp16-weights' and width==1:v=30.
        if spec.engine=='gather' and spec.precision=='bf16-weights' and width==8:v=60.
        if spec.engine=='branch' and spec.precision=='fp32' and width==4:v=70.
        result=dict(status='MEASURED',spec=L.asdict(spec),precision=spec.precision,batch=width,requests=len(rows),seconds=len(rows)/v,requestsPerSecond=v)
        N.H.save(root/f'{spec.name}-b{width}.json',dict(result=result,rows=[]));return result
    monkeypatch.setattr(N,'screen_cell',cell)
    report={'screen':[]};args=SimpleNamespace(skip_compile=False,repeats=1)
    single,batch,direction,branch=N.benchmark(args,{}, {},items,ctx,tmp_path/'screen',report)
    assert single['precision']=='fp16-weights' and batch['precision']=='bf16-weights' and batch['batch']==8
    assert direction==batch and branch['precision']=='fp32' and branch['batch']==4
    assert all((L.Spec(p),w,18) in calls for p in L.PRECISIONS for w in L.WIDTHS)
    assert all(n==54 if s.engine=='branch' else n==18 for s,w,n in calls)
