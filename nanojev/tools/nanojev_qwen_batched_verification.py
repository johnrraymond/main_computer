"""NJLV11B: research-only layer-major batch verification of canonical W8A16.
Fresh requester-private projections after the complete committed trace.
One prime above all supported accumulator differences; four independent banks.
No physical execution or native FP32 proof.
"""
from __future__ import annotations
import argparse
import gc
import hashlib
import math
import secrets
import struct
import time
import uuid
from pathlib import Path

import numpy as np
from tools import nanojev_qwen_private_verification as N
from tools import nanojev_qwen_optimized_verification as O
from tools import nanojev_qwen_optimized_kernels as K

L=N.L
ROOT=L.ROOT/"runtime/reports/nanojev-latent/NJLV11B"
P=68719476767  # 2**36 + 31, checked by trial division at startup
BANKS=4
B=1<<18
MASK=B-1
SOUNDNESS=BANKS*math.log2(P)
MODES=("direct-attention","direct-attention-head","hybrid-attention-head","thin-down-o","thin-down","token-only")
def direct(name,mode):
    tag=name.rsplit("/",1)[-1]
    if mode=="token-only":return True
    if mode=="thin-down":return tag!="down"
    if mode=="thin-down-o":return tag not in ("down","o")
    if mode=="hybrid-attention-head":return tag in ("q","k","v","o","head")
    return name=="head" and mode=="direct-attention-head"

class Worker(O.Worker):
    def linear(self,name,x):
        y,s,scale=O.linear_result(self,name,x)
        if not direct(name,self.mode):self.emit(name,y)
        return N.array64(y.astype(np.float64)*s*scale)


def prime_check():
    N.need(P==B*B+31 and P%2==1 and all(P%d for d in range(3,math.isqrt(P)+1,2)),"FIELD_PRIME")

def bound(w):
    n=w.q.shape[1]*N.A*N.W
    N.need(2*n<P,"SINGLE_FIELD_RANGE")
    return n

