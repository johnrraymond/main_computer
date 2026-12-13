"""Bounded experimental inference components. No training or production selection.
The executor owns its cache/graph/compiler state; never share it across readers.
"""
from __future__ import annotations
import contextlib, copy, importlib.util, math, time
from collections import OrderedDict
from dataclasses import dataclass, asdict
from tools import nanojev_sc27i_recovery_bakeoff as I
K,H,A=I.K,I.H,I.A

@dataclass(frozen=True)
class Spec:
    precision: str='fp32'
    engine: str='gather'
    kernel: str='default'
    form: str='original'
    @property
    def name(self):return '-'.join((self.precision,self.engine,self.kernel,self.form))
    @property
    def storage(self):return self.precision if self.precision.endswith('-weights') else 'fp32'
    @property
    def kind(self):return 'fp32' if self.storage!='fp32' else self.precision.removesuffix('-autocast')

PRECISIONS=('fp32','tf32','fp16-autocast','fp16-weights','bf16-autocast','bf16-weights')
WIDTHS=(1,2,4,8,16)

def component_specs(fast):
    """One-factor experiments; all six precision/width combinations are separate."""
    yield from (Spec(fast.precision,e) for e in ('legacy','vector','bucket','eager','kv','kv64','graph','compile','triton'))
    yield from (Spec(p) for p in ('bf16-prefix','bf16-suffix','fp16-prefix','fp16-suffix','tf32-prefix','tf32-suffix'))
    for p in dict.fromkeys(('fp32',fast.precision,'fp16-autocast','bf16-autocast')):
        for k in ('MATH','FLASH_ATTENTION','EFFICIENT_ATTENTION','CUDNN_ATTENTION'):
            yield Spec(p,kernel=k)
    for form in ('prose','records'):yield Spec(fast.precision,form=form)


def branch_groups(items,encoded,width):
    triples=K.make_groups(items,encoded,'branch',3)
    # width is number of independent triplets, not number of logical rows.
    triples.sort(key=lambda g:len(encoded[g[0]['index']][0]))
    return [sum(triples[i:i+width],[]) for i in range(0,len(triples),width)]


def groups_for(items,encoded,spec,width):
    if spec.engine=='branch':return branch_groups(items,encoded,width)
    if spec.engine=='legacy':A.need(width==1,'SC27L_LEGACY_SINGLE_ONLY')
    return K.make_groups(items,encoded,'bucket' if spec.engine=='bucket' else 'gather',width)


def multi_branch(reader,group,encoded):
    """One padded neutral backbone for N distinct prompts, one 2N suffix batch.
    Capture real Qwen suffix arguments, not guessed masks/position embeddings.
    """
    torch=reader.torch;triples=K.make_groups(group,encoded,'branch',3);n=len(triples)
    if n==1:return K.branch(reader,group,encoded)[0]
    ordered=[sorted(t,key=lambda i:{0:0,1:1,-1:2}[i['request'][1]]) for t in triples]
    neutral=[t[0] for t in ordered]
    A.need(all(all(encoded[i['index']]==encoded[t[0]['index']] for i in t) for t in ordered),'SC27L_BRANCH_INPUT')
    x,mask,last,labels,pairs,_=K.pack(reader,neutral,encoded);layers=list(reader.model.model.layers);site=layers.index(reader.layer);saved=[];templates=[]
    def capture(m,a,o):saved.append(K.hidden(o))
    def template(m,a,kw):
        _,tail,kw,named=K.split_call(a,kw);templates.append((m,tail,kw,named))
    handles=[reader.layer.register_forward_hook(capture)]+[m.register_forward_pre_hook(template,with_kwargs=True) for m in layers[site+1:]]
    try:
        with torch.inference_mode():out=reader.model.model(input_ids=x,attention_mask=mask,use_cache=False,return_dict=True)
    finally:
        for h in handles:h.remove()
    A.need(len(saved)==1 and [m for m,*_ in templates]==layers[site+1:],'SC27L_BRANCH_CAPTURE')
    def replicate(v):
        if torch.is_tensor(v):
            # 1D cache/sequence positions are not batch dimensions.
            return v.repeat_interleave(2,dim=0) if v.ndim>=2 and v.shape[0]==n else v
        if v is None or isinstance(v,(str,int,float,bool)):return v
        if isinstance(v,tuple):return tuple(map(replicate,v))
        if isinstance(v,list):return list(map(replicate,v))
        if isinstance(v,dict):return {k:replicate(a) for k,a in v.items()}
        raise ValueError('SC27L_BRANCH_ARGUMENT '+type(v).__name__)
    with torch.inference_mode():
        z=saved[0].repeat_interleave(2,dim=0).clone();rows=torch.arange(2*n,device=z.device);positions=last.repeat_interleave(2);sign=torch.tensor([1,-1]*n,device=z.device,dtype=z.dtype)[:,None]
        z[rows,positions]+=sign*reader.delta.to(z.device,z.dtype)
        for m,tail,kw,named in templates:
            A.need(not any(kw.get(k) is not None for k in ('past_key_value','past_key_values')) and not kw.get('use_cache',False),'SC27L_BRANCH_MUTABLE_CACHE')
            tail,kw=replicate(tail),replicate(kw);z=K.hidden(m(*tail,hidden_states=z,**kw) if named else m(z,*tail,**kw))
        z=reader.model.model.norm(z);base=out.last_hidden_state[torch.arange(n,device=z.device),last]
        features=torch.cat((base[:,None,:],z[rows,positions].reshape(n,2,-1)),dim=1).reshape(3*n,-1)
        vals=K.readout(reader,reader.model.lm_head(features),labels.repeat_interleave(3,dim=0),[p for p in pairs for _ in range(3)])
    reader.calls+=3*n;by={i['index']:v for i,v in zip(sum(ordered,[]),vals)}
    return [by[i['index']] for i in group]


