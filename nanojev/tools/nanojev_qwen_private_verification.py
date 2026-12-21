"""NJLV10: pinned Qwen3-0.6B W8A16 causal CPU research verifier.

Exact integer matrix accumulators, two prime fields, requester-private checks.
The verifier evaluates canonical rounded quantized nonlinear semantics; it
does not rerun the model's matrix multiplications. This is NOT a proof of
native FP32 equivalence, a production protocol, or physical worker execution.
"""
from __future__ import annotations
import argparse
import gc
import hashlib
import json
import math
import secrets
import struct
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from tools import nanojev_native_latent_verification as L

ROOT=L.ROOT/"runtime/reports/nanojev-latent/NJLV10"
BASE_SHA="3c1dc13c2be52d912fcd9f3fb4eb37bb7fd61d83b6f7a003bbf025c1bf85ed70"
PRIMES=(16777213,16777199)
CRT=math.prod(PRIMES)
A=32767
W=127
I32=np.iinfo(np.int32)
PINNED_FILES={'config.json': '660db3b73d788119c04535e48cf9be5f55bc3100841a718637ae695b442f27dd', 'generation_config.json': '2325da0f15bb848e018c5ae071b7943332e9f871d6b60e2ed22ca97d4cb993d2', 'model.safetensors': 'f47f71177f32bcd101b7573ec9171e6a57f4f4d31148d38e382306f42996874b', 'tokenizer.json': 'aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4', 'tokenizer_config.json': 'd5d09f07b48c3086c508b30d1c9114bd1189145b74e982a265350c923acd8101'}

QWEN_EXPECTED={"model_type":"qwen3","hidden_size":1024,"num_attention_heads":16,
              "num_key_value_heads":8,"head_dim":128,"intermediate_size":3072,
              "num_hidden_layers":28,"vocab_size":151936,"rms_norm_eps":1e-6,
              "rope_theta":1000000.0,"attention_bias":False,"tie_word_embeddings":True,
              "hidden_act":"silu"}

def need(ok,msg):
    if not ok: raise ValueError(msg)


def ms(start):return (time.perf_counter()-start)*1000.


def finite(x):
    return np.isfinite(x).all()


def array64(x):
    y=np.asarray(x,dtype=np.float64)
    need(finite(y),"NONFINITE_STATE")
    return y


def quant(x,limit=A):
    """Canonical symmetric dynamic quantization, round-to-nearest-even."""
    x=array64(x)
    z=float(np.max(np.abs(x)))
    scale=z/limit if z else 1.
    need(math.isfinite(scale) and scale>0,"QUANTIZATION_SCALE")
    q=np.clip(np.rint(x/scale),-limit,limit).astype(np.int64)
    return q,scale


def qrows(w,block_rows):
    """W8 per output channel, bound to trusted original FP32 weights."""
    x=np.asarray(w)
    need(x.ndim==2 and finite(x),"WEIGHT_INPUT")
    q=np.empty(x.shape,np.int8)
    s=np.empty(x.shape[0],np.float64)
    for lo in range(0,len(x),block_rows):
        hi=min(lo+block_rows,len(x))
        z=x[lo:hi].astype(np.float64)
        a=np.max(np.abs(z),axis=1)
        scale=np.where(a>0,a/W,1.)
        q[lo:hi]=np.clip(np.rint(z/scale[:,None]),-W,W).astype(np.int8)
        s[lo:hi]=scale
    return QWeight(q,s)


def exact_fp64(a,b,a_max,b_max):
    """Integer-valued binary64 GEMM; all integer partial sums fit 53 bits.

    Bound independent of summation order. Assumes conforming binary64 GEMM.
    No reduced-precision kernels, wraparound or approximate accumulator.
    """
    need(a.shape[-1]==b.shape[0]
         and a.shape[-1]*int(a_max)*int(b_max) < 2**53,"FP64_EXACT_RANGE")
    y=np.asarray(a,dtype=np.float64)@np.asarray(b,dtype=np.float64)
    need(finite(y) and np.array_equal(y,np.rint(y)),"FP64_INTEGER_ACCUMULATOR")
    return y.astype(np.int64)


