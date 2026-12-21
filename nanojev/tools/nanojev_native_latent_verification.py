"""NJLV02: full autoregressive inference + differential logit watermark.

Research only. A matching fingerprint is not a cryptographic proof. No affine
model, download, training, game execution, or production mutation.
"""
from __future__ import annotations
import argparse
import hashlib
import inspect
import json
import math
import os
import platform
import struct
import time
import uuid
from pathlib import Path

import numpy as np

ROOT=Path(__file__).resolve().parents[2]
REPORTS=ROOT/"runtime/reports/nanojev-latent/NJLV02"
MODEL="Qwen/Qwen3-0.6B"
PIN="c1899de289a04d12100db370d81485cdf75e47ca"
TOK="c25e44064ae1657c3bcc2e4b0b4b0b2205dfb8b5af8160ad77ce2cfc34d9d462"
TEMPLATE="41d5929bf73796beb66809ac700b2cf3ff81694f933e5c14d52b7fd6963c947d"
MODES=("token32","dense_fp32","dense_fp16","token32_seed")
REQ=struct.Struct("<4sBII16sQ") # magic, route, token count, width, id, payload bytes
RES=struct.Struct("<4s16sIIQ")  # magic, id, step count, vocabulary, payload bytes
MASK=struct.Struct("<32sd")
MAX_CONTEXT=4096
MAX_NEW=128
MAX_VOCAB=200000


def need(ok,text):
    if not ok: raise ValueError(text)


def sha(data): return hashlib.sha256(data).hexdigest()