def common_prefix(rows):
    n=min(map(len,rows));first=rows[0]
    for j in range(n):
        if any(r[j]!=first[j] for r in rows[1:]):return j
    return n

class Executor:
    def __init__(self,reader,spec):
        self.r=reader;self.spec=spec;self.cache=OrderedDict();self.graphs=OrderedDict();self.compiled={};self.setupSeconds=0.;self.prefixHits=0;self.prefixMisses=0;self.reusedTokens=0;self.graphCaptures=0;self.graphReplays=0;self.backboneForwards=0;self.suffixReplays=0;self.prefixWidth=16;self.prefixSignatures={};self.crossPromptHits=0
    def prepare(self,encoded):
        # Prefix is chosen only from exact token IDs. Never cache an answer or
        # a complete prompt; leave at least one uncached suffix token.
        rows=[x[0] for x in encoded.values()]
        if rows:
            if self.spec.engine=='kv64':self.prefixWidth=max(1,min(64,min(map(len,rows))-1))
            else:self.prefixWidth=max(1,min(128,common_prefix(rows),min(map(len,rows))-1,16 if len(rows)==1 else 128))
    def stats(self):return {k:getattr(self,k) for k in ('setupSeconds','prefixHits','prefixMisses','crossPromptHits','reusedTokens','graphCaptures','graphReplays','backboneForwards','suffixReplays')}
    @contextlib.contextmanager
    def intervention(self,levels,last):
        r=self.r;torch=r.torch
        def hook(m,a,o):
            z=K.hidden(o);positions=torch.arange(z.shape[1],device=z.device)[None,:]==last[:,None]
            v=z+positions[:,:,None]*levels[:,None,None].to(z.dtype)*r.delta.to(z.device,z.dtype)
            return (v,*o[1:]) if isinstance(o,tuple) else v
        h=r.layer.register_forward_hook(hook)
        try:yield
        finally:h.remove()
    def tensor(self,x,mask,last,levels,intervene=True):
        r=self.r
        with self.intervention(levels,last) if intervene else contextlib.nullcontext():
            out=r.model.model(input_ids=x,attention_mask=mask,use_cache=False,return_dict=True)
            return r.model.lm_head(out.last_hidden_state[r.torch.arange(x.shape[0],device=x.device),last])
    def accelerated(self,g,enc):
        r=self.r;torch=r.torch;A.need(str(r.device).startswith('cuda'),'SC27L_ACCELERATOR_REQUIRES_CUDA')
        x,mask,last,labels,pairs,_=K.pack(r,g,enc);levels=torch.tensor([i['request'][1] for i in g],device=r.device,dtype=torch.float32)
        # Bounded shape bins; steady-state graph and compile are explicitly
        # separated from cold capture/compilation overhead.
        width=((x.shape[1]+63)//64)*64;pad=r.tok.pad_token_id if r.tok.pad_token_id is not None else r.tok.eos_token_id
        x=torch.nn.functional.pad(x,(0,width-x.shape[1]),value=pad);mask=torch.nn.functional.pad(mask,(0,width-mask.shape[1]));args=(x,mask,last,levels)
        with torch.inference_mode():
            if self.spec.engine=='compile':
                A.need(importlib.util.find_spec('triton') is not None,'SC27L_TRITON_NOT_INSTALLED')
                # Compile tensor compute (including directed hook), not Python
                # host readout. Fullgraph means graph breaks cannot masquerade as compiled execution.
                # Hook is installed outside tracing; mutable tensor input carries levels.
                key=tuple(x.shape)
                cold=key not in self.compiled
                if cold:
                    static_last=last.clone();static_levels=levels.clone()
                    def compute(x,mask,last):
                        out=r.model.model(input_ids=x,attention_mask=mask,use_cache=False,return_dict=True)
                        return r.model.lm_head(out.last_hidden_state[torch.arange(x.shape[0],device=x.device),last])
                    self.compiled[key]=(torch.compile(compute,backend='inductor',fullgraph=True,dynamic=False),static_last,static_levels)
                fn,static_last,static_levels=self.compiled[key];static_last.copy_(last);static_levels.copy_(levels)
                start=time.perf_counter()
                with self.intervention(static_levels,static_last):z=fn(x,mask,static_last)
                torch.cuda.synchronize()
                if cold:self.setupSeconds+=time.perf_counter()-start
            else:
                key=tuple(x.shape)
                if key not in self.graphs:
                    start=time.perf_counter();static=tuple(a.clone() for a in args);stream=torch.cuda.Stream();stream.wait_stream(torch.cuda.current_stream())
                    with torch.cuda.stream(stream):
                        for _ in range(2):self.tensor(*static)
                    torch.cuda.current_stream().wait_stream(stream);torch.cuda.synchronize();graph=torch.cuda.CUDAGraph()
                    with torch.cuda.graph(graph):z=self.tensor(*static)
                    torch.cuda.synchronize();self.setupSeconds+=time.perf_counter()-start;self.graphCaptures+=1
                    self.graphs[key]=(static,graph,z)
                    if len(self.graphs)>2:self.graphs.popitem(last=False)
                static,graph,z=self.graphs[key];self.graphs.move_to_end(key)
                for dst,src in zip(static,args):dst.copy_(src)
                graph.replay();self.graphReplays+=1
            vals=K.readout(r,z,labels,pairs)
        r.calls+=len(g);self.backboneForwards+=1;return vals
    def kv(self,g,enc):
        r=self.r;torch=r.torch;x,mask,last,labels,pairs,lengths=K.pack(r,g,enc);n=len(g)
        prefix=min(self.prefixWidth,common_prefix([p[0] for p in pairs]),min(lengths)-1);A.need(prefix>=1,'SC27L_KV_NO_PREFIX')
        key=tuple(pairs[0][0][:prefix]);levels=torch.tensor([i['request'][1] for i in g],device=r.device,dtype=torch.float32)
        with torch.inference_mode():
            if key in self.cache:
                self.prefixHits+=1;self.cache.move_to_end(key);self.reusedTokens+=prefix*n
                self.crossPromptHits+=sum(tuple(p[0])!=self.prefixSignatures[key] for p in pairs)
            else:
                out=r.model.model(input_ids=x[:1,:prefix],attention_mask=mask[:1,:prefix],use_cache=True,return_dict=True);base=out.past_key_values
                A.need(base is not None and callable(getattr(base,'get_seq_length',None)) and base.get_seq_length()==prefix,'SC27L_KV_CACHE_CONTRACT')
                self.cache[key]=base;self.prefixSignatures[key]=tuple(pairs[0][0]);self.prefixMisses+=1;self.backboneForwards+=1;self.reusedTokens+=prefix*(n-1);self.crossPromptHits+=sum(tuple(p[0])!=self.prefixSignatures[key] for p in pairs[1:])
                if len(self.cache)>4:
                    evicted,_=self.cache.popitem(last=False);self.prefixSignatures.pop(evicted)
            cache=copy.deepcopy(self.cache[key]);A.need(cache is not self.cache[key],'SC27L_KV_ALIAS')
            if n>1:
                A.need(callable(getattr(cache,'batch_repeat_interleave',None)),'SC27L_KV_BATCH_UNSUPPORTED');cache.batch_repeat_interleave(n)
            with self.intervention(levels,last-prefix):out=r.model.model(input_ids=x[:,prefix:],attention_mask=mask,past_key_values=cache,use_cache=True,return_dict=True)
            A.need(self.cache[key].get_seq_length()==prefix,'SC27L_KV_MUTATED_PREFIX')
            z=r.model.lm_head(out.last_hidden_state[torch.arange(n,device=x.device),last-prefix]);vals=K.readout(r,z,labels,pairs)
        r.calls+=n;self.backboneForwards+=1;return vals
    def read(self,g,enc):
        r=self.r;s=self.spec;start=time.perf_counter();before=r.calls
        # I.execution installs diagnostic hooks. For graph/compile these hooks
        # are unnecessary and can prevent capture; use a minimal equivalent scope.
        cm=fast_execution(r,s) if s.engine in ('graph','compile') else I.execution(r,s.kind,s.kernel)
        with cm:
            if s.engine=='branch':vals=multi_branch(r,g,enc);self.backboneForwards+=1;self.suffixReplays+=1
            elif s.engine in ('kv','kv64'):vals=self.kv(g,enc)
            elif s.engine in ('graph','compile'):vals=self.accelerated(g,enc)
            elif s.engine in ('triton','eager'):
                x,mask,last,labels,pairs,_=K.pack(r,g,enc);levels=r.torch.tensor([i['request'][1] for i in g],device=r.device,dtype=r.torch.float32)
                with r.torch.inference_mode():
                    z=self.tensor(x,mask,last,levels,intervene=any(i['request'][1] for i in g))
                    if s.engine=='triton':
                        from tools import sc27l_triton_readout as tr
                        raw=tr.readout(z,labels);vals=[dict(logits=v[:2],choiceProbabilityMass=v[2],labelTokenIDs=lab,inputSHA256=H.digest(ids)) for v,(ids,lab) in zip(raw,pairs)]
                    else:vals=K.readout(r,z,labels,pairs)
                r.calls+=len(g);self.backboneForwards+=1
            elif s.engine=='legacy':
                A.need(len(g)==1,'SC27L_LEGACY_WIDTH');i=g[0];vals=[r.forward(*i['request'])];self.backboneForwards+=1
            else:vals=K.optimized(r,g,enc,'vector' if s.engine=='vector' else 'gather')[0];self.backboneForwards+=1
        A.need(r.calls-before==len(g)==len(vals),'SC27L_CALL_COUNT')
        for i,v in zip(g,vals):
            ids,lab=enc[i['index']];A.need(v['inputSHA256']==H.digest(ids) and v['labelTokenIDs']==lab and all(math.isfinite(x) for x in v['logits']+[v['choiceProbabilityMass']]) and 0<=v['choiceProbabilityMass']<=1,'SC27L_READOUT')
        return vals,time.perf_counter()-start

@contextlib.contextmanager
def fast_execution(r,s):
    torch=r.torch;old=torch.get_float32_matmul_precision();tf=torch.backends.cuda.matmul.allow_tf32
    A.need(s.kernel=='default' and '-' not in s.kind,'SC27L_ACCELERATOR_SCOPE')
    try:
        torch.set_float32_matmul_precision('high' if s.kind=='tf32' else 'highest');torch.backends.cuda.matmul.allow_tf32=s.kind=='tf32'
        with contextlib.ExitStack() as stack:
            if s.kind in ('fp16','bf16'):stack.enter_context(torch.autocast(device_type='cuda',dtype=torch.float16 if s.kind=='fp16' else torch.bfloat16))
            yield
    finally:torch.set_float32_matmul_precision(old);torch.backends.cuda.matmul.allow_tf32=tf
