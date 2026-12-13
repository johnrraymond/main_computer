import json
from types import SimpleNamespace
import pytest
from tools import nanojev_sc27h_inference_bakeoff as H
from test_sc27_bounded_bakeoff import fixture_precheck


def tensor_fixture(monkeypatch):
    torch=pytest.importorskip('torch');torch.set_num_threads(1);torch.manual_seed(22)
    class Layer(torch.nn.Module):
        def __init__(self):
            super().__init__();self.linear=torch.nn.Linear(8,8)
        def forward(self,hidden_states,attention_mask=None,position_embeddings=None,use_cache=False):
            assert not use_cache
            # Causal computation with position embeddings and explicit kwargs.
            z=hidden_states+position_embeddings[0]
            return self.linear(z.cumsum(1)) + hidden_states
    class Backbone(torch.nn.Module):
        def __init__(self):
            super().__init__();self.layers=torch.nn.ModuleList([Layer() for _ in range(4)]);self.norm=torch.nn.LayerNorm(8);self.invocations=0
        def forward(self,input_ids,attention_mask,use_cache=False,return_dict=True):
            self.invocations+=1
            z=torch.nn.functional.one_hot(input_ids,num_classes=8).float();pos=torch.arange(z.shape[1]).reshape(1,-1,1).float()/100
            for n,layer in enumerate(self.layers):
                if n%2:z=layer(hidden_states=z,attention_mask=attention_mask,position_embeddings=(pos,pos),use_cache=use_cache)
                else:z=layer(z,attention_mask=attention_mask,position_embeddings=(pos,pos),use_cache=use_cache)
            return SimpleNamespace(last_hidden_state=self.norm(z))
    class Model(torch.nn.Module):
        def __init__(self):
            super().__init__();self.model=Backbone();self.lm_head=torch.nn.Linear(8,11,bias=False)
        def forward(self,input_ids,attention_mask,use_cache=False,return_dict=True,logits_to_keep=None):
            z=self.model(input_ids,attention_mask,use_cache,return_dict).last_hidden_state
            return SimpleNamespace(logits=self.lm_head(z if logits_to_keep is None else z[:,logits_to_keep]))
    m=Model().eval().requires_grad_(False);r=SimpleNamespace(torch=torch,model=m,layer=m.model.layers[1],tok=SimpleNamespace(pad_token_id=0),device='cpu',delta=torch.arange(8).float()/20,calls=0)
    monkeypatch.setattr(H.H,'encode_choice',lambda tok,q:([int(c) for c in q],[1,2]));r.forward=lambda q,level:H.H.Native.forward(r,q,level)
    items=[];enc={}
    for j,q in enumerate(('123','21','123412')):
        for a in (0,1,-1):
            idx=len(items);enc[idx]=H.H.encode_choice(r.tok,q);items.append(dict(index=idx,request=(q,a),expected=dict(id=str(j),channel='phase',W=100,reverse=False,**r.forward(q,a))))
    return r,items,enc


def test_actual_tensor_paths(monkeypatch):
    r,items,enc=tensor_fixture(monkeypatch)
    for e in ('vector','gather','bucket','branch'):
        groups=H.make_groups(items,enc,e,4);out={};before=r.calls;prefix=0
        for g in groups:
            v,parts,counts=(H.branch(r,g,enc) if e=='branch' else H.optimized(r,g,enc,e));out.update(zip([i['index'] for i in g],v));prefix+=counts['prefixRows']
            assert parts and all(t>=0 for t in parts.values())
            if e=='branch':assert counts['suffixRows']==3 and counts['prefixRows']==1
        assert r.calls-before==len(items)
        p=H.metrics(items,out,{},None,False)
        assert p['inputIdentity'] and p['maxLogitError']<1e-5 and p['maxChoiceMassError']<1e-6
        assert prefix==(3 if e=='branch' else 9)
        assert not any(l._forward_hooks or l._forward_pre_hooks for l in r.model.model.layers)


def test_bucket_reduces_padding(monkeypatch):
    r,items,enc=tensor_fixture(monkeypatch)
    def pad(e):return sum(len(g)*max(len(enc[i['index']][0]) for i in g) for g in H.make_groups(items,enc,e,2))
    assert pad('bucket')<=pad('gather')


def test_real_precheck_shape_and_binding(tmp_path,monkeypatch):
    _,r,folder,row=fixture_precheck(tmp_path,monkeypatch)
    donor=dict(layer=H.H.LAYER,strength=H.H.STRENGTH,donors=list(H.H.DONORS),delta=[1.,2.],deltaSHA256=H.H.digest([1.,2.]))
    H.H.save(folder/'intervention.json',donor)
    ref=tmp_path/'schedule-report.json';data=dict(status='SEQUENTIAL_ONLY',sources=H.M.sources(),precheck=dict(status='PASS'),calibration=dict(status='PASS'),binding=dict(row=row,precheckFiles=H.B.manifest(folder)),preparation='.')
    H.H.save(ref,data);report,items,ctx,row,retained=H.load_evidence(ref)
    assert len(items)==270 and len(H.select_screen(items))==54 and retained==donor
    assert len(H.make_groups(items,{},'branch',3))==90
    values={i['index']:i['expected'] for i in items};p=H.metrics(items,values,ctx,row,True)
    assert p['researchParityPassed'] and p['originalGatePassed']
    # Small numerical discrepancy is measured against both gates.
    values={k:dict(v,logits=[v['logits'][0]+.00002,v['logits'][1]]) for k,v in values.items()}
    p=H.metrics(items,values,ctx,row,True)
    assert not p['originalGatePassed'] and p['researchParityPassed']
    (folder/'intervention.json').write_text('{}')
    with pytest.raises(ValueError,match='REFERENCE_RECEIPT_DRIFT'):H.load_evidence(ref)


def test_resume_exact_completed_groups(tmp_path,monkeypatch):
    r,items,enc=tensor_fixture(monkeypatch);original=H.optimized;calls=[]
    def interrupted(*args):
        calls.append(1)
        if len(calls)==4:raise KeyboardInterrupt
        return original(*args)
    monkeypatch.setattr(H,'optimized',interrupted)
    with pytest.raises(KeyboardInterrupt):H.sweep(r,items,enc,{},None,'gather',2,False,tmp_path)
    assert len(H.B.read_json(tmp_path/'checkpoint.json')['batches'])==2
    monkeypatch.setattr(H,'optimized',original);before=r.calls
    result=H.sweep(r,items,enc,{},None,'gather',2,False,tmp_path)
    assert result['status']=='MEASURED' and result['requests']==9 and r.calls-before==7 # 5 remaining + 2 warmup
    before=r.calls;assert H.sweep(r,items,enc,{},None,'gather',2,False,tmp_path)==result and r.calls==before


def test_expansion_rejects_mutable_cache():
    torch=pytest.importorskip('torch')
    with pytest.raises(ValueError,match='UNSUPPORTED_SUFFIX_ARGUMENT'):H.expand_arg(object(),2,torch)
