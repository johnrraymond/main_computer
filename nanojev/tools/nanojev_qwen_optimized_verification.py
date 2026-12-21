"""NJLV11A: exact optimized NJLV10A Qwen verification research bake-off.
Compared against pinned native greedy quality and optional original contract.
No production admission; no physical execution or native FP32 proof.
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
from tools import nanojev_qwen_optimized_kernels as K

L=N.L
ROOT=L.ROOT/"runtime/reports/nanojev-latent/NJLV11A"
BASE_SHA="435665f1ed0fbfb6f3e96c3d9ddda6f22970047517035e44d9079bd45ee9d9d5"
MODES=("projected","direct-attention","direct-attention-head")
CODECS=("none","shuffle-zstd")

def linear_result(owner,name,x):
    q,s=N.quant(x);w=owner.model.weights[name]
    N.need(w.q.shape[1]==len(q),"LINEAR_INPUT")
    N.bound_check(len(q)*N.A*N.W)
    raw=owner.kernels.linear(w.q,q)
    owner.fixed_macs+=w.q.size;owner.linear_count+=1
    return raw,s,w.scale

class Worker(N.Worker):
    def __init__(self,m,maxpos,kernels,mode):
        super().__init__(m,maxpos,kernels.block_rows)
        self.kernels=kernels;self.mode=mode
    def linear(self,name,x):
        raw,s,scale=linear_result(self,name,x)
        if not (name=="head" and self.mode=="direct-attention-head"):
            self.emit(name,raw)
        return N.array64(raw.astype(np.float64)*s*scale)
    def attention(self,l,h,pos,q):
        if self.mode=="projected":return super().attention(l,h,pos,q)
        return direct_attention(self,l,h,pos,q)

def direct_attention(owner,l,h,pos,q):
    """Exact recomputation of the original quantized attention equation."""
    kh=h//(owner.model.heads//owner.model.kv_heads);n=pos+1
    qi,qs=N.quant(q);ks,vs=owner.scales[l,kh]
    N.bound_check(len(qi)*N.A*N.A)
    score=owner.keys[l,kh][:n].astype(np.int64)@qi
    prob=N.softmax(score.astype(np.float64)*qs*ks[:n]/math.sqrt(len(qi)))
    c,cs=N.quant(prob*vs[:n]);N.bound_check(n*N.A*N.A)
    raw=c@owner.vals[l,kh][:n].astype(np.int64)
    owner.attention_macs+=2*n*len(qi)
    return N.array64(raw.astype(np.float64)*cs)

class Checker(N.Checker):
    def __init__(self,m,maxpos,banks,wire,kernels,mode,progress):
        self.model=m;self.banks=banks;self.reader=N.Reader(wire);self.kernels=kernels;self.mode=mode
        self.fixed_macs=0;self.attention_macs=0;self.prepare_macs=0;self.linear_count=0
        self.projected_count=0;self.direct_head_count=0
        self.checks={};self.key_checks={};self.val_checks={};self.scales={};self.keys={};self.vals={}
        for name,w in m.weights.items():
            if name=="head" and mode=="direct-attention-head":continue
            rs=[N.random_field((w.q.shape[0],banks),p) for p in N.PRIMES]
            projected=K.project_fused(w.q,rs,kernels.block_rows)
            self.checks[name]=[(p,kernels.store(r),kernels.store(z))
                               for p,r,z in zip(N.PRIMES,rs,projected)]
            self.prepare_macs+=2*w.q.size*banks
            if name.endswith("/down") or name=="head":progress("PRIVATE_PREPARE",name)
        for l in range(m.layers):
            for h in range(m.kv_heads):
                if mode=="projected":
                    self.key_checks[l,h]=[(p,N.random_field((maxpos,banks),p),
                        np.zeros((m.head_dim,banks),np.int64)) for p in N.PRIMES]
                    self.val_checks[l,h]=[(p,N.random_field((m.head_dim,banks),p),
                        np.empty((maxpos,banks),np.int64)) for p in N.PRIMES]
                else:
                    self.keys[l,h]=np.empty((maxpos,m.head_dim),np.int16)
                    self.vals[l,h]=np.empty((maxpos,m.head_dim),np.int16)
                self.scales[l,h]=(np.empty(maxpos),np.empty(maxpos))
    def linear(self,name,x):
        if name=="head" and self.mode=="direct-attention-head":
            raw,s,scale=linear_result(self,name,x)
            self.direct_head_count+=1
            return N.array64(raw.astype(np.float64)*s*scale)
        q,s=N.quant(x);w=self.model.weights[name]
        raw=self.reader.read(name,w.q.shape[0],len(q)*N.A*N.W)
        for p,r,wr in self.checks[name]:
            N.need(np.array_equal(self.kernels.field(raw,r,p),self.kernels.field(q,wr,p)),
                   "PRIVATE_LINEAR_CHECK:"+name)
            self.fixed_macs+=self.banks*(len(raw)+len(q))
        self.linear_count+=1;self.projected_count+=1
        return N.array64(raw.astype(np.float64)*s*w.scale)
    def append_kv(self,l,pos,k,v):
        if self.mode=="projected":return super().append_kv(l,pos,k,v)
        return N.Worker.append_kv(self,l,pos,k,v)
    def attention(self,l,h,pos,q):
        if self.mode=="projected":return super().attention(l,h,pos,q)
        return direct_attention(self,l,h,pos,q)

def domain(m,ids,budget,nonce,mode,codec,raw_size):
    N.need(mode in MODES and codec in CODECS,"MODE")
    return (b"NJLV11A-W8A16-QWEN-CPU-V1\0"+mode.encode()+b"\0"+codec.encode()+b"\0"+
            struct.pack("<Q",raw_size)+N.header(m,ids,budget,nonce))

def run_case(m,ids,budget,banks,kernels,mode,codec,progress,stage):
    maxpos=len(ids)+budget-1
    limit=K.max_trace_bytes(m,len(ids),budget)
    nonce=secrets.token_bytes(16)
    t=time.perf_counter()
    worker=Worker(m,maxpos,kernels,mode)
    tokens=N.causal(m,worker,ids,budget,progress,"WORKER")
    raw=bytes(worker.frames);worker.frames.clear()
    inference_ms=N.ms(t)
    N.need(0<len(raw)<=limit,"TRACE_LIMIT")
    t=time.perf_counter()
    h=domain(m,ids,budget,nonce,mode,codec,len(raw))
    commit=N.digest(h,raw)
    trace_hash=hashlib.sha256(raw).hexdigest()
    commit_ms=N.ms(t)
    t=time.perf_counter();encoded=K.encode(raw,codec);encode_ms=N.ms(t)
    uncompressed=len(raw);del raw
    stage("COMMITTED",{"worker_inference_ms":inference_ms,"raw_trace_bytes":uncompressed,
                       "encoded_trace_bytes":len(encoded),"trace_sha256":trace_hash})
    t=time.perf_counter();wire=K.decode(encoded,codec,uncompressed,limit);decode_ms=N.ms(t)
    t=time.perf_counter()
    N.need(secrets.compare_digest(commit,N.digest(h,wire)),"COMMITMENT_MISMATCH")
    bind_ms=N.ms(t)
    # No requester-private challenges generated before complete fixed commitment.
    t=time.perf_counter();checker=Checker(m,maxpos,banks,wire,kernels,mode,progress);prep_ms=N.ms(t)
    stage("PRIVATE_PREPARED",{"preparation_ms":prep_ms})
    t=time.perf_counter()
    checked=N.causal(m,checker,ids,budget,progress,"VERIFY");checker.done()
    verify_ms=N.ms(t)
    N.need(tokens==checked,"COMPLETION_MISMATCH")
    worker_ms=inference_ms+commit_ms+encode_ms
    requester_ms=decode_ms+bind_ms+prep_ms+verify_ms
    wire_bytes=len(h)+len(encoded)+len(commit)
    return dict(accepted=True,mode=mode,codec=codec,kernel=kernels.kind,tokens=tokens,
        steps=len(tokens),prompt_tokens=len(ids),worker_inference_ms=inference_ms,
        worker_commitment_ms=commit_ms,encode_ms=encode_ms,worker_ms=worker_ms,
        decode_ms=decode_ms,commitment_open_ms=bind_ms,preparation_ms=prep_ms,
        verification_ms=verify_ms,requester_total_ms=requester_ms,
        wire_bytes=wire_bytes,raw_trace_bytes=uncompressed,encoded_trace_bytes=len(encoded),
        trace_sha256=trace_hash,trace_max_bytes=limit,ordinary_token_bytes=4*(len(ids)+len(tokens)),
        worker_fixed_macs=worker.fixed_macs,worker_attention_macs=worker.attention_macs,
        verifier_fixed_macs=checker.fixed_macs,verifier_attention_macs=checker.attention_macs,
        preparation_macs=checker.prepare_macs,projected_linear_operations=checker.projected_count,
        directly_recomputed_head_operations=checker.direct_head_count,
        checked_linear_operations=checker.linear_count,
        ideal_conditional_soundness_bits=banks*math.log2(min(N.PRIMES)),
        private_keys_transmitted=0,worker_fingerprint_bytes=0,
        transport_only_ms_at_mbps={str(b):wire_bytes*8/(b*1000) for b in (10,100,1000)},
        timing_scope="IN_PROCESS; NO_REAL_NETWORK")

def shape_fixture(seed):
    """Full Qwen dimensions with invented weights; never a native substitute."""
    c=dict(N.QWEN_EXPECTED);rng=np.random.default_rng(seed)
    d=c["hidden_size"];dh=c["head_dim"];hq=c["num_attention_heads"]
    hk=c["num_key_value_heads"];ff=c["intermediate_size"];layers=c["num_hidden_layers"];vocab=c["vocab_size"]
    weights={};norms={"final":np.ones(d)}
    def mat(rows,cols):
        q=rng.integers(-127,128,(rows,cols),dtype=np.int8)
        scale=np.full(rows,0.02/(127*math.sqrt(cols/1024)),dtype=np.float64)
        return N.QWeight(q,scale)
    for l in range(layers):
        for name,rows,cols in (("q",hq*dh,d),("k",hk*dh,d),("v",hk*dh,d),("o",d,hq*dh),
                               ("gate",ff,d),("up",ff,d),("down",d,ff)):
            weights[f"{l}/{name}"]=mat(rows,cols)
        norms.update({f"{l}/input":np.ones(d),f"{l}/post":np.ones(d),
                      f"{l}/qn":np.ones(dh),f"{l}/kn":np.ones(dh)})
    weights["head"]=mat(vocab,d)
    emb=weights["head"].q.astype(np.float32)
    emb*=weights["head"].scale[:,None].astype(np.float32)
    return N.make_model(c,emb,weights,norms,set(),{"kind":"FULL_SHAPE_SYNTHETIC_NOT_NATIVE","seed":seed})

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine",choices=("native","fixture","shape-fixture"),default="native")
    p.add_argument("--device",choices=("cpu",),default="cpu")
    p.add_argument("--threads",type=int,default=4)
    p.add_argument("--max-prompts",type=int,default=1)
    p.add_argument("--max-new-tokens",type=int,default=12)
    p.add_argument("--prompts-jsonl",type=Path)
    p.add_argument("--banks",type=int,default=6)
    p.add_argument("--block-rows",type=int,default=2048)
    p.add_argument("--mode",choices=MODES,nargs="+",default=["direct-attention"])
    p.add_argument("--kernel",choices=("fp64","split","native","cached-fp64"),default="fp64")
    p.add_argument("--native-library",type=Path)
    p.add_argument("--cache-mib",type=int,default=0)
    p.add_argument("--codec",choices=CODECS,default="none")
    p.add_argument("--compare-baseline",action="store_true")
    p.add_argument("--skip-native-comparison",action="store_true")
    p.add_argument("--include-text",action="store_true")
    p.add_argument("--seed",type=int,default=20261220)
    p.add_argument("--output",type=Path)
    a=p.parse_args(argv)
    N.need(1<=a.threads<=64 and 1<=a.max_prompts<=8 and 1<=a.max_new_tokens<=128
           and 6<=a.banks<=16 and 64<=a.block_rows<=8192 and len(set(a.mode))==len(a.mode),"BOUNDS")
    N.need(a.kernel!="cached-fp64" or "direct-attention-head" not in a.mode,"CACHE_WORKER_ONLY")
    path=a.output or ROOT/f"run-{time.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"/"report.json"
    N.need(not path.exists(),"REPORT_EXISTS")
    r=dict(schema="nanojev.njlv11a.qwen-exact-optimized-verification.v1",status="RUNNING",
           engine=a.engine,device=a.device,threads=a.threads,banks=a.banks,primes=list(N.PRIMES),
           kernel=a.kernel,modes=a.mode,codec=a.codec,block_rows=a.block_rows,cache_mib=a.cache_mib,
           source_sha256=L.file_sha(__file__),kernel_source_sha256=L.file_sha(K.__file__),
           base_source_sha256=L.file_sha(N.__file__),native_source_sha256=L.file_sha(L.__file__),
           production_admitted=False,security_qualified=False,native_fp32_execution_proof=False,
           scope="CANONICAL_QUANTIZED_W8A16_CONTRACT_ONLY",watermark_used=False,
           independent_full_inference_required_for_verification=False,
           soundness_assumptions=["Complete trace fixed before fresh independent private projections.",
              "Canonical deterministic W8A16 semantics and bounded integer accumulators.",
              "For a fixed incorrect committed trace with a nonzero projected residual, at least one field is nonzero; six or more independent uniform banks in that field give p_min^-banks.",
              "Direct attention/head modes compute the omitted relations exactly from checked inputs.",
              "Trusted locally installed kernels; no challenge reuse or verifier feedback; no production security claim."],
           rows=[],stages=[])
    L.save(path,r);print("NJLV11A REPORT",path,flush=True)
    def progress(*args):print("NJLV11A",*args,flush=True)
    def stage(name,values):
        r["stages"].append(dict(stage=name,**values));L.save(path,r)
    try:
        N.need(r["base_source_sha256"]==BASE_SHA and r["native_source_sha256"]==N.BASE_SHA,"BASE_SOURCE_DRIFT")
        if a.codec=="shuffle-zstd":
            import zstandard
            r["zstandard_version"]=zstandard.__version__
        t=time.perf_counter()
        kernels=K.Kernels(a.kernel,a.block_rows,a.native_library,a.threads,a.cache_mib);kernels.check()
        stage("KERNEL_SELF_TEST",dict(passed=True,wall_ms=N.ms(t),native_library_sha256=kernels.identity))
        rows=N.prompts(a.prompts_jsonl,a.max_prompts);inputs=[];native_data={};decoder=None
        t=time.perf_counter()
        if a.engine=="native":
            eng=L.Native("cpu",a.threads)
            N.need(eng.identity["local_file_sha256"]==N.PINNED_FILES,"PINNED_FILE_HASH_DRIFT")
            decoder=eng.tok;stage("NATIVE_LOAD",dict(model=eng.identity,setup_ms=N.ms(t)))
            for row in rows:
                ids=eng.tokenize(row["prompt"]).tolist();inputs.append(ids)
                if not a.skip_native_comparison:
                    progress("NATIVE_QUALITY_BASELINE",row["id"])
                    tt=time.perf_counter();ys,_,tm=eng.run(eng.lookup(ids),a.max_new_tokens)
                    n=dict(tokens=ys.tolist(),wall_ms=N.ms(tt),timings_ms=tm)
                    if a.include_text:n["text"]=eng.text(ys)
                    native_data[row["id"]]=n;stage("NATIVE_QUALITY_BASELINE",dict(id=row["id"],**n))
            t=time.perf_counter();m=N.from_native(eng,a.block_rows,progress);del eng;gc.collect()
        else:
            m=shape_fixture(a.seed) if a.engine=="shape-fixture" else N.fixture(a.seed,a.block_rows)
            inputs=[list(x["prompt"].encode("utf-8")) for x in rows]
        stage("QUANTIZED_MODEL",dict(identity=m.identity,width=m.width,layers=m.layers,heads=m.heads,
              kv_heads=m.kv_heads,head_dim=m.head_dim,vocab=m.vocab,head_shape=list(m.weights["head"].q.shape),
              source=m.source,setup_ms=N.ms(t)))
        for row,ids in zip(rows,inputs):
            rid=row["id"];reference=None;baseline=None
            def tagged(label):
                return lambda name,data:stage(name,dict(id=rid,mode=label,**data))
            if a.compare_baseline:
                progress("ORIGINAL_NJLV10A",rid)
                baseline=N.run_case(m,ids,a.max_new_tokens,a.banks,a.block_rows,progress,tagged("original"))
                reference=baseline["tokens"];stage("ORIGINAL_NJLV10A",dict(id=rid,**baseline))
            if kernels.kind=="cached-fp64" and not kernels.cache:
                t=time.perf_counter();required=kernels.prepare_model(m)
                stage("WORKER_FP64_CACHE",dict(cache_bytes=required,setup_ms=N.ms(t),scope="ONE_TIME_WORKER_ONLY"))
            for mode in a.mode:
                progress("CASE",rid,mode)
                x=run_case(m,ids,a.max_new_tokens,a.banks,kernels,mode,a.codec,progress,tagged(mode))
                if reference is not None:N.need(reference==x["tokens"],"CONTRACT_TOKEN_DRIFT")
                else:reference=x["tokens"]
                x.update(id=rid,prompt_sha256=L.sha(row["prompt"].encode()),worker_cache_bytes=kernels.cache_bytes)
                if baseline is not None:
                    x["original_njlv10a"]=dict(tokens_equal=True,worker_ms=baseline["worker_ms"],
                      requester_ms=baseline["requester_total_ms"],wire_bytes=baseline["wire_bytes"],
                      worker_speedup=baseline["worker_ms"]/max(x["worker_ms"],1e-9),
                      requester_speedup=baseline["requester_total_ms"]/max(x["requester_total_ms"],1e-9))
                if rid in native_data:
                    n=native_data[rid];x["native_quality_comparison"]=dict(exact_greedy_match=x["tokens"]==n["tokens"],
                      native=n,requester_to_native_ratio=x["requester_total_ms"]/max(n["wall_ms"],1e-9),
                      worker_to_native_ratio=x["worker_ms"]/max(n["wall_ms"],1e-9))
                if decoder is not None and a.include_text:x["completion"]=decoder.decode(x["tokens"],skip_special_tokens=True)
                r["rows"].append(x);L.save(path,r)
                progress("RESULT",rid,mode,"accepted",x["accepted"],"worker_ms",round(x["worker_ms"],2),
                         "requester_ms",round(x["requester_total_ms"],2),"wire_bytes",x["wire_bytes"])
        r["status"]="MEASURED_RESEARCH_ONLY" if a.engine=="native" else "FIXTURE_ONLY"
    except Exception as exc:r.update(status="BLOCKED_OR_FAILED",error=f"{type(exc).__name__}: {exc}")
    L.save(path,r);print("NJLV11A",r["status"],"REPORT",path,r.get("error",""),flush=True)
    return 0 if r["status"] in ("MEASURED_RESEARCH_ONLY","FIXTURE_ONLY") else 2

if __name__=="__main__":raise SystemExit(main())