def digest(o): return sha(json.dumps(o,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode())


def file_sha(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
    return h.hexdigest()


def timed(fn):
    t=time.perf_counter_ns(); out=fn(); return out,(time.perf_counter_ns()-t)/1e6


def sign_bits(shape,key,domain):
    need(len(key)==32,"KEY_LENGTH")
    n=math.prod(shape)
    b=hashlib.shake_256(domain+b"\0"+key).digest((n+7)//8)
    return np.unpackbits(np.frombuffer(b,np.uint8),count=n).astype(np.float32).reshape(shape)*2-1


def perturb(x,key,relative):
    need(x.ndim==2 and np.isfinite(x).all() and math.isfinite(relative) and 0<=relative<=1,"PERTURBATION_INPUT")
    e=np.float32(relative*np.sqrt(np.mean(x.astype(np.float64)**2)))
    return x.astype(np.float32,copy=False)+e*sign_bits(x.shape,key,b"NJLV02/embedding")


def projection(vocab,count,key):
    need(0<count<=64 and 0<vocab<=MAX_VOCAB,"PROJECTION_SHAPE")
    return (sign_bits((vocab,count),key,b"NJLV02/extractor")/np.float32(np.sqrt(vocab))).astype(np.float64)


def extract(logits,clean,p):
    """Full-vocabulary differential projected to a compact per-step signature."""
    need(logits.shape==clean.shape and logits.ndim==2 and logits.shape[1]==p.shape[0],"ALIGNMENT_SHAPE")
    d=logits.astype(np.float64)-clean.astype(np.float64)
    need(np.isfinite(d).all(),"LOGIT_NONFINITE")
    return d@p, np.sqrt(np.mean(d*d,axis=1))


def pack_request(mode,ids,width,rid,x=None,key=None,relative=0.):
    n=len(ids); need(0<n<=MAX_CONTEXT and 0<width<=8192 and len(rid)==16,"REQUEST_BOUNDS")
    if mode.startswith("token32"):
        data=np.asarray(ids,dtype="<u4").tobytes()
        if mode=="token32_seed": data=MASK.pack(key,relative)+data
    else:
        need(x.shape==(n,width),"DENSE_SHAPE")
        data=np.asarray(x,dtype="<f4" if mode=="dense_fp32" else "<f2").tobytes()
    return REQ.pack(b"LV02",MODES.index(mode),n,width,rid,len(data))+data


def unpack_request(frame,width,vocab):
    need(len(frame)>=REQ.size,"REQUEST_SHORT")
    magic,m,n,w,rid,b=REQ.unpack_from(frame)
    need(magic==b"LV02" and m<len(MODES) and 0<n<=MAX_CONTEXT and w==width and b==len(frame)-REQ.size,"REQUEST_HEADER")
    mode=MODES[m]; body=memoryview(frame)[REQ.size:]
    if mode.startswith("token32"):
        offset=MASK.size if mode=="token32_seed" else 0
        need(b==offset+4*n,"TOKEN_SIZE")
        key,rel=MASK.unpack_from(body) if offset else (None,0.)
        ids=np.frombuffer(body[offset:],"<u4").copy()
        need(np.all(ids<vocab) and math.isfinite(rel) and 0<=rel<=1,"TOKEN_RANGE")
        return mode,rid,ids,key,rel
    dt=np.dtype("<f4" if mode=="dense_fp32" else "<f2")
    need(b==n*w*dt.itemsize,"TENSOR_SIZE")
    x=np.frombuffer(body,dt).reshape(n,w).astype(np.float32,copy=True)
    need(np.isfinite(x).all(),"DENSE_NONFINITE")
    return mode,rid,x,None,0.


def pack_response(rid,ids,logits=None):
    ids=np.asarray(ids,dtype="<u4").reshape(-1)
    need(0<len(ids)<=MAX_NEW and len(rid)==16,"RESPONSE_BOUNDS")
    if logits is None: v=0; data=ids.tobytes()
    else:
        logits=np.asarray(logits,dtype="<f4")
        need(logits.ndim==2 and logits.shape[0]==len(ids) and 0<logits.shape[1]<=MAX_VOCAB and np.isfinite(logits).all(),"RESPONSE_LOGITS")
        v=logits.shape[1]; data=ids.tobytes()+logits.tobytes()
    return RES.pack(b"LVR2",rid,len(ids),v,len(data))+data


def unpack_response(frame,rid,vocab,budget):
    need(len(frame)>=RES.size,"RESPONSE_SHORT")
    magic,r,n,v,b=RES.unpack_from(frame)
    need(magic==b"LVR2" and r==rid and 0<n<=budget<=MAX_NEW and v==vocab
         and b==n*(4+4*v)==len(frame)-RES.size,"RESPONSE_HEADER")
    ids=np.frombuffer(frame,"<u4",n,RES.size).copy()
    logits=np.frombuffer(frame,"<f4",n*v,RES.size+4*n).reshape(n,v).copy()
    need(np.all(ids<vocab) and np.isfinite(logits).all(),"RESPONSE_VALUES")
    return ids,logits


class Fixture:
    """Synthetic causal recurrent model with full vocabulary head, not an LLM."""
    width,vocab=64,256
    eos=set()
    def __init__(self,seed):
        r=np.random.default_rng(seed)
        self.emb=r.normal(0,.2,(self.vocab,self.width)).astype(np.float32)
        self.W=r.normal(0,.1,(self.width,self.width)).astype(np.float32)
        self.head=r.normal(0,.1,(self.width,self.vocab)).astype(np.float32)
        self.bias=r.normal(0,.1,self.vocab).astype(np.float32)
        self.identity={"kind":"synthetic_causal_recurrent_not_transformer","seed":seed,"width":self.width,"vocab":self.vocab,
                       "weights_sha256":sha(b"".join(a.tobytes() for a in (self.emb,self.W,self.head,self.bias)))}
    def tokenize(self,text): return np.frombuffer(text.encode("utf-8"),np.uint8).astype("<u4")
    def lookup(self,ids): return self.emb[np.asarray(ids)]
    def text(self,ids): return None
    def run(self,x,steps,forced=None):
        start=time.perf_counter_ns(); h=np.zeros(self.width,np.float32)
        for row in x: h=np.tanh(h@self.W+row)
        ids=[]; rows=[]; prefill=0.; decode=0.
        for i in range(steps):
            t=time.perf_counter_ns()
            if i: h=np.tanh(h@self.W+self.emb[ids[-1]])
            logits=h@self.head+self.bias
            token=int(forced[i]) if forced is not None else int(np.argmax(logits))
            rows.append(logits.copy()); ids.append(token)
            if i==0: prefill=(time.perf_counter_ns()-start)/1e6
            else: decode+=(time.perf_counter_ns()-t)/1e6
        return np.array(ids,dtype="<u4"),np.stack(rows),{"prefill_ms":prefill,"decode_ms":decode}


def validate_native_identity(cfg, snapshot):
    # snapshot_download resolves the requested immutable revision. The loader
    # must subsequently open that exact local directory. Transformers may
    # legitimately omit its private _commit_hash on local config objects.
    snapshot=Path(snapshot)
    need(snapshot.name==PIN and snapshot.parent.name=="snapshots",
         "SNAPSHOT_REVISION:"+str(snapshot))
    observed={k:getattr(cfg,k,None) for k in
              ("_commit_hash","model_type","hidden_size","num_hidden_layers","vocab_size")}
    expected={"model_type":"qwen3","hidden_size":1024,"num_hidden_layers":28,"vocab_size":151936}
    mismatches={k:{"expected":v,"observed":observed[k]} for k,v in expected.items() if observed[k]!=v}
    if observed["_commit_hash"] not in (None,PIN):
        mismatches["_commit_hash"]={"expected":PIN,"observed":observed["_commit_hash"]}
    need(not mismatches,"MODEL_IDENTITY:"+json.dumps(mismatches,sort_keys=True))
    return {"resolved_snapshot":str(snapshot),"config_commit_hash":observed["_commit_hash"],
            "revision_binding":"PINNED_LOCAL_SNAPSHOT_PATH_AND_FILE_HASHES"}


class Native:
    def __init__(self,device,threads):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        from huggingface_hub import snapshot_download
        torch.set_num_threads(threads)
        need(device=="cpu" or torch.cuda.is_available(),"CUDA_UNAVAILABLE")
        if device=="cuda":
            need(torch.cuda.mem_get_info()[0]>=3*1024**3,"CUDA_FREE_MEMORY_BELOW_3_GIB")
        # Cache only, exact pinned revision. Record weight/config bytes separately.
        local=Path(snapshot_download(MODEL,revision=PIN,local_files_only=True))
        need(local.name==PIN and local.parent.name=="snapshots","SNAPSHOT_REVISION:"+str(local))
        files=sorted(p for p in local.iterdir() if p.is_file() and (p.suffix==".safetensors" or p.name in
                     ("config.json","generation_config.json","tokenizer.json","tokenizer_config.json","model.safetensors.index.json")))
        need(any(p.suffix==".safetensors" for p in files) and any(p.name=="config.json" for p in files),"PINNED_FILES_MISSING")
        hashes={p.name:file_sha(p) for p in files}
        self.tok=AutoTokenizer.from_pretrained(str(local),local_files_only=True,trust_remote_code=False)
        tok_sig=digest({"vocab":self.tok.get_vocab(),"special":sorted(self.tok.all_special_ids),"bos":self.tok.bos_token_id,"eos":self.tok.eos_token_id})
        template_sig=sha(json.dumps(self.tok.chat_template,ensure_ascii=False,sort_keys=True).encode("utf-8"))
        need(tok_sig==TOK and template_sig==TEMPLATE,"TOKENIZER_OR_TEMPLATE_DRIFT")
        self.model=AutoModelForCausalLM.from_pretrained(str(local),local_files_only=True,trust_remote_code=False,
                    use_safetensors=True,dtype=torch.float32,attn_implementation="eager").to(device).eval().requires_grad_(False)
        cfg=self.model.config
        provenance=validate_native_identity(cfg,local)
        self.width,self.vocab=cfg.hidden_size,cfg.vocab_size
        need(self.vocab<=MAX_VOCAB and self.model.get_output_embeddings().weight.shape==(self.vocab,self.width),"FULL_HEAD_SHAPE")
        self.torch,self.device=torch,device
        eos=self.model.generation_config.eos_token_id
        self.eos=set(eos if isinstance(eos,list) else [eos])-{None}
        if self.tok.eos_token_id is not None: self.eos.add(self.tok.eos_token_id)
        # Keep all vocabulary coordinates, only the last sequence position
        # needed for next-token prediction (not selected vocabulary rows).
        params=inspect.signature(self.model.forward).parameters
        self.keep={"logits_to_keep":1} if "logits_to_keep" in params else ({"num_logits_to_keep":1} if "num_logits_to_keep" in params else {})
        self.identity={"kind":"native_full_qwen","model":MODEL,"revision":PIN,"tokenizer":tok_sig,"template":TEMPLATE,
                       "local_file_sha256":hashes,"device":device,"dtype":"float32","torch":torch.__version__,
                       "layers":cfg.num_hidden_layers,"width":self.width,"vocab":self.vocab,
                       "head_shape":list(self.model.get_output_embeddings().weight.shape),"last_position_argument":self.keep,
                       "eos":sorted(self.eos),"parameter_count":sum(p.numel() for p in self.model.parameters()),**provenance}
    def sync(self):
        if self.device=="cuda": self.torch.cuda.synchronize()
    def tokenize(self,text):
        rendered=self.tok.apply_chat_template([{"role":"user","content":text}],tokenize=False,add_generation_prompt=True,enable_thinking=False)
        return np.asarray(self.tok(rendered,add_special_tokens=False)["input_ids"],dtype="<u4")
    def lookup(self,ids):
        t=self.torch
        with t.inference_mode():
            out=self.model.get_input_embeddings()(t.tensor(np.asarray(ids,np.int64),device=self.device)).float().cpu().numpy()
        return out
    def text(self,ids): return self.tok.decode(ids.tolist(),skip_special_tokens=True)
    def run(self,x,steps,forced=None):
        t=self.torch; cache=None; rows=[]; ids=[]; prefill=0.; decode=0.
        need(len(x)+steps<=int(self.model.config.max_position_embeddings),"NATIVE_CONTEXT_LIMIT")
        self.sync(); start=time.perf_counter_ns()
        with t.inference_mode():
            for i in range(steps):
                self.sync(); tick=time.perf_counter_ns()
                mask=t.ones((1,len(x)+i),dtype=t.long,device=self.device)
                kwargs=({"inputs_embeds":t.tensor(x[None],dtype=t.float32,device=self.device)} if i==0 else
                        {"input_ids":t.tensor([[ids[-1]]],dtype=t.long,device=self.device)})
                out=self.model(**kwargs,attention_mask=mask,past_key_values=cache,use_cache=True,return_dict=True,**self.keep)
                cache=out.past_key_values
                need(cache is not None,"CACHE_MISSING")
                logits=out.logits[0,-1].float().cpu().numpy().copy()
                need(logits.shape==(self.vocab,) and np.isfinite(logits).all(),"FULL_VOCAB_LOGITS")
                token=int(forced[i]) if forced is not None else int(np.argmax(logits))
                rows.append(logits); ids.append(token); self.sync()
                if i==0: prefill=(time.perf_counter_ns()-start)/1e6
                else: decode+=(time.perf_counter_ns()-tick)/1e6
                if forced is None and token in self.eos: break
        return np.asarray(ids,dtype="<u4"),np.stack(rows),{"prefill_ms":prefill,"decode_ms":decode}


def expected_input(engine,mode,ids,key,relative):
    x=engine.lookup(ids)
    if mode!="token32": x=perturb(x,key,relative)
    if mode=="dense_fp16": x=x.astype("<f2").astype(np.float32)
    return x


def worker_input(engine,parsed):
    m,_,data,key,rel=parsed
    if m.startswith("token32"):
        data=engine.lookup(data)
        if m=="token32_seed": data=perturb(data,key,rel)
    return data


def valid_greedy(ids,logits,eos,budget):
    return (0<len(ids)<=budget and ids.shape==(len(logits),) and np.array_equal(ids,np.argmax(logits,axis=1))
            and not any(int(i) in eos for i in ids[:-1]) and (len(ids)==budget or int(ids[-1]) in eos))


def signature_check(actual,expected,atol,rtol):
    return bool(actual.shape==expected.shape and np.allclose(actual,expected,atol=atol,rtol=rtol))


def run_trial(engine,mode,prompt,key,probe_key,relative,budget,probes,atol,rtol,include_text=False,evidence_path=None):
    costs={}
    ids,costs["tokenize_ms"]=timed(lambda:engine.tokenize(prompt))
    need(0<len(ids)<=MAX_CONTEXT and len(ids)+budget<=MAX_CONTEXT+MAX_NEW,"PROMPT_BOUND")
    rid=hashlib.sha256(b"NJLV02/request"+key+mode.encode()+struct.pack("<d",relative)+ids.tobytes()).digest()[:16]
    if mode.startswith("dense"):
        x,costs["requester_embedding_ms"]=timed(lambda:engine.lookup(ids))
        x,costs["requester_watermark_ms"]=timed(lambda:perturb(x,key,relative))
    else: x=None
    wire,costs["request_pack_ms"]=timed(lambda:pack_request(mode,ids,engine.width,rid,x,key,relative))
    parsed,costs["worker_unpack_ms"]=timed(lambda:unpack_request(wire,engine.width,engine.vocab))
    worker_x,costs["worker_prepare_ms"]=timed(lambda:worker_input(engine,parsed))
    (emitted,raw,gen),costs["worker_generation_ms"]=timed(lambda:engine.run(worker_x,budget))
    receipt,costs["response_pack_ms"]=timed(lambda:pack_response(rid,emitted,raw))
    (actual_ids,actual),costs["requester_unpack_ms"]=timed(lambda:unpack_response(receipt,rid,engine.vocab,budget))
    service=sum(costs.values())
    # Same exact emitted token history in all differential runs. Quantization
    # control uses the same wire precision, so zero challenge is a true null.
    clean_x,costs["clean_aligned_prepare_ms"]=timed(lambda:expected_input(engine,mode,ids,key,0.))
    (_,clean,_),costs["clean_aligned_generation_ms"]=timed(lambda:engine.run(clean_x,len(actual_ids),actual_ids))
    p,costs["extractor_setup_ms"]=timed(lambda:projection(engine.vocab,probes,probe_key))
    (signature,rms),costs["watermark_extract_ms"]=timed(lambda:extract(actual,clean,p))
    # Independently regenerate specified input and full logit trajectory.
    def reference():
        ref=engine.run(expected_input(engine,mode,ids,key,relative),len(actual_ids),actual_ids)[1]
        return ref,extract(ref,clean,p)[0]
    (ref,expected),costs["full_reference_ms"]=timed(reference)
    (honest_sig,honest_full,honest_greedy),costs["receipt_compare_ms"]=timed(lambda:(
        signature_check(signature,expected,atol,rtol),signature_check(actual,ref,atol,rtol),
        bool(valid_greedy(actual_ids,actual,engine.eos,budget))))
    # Baseline free generation for actual completion parity; attack diagnostics
    # intentionally excluded from measured serving and verification times.
    base_ids,_,_=engine.run(engine.lookup(ids),budget)
    wrong_key=hashlib.sha256(b"NJLV02/wrong"+key).digest()
    wrong=engine.run(expected_input(engine,mode,ids,wrong_key,relative),len(actual_ids),actual_ids)[1]
    wrong_sig=extract(wrong,clean,p)[0]
    tamper=actual.copy(); tamper[0,0]+=1.
    tamper_sig=extract(tamper,clean,p)[0]
    changed=actual_ids.copy(); changed[0]=(int(changed[0])+1)%engine.vocab
    null=np.zeros_like(signature)
    zero_match=signature_check(null,expected,atol,rtol)
    wrong_match=signature_check(wrong_sig,expected,atol,rtol)
    # Report actual full-logit framing. Compact sketch size is measured only as
    # an illustrative float64 frame, not a transmitted or authenticated proof.
    compact=RES.size+4*len(actual_ids)+8*signature.size
    token_control=len(pack_request("token32",ids,engine.width,rid))+len(pack_response(rid,base_ids))
    row=dict(mode=mode,tokens=len(ids),relative=relative,generated_steps=len(actual_ids),full_vocab=engine.vocab,
             request_bytes=len(wire),full_response_bytes=len(receipt),total_full_wire_bytes=len(wire)+len(receipt),
             ordinary_token_wire_bytes=token_control,wire_ratio_to_token_only=(len(wire)+len(receipt))/token_control,
             compact_signature_response_bytes_estimate=compact,compact_signature_total_bytes_estimate=len(wire)+compact,
             service_ms=service,full_verified_ms=sum(costs.values()),stage_ms=costs,worker_prefill_decode_ms=gen,
             completion_exact_token_match=bool(np.array_equal(actual_ids,base_ids)),emitted_token_ids=actual_ids.tolist(),
             baseline_token_ids=base_ids.tolist(),signature=signature.tolist(),expected_signature=expected.tolist(),
             wrong_signature=wrong_sig.tolist(),per_step_logit_rms_delta=rms.tolist(),
             per_step_signature_l2=np.linalg.norm(signature,axis=1).tolist(),
             per_step_wrong_distance_l2=np.linalg.norm(signature-wrong_sig,axis=1).tolist(),
             per_step_honest_signature_accept=[signature_check(s,e,atol,rtol) for s,e in zip(signature,expected)],
             per_step_unmodified_signature_accept=[signature_check(s,e,atol,rtol) for s,e in zip(null,expected)],
             per_step_wrong_signature_accept=[signature_check(s,e,atol,rtol) for s,e in zip(wrong_sig,expected)],
             signature_sha256=sha(np.asarray(signature,dtype="<f8").tobytes()),
             honest_signature_accept=honest_sig,honest_full_logits_accept=honest_full,honest_greedy_accept=honest_greedy,
             unmodified_signature_accept=zero_match,wrong_challenge_signature_accept=wrong_match,
             changed_logit_signature_accept=signature_check(tamper_sig,expected,atol,rtol),
             changed_logit_full_accept=signature_check(tamper,ref,atol,rtol),
             changed_token_greedy_accept=bool(valid_greedy(changed,actual,engine.eos,budget)),
             changed_input_fraction=float(np.mean(worker_x!=clean_x)),challenge_sha256=sha(key),extractor_key_sha256=sha(probe_key))
    if include_text: row.update(completion=engine.text(actual_ids),baseline_completion=engine.text(base_ids))
    if evidence_path is not None:
        evidence_path=Path(evidence_path);evidence_path.parent.mkdir(parents=True,exist_ok=True)
        need(not evidence_path.exists(),"EVIDENCE_EXISTS")
        # Public, deterministic laboratory extractor key only. This is an
        # optional audit artifact, not a production receipt or wire cost.
        np.savez_compressed(evidence_path,actual=actual,clean=clean,reference=ref,wrong=wrong,
                            token_ids=actual_ids,probe_key=np.frombuffer(probe_key,np.uint8),projections=np.array(probes))
        row["evidence"]={"path":str(evidence_path),"sha256":file_sha(evidence_path),"bytes":evidence_path.stat().st_size}
    return row


def extract_evidence(path):
    with np.load(path,allow_pickle=False) as z:
        need(set(z.files)=={"actual","clean","reference","wrong","token_ids","probe_key","projections"},"EVIDENCE_SCHEMA")
        actual,clean,reference,wrong=(z[k] for k in ("actual","clean","reference","wrong"))
        need(actual.ndim==2 and 0<actual.shape[0]<=MAX_NEW and 0<actual.shape[1]<=MAX_VOCAB
             and all(a.shape==actual.shape for a in (clean,reference,wrong)),"EVIDENCE_SHAPE")
        p=projection(actual.shape[1],int(z["projections"]),z["probe_key"].tobytes())
        signature,rms=extract(actual,clean,p)
        expected,_=extract(reference,clean,p); other,_=extract(wrong,clean,p)
        return dict(evidence_sha256=file_sha(path),signature_sha256=sha(np.asarray(signature,dtype="<f8").tobytes()),
                    signature=signature.tolist(),expected_signature=expected.tolist(),wrong_signature=other.tolist(),
                    per_step_logit_rms_delta=rms.tolist())


def save(path,report):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    os.replace(tmp,path)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine",choices=("fixture","native"),default="fixture")
    p.add_argument("--device",choices=("cpu","cuda"),default="cpu")
    p.add_argument("--threads",type=int,default=4)
    p.add_argument("--prompts-jsonl",type=Path)
    p.add_argument("--modes",choices=MODES,nargs="+",default=["dense_fp32"])
    p.add_argument("--relative",type=float,nargs="+",default=[0.,.02])
    p.add_argument("--max-new-tokens",type=int,default=8)
    p.add_argument("--max-prompt-tokens",type=int,default=256)
    p.add_argument("--max-prompts",type=int,default=2)
    p.add_argument("--repeats",type=int,default=1)
    p.add_argument("--projections",type=int,default=16)
    p.add_argument("--atol",type=float,default=1e-5);p.add_argument("--rtol",type=float,default=1e-5)
    p.add_argument("--seed",type=int,default=20261219)
    p.add_argument("--include-text",action="store_true")
    p.add_argument("--save-evidence",action="store_true",help="Optional full local logit NPZs; substantial disk use")
    p.add_argument("--extract-evidence",type=Path,help="Re-extract differential fingerprint from one saved laboratory NPZ")
    p.add_argument("--output",type=Path)
    a=p.parse_args(argv)
    if a.extract_evidence:
        print(json.dumps(extract_evidence(a.extract_evidence),indent=2,allow_nan=False));return 0
    need(1<=a.max_new_tokens<=MAX_NEW and 1<=a.max_prompt_tokens<=MAX_CONTEXT and 1<=a.max_prompts<=16
         and 1<=a.repeats<=16 and 1<=a.threads<=64 and 1<=a.projections<=64,"BOUNDS")
    need(len(set(a.modes))==len(a.modes) and len(set(a.relative))==len(a.relative) and 0. in a.relative
         and len(a.relative)<=8 and all(math.isfinite(v) and 0<=v<=1 for v in a.relative),"ARMS")
    need(0<a.atol<1 and 0<=a.rtol<1,"TOLERANCE")
    path=a.output or REPORTS/f"run-{time.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"/"report.json"
    need(not path.exists(),"REPORT_EXISTS")
    report=dict(schema="nanojev.njlv02.native-latent-verification.v1",status="RUNNING",production_admitted=False,
                verification="FULL_REFERENCE_PLUS_DIFFERENTIAL_PRIVATE_SKETCH_RESEARCH_NOT_PROOF",
                wire_scope="ACTUAL_IN_PROCESS_FULL_LOGIT_FRAMES_COMPACT_ESTIMATE_ONLY_NO_TLS_OR_AUTHENTICATION",
                source_sha256=file_sha(__file__),engine=a.engine,device=a.device,seed=a.seed,projections=a.projections,
                modes=a.modes,relative=a.relative,atol=a.atol,rtol=a.rtol,python=platform.python_version(),
                numpy=np.__version__,greedy=True,max_new_tokens=a.max_new_tokens,rows=[])
    save(path,report);print("NJLV02 REPORT",path,flush=True)
    try:
        need(a.engine=="fixture" or a.prompts_jsonl,"NATIVE_REQUIRES_EXPLICIT_PROMPTS")
        need(a.engine!="fixture" or a.device=="cpu","FIXTURE_CPU_ONLY")
        engine,setup=timed(lambda:Fixture(a.seed) if a.engine=="fixture" else Native(a.device,a.threads))
        report.update(model=engine.identity,setup_ms=setup)
        if a.prompts_jsonl:
            prompts=[json.loads(s) for s in a.prompts_jsonl.read_text(encoding="utf-8-sig").splitlines() if s.strip()]
            report["prompt_file_sha256"]=file_sha(a.prompts_jsonl)
        else: prompts=[{"id":"fixture-a","prompt":"The small blue bird."},{"id":"fixture-b","prompt":"A green tree grows."}]
        need(0<len(prompts)<=a.max_prompts and len({x["id"] for x in prompts})==len(prompts),"PROMPT_COUNT")
        for q in prompts:
            need(isinstance(q["id"],str) and isinstance(q["prompt"],str) and 0<len(engine.tokenize(q["prompt"]))<=a.max_prompt_tokens,"PROMPT_BOUND")
        for q in prompts:
            for i in range(a.repeats):
                key=hashlib.sha256(f"challenge:{a.seed}:{q['id']}:{i}".encode()).digest()
                probe=hashlib.sha256(f"extractor:{a.seed}:{q['id']}:{i}".encode()).digest()
                for rel in a.relative:
                    for mode in a.modes:
                        print("NJLV02 START",q["id"],i,rel,mode,flush=True)
                        evidence_path=path.parent/"evidence"/f"row-{len(report['rows']):05}.npz" if a.save_evidence else None
                        row=run_trial(engine,mode,q["prompt"],key,probe,rel,a.max_new_tokens,a.projections,a.atol,a.rtol,a.include_text,evidence_path)
                        row.update(prompt_id=q["id"],prompt_sha256=sha(q["prompt"].encode()),repeat=i)
                        report["rows"].append(row);save(path,report)
                        print("NJLV02 ROW",mode,"steps",row["generated_steps"],"wire",row["total_full_wire_bytes"],
                              "signature",row["honest_signature_accept"],"wrongAccepted",row["wrong_challenge_signature_accept"],
                              "sameCompletion",row["completion_exact_token_match"],flush=True)
        report["status"]="MEASURED_RESEARCH_ONLY" if all(r["honest_signature_accept"] and r["honest_full_logits_accept"] and r["honest_greedy_accept"] for r in report["rows"]) else "HONEST_REFERENCE_MISMATCH"
    except Exception as exc: report.update(status="BLOCKED_OR_FAILED",error=f"{type(exc).__name__}: {exc}")
    save(path,report);print("NJLV02",report["status"],"REPORT",path,report.get("error",""),flush=True)
    return 0 if report["status"]=="MEASURED_RESEARCH_ONLY" else 2


if __name__=="__main__": raise SystemExit(main())