def fvec(a,b,p):
    """Exact modular vector-matrix product, chunked to prevent int64 overflow."""
    x=np.asarray(a,dtype=np.int64)%p
    y=np.asarray(b,dtype=np.int64)%p
    need(x.ndim==1 and y.ndim==2 and len(x)==len(y),"FIELD_SHAPE")
    block=(np.iinfo(np.int64).max//2)//((p-1)**2)
    need(block>=1,"FIELD_RANGE")
    out=np.zeros(y.shape[1],dtype=np.int64)
    for lo in range(0,len(x),block):
        hi=min(lo+block,len(x))
        out=(out+(x[lo:hi]@y[lo:hi])%p)%p
    return out


def random_field(shape,p):
    n=math.prod(shape);out=np.empty(n,np.int64);off=0
    limit=(2**32//p)*p
    while off<n:
        a=np.frombuffer(secrets.token_bytes(4*(n-off+32)),dtype="<u4").astype(np.int64)
        a=a[a<limit];take=min(len(a),n-off)
        out[off:off+take]=a[:take]%p;off+=take
    return out.reshape(shape)


def bound_check(bound):
    need(0<=bound and 2*bound<CRT,"CRT_INTEGER_RANGE")


def precompute(w,r,p,block_rows):
    """Calculate W.T R over one field using exact bounded integer-valued GEMM."""
    out=np.zeros((w.shape[1],r.shape[1]),np.int64)
    for lo in range(0,len(w),block_rows):
        hi=min(lo+block_rows,len(w))
        q=exact_fp64(w[lo:hi].T,r[lo:hi],W,p-1)
        out=(out+q%p)%p
    return out


@dataclass(frozen=True)
class QWeight:
    q:np.ndarray
    scale:np.ndarray


@dataclass
class Model:
    width:int; heads:int; kv_heads:int; head_dim:int; ff:int; layers:int; vocab:int
    eps:float; theta:float
    embedding:np.ndarray
    weights:dict
    norms:dict
    eos:set
    identity:str
    source:dict


def make_model(config,embedding,weights,norms,eos,source):
    width,heads,kv,dh,ff,layers,vocab=(config[k] for k in
        ("hidden_size","num_attention_heads","num_key_value_heads","head_dim",
         "intermediate_size","num_hidden_layers","vocab_size"))
    need(heads%kv==0 and dh%2==0 and 0<width<=4096
         and 0<ff<=16384 and 0<layers<=64 and 1<vocab<=200000,"MODEL_BOUNDS")
    need(embedding.shape==(vocab,width) and finite(embedding),"EMBEDDING_SHAPE")
    shape={}
    ns={"final":width}
    for l in range(layers):
        shape.update({f"{l}/q":(heads*dh,width),f"{l}/k":(kv*dh,width),
                      f"{l}/v":(kv*dh,width),f"{l}/o":(width,heads*dh),
                      f"{l}/gate":(ff,width),f"{l}/up":(ff,width),f"{l}/down":(width,ff)})
        ns.update({f"{l}/input":width,f"{l}/post":width,f"{l}/qn":dh,f"{l}/kn":dh})
    shape["head"]=(vocab,width)
    need(set(shape)==set(weights) and set(ns)==set(norms),"MODEL_TENSOR_SET")
    h=hashlib.sha256(b"NJLV10-W8A16-QWEN-CPU-V1")
    h.update(json.dumps(config,sort_keys=True).encode());h.update(json.dumps(sorted(eos)).encode())
    h.update(np.asarray(embedding,dtype="<f4").tobytes())
    for name in sorted(shape):
        w=weights[name]
        need(w.q.shape==shape[name] and w.q.dtype==np.int8 and np.all(w.q>=-W)
             and w.scale.shape==(shape[name][0],) and np.all(w.scale>0) and finite(w.scale),"WEIGHT_SHAPE:"+name)
        h.update(name.encode()+b"\0");h.update(w.q.tobytes());h.update(w.scale.astype("<f8").tobytes())
    for name in sorted(ns):
        z=norms[name]
        need(z.shape==(ns[name],) and finite(z),"NORM_SHAPE:"+name)
        h.update(name.encode()+b"\0");h.update(z.astype("<f8").tobytes())
    return Model(width,heads,kv,dh,ff,layers,vocab,float(config["rms_norm_eps"]),
                 float(config["rope_theta"]),np.asarray(embedding,dtype=np.float32),
                 weights,norms,eos,h.hexdigest(),source)


def config_value(cfg,name,default=None):
    return cfg.get(name,default) if isinstance(cfg,dict) else getattr(cfg,name,default)


def validate_qwen_config(cfg,original,expected):
    """Bind canonical contract to raw pinned config; normalize only RoPE aliases.

    Transformers v5 represents default RoPE in rope_parameters rather than
    the earlier top-level rope_theta. Every observed representation must agree,
    and actual scaling, partial rotary, or sliding attention remain excluded.
    """
    observed={}
    mismatches={}
    def check(scope,name,want,got):
        if got!=want:
            mismatches[f"{scope}.{name}"]={"expected":want,"observed":got}

    for scope,obj in (("snapshot",original),("runtime",cfg)):
        for name,want in expected.items():
            if name!="rope_theta":
                check(scope,name,want,config_value(obj,name))
        thetas={}
        theta=config_value(obj,"rope_theta")
        if theta is not None:
            thetas["rope_theta"]=theta
        for alias in ("rope_parameters","rope_scaling"):
            params=config_value(obj,alias)
            if params is None:
                continue
            if not isinstance(params,dict):
                mismatches[f"{scope}.{alias}"]={"expected":"default RoPE dictionary or null","observed":str(params)}
                continue
            if params.get("rope_theta") is not None:
                thetas[alias+".rope_theta"]=params["rope_theta"]
            types=[params[k] for k in ("rope_type","type") if params.get(k) is not None]
            for kind in types:
                check(scope,alias+".rope_type","default",kind)
            for key in ("factor","partial_rotary_factor","attention_factor"):
                if params.get(key) is not None:
                    check(scope,alias+"."+key,1.,params[key])
            # A non-default schema (including per-layer RoPE, YaRN, LongRoPE)
            # must not appear as a silently accepted compatibility alias.
            extra=set(params)-{"rope_theta","rope_type","type","factor","partial_rotary_factor","attention_factor"}
            if extra:
                mismatches[f"{scope}.{alias}.extra"]={"expected":[],"observed":sorted(extra)}
        if not thetas:
            mismatches[f"{scope}.rope_theta"]={"expected":expected["rope_theta"],"observed":"no recognized representation"}
        for name,value in thetas.items():
            check(scope,name,expected["rope_theta"],value)
        check(scope,"use_sliding_window",False,config_value(obj,"use_sliding_window",False))
        check(scope,"sliding_window",None,config_value(obj,"sliding_window"))
        layers=config_value(obj,"layer_types")
        if layers is not None:
            check(scope,"layer_types",["full_attention"]*expected["num_hidden_layers"],list(layers))
        partial=config_value(obj,"partial_rotary_factor")
        if partial is not None:
            check(scope,"partial_rotary_factor",1.,partial)
        observed[scope]={"theta_representations":thetas,"layer_types":layers}
    need(not mismatches,"QWEN_CONFIG_DRIFT:"+json.dumps(mismatches,sort_keys=True,default=str))
    return observed


def from_native(engine,block_rows,progress):
    cfg=engine.model.config
    expected=QWEN_EXPECTED
    need(engine.identity["local_file_sha256"]==PINNED_FILES,"PINNED_FILE_HASH_DRIFT")
    original=json.loads((Path(engine.identity["resolved_snapshot"])/"config.json").read_text(encoding="utf-8"))
    resolved=validate_qwen_config(cfg,original,expected)
    progress("CONFIG_IDENTITY",json.dumps(resolved,sort_keys=True,default=str))
    sd=engine.model.state_dict()
    def get(name):
        need(name in sd,"WEIGHT_MISSING:"+name)
        return sd[name].detach().float().cpu().numpy()
    emb=get("model.embed_tokens.weight")
    weights={};norms={}
    for l in range(cfg.num_hidden_layers):
        prefix=f"model.layers.{l}."
        for short,long in (("q","self_attn.q_proj.weight"),("k","self_attn.k_proj.weight"),
                          ("v","self_attn.v_proj.weight"),("o","self_attn.o_proj.weight"),
                          ("gate","mlp.gate_proj.weight"),("up","mlp.up_proj.weight"),
                          ("down","mlp.down_proj.weight")):
            weights[f"{l}/{short}"]=qrows(get(prefix+long),block_rows)
        for short,long in (("input","input_layernorm.weight"),("post","post_attention_layernorm.weight"),
                           ("qn","self_attn.q_norm.weight"),("kn","self_attn.k_norm.weight")):
            norms[f"{l}/{short}"]=array64(get(prefix+long))
        progress("QUANTIZE",l+1,cfg.num_hidden_layers)
    # Pinned Qwen ties the full output head to the token embeddings.
    head=engine.model.get_output_embeddings().weight.detach().float().cpu().numpy()
    need(head.shape==emb.shape and (np.shares_memory(head,emb) or np.array_equal(head,emb)),"TIED_HEAD_DRIFT")
    weights["head"]=qrows(head,block_rows)
    norms["final"]=array64(get("model.norm.weight"))
    return make_model(expected,emb,weights,norms,set(engine.eos),dict(engine.identity,configuration_resolution=resolved))


def fixture(seed,block_rows):
    """Explicit synthetic Qwen-shaped test only. Never a native fallback."""
    c={"hidden_size":32,"num_attention_heads":4,"num_key_value_heads":2,"head_dim":16,
       "intermediate_size":64,"num_hidden_layers":2,"vocab_size":256,
       "rms_norm_eps":1e-6,"rope_theta":1000000.}
    r=np.random.default_rng(seed);d=32;kv=2;dh=16;ff=64
    weights={};norms={"final":np.ones(d)}
    def mat(shape):return qrows(r.normal(0,.09,shape).astype(np.float32),block_rows)
    for l in range(2):
        for name,m,n in (("q",4*dh,d),("k",kv*dh,d),("v",kv*dh,d),("o",d,4*dh),
                         ("gate",ff,d),("up",ff,d),("down",d,ff)):
            weights[f"{l}/{name}"]=mat((m,n))
        norms.update({f"{l}/input":np.ones(d),f"{l}/post":np.ones(d),
                      f"{l}/qn":np.ones(dh),f"{l}/kn":np.ones(dh)})
    emb=r.normal(0,.2,(256,d)).astype(np.float32)
    weights["head"]=qrows(emb,block_rows)
    return make_model(c,emb,weights,norms,set(),{"kind":"QWEN_SHAPED_FIXTURE_NOT_NATIVE","seed":seed})


def norm(x,weight,eps):
    z=array64(x)
    y=z*weight/np.sqrt(np.mean(z*z,axis=-1,keepdims=True)+eps)
    return array64(y)


def rotate(x,position,theta):
    """Qwen half-split rotary embedding, canonical CPU FP64."""
    d=len(x);f=1./(theta**(np.arange(0,d,2,dtype=np.float64)/d))
    cos=np.cos(position*f);sin=np.sin(position*f);half=d//2
    return array64(np.concatenate((x[:half]*cos-x[half:]*sin,
                                   x[half:]*cos+x[:half]*sin)))


def softmax(x):
    x=array64(x)
    z=np.exp(x-np.max(x));return array64(z/z.sum())


def silu(x):
    x=array64(x);return array64(x/(1.+np.exp(-np.clip(x,-700.,700.))))


def frame(name,ys):
    y=np.asarray(ys,dtype=np.int64);need(y.ndim==1,"FRAME_DIM")
    tag=name.encode("ascii"); fits=bool(np.all((y>=I32.min)&(y<=I32.max)))
    size=4 if fits else 8
    return struct.pack("<HIB",len(tag),len(y),size)+tag+y.astype("<i4" if fits else "<i8").tobytes()


class Reader:
    def __init__(self,wire):self.wire=wire;self.offset=0
    def read(self,name,n,bound):
        bound_check(bound)
        start=self.offset;end=start+7
        need(end<=len(self.wire),"FRAME_SHORT")
        taglen,count,size=struct.unpack_from("<HIB",self.wire,start)
        need(1<=taglen<=128 and count==n and size in (4,8),"FRAME_SHAPE")
        name_end=end+taglen;data_end=name_end+size*n
        need(data_end<=len(self.wire) and self.wire[end:name_end]==name.encode("ascii"),"FRAME_TAG")
        y=np.frombuffer(self.wire,dtype="<i4" if size==4 else "<i8",count=n,offset=name_end).astype(np.int64)
        need(np.all((y>=-bound)&(y<=bound)),"FRAME_RANGE")
        need(size==4 or not np.all((y>=I32.min)&(y<=I32.max)),"NONCANONICAL_FRAME")
        self.offset=data_end
        return y
    def done(self):need(self.offset==len(self.wire),"FRAME_TRAILING")


def header(model,ids,budget,nonce):
    return b"NJLV10-W8A16-QWEN-CPU-V1"+bytes.fromhex(model.identity)+nonce+struct.pack("<II",len(ids),budget)+np.asarray(ids,dtype="<u4").tobytes()


def digest(head,wire):
    h=hashlib.sha256();h.update(head);h.update(wire);return h.digest()


class Worker:
    def __init__(self,model,maxpos,block_rows):
        self.model=model;self.maxpos=maxpos;self.block_rows=block_rows
        self.frames=bytearray();self.fixed_macs=0;self.attention_macs=0;self.linear_count=0
        self.keys={};self.vals={};self.scales={}
        for l in range(model.layers):
            for h in range(model.kv_heads):
                self.keys[l,h]=np.empty((maxpos,model.head_dim),np.int16)
                self.vals[l,h]=np.empty((maxpos,model.head_dim),np.int16)
                self.scales[l,h]=(np.empty(maxpos),np.empty(maxpos))
    def emit(self,name,y):
        self.frames.extend(frame(name,y));return y
    def linear(self,name,x):
        q,s=quant(x);w=self.model.weights[name];n=len(w.q)
        need(w.q.shape[1]==len(q),"LINEAR_INPUT")
        bound_check(len(q)*A*W)
        raw=np.empty(n,np.int64)
        for lo in range(0,n,self.block_rows):
            hi=min(lo+self.block_rows,n)
            raw[lo:hi]=exact_fp64(w.q[lo:hi],q,W,A)
        self.fixed_macs+=w.q.size;self.linear_count+=1
        self.emit(name,raw)
        return array64(raw.astype(np.float64)*s*w.scale)
    def append_kv(self,l,pos,k,v):
        for h in range(self.model.kv_heads):
            ki,ks=quant(k[h]);vi,vs=quant(v[h])
            self.keys[l,h][pos]=ki;self.vals[l,h][pos]=vi
            self.scales[l,h][0][pos]=ks;self.scales[l,h][1][pos]=vs
    def attention(self,l,h,pos,q):
        kh=h//(self.model.heads//self.model.kv_heads);n=pos+1
        qi,qs=quant(q);ks,vs=self.scales[l,kh]
        bound_check(len(qi)*A*A)
        score=self.emit(f"{l}/{h}/score",self.keys[l,kh][:n].astype(np.int64)@qi)
        prob=softmax(score.astype(np.float64)*qs*ks[:n]/math.sqrt(len(qi)))
        c,cs=quant(prob*vs[:n]);bound_check(n*A*A)
        raw=self.emit(f"{l}/{h}/att",c@self.vals[l,kh][:n].astype(np.int64))
        self.attention_macs+=2*n*len(qi)
        return array64(raw.astype(np.float64)*cs)
    def token(self,t):self.emit("token",np.array([t],np.int64))


class Checker:
    """Private verifier. Neither generates a completion nor redoes any dense product."""
    def __init__(self,model,maxpos,banks,wire,block_rows,progress):
        self.model=model;self.banks=banks;self.reader=Reader(wire)
        self.fixed_macs=0;self.attention_macs=0;self.prepare_macs=0;self.linear_count=0
        self.checks={};self.key_checks={};self.val_checks={};self.scales={}
        for name,w in model.weights.items():
            group=[]
            for p in PRIMES:
                r=random_field((w.q.shape[0],banks),p)
                group.append((p,r,precompute(w.q,r,p,block_rows)))
                self.prepare_macs+=w.q.size*banks
            self.checks[name]=group
            if name.endswith("/down") or name=="head":
                progress("PRIVATE_PREPARE",name)
        for l in range(model.layers):
            for h in range(model.kv_heads):
                self.key_checks[l,h]=[(p,random_field((maxpos,banks),p),
                    np.zeros((model.head_dim,banks),np.int64)) for p in PRIMES]
                self.val_checks[l,h]=[(p,random_field((model.head_dim,banks),p),
                    np.empty((maxpos,banks),np.int64)) for p in PRIMES]
                self.scales[l,h]=(np.empty(maxpos),np.empty(maxpos))
    def linear(self,name,x):
        q,s=quant(x);w=self.model.weights[name]
        raw=self.reader.read(name,w.q.shape[0],len(q)*A*W)
        for p,r,wr in self.checks[name]:
            need(np.array_equal(fvec(raw,r,p),fvec(q,wr,p)),"PRIVATE_LINEAR_CHECK:"+name)
            self.fixed_macs+=self.banks*(len(raw)+len(q))
        self.linear_count+=1
        return array64(raw.astype(np.float64)*s*w.scale)
    def append_kv(self,l,pos,k,v):
        for h in range(self.model.kv_heads):
            ki,ks=quant(k[h]);vi,vs=quant(v[h])
            for p,r,cache in self.key_checks[l,h]:
                cache[:]=(cache+(ki[:,None]*r[pos][None,:])%p)%p
                self.attention_macs+=len(ki)*self.banks
            for p,r,cache in self.val_checks[l,h]:
                cache[pos]=fvec(vi,r,p);self.attention_macs+=len(vi)*self.banks
            self.scales[l,h][0][pos]=ks;self.scales[l,h][1][pos]=vs
    def attention(self,l,h,pos,q):
        kh=h//(self.model.heads//self.model.kv_heads);n=pos+1
        qi,qs=quant(q);ks,vs=self.scales[l,kh]
        score=self.reader.read(f"{l}/{h}/score",n,len(qi)*A*A)
        for p,r,cache in self.key_checks[l,kh]:
            need(np.array_equal(fvec(score,r[:n],p),fvec(qi,cache,p)),"PRIVATE_ATTN_SCORE")
            self.attention_macs+=self.banks*(n+len(qi))
        prob=softmax(score.astype(np.float64)*qs*ks[:n]/math.sqrt(len(qi)))
        c,cs=quant(prob*vs[:n])
        raw=self.reader.read(f"{l}/{h}/att",len(qi),n*A*A)
        for p,r,cache in self.val_checks[l,kh]:
            need(np.array_equal(fvec(raw,r,p),fvec(c,cache[:n],p)),"PRIVATE_ATTN_VALUE")
            self.attention_macs+=self.banks*(len(qi)+n)
        return array64(raw.astype(np.float64)*cs)
    def token(self,t):
        y=self.reader.read("token",1,self.model.vocab-1)
        need(int(y[0])==t,"CANONICAL_GREEDY_TOKEN")
    def done(self):self.reader.done()


def position(m,backend,t,pos,head):
    x=array64(m.embedding[t])
    for l in range(m.layers):
        n=norm(x,m.norms[f"{l}/input"],m.eps)
        q=backend.linear(f"{l}/q",n).reshape(m.heads,m.head_dim)
        k=backend.linear(f"{l}/k",n).reshape(m.kv_heads,m.head_dim)
        v=backend.linear(f"{l}/v",n).reshape(m.kv_heads,m.head_dim)
        q=np.stack([rotate(z,pos,m.theta) for z in norm(q,m.norms[f"{l}/qn"],m.eps)])
        k=np.stack([rotate(z,pos,m.theta) for z in norm(k,m.norms[f"{l}/kn"],m.eps)])
        backend.append_kv(l,pos,k,v)
        out=np.concatenate([backend.attention(l,h,pos,q[h]) for h in range(m.heads)])
        x=array64(x+backend.linear(f"{l}/o",out))
        n=norm(x,m.norms[f"{l}/post"],m.eps)
        gate=silu(backend.linear(f"{l}/gate",n))
        up=backend.linear(f"{l}/up",n)
        x=array64(x+backend.linear(f"{l}/down",gate*up))
    if head:
        logits=backend.linear("head",norm(x,m.norms["final"],m.eps))
        need(logits.shape==(m.vocab,),"FULL_HEAD")
        pred=int(np.argmax(logits));backend.token(pred)
        return pred
    return None


def causal(m,backend,ids,budget,progress,label):
    need(1<=len(ids)<=256 and 1<=budget<=128 and all(0<=int(t)<m.vocab for t in ids),"REQUEST_BOUNDS")
    pos=0;t=None
    for i,x in enumerate(ids):
        t=position(m,backend,int(x),pos,i==len(ids)-1);pos+=1
        progress(label,"prefill",i+1,len(ids))
    result=[t];progress(label,"generated",1,budget)
    while len(result)<budget and t not in m.eos:
        t=position(m,backend,t,pos,True);pos+=1;result.append(t)
        progress(label,"generated",len(result),budget)
    return result


def run_case(m,ids,budget,banks,block_rows,progress,stage):
    nonce=secrets.token_bytes(16); h=header(m,ids,budget,nonce)
    maxpos=len(ids)+budget-1
    t=time.perf_counter()
    worker=Worker(m,maxpos,block_rows)
    tokens=causal(m,worker,ids,budget,progress,"WORKER")
    wire=bytes(worker.frames);commit=digest(h,wire)
    worker_ms=ms(t);stage("COMMITTED",{"worker_ms":worker_ms,"trace_bytes":len(wire)+32})
    t=time.perf_counter();need(secrets.compare_digest(commit,digest(h,wire)),"COMMITMENT_MISMATCH");bind_ms=ms(t)
    # New independent private projections ONLY AFTER the entire wire is fixed.
    t=time.perf_counter();checker=Checker(m,maxpos,banks,wire,block_rows,progress);prep_ms=ms(t)
    stage("PRIVATE_PREPARED",{"preparation_ms":prep_ms})
    t=time.perf_counter();checked=causal(m,checker,ids,budget,progress,"VERIFY");checker.done()
    verify_ms=ms(t)
    need(tokens==checked,"COMPLETION_MISMATCH")
    return {"accepted":True,"tokens":tokens,"steps":len(tokens),"prompt_tokens":len(ids),
            "worker_ms":worker_ms,"commitment_open_ms":bind_ms,"preparation_ms":prep_ms,
            "verification_ms":verify_ms,"requester_total_ms":bind_ms+prep_ms+verify_ms,
            "wire_bytes":len(h)+len(wire)+len(commit),"trace_bytes":len(wire)+len(commit),
            "ordinary_token_bytes":4*(len(ids)+len(tokens)),
            "worker_fixed_macs":worker.fixed_macs,"worker_attention_macs":worker.attention_macs,
            "verifier_fixed_macs":checker.fixed_macs,"verifier_attention_macs":checker.attention_macs,
            "preparation_macs":checker.prepare_macs,"checked_linear_operations":checker.linear_count,
            "ideal_conditional_soundness_bits":banks*math.log2(min(PRIMES)),
            "private_keys_transmitted":0,"worker_fingerprint_bytes":0}


def prompts(path,limit):
    rs=[{"id":"p0","prompt":"Explain why the sky appears blue in one short sentence."}] if path is None else [
        json.loads(x) for x in path.read_text(encoding="utf-8-sig").splitlines() if x.strip()]
    rs=rs[:limit]
    need(len(rs)==limit and len({r["id"] for r in rs})==len(rs)
         and all(isinstance(r["prompt"],str) and r["prompt"] for r in rs),"PROMPTS")
    return rs


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine",choices=("native","fixture"),default="native")
    p.add_argument("--device",choices=("cpu",),default="cpu")
    p.add_argument("--threads",type=int,default=4)
    p.add_argument("--max-prompts",type=int,default=1)
    p.add_argument("--max-new-tokens",type=int,default=12)
    p.add_argument("--prompts-jsonl",type=Path)
    p.add_argument("--banks",type=int,default=6)
    p.add_argument("--block-rows",type=int,default=2048)
    p.add_argument("--skip-native-comparison",action="store_true")
    p.add_argument("--include-text",action="store_true")
    p.add_argument("--seed",type=int,default=20261220)
    p.add_argument("--output",type=Path)
    a=p.parse_args(argv)
    need(1<=a.threads<=64 and 1<=a.max_prompts<=8 and 1<=a.max_new_tokens<=128
         and 1<=a.banks<=16 and 64<=a.block_rows<=8192,"BOUNDS")
    path=a.output or ROOT/f"run-{time.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"/"report.json"
    need(not path.exists(),"REPORT_EXISTS")
    r={"schema":"nanojev.njlv10.qwen-private-integer-verification.v1","status":"RUNNING",
       "engine":a.engine,"device":a.device,"banks":a.banks,"primes":list(PRIMES),
       "torch_threads":a.threads,"block_rows":a.block_rows,
       "source_sha256":L.file_sha(__file__),"native_source_sha256":L.file_sha(L.__file__),
       "scope":"QUANTIZED_W8A16_QWEN_CONTRACT_NOT_NATIVE_FP32_PROOF",
       "production_admitted":False,"security_qualified":False,"native_fp32_execution_proof":False,
       "watermark_used":False,"independent_full_inference_required_for_verification":False,
       "native_comparison_is_offline_quality_only":True,"canonical_nonlinearity":"CPU_FP64_NUMPY_WITH_ROUNDED_INTEGER_MATMUL_INPUTS",
       "soundness_assumptions":["Complete trace committed before independent private field projections.",
        "Integer accumulator true and claimed bounds ensure nonzero differences remain nonzero in at least one prime field.",
        "Fixed model and deterministic canonical quantization/nonlinear semantics; same CPU semantics for both roles.",
        "Per fixed incorrect committed trace, one nonzero field residual passes k independent checks with probability at most p_min^-k.",
        "No challenge reuse or verification feedback; no physical execution claim; no production security claim."],
       "rows":[],"stages":[]}
    L.save(path,r);print("NJLV10 REPORT",path,flush=True)
    def progress(*args):print("NJLV10",*args,flush=True)
    def stage(name,values):
        r["stages"].append({"stage":name,**values});L.save(path,r)
    try:
        need(r["native_source_sha256"]==BASE_SHA,"BASE_SOURCE_DRIFT")
        rows=prompts(a.prompts_jsonl,a.max_prompts)
        inputs=[];native_data={};decoder=None
        t=time.perf_counter()
        if a.engine=="native":
            eng=L.Native("cpu",a.threads)
            need(eng.identity["local_file_sha256"]==PINNED_FILES,"PINNED_FILE_HASH_DRIFT")
            decoder=eng.tok
            stage("NATIVE_LOAD",{"model":eng.identity,"setup_ms":ms(t)})
            for row in rows:
                ids=eng.tokenize(row["prompt"]).tolist();inputs.append(ids)
                if not a.skip_native_comparison:
                    progress("NATIVE_QUALITY_BASELINE",row["id"])
                    tt=time.perf_counter();ys,_,tm=eng.run(eng.lookup(ids),a.max_new_tokens)
                    native_data[row["id"]]={"tokens":ys.tolist(),"wall_ms":ms(tt),"timings_ms":tm}
                    if a.include_text:native_data[row["id"]]["text"]=eng.text(ys)
                    stage("NATIVE_QUALITY_BASELINE",{"id":row["id"],**native_data[row["id"]]})
            t=time.perf_counter();m=from_native(eng,a.block_rows,progress);del eng;gc.collect()
        else:
            m=fixture(a.seed,a.block_rows)
            inputs=[list(x["prompt"].encode("utf-8")) for x in rows]
        stage("QUANTIZED_MODEL",{"identity":m.identity,"width":m.width,"layers":m.layers,"heads":m.heads,
              "kv_heads":m.kv_heads,"head_dim":m.head_dim,"vocab":m.vocab,"head_shape":list(m.weights["head"].q.shape),
              "source":m.source,"setup_ms":ms(t)})
        for row,ids in zip(rows,inputs):
            progress("CASE",row["id"])
            x=run_case(m,ids,a.max_new_tokens,a.banks,a.block_rows,progress,
                  lambda n,v:stage(n,dict(id=row["id"],**v)))
            x["id"]=row["id"];x["prompt_sha256"]=L.sha(row["prompt"].encode())
            if decoder is not None and a.include_text:x["completion"]=decoder.decode(x["tokens"],skip_special_tokens=True)
            if row["id"] in native_data:
                n=native_data[row["id"]];c=0
                for i,j in zip(x["tokens"],n["tokens"]):
                    if i!=j:break
                    c+=1
                x["native_quality_comparison"]={"exact_greedy_match":x["tokens"]==n["tokens"],
                    "common_prefix_tokens":c,"native":n}
            r["rows"].append(x);L.save(path,r)
            progress("RESULT",row["id"],"accepted",x["accepted"],"bits",x["ideal_conditional_soundness_bits"],
                     "worker_ms",round(x["worker_ms"],2),"requester_ms",round(x["requester_total_ms"],2),
                     "wire_bytes",x["wire_bytes"])
        r["status"]="MEASURED_RESEARCH_ONLY" if a.engine=="native" else "FIXTURE_ONLY"
    except Exception as exc:r.update(status="BLOCKED_OR_FAILED",error=f"{type(exc).__name__}: {exc}")
    L.save(path,r);print("NJLV10",r["status"],"REPORT",path,r.get("error",""),flush=True)
    return 0 if r["status"] in ("MEASURED_RESEARCH_ONLY","FIXTURE_ONLY") else 2


if __name__=="__main__":raise SystemExit(main())