def uniform(shape):
    n=math.prod(shape);out=np.empty(n,np.int64);off=0
    limit=(2**64//P)*P
    while off<n:
        raw=np.frombuffer(secrets.token_bytes(8*(n-off+16)),dtype="<u8")
        raw=raw[raw<np.uint64(limit)]
        take=min(len(raw),n-off)
        out[off:off+take]=(raw[:take]%np.uint64(P)).astype(np.int64)
        off+=take
    return out.reshape(shape)

def precompute(w,r,rows):
    # Exact integer-valued FP64 GEMM over 18-bit limbs. All partials fit 53 bits.
    lo=r&MASK;hi=r>>18
    rhs=np.concatenate((lo,hi),axis=1).astype(np.float64)
    result=np.zeros((w.shape[1],r.shape[1]),np.int64)
    for i in range(0,len(w),rows):
        j=min(i+rows,len(w))
        y=N.exact_fp64(w[i:j].T,rhs[i:j],N.W,B)
        a,b=np.split(y,2,axis=1)
        result=(result+a+b*B)%P
    return result

def prepare_limb(r):
    return np.ascontiguousarray(np.concatenate((r&MASK,r>>18),axis=1),dtype=np.float64)

def field_batch(a,r_limbs,small=False):
    """Independent row projections; exact FP64 limb sums with modular reduction."""
    N.need(a.ndim==2 and r_limbs.ndim==2 and a.shape[1]==r_limbs.shape[0]
           and r_limbs.shape[1]==2*BANKS,"BATCH_FIELD_SHAPE")
    n,t=a.shape[1],a.shape[0]
    if small:
        N.need(n*N.A*B<2**53,"SMALL_FIELD_RANGE")
        y=N.exact_fp64(a,r_limbs,N.A,B)
        lo,hi=np.split(y,2,axis=1)
        # Individual sums may be large; reduce before multiplying by B.
        return ((lo%P)+(hi%P)*B)%P
    out=np.zeros((t,BANKS),np.int64)
    # Even if a limb equals B, 65536*B**2 <2**53.
    for i in range(0,n,65536):
        j=min(i+65536,n)
        x=a[:,i:j]%P
        xx=np.concatenate((x&MASK,x>>18),axis=0).astype(np.float64)
        y=N.exact_fp64(xx,r_limbs[i:j],B,B)
        ll=y[:t,:BANKS];lh=y[:t,BANKS:]
        hl=y[t:,:BANKS];hh=y[t:,BANKS:]
        # B**2 = P-31. Reduce before multiplication; all int64 sums bounded.
        out=(out+ll%P+((lh+hl)%P)*B-31*(hh%P))%P
    return out

def qbatch(x):
    x=N.array64(x)
    z=np.max(np.abs(x),axis=-1,keepdims=True)
    s=np.where(z>0,z/N.A,1.)
    N.need(np.all(np.isfinite(s)&(s>0)),"BATCH_QUANT_SCALE")
    q=np.clip(np.rint(x/s),-N.A,N.A).astype(np.int64)
    return q,s[...,0]

def rotary(x,theta):
    d=x.shape[-1];f=1./(theta**(np.arange(0,d,2,dtype=np.float64)/d))
    ang=np.arange(x.shape[0],dtype=np.float64)[:,None]*f[None,:]
    co=np.cos(ang)[:,None,:];si=np.sin(ang)[:,None,:];h=d//2
    return N.array64(np.concatenate((x[...,:h]*co-x[...,h:]*si,
                                      x[...,:h]*si+x[...,h:]*co),axis=-1))

def attention(m,q,k,v):
    """Same exact quantized causal attention, batched over heads per position."""
    t,h,d=q.shape
    qi,qs=qbatch(q);ki,ks=qbatch(k);vi,vs=qbatch(v)
    owners=np.arange(h)//(m.heads//m.kv_heads)
    # Contiguous head-major exact K/V arrays.
    keys=np.ascontiguousarray(ki[:,owners,:].transpose(1,0,2))
    vals=np.ascontiguousarray(vi[:,owners,:].transpose(1,2,0))
    key_scales=ks[:,owners].T;val_scales=vs[:,owners].T
    out=np.empty((t,h,d),np.float64)
    for pos in range(t):
        n=pos+1
        N.bound_check(d*N.A*N.A);N.bound_check(n*N.A*N.A)
        score=(keys[:,:n,:]@qi[pos,:,:,None])[...,0]
        logits=score.astype(np.float64)*qs[pos,:,None]*key_scales[:,:n]/math.sqrt(d)
        z=np.exp(logits-np.max(logits,axis=-1,keepdims=True))
        prob=z/z.sum(axis=-1,keepdims=True)
        c,cs=qbatch(prob*val_scales[:,:n])
        raw=(vals[:,:,:n]@c[...,None])[...,0]
        out[pos]=raw.astype(np.float64)*cs[:,None]
    return N.array64(out.reshape(t,h*d))

def parse(m,ids,budget,wire,mode):
    """Bounded canonical position-major input; reindex without trusting shapes."""
    N.need(mode in MODES and 1<=len(ids)<=256 and 1<=budget<=128
           and all(0<=int(x)<m.vocab for x in ids),"REQUEST_BOUNDS")
    maxpos=len(ids)+budget-1
    N.need(0<len(wire)<=K.max_trace_bytes(m,len(ids),budget),"TRACE_LIMIT")
    r=N.Reader(wire);tokens=[]
    arrays={}
    for name,w in m.weights.items():
        bound(w)
        if direct(name,mode):continue
        arrays[name]=np.empty((budget if name=="head" else maxpos,w.q.shape[0]),np.int64)
    for pos in range(maxpos):
        for l in range(m.layers):
            for tag in ("q","k","v","o","gate","up","down"):
                name=f"{l}/{tag}";w=m.weights[name]
                if not direct(name,mode):arrays[name][pos]=r.read(name,w.q.shape[0],bound(w))
        if pos>=len(ids)-1:
            if not direct("head",mode):
                w=m.weights["head"];arrays["head"][len(tokens)]=r.read("head",m.vocab,bound(w))
            token=int(r.read("token",1,m.vocab-1)[0])
            N.need(0<=token<m.vocab,"TOKEN_RANGE");tokens.append(token)
            if token in m.eos or len(tokens)==budget:break
    r.done()
    n=len(ids)+len(tokens)-1
    N.need(tokens and (len(tokens)==budget or tokens[-1] in m.eos),"GENERATION_LENGTH")
    return tokens,{k:v[:len(tokens) if k=="head" else n] for k,v in arrays.items()}

class Verifier:
    def __init__(self,m,arrays,mode,block_rows):
        self.m=m;self.arrays=arrays;self.mode=mode;self.block_rows=block_rows
        self.prepare_ms=0.;self.field_ms=0.;self.head_ms=0.;self.attention_ms=0.;self.projected=0
        self.prepare_macs=0;self.field_macs=0;self.direct_head_macs=0;self.direct_macs=0;self.direct_operations=0;self.direct_ms=0.
    def linear(self,name,x):
        q,s=qbatch(x);w=self.m.weights[name]
        N.need(q.ndim==2 and q.shape[1]==w.q.shape[1],"BATCH_LINEAR_INPUT")
        bound(w)
        if direct(name,self.mode):
            start=time.perf_counter()
            y=np.empty((len(q),len(w.q)),np.int64)
            for i in range(0,len(w.q),self.block_rows):
                j=min(i+self.block_rows,len(w.q))
                y[:,i:j]=N.exact_fp64(w.q[i:j],q.T,N.W,N.A).T
            elapsed=N.ms(start);self.direct_macs+=len(q)*w.q.size;self.direct_operations+=len(q);self.direct_ms+=elapsed
            if name=="head":self.direct_head_macs+=len(q)*w.q.size;self.head_ms+=elapsed
        else:
            y=self.arrays.pop(name)
            N.need(y.shape==(len(q),len(w.q)),"BATCH_LINEAR_OUTPUT")
            # Generate fresh independent private uniform banks only after binding.
            start=time.perf_counter();r=uniform((len(w.q),BANKS))
            wr=precompute(w.q,r,self.block_rows)
            rl=prepare_limb(r);wl=prepare_limb(wr)
            self.prepare_macs+=BANKS*w.q.size
            self.prepare_ms+=N.ms(start)
            start=time.perf_counter()
            a=field_batch(y,rl);b=field_batch(q,wl,small=True)
            N.need(np.array_equal(a,b),"PRIVATE_BATCH_LINEAR_CHECK:"+name)
            self.field_ms+=N.ms(start)
            self.projected+=len(q)
            self.field_macs+=BANKS*len(q)*(q.shape[1]+y.shape[1])
        return N.array64(y.astype(np.float64)*s[:,None]*w.scale[None,:])
    def verify(self,ids,tokens,progress):
        m=self.m;t=len(ids)+len(tokens)-1
        x=N.array64(m.embedding[np.array(list(ids)+tokens[:-1],dtype=np.int64)])
        for l in range(m.layers):
            n=N.norm(x,m.norms[f"{l}/input"],m.eps)
            q=self.linear(f"{l}/q",n).reshape(t,m.heads,m.head_dim)
            k=self.linear(f"{l}/k",n).reshape(t,m.kv_heads,m.head_dim)
            v=self.linear(f"{l}/v",n).reshape(t,m.kv_heads,m.head_dim)
            q=rotary(N.norm(q,m.norms[f"{l}/qn"],m.eps),m.theta)
            k=rotary(N.norm(k,m.norms[f"{l}/kn"],m.eps),m.theta)
            start=time.perf_counter();att=attention(m,q,k,v);self.attention_ms+=N.ms(start)
            x=N.array64(x+self.linear(f"{l}/o",att))
            n=N.norm(x,m.norms[f"{l}/post"],m.eps)
            gate=N.silu(self.linear(f"{l}/gate",n));up=self.linear(f"{l}/up",n)
            x=N.array64(x+self.linear(f"{l}/down",gate*up))
            progress("VERIFY_LAYER",l+1,m.layers)
        logits=self.linear("head",N.norm(x[len(ids)-1:],m.norms["final"],m.eps))
        N.need(logits.shape==(len(tokens),m.vocab),"FULL_HEAD")
        N.need(np.array_equal(np.argmax(logits,axis=1),tokens),"CANONICAL_GREEDY_TOKEN")
        N.need(not self.arrays,"UNCONSUMED_TRACE")
        N.need((self.projected==0)==(self.mode=="token-only"),"PROJECTED_OPERATION_COUNT")
        return tokens

def bind_header(m,ids,budget,nonce,mode,codec,n):
    N.need(mode in MODES and codec in O.CODECS,"MODE")
    return (b"NJLV11B-BATCHED-P37-B4-V1\0"+struct.pack("<QI",P,BANKS)+
            mode.encode()+b"\0"+codec.encode()+b"\0"+struct.pack("<Q",n)+N.header(m,ids,budget,nonce))

def verify_wire(m,ids,budget,mode,codec,encoded,n,h,commit,block_rows,progress):
    t=time.perf_counter();wire=K.decode(encoded,codec,n,K.max_trace_bytes(m,len(ids),budget));decode=N.ms(t)
    t=time.perf_counter();N.need(secrets.compare_digest(commit,N.digest(h,wire)),"COMMITMENT_MISMATCH");binding=N.ms(t)
    t=time.perf_counter();tokens,arrays=parse(m,ids,budget,wire,mode);parse_ms=N.ms(t);del wire
    verifier=Verifier(m,arrays,mode,block_rows)
    t=time.perf_counter();checked=verifier.verify(ids,tokens,progress);compute=N.ms(t)
    return checked,dict(decode_ms=decode,commitment_open_ms=binding,parse_ms=parse_ms,
        preparation_ms=verifier.prepare_ms,field_check_ms=verifier.field_ms,
        direct_head_ms=verifier.head_ms,attention_ms=verifier.attention_ms,verification_ms=compute-verifier.prepare_ms,
        requester_total_ms=decode+binding+parse_ms+compute,
        projected_linear_operations=verifier.projected,preparation_field_macs=verifier.prepare_macs,
        online_field_macs=verifier.field_macs,direct_head_macs=verifier.direct_head_macs,
        direct_fixed_macs=verifier.direct_macs,direct_linear_operations=verifier.direct_operations,direct_fixed_ms=verifier.direct_ms,
        ideal_conditional_soundness_bits=SOUNDNESS if verifier.projected else None,
        full_model_recomputation=mode=="token-only")

def run_case(m,ids,budget,mode,codec,kernels,progress,stage):
    t=time.perf_counter()
    worker=Worker(m,len(ids)+budget-1,kernels,mode)
    honest=N.causal(m,worker,ids,budget,progress,"WORKER")
    wire=bytes(worker.frames);worker.frames.clear();inference=N.ms(t)
    h=bind_header(m,ids,budget,secrets.token_bytes(16),mode,codec,len(wire))
    t=time.perf_counter();commit=N.digest(h,wire);trace=hashlib.sha256(wire).hexdigest();commit_ms=N.ms(t)
    t=time.perf_counter();encoded=K.encode(wire,codec);encode=N.ms(t);n=len(wire);del wire
    stage("COMMITTED",dict(trace_sha256=trace,raw_trace_bytes=n,encoded_trace_bytes=len(encoded)))
    checked,stats=verify_wire(m,ids,budget,mode,codec,encoded,n,h,commit,kernels.block_rows,progress)
    N.need(checked==honest,"TOKENS")
    size=len(h)+len(encoded)+len(commit)
    return dict(accepted=True,mode=mode,codec=codec,kernel=kernels.kind,tokens=checked,
       prompt_tokens=len(ids),steps=len(checked),trace_sha256=trace,
       worker_inference_ms=inference,worker_commitment_ms=commit_ms,encode_ms=encode,
       worker_ms=inference+commit_ms+encode,wire_bytes=size,raw_trace_bytes=n,
       encoded_trace_bytes=len(encoded),worker_fixed_macs=worker.fixed_macs,
       worker_attention_macs=worker.attention_macs,private_keys_transmitted=0,
       transport_only_ms_at_mbps={str(b):size*8/(b*1000) for b in (10,100,1000)},**stats)

def native_greedy_control(engine,ids,budget):
    """Same pinned native model, ordinary sequential KV-cache greedy generation.
    No full-vocabulary logit copying to Python or retained logit history.
    """
    t=engine.torch
    N.need(0<len(ids)<=256 and 1<=budget<=128 and all(0<=int(x)<engine.vocab for x in ids),"NATIVE_REQUEST_BOUNDS")
    N.need(len(ids)+budget-1<=int(engine.model.config.max_position_embeddings),"NATIVE_CONTEXT_LIMIT")
    tokens=[];cache=None;engine.sync();start=time.perf_counter()
    with t.inference_mode():
        for i in range(budget):
            input_ids=t.tensor([list(ids) if i==0 else [tokens[-1]]],dtype=t.long,device=engine.device)
            mask=t.ones((1,len(ids)+i),dtype=t.long,device=engine.device)
            out=engine.model(input_ids=input_ids,attention_mask=mask,past_key_values=cache,
                             use_cache=True,return_dict=True,**engine.keep)
            cache=out.past_key_values
            logits=out.logits[0,-1]
            N.need(cache is not None and tuple(logits.shape)==(engine.vocab,) and
                   bool(t.isfinite(logits).all().item()),"NATIVE_GREEDY_LOGITS")
            token=int(t.argmax(logits).item());tokens.append(token)
            if token in engine.eos:break
        engine.sync()
    return dict(tokens=tokens,wall_ms=N.ms(start),scope="NATIVE_SEQUENTIAL_KV_GREEDY_NO_LOGIT_COPY")

def native_teacher_forced(engine,ids,tokens,budget):
    """Independent full native forward (not proof of FP32 operation equivalence).
    The complete claimed history lets causal positions be evaluated in one pass.
    """
    t=engine.torch
    N.need(0<len(ids)<=256 and 0<len(tokens)<=budget and all(0<=int(x)<engine.vocab for x in list(ids)+list(tokens))
          and not any(x in engine.eos for x in tokens[:-1])
          and (len(tokens)==budget or tokens[-1] in engine.eos),"NATIVE_CLAIM_BOUNDS")
    seq=list(ids)+list(tokens)[:-1]
    N.need(len(seq)<=int(engine.model.config.max_position_embeddings),"NATIVE_CONTEXT_LIMIT")
    engine.sync();start=time.perf_counter()
    with t.inference_mode():
        input_ids=t.tensor([seq],device=engine.device,dtype=t.long)
        kwargs={k:len(tokens) for k in engine.keep}
        out=engine.model(input_ids=input_ids,attention_mask=t.ones_like(input_ids),use_cache=False,return_dict=True,**kwargs)
        logits=out.logits[0,-len(tokens):].float().cpu().numpy()
        N.need(logits.shape==(len(tokens),engine.vocab) and np.isfinite(logits).all(),"NATIVE_FULL_HEAD")
        predicted=np.argmax(logits,axis=1).tolist()
        engine.sync()
    elapsed=N.ms(start)
    return dict(wall_ms=elapsed,tokens=predicted,exact_greedy_match=predicted==list(tokens),
                full_model_recomputation=True,claim_token_payload_bytes=4*(len(ids)+len(tokens)),
                wire_scope="TOKEN_PAYLOAD_ONLY_NO_PROTOCOL",scope="NATIVE_FULL_FORWARD_CONTROL_NOT_CANONICAL_EXECUTION_PROOF")

def startup_check():
    prime_check()
    rng=np.random.default_rng(1102)
    for cols,rows in ((1,17),(31,131),(1025,79),(33,65537)):
        w=rng.integers(-127,128,(rows,cols),dtype=np.int8)
        r=uniform((rows,BANKS));wr=precompute(w,r,2048)
        q=rng.integers(-N.A,N.A+1,(3,cols),dtype=np.int64)
        y=q@w.astype(np.int64).T
        N.need(np.array_equal(field_batch(y,prepare_limb(r)),field_batch(q,prepare_limb(wr),True)),"BATCH_STARTUP")
        # Independent exact Python integer reference for representative row.
        expected=[sum(int(a)*int(b) for a,b in zip(y[0],r[:,j]))%P for j in range(BANKS)]
        N.need(np.array_equal(field_batch(y[:1],prepare_limb(r))[0],expected),"FIELD_REFERENCE")

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine",choices=("native","native-control","fixture","shape-fixture"),default="native")
    p.add_argument("--device",choices=("cpu",),default="cpu")
    p.add_argument("--threads",type=int,default=4)
    p.add_argument("--max-prompts",type=int,default=1)
    p.add_argument("--max-new-tokens",type=int,default=12)
    p.add_argument("--prompts-jsonl",type=Path)
    p.add_argument("--mode",choices=MODES,nargs="+",default=["thin-down"])
    p.add_argument("--kernel",choices=("fp64","native"),default="fp64")
    p.add_argument("--native-library",type=Path)
    p.add_argument("--codec",choices=O.CODECS,default="none")
    p.add_argument("--block-rows",type=int,default=2048)
    p.add_argument("--compare-njlv11a",action="store_true")
    p.add_argument("--skip-native-comparison",action="store_true")
    p.add_argument("--include-text",action="store_true")
    p.add_argument("--seed",type=int,default=20261220)
    p.add_argument("--output",type=Path)
    a=p.parse_args(argv)
    N.need(1<=a.threads<=64 and 1<=a.max_prompts<=8 and 1<=a.max_new_tokens<=128
           and 64<=a.block_rows<=8192 and len(set(a.mode))==len(a.mode),"BOUNDS")
    path=a.output or ROOT/f"run-{time.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"/"report.json"
    N.need(not path.exists(),"REPORT_EXISTS")
    r=dict(schema="nanojev.njlv11b.qwen-batched-verification.v1",status="RUNNING",engine=a.engine,
           kernel=a.kernel,codec=a.codec,modes=a.mode,threads=a.threads,prime=P,banks=BANKS,
           ideal_conditional_soundness_bits=None if a.engine=="native-control" else SOUNDNESS,source_sha256=L.file_sha(__file__),
           original_source_sha256=L.file_sha(N.__file__),optimized_source_sha256=L.file_sha(O.__file__),
           kernel_source_sha256=L.file_sha(K.__file__),production_admitted=False,security_qualified=False,
           native_fp32_execution_proof=False,scope=("NATIVE_TEACHER_FORCED_CONTROL_ONLY" if a.engine=="native-control" else "CANONICAL_QUANTIZED_W8A16_CONTRACT_ONLY"),
           soundness_assumptions=["Complete fixed trace before independent private uniformly sampled projection banks.",
              "For each fixed matrix residual, twice the true/claimed accumulator bound is smaller than the single prime.",
              "For a fixed wrong committed trace with a nonzero residual row, probability of four independent orthogonality checks is p^-4.",
              "Canonical nonlinear semantics, exact direct attention and full head where selected; no challenge reuse across traces, no production claim."],
           rows=[],stages=[])
    if a.engine=="native-control":r["soundness_assumptions"]=["Full local native forward control; not a private projection proof; reject any token mismatch; native floating point scheduling may change near-tie argmax."]
    L.save(path,r);print("NJLV11B REPORT",path,flush=True)
    def progress(*args):print("NJLV11B",*args,flush=True)
    def stage(name,values):r["stages"].append(dict(stage=name,**values));L.save(path,r)
    try:
        N.need(r["original_source_sha256"]==O.BASE_SHA and L.file_sha(L.__file__)==N.BASE_SHA
               and r["optimized_source_sha256"]=="e503fbe7037fe925dbc1e7f718e4f1b8374e870c83df56cb7d5f86b48332307c"
               and r["kernel_source_sha256"]=="853987d9168bef763e15516b21e1bdf731b2cf91a2896def329c042d4809e66f","BASE_SOURCE_DRIFT")
        if a.engine!="native-control":
            t=time.perf_counter();startup_check()
            kernels=K.Kernels(a.kernel,a.block_rows,a.native_library,a.threads);kernels.check()
            stage("KERNEL_SELF_TEST",dict(passed=True,wall_ms=N.ms(t),native_library_sha256=kernels.identity))
        rows=N.prompts(a.prompts_jsonl,a.max_prompts);inputs=[];native={};decoder=None
        t=time.perf_counter()
        if a.engine in ("native","native-control"):
            eng=L.Native("cpu",a.threads)
            N.need(eng.identity["local_file_sha256"]==N.PINNED_FILES,"PINNED_FILE_HASH_DRIFT")
            decoder=eng.tok;stage("NATIVE_LOAD",dict(model=eng.identity,setup_ms=N.ms(t)))
            for row in rows:
                ids=eng.tokenize(row["prompt"]).tolist();inputs.append(ids)
                if not a.skip_native_comparison or a.engine=="native-control":
                    if a.engine=="native-control":
                        v=native_greedy_control(eng,ids,a.max_new_tokens)
                        if a.include_text:v["text"]=eng.text(np.asarray(v["tokens"],np.uint32))
                    else:
                        tt=time.perf_counter();ys,_,tm=eng.run(eng.lookup(ids),a.max_new_tokens)
                        v=dict(tokens=ys.tolist(),wall_ms=N.ms(tt),timings_ms=tm)
                        if a.include_text:v["text"]=eng.text(ys)
                    native[row["id"]]=v;stage("NATIVE_BASELINE",dict(id=row["id"],**v))
                    control=native_teacher_forced(eng,ids,v["tokens"],a.max_new_tokens)
                    control["native_generation_ms"]=v["wall_ms"]
                    control["generation_to_check_speedup"]=v["wall_ms"]/max(control["wall_ms"],1e-9)
                    stage("NATIVE_TEACHER_FORCED_CONTROL",dict(id=row["id"],**control))
            if a.engine=="native-control":
                controls=[z for z in r["stages"] if z["stage"]=="NATIVE_TEACHER_FORCED_CONTROL"]
                N.need(len(controls)==len(rows),"NATIVE_CONTROL_COUNT")
                r["rows"]=[dict(z) for z in controls]
                r["status"]="MEASURED_NATIVE_CONTROL_ONLY" if all(z["exact_greedy_match"] for z in controls) else "MEASURED_NATIVE_NUMERIC_DRIFT"
                L.save(path,r);print("NJLV11B",r["status"],"REPORT",path,flush=True)
                return 0 if r["status"]=="MEASURED_NATIVE_CONTROL_ONLY" else 2
            t=time.perf_counter();m=N.from_native(eng,a.block_rows,progress);del eng;gc.collect()
        else:
            m=O.shape_fixture(a.seed) if a.engine=="shape-fixture" else N.fixture(a.seed,a.block_rows)
            inputs=[list(x["prompt"].encode("utf-8")) for x in rows]
        stage("QUANTIZED_MODEL",dict(identity=m.identity,width=m.width,layers=m.layers,head_shape=list(m.weights["head"].q.shape),source=m.source,setup_ms=N.ms(t)))
        for row,ids in zip(rows,inputs):
            rid=row["id"];ref=None
            if a.compare_njlv11a:
                base=O.run_case(m,ids,a.max_new_tokens,6,kernels,"direct-attention",a.codec,progress,
                    lambda name,data:stage("NJLV11A_"+name,dict(id=rid,**data)))
                stage("NJLV11A_BASELINE",dict(id=rid,**base));ref=base["tokens"]
            for mode in a.mode:
                x=run_case(m,ids,a.max_new_tokens,mode,a.codec,kernels,progress,
                    lambda name,data:stage(name,dict(id=rid,mode=mode,**data)))
                if ref is not None:N.need(ref==x["tokens"],"CONTRACT_TOKEN_DRIFT")
                ref=x["tokens"];x["id"]=rid
                if rid in native:
                    n=native[rid];x["native_quality_comparison"]=dict(exact_greedy_match=x["tokens"]==n["tokens"],native=n,
                        requester_to_native_ratio=x["requester_total_ms"]/n["wall_ms"])
                    margin=n["wall_ms"]-x["requester_total_ms"]
                    x["break_even_transport_mbps"]=x["wire_bytes"]*8/(1000*margin) if margin>0 else None
                if decoder is not None and a.include_text:x["completion"]=decoder.decode(x["tokens"],skip_special_tokens=True)
                r["rows"].append(x);L.save(path,r)
                progress("RESULT",rid,mode,"accepted",x["accepted"],"requester_ms",round(x["requester_total_ms"],2),"wire_bytes",x["wire_bytes"])
        r["status"]="MEASURED_RESEARCH_ONLY" if a.engine=="native" else "FIXTURE_ONLY"
    except Exception as exc:r.update(status="BLOCKED_OR_FAILED",error=f"{type(exc).__name__}: {exc}")
    L.save(path,r);print("NJLV11B",r["status"],"REPORT",path,r.get("error",""),flush=True)
    return 0 if r["status"] in ("MEASURED_RESEARCH_ONLY","FIXTURE_ONLY") else 2
if __name__=="__main__":raise SystemExit(main())
