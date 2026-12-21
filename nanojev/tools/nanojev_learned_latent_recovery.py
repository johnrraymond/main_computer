"""Local frozen-transformer challenge recovery experiment (not an execution proof)."""
from __future__ import annotations
import argparse, json, math, time, hashlib, secrets, os, uuid
from datetime import datetime, timezone
from pathlib import Path
import numpy as np

def ms(t):return (time.perf_counter()-t)*1000

def need(ok,why):
    if not ok:raise ValueError(why)

def rms(x):return float(np.sqrt(np.mean(np.asarray(x,dtype=np.float64)**2)))

def codebook(seed,width,bits):
    need(1<=bits<=width,"BITS")
    r=np.random.default_rng(seed)
    q,_=np.linalg.qr(r.standard_normal((width,bits)))
    return np.ascontiguousarray(q.T,dtype=np.float32)

def labels(r,bits):return r.choice(np.array([-1,1],np.int8),size=bits)

def encode(emb,key,basis,relative):
    e=np.asarray(emb,np.float32);key=np.asarray(key,np.float32)
    need(e.ndim==2 and basis.shape==(len(key),e.shape[1]) and np.isfinite(e).all(),"EMBED")
    v=key@basis
    v=v*(relative*rms(e)/max(rms(v),1e-30))
    out=np.ascontiguousarray(e+v[None,:],dtype=np.float32)
    need(np.isfinite(out).all(),"EMBED_NONFINITE")
    return out

def calibrate_encoder(engine,prompts,bits,width,relative,budget,seed,progress=print):
    """Learn an input subspace from benign paired frozen-model responses.
    Low-dimensional response calibration rather than end-to-end LLM training.
    All calibration prompts are disjoint from decoder-training/holdout prompts.
    """
    need(bits<=width<=engine.width and len(prompts)>=2,"CALIBRATION_GEOMETRY")
    candidates=codebook(seed,engine.width,width)
    response=[];clean=[]
    start=time.perf_counter()
    for idx,ids in enumerate(prompts):
        e=engine.lookup(ids);t,_=engine.generate(e,budget)
        clean.append(feature(engine.hidden(e,t)))
        rs=[]
        scale=relative*rms(e)
        for direction in candidates:
            d=direction*(scale/max(rms(direction),1e-30))
            plus=feature(engine.hidden(np.ascontiguousarray(e+d[None,:],np.float32),t))
            minus=feature(engine.hidden(np.ascontiguousarray(e-d[None,:],np.float32),t))
            rs.append((plus-minus)/max(2*scale,1e-30))
        response.append(np.stack(rs))
        progress("ENCODER_CALIBRATE",idx+1,len(prompts))
    jac=np.mean(response,axis=0)
    # Low-rank clean-prompt variability regularization. No holdout is involved.
    c=np.asarray(clean,np.float64);c-=c.mean(axis=0)
    _,sv,vt=np.linalg.svd(c,full_matrices=False)
    scale=max(float(np.mean(np.sum(c*c,axis=1)))/max(engine.width,1),1e-6)
    coeff=(1./np.sqrt(1+sv*sv/(max(len(c)-1,1)*scale))-1)
    whiten=jac+(jac@vt.T*coeff[None,:])@vt
    u,_,_=np.linalg.svd(whiten,full_matrices=False)
    basis=np.ascontiguousarray(u[:,:bits].T@candidates,dtype=np.float32)
    return basis,ms(start)

def feature(h,region="all"):
    a=np.asarray(h,np.float32);need(a.ndim==2 and len(a)>0 and np.isfinite(a).all(),"HIDDEN")
    if region=="first":a=a[:1]
    elif region=="tail":a=a[max(0,len(a)//2):]
    else:need(region=="all","REGION")
    return a.mean(axis=0,dtype=np.float64)

class Decoder:
    def __init__(self,ridge=.1):self.ridge=ridge
    def fit(self,features,keys):
        x=np.asarray(features,np.float64);y=np.asarray(keys,np.float64)
        need(x.ndim==2 and y.ndim==2 and len(x)==len(y) and len(x)>=2,"TRAIN")
        self.mean=x.mean(axis=0);self.ymean=y.mean(axis=0)
        a=x-self.mean
        # Dimension-normalized ridge; solve in sample space where cheaper.
        reg=max(self.ridge*float(np.sum(a*a))/min(a.shape),1e-10)
        if len(a)<=a.shape[1]:
            self.weight=a.T@np.linalg.solve(a@a.T+reg*np.eye(len(a)),y-self.ymean)
        else:
            self.weight=np.linalg.solve(a.T@a+reg*np.eye(a.shape[1]),a.T@(y-self.ymean))
        return self
    def predict(self,h,region="all"):
        return np.where((feature(h,region)-self.mean)@self.weight+self.ymean>=0,1,-1).astype(np.int8)

class Toy:
    """Frozen, nonlinear causal attention transformer with a full vocabulary head."""
    def __init__(self,seed=1201,width=96,layers=3,vocab=512,heads=4):
        self.width=width;self.layers=layers;self.vocab=vocab;self.heads=heads;self.eos=set()
        r=np.random.default_rng(seed)
        self.emb=r.normal(0,.35,(vocab,width)).astype(np.float32)
        self.head=r.normal(0,1/math.sqrt(width),(vocab,width)).astype(np.float32)
        self.weights=[]
        for _ in range(layers):
            def m(a,b,g=.5):return r.normal(0,g/math.sqrt(a),(a,b)).astype(np.float32)
            self.weights.append((m(width,width),m(width,width),m(width,width),m(width,width),
                                 m(width,width*2),m(width*2,width)))
        self.identity={"kind":"FROZEN_SYNTHETIC_CAUSAL_TRANSFORMER","seed":seed,"width":width,"layers":layers,"vocab":vocab,"head_shape":[vocab,width]}
    def lookup(self,ids):return self.emb[np.asarray(ids,np.int64)]
    def forward(self,x):
        x=np.asarray(x,np.float32);single=x.ndim==2
        if single:x=x[None]
        b,t,d=x.shape;hd=d//self.heads
        mask=np.triu(np.ones((t,t),bool),1)
        # Frozen sinusoidal position encoding; deterministic.
        pos=np.arange(t,dtype=np.float32)[:,None];f=np.exp(-np.arange(d,dtype=np.float32)/d*5)[None,:]
        x=x+.04*np.sin(pos*f)[None]
        def norm(z):return z/np.sqrt(np.mean(z*z,axis=-1,keepdims=True)+1e-6)
        for wq,wk,wv,wo,wi,wu in self.weights:
            n=norm(x)
            q=(n@wq).reshape(b,t,self.heads,hd).transpose(0,2,1,3)
            k=(n@wk).reshape(b,t,self.heads,hd).transpose(0,2,1,3)
            v=(n@wv).reshape(b,t,self.heads,hd).transpose(0,2,1,3)
            s=q@k.transpose(0,1,3,2)/math.sqrt(hd)
            s=np.where(mask,s.dtype.type(-1e9),s)
            a=np.exp(s-np.max(s,axis=-1,keepdims=True));a/=a.sum(axis=-1,keepdims=True)
            x=x+((a@v).transpose(0,2,1,3).reshape(b,t,d)@wo)
            x=x+np.tanh(norm(x)@wi)@wu
        h=np.ascontiguousarray(norm(x),dtype=np.float32)
        return h[0] if single else h
    def logits(self,h):return np.asarray(h,np.float32)@self.head.T
    def hidden(self,emb,tokens):
        seq=np.concatenate((emb,self.lookup(tokens[:-1])),axis=0) if len(tokens)>1 else emb
        return self.forward(seq)[-len(tokens):]
    def generate(self,emb,budget):
        h=[];tokens=[]
        for _ in range(budget):
            seq=np.concatenate((emb,self.lookup(tokens)),axis=0) if tokens else emb
            z=self.forward(seq)[-1]
            t=int(self.logits(z[None])[0].argmax());h.append(z);tokens.append(t)
        return tokens,np.stack(h)

def reconstruct(engine,h):
    logits=engine.logits(h)
    need(logits.shape==(len(h),engine.vocab) and np.isfinite(logits).all(),"HEAD")
    return np.argmax(logits,axis=1).astype(np.int64).tolist()

def trial(engine,train_prompts,hold_prompts,bits,relative,train_samples,hold_samples,budget,seed,progress=print,cal_prompts=None,candidate_width=None):
    need(len(train_prompts)>0 and len(hold_prompts)>0 and train_samples>=len(train_prompts)
         and hold_samples>=len(hold_prompts),"PROMPT_COVERAGE")
    need(1<=bits<=engine.width and 0<=relative<=1 and budget>=1 and train_samples>=2 and hold_samples<2**bits,"CASE_LIMIT")
    groups=[set(tuple(p) for p in train_prompts),set(tuple(p) for p in hold_prompts)]
    if cal_prompts is not None:groups.append(set(tuple(p) for p in cal_prompts))
    need(all(not a.intersection(b) for i,a in enumerate(groups) for b in groups[i+1:]),"PROMPT_SPLIT_OVERLAP")
    r=np.random.default_rng(seed);basis=codebook(seed+1,engine.width,bits)
    if cal_prompts is not None:
        basis,encoder_ms=calibrate_encoder(engine,cal_prompts,bits,candidate_width,relative,budget,seed+1,progress)
    else:encoder_ms=0.
    # Prompt IDs are disjoint; all labels independently sampled; no matched clean
    # activations at requester verification time. Baseline tokens used only for training/quality.
    def base(prompts):
        out=[]
        for ids in prompts:
            e=engine.lookup(ids);t,_=engine.generate(e,budget);out.append((e,t))
        return out
    tm=time.perf_counter()
    tr=base(train_prompts);ho=base(hold_prompts);baseline_ms=ms(tm)
    # Reserve distinct challenge values for holdout; none appears in training.
    need(hold_samples<2**bits,"HOLDOUT_CHALLENGE_SPACE")
    hold_keys=[];held=set()
    while len(hold_keys)<hold_samples:
        k=labels(r,bits);identity=k.tobytes()
        if identity not in held:held.add(identity);hold_keys.append(k)
    samples=[];first_samples=[];tail_samples=[];keys=[]
    tm=time.perf_counter()
    for i in range(train_samples):
        e,t=tr[i%len(tr)];k=labels(r,bits)
        while k.tobytes() in held:k=labels(r,bits)
        marked=encode(e,k,basis,relative)
        h=engine.hidden(marked,t);samples.append(feature(h));first_samples.append(feature(h,"first"));tail_samples.append(feature(h,"tail"));keys.append(k)
        if (i+1)%max(1,train_samples//4)==0:progress("TRAIN",relative,bits,i+1,train_samples)
    fit=Decoder().fit(samples,keys);first_fit=Decoder().fit(first_samples,keys);tail_fit=Decoder().fit(tail_samples,keys);training_ms=ms(tm)
    honest=[];first=[];tail=[];wrong=[];clean=[];preserve=[];preserved_tokens=0;total_tokens=0;head_equal=[]
    timing=[];all_input=[];all_output=[]
    for i in range(hold_samples):
        e,t=ho[i%len(ho)];k=hold_keys[i]
        a=time.perf_counter();marked=encode(e,k,basis,relative);payload=marked.astype("<f4",copy=False).tobytes();enc_ms=ms(a)
        # In-process simulated wire, no network or authentication.
        local=np.frombuffer(payload,dtype="<f4").reshape(marked.shape).copy()
        a=time.perf_counter();tt,h=engine.generate(local,budget);worker_ms=ms(a)
        need(len(tt)==len(h) and h.shape==(len(tt),engine.width),"RESPONSE_SHAPE")
        a=time.perf_counter();wire=h.astype("<f4",copy=False).tobytes();pack_ms=ms(a)
        a=time.perf_counter();hr=np.frombuffer(wire,dtype="<f4").reshape(len(tt),engine.width).copy();dec_ms=ms(a)
        a=time.perf_counter();pred=fit.predict(hr);extract_ms=ms(a)
        a=time.perf_counter();derived=reconstruct(engine,hr);head_ms=ms(a)
        # Comparison is only an independent legitimate reference for measuring cost/quality.
        a=time.perf_counter();control=reconstruct(engine,engine.hidden(e,t));direct_ms=ms(a)
        # Clean hidden states and independently sampled different challenges are
        # benign negative controls, not evidence about an active adversary.
        other=labels(r,bits)
        while np.array_equal(other,k):other=labels(r,bits)
        clean_pred=fit.predict(engine.hidden(e,t))
        honest.append(int(np.sum(pred==k)));wrong.append(int(np.array_equal(pred,other)))
        first.append(int(np.sum(first_fit.predict(hr,"first")==k)))
        tail.append(int(np.sum(tail_fit.predict(hr,"tail")==k)))
        clean.append(int(np.array_equal(clean_pred,k)));preserve.append(int(tt==t))
        preserved_tokens+=sum(x==y for x,y in zip(tt,t));total_tokens+=max(len(tt),len(t))
        head_equal.append(int(derived==tt));all_input.append(len(payload));all_output.append(len(wire))
        timing.append(dict(encode_ms=enc_ms,worker_ms=worker_ms,pack_ms=pack_ms,decode_ms=dec_ms,
            extract_ms=extract_ms,head_ms=head_ms,direct_control_ms=direct_ms,
            requester_ms=enc_ms+dec_ms+extract_ms+head_ms,control_tokens_match=control==t))
        if (i+1)%max(1,hold_samples//4)==0:progress("HOLDOUT",relative,bits,i+1,hold_samples)
    med={k:float(np.median([a[k] for a in timing])) for k in timing[0] if k!="control_tokens_match"}
    raw=int(np.median(all_input))+int(np.median(all_output))
    return dict(bits=bits,relative=relative,training_samples=train_samples,holdout_samples=hold_samples,
        training_unique_prompts=len(train_prompts),holdout_unique_prompts=len(hold_prompts),
        honest_bit_accuracy=sum(honest)/(bits*hold_samples),honest_exact_recovery=sum(x==bits for x in honest),
        first_step_bit_accuracy=sum(first)/(bits*hold_samples),first_step_exact_recovery=sum(x==bits for x in first),
        tail_bit_accuracy=sum(tail)/(bits*hold_samples),tail_exact_recovery=sum(x==bits for x in tail),
        holdout_challenge_values_disjoint=True,
        independent_wrong_challenge_accepted=sum(wrong),clean_control_accepted=sum(clean),
        exact_completion_preserved=sum(preserve),joint_recovery_and_preservation=sum(x==bits and p==1 for x,p in zip(honest,preserve)),aligned_token_match_fraction=preserved_tokens/max(total_tokens,1),
        requester_full_head_matches_worker=sum(head_equal),ordinary_token_payload_bytes_median=int(np.median([n//(engine.width*4)*4 for n in all_input]))+int(np.median([n//(engine.width*4)*4 for n in all_output])),direct_control_tokens_match=sum(a["control_tokens_match"] for a in timing),
        training_ms=training_ms,encoder_calibration_ms=encoder_ms,encoder_kind="CALIBRATED_RESPONSE_SUBSPACE" if cal_prompts is not None else "FIXED_RANDOM_ORTHONORMAL",baseline_setup_ms=baseline_ms,
        prompt_embedding_payload_bytes_median=int(np.median(all_input)),hidden_response_payload_bytes_median=int(np.median(all_output)),
        total_payload_bytes_median=raw,estimated_transport_ms_100mbps=raw*8/100000,
        timing_median_ms=med,
        requester_plus_estimated_transport_ms_100mbps=med["requester_ms"]+raw*8/100000,
        direct_control_to_requester_ratio=med["direct_control_ms"]/max(med["requester_ms"],1e-9),
        scope="RECOVERY_ONLY_NOT_SOUNDNESS",production_admitted=False,
        security_qualified=False,privacy_backend_used=False,watermark_is_completion_bound=False)

class NativeAdapter:
    """Frozen local pinned Qwen. No training of model weights, no network service."""
    def __init__(self,threads):
        from tools import nanojev_native_latent_verification as L
        from tools import nanojev_qwen_private_verification as N
        need(L.file_sha(L.__file__)==N.BASE_SHA,"BASE_SOURCE_DRIFT")
        self.eng=L.Native("cpu",threads)
        need(self.eng.identity["local_file_sha256"]==N.PINNED_FILES,"PINNED_FILE_HASH_DRIFT")
        self.model=self.eng.model.model
        self.head=self.eng.model.get_output_embeddings()
        self.torch=self.eng.torch
        self.width,self.vocab,self.eos=self.eng.width,self.eng.vocab,self.eng.eos
        self.identity=self.eng.identity
    def tokenize(self,prompt):return self.eng.tokenize(prompt).tolist()
    def lookup(self,ids):return self.eng.lookup(ids)
    def hidden(self,emb,tokens):
        need(len(tokens)>0,"EMPTY_TOKENS")
        t=self.torch
        seq=np.concatenate((emb,self.lookup(tokens[:-1])),axis=0) if len(tokens)>1 else emb
        with t.inference_mode():
            x=t.from_numpy(np.ascontiguousarray(seq,np.float32))[None]
            out=self.model(inputs_embeds=x,attention_mask=t.ones((1,len(seq)),dtype=t.long),
                           use_cache=False,return_dict=True)
            return out.last_hidden_state[0,-len(tokens):].float().cpu().numpy().copy()
    def logits(self,h):
        t=self.torch
        with t.inference_mode():
            return self.head(t.from_numpy(np.ascontiguousarray(h,np.float32))).float().cpu().numpy().copy()
    def generate(self,emb,budget):
        t=self.torch;cache=None;tokens=[];hs=[]
        need(len(emb)+budget<=self.eng.model.config.max_position_embeddings,"CONTEXT_LIMIT")
        with t.inference_mode():
            for i in range(budget):
                kwargs={"inputs_embeds":t.from_numpy(np.ascontiguousarray(emb[None],np.float32))} if i==0 else {
                    "input_ids":t.tensor([[tokens[-1]]],dtype=t.long)}
                out=self.model(**kwargs,attention_mask=t.ones((1,len(emb)+i),dtype=t.long),
                               past_key_values=cache,use_cache=True,return_dict=True)
                cache=out.past_key_values
                need(cache is not None,"CACHE_MISSING")
                h=out.last_hidden_state[0,-1:]
                logits=self.head(h)
                need(tuple(logits.shape)==(1,self.vocab),"FULL_HEAD_SHAPE")
                token=int(t.argmax(logits,dim=-1).item())
                hs.append(h[0].float().cpu().numpy().copy());tokens.append(token)
                if token in self.eos:break
        return tokens,np.stack(hs)

PROMPTS={
 "calibration":["Explain why plants need sunlight.","What is the purpose of a bicycle chain?",
                "Define an isosceles triangle.","Give one use of a compass."],
 "train":["Describe the function of a cell membrane.","Write a sentence about ocean tides.",
          "What is a prime number?","Explain why bread rises.","Define a renewable resource.",
          "Describe how clouds form.","What is a haiku?","Explain a pulley in simple terms.",
          "Describe the role of a library.","What is the capital of Canada?",
          "Explain how magnets attract.","Give one example of a mammal.",
          "What is a unit fraction?","Describe a rain gauge.","Why does ice float?",
          "Name a benefit of crop rotation."],
 "holdout":["Explain why the sky appears blue in one short sentence.","What is the purpose of a thermometer?",
            "Describe how a shadow forms.","Explain the difference between a river and a lake.",
            "What does a seed need to sprout?","Describe a rectangle.","Why does a bell ring?",
            "Name the largest ocean."]
}

def make_prompts(engine,args):
    counts={"calibration":args.calibration_prompts,"train":args.training_prompts,"holdout":args.holdout_prompts}
    if args.engine=="fixture":
        need(args.prompts_jsonl is None,"FIXTURE_PROMPTS_ONLY")
        r=np.random.default_rng(args.seed+3)
        result={k:[r.integers(0,engine.vocab,24).tolist() for _ in range(n)] for k,n in counts.items()}
    else:
        corpus=PROMPTS
        if args.prompts_jsonl:
            corpus={k:[] for k in counts}
            for line in args.prompts_jsonl.read_text(encoding="utf-8-sig").splitlines():
                if not line.strip():continue
                row=json.loads(line);split=row["split"];prompt=row["prompt"]
                need(split in corpus and isinstance(prompt,str) and prompt.strip(),"PROMPT_RECORD")
                corpus[split].append(prompt)
        need(all(len(corpus[k])>=n for k,n in counts.items()),"PROMPT_COUNT")
        result={k:[engine.tokenize(s) for s in corpus[k][:n]] for k,n in counts.items()}
    all_ids=[tuple(ids) for group in result.values() for ids in group]
    need(len(set(all_ids))==len(all_ids),"DUPLICATE_TOKENIZED_PROMPT")
    need(all(0<len(ids)<=args.max_prompt_tokens for ids in all_ids),"PROMPT_LENGTH")
    return result

def save(path,report):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    os.replace(tmp,path)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine",choices=("fixture","native"),default="fixture")
    p.add_argument("--device",choices=("cpu",),default="cpu")
    p.add_argument("--encoder",nargs="+",choices=("fixed","calibrated"),default=["calibrated"])
    p.add_argument("--bits",type=int,nargs="+",default=[8])
    p.add_argument("--relative",type=float,nargs="+",default=[.02])
    p.add_argument("--train-samples",type=int,default=128)
    p.add_argument("--holdout-samples",type=int,default=16)
    p.add_argument("--calibration-prompts",type=int,default=4)
    p.add_argument("--training-prompts",type=int,default=16)
    p.add_argument("--holdout-prompts",type=int,default=8)
    p.add_argument("--candidate-width",type=int,default=24)
    p.add_argument("--max-new-tokens",type=int,default=12)
    p.add_argument("--max-prompt-tokens",type=int,default=256)
    p.add_argument("--threads",type=int,default=4)
    p.add_argument("--seed",type=int,default=1201,help="Fixture seed only; native uses ephemeral random seed")
    p.add_argument("--prompts-jsonl",type=Path)
    p.add_argument("--output",type=Path)
    a=p.parse_args(argv)
    path=a.output or Path(__file__).resolve().parents[2]/"runtime/reports/nanojev-latent/NJLV12"/(
        "run-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")+"-"+uuid.uuid4().hex[:8])/"report.json"
    report={"schema":"nanojev.njlv12.learned_latent_recovery.v1","status":"RUNNING","engine":a.engine,
            "device":"cpu","threads":a.threads,"source_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "production_admitted":False,"security_qualified":False,"privacy_backend_used":False,
            "watermark_is_completion_bound":False,"native_execution_proof":False,
            "scope":"HONEST_RECOVERY_SCREEN_NOT_ACTIVE_ADVERSARY_PROOF",
            "wire_scope":"IN_PROCESS_EMBEDDING_AND_HIDDEN_FP32_PAYLOAD_ONLY_NO_PROTOCOL",
            "seed_policy":"REPRODUCIBLE_FIXTURE" if a.engine=="fixture" else "EPHEMERAL_EXPERIMENT_SEED_NOT_CRYPTOGRAPHIC",
            "prior_native_control_ms":283.1112,"rows":[]}
    save(path,report);print("NJLV12 REPORT",path,flush=True)
    try:
        need(1<=a.threads<=64 and 1<=a.max_new_tokens<=128 and 0<a.max_prompt_tokens<=4096,
             "LIMIT")
        need(2<=a.train_samples<=4096 and 1<=a.holdout_samples<=1024 and
             2<=a.calibration_prompts<=128 and 1<=a.training_prompts<=a.train_samples and
             1<=a.holdout_prompts<=a.holdout_samples,"SAMPLE_LIMIT")
        need(all(2<=b<=64 and a.holdout_samples<2**b for b in a.bits) and
             all(math.isfinite(r) and 0<=r<=1 for r in a.relative),"CASE_LIMIT")
        start=time.perf_counter()
        engine=Toy(a.seed) if a.engine=="fixture" else NativeAdapter(a.threads)
        report["model"]=engine.identity;report["model_setup_ms"]=ms(start);save(path,report)
        groups=make_prompts(engine,a)
        seed=a.seed if a.engine=="fixture" else secrets.randbits(64)
        progress=lambda *x:print("NJLV12",*x,flush=True)
        for kind in a.encoder:
            for bits in a.bits:
                for rel in a.relative:
                    progress("CASE",kind,bits,rel)
                    row=trial(engine,groups["train"],groups["holdout"],bits,rel,
                              a.train_samples,a.holdout_samples,a.max_new_tokens,seed+bits,progress,
                              cal_prompts=groups["calibration"] if kind=="calibrated" else None,
                              candidate_width=a.candidate_width)
                    report["rows"].append(row);save(path,report)
                    progress("RESULT",kind,bits,rel,"recover",row["honest_exact_recovery"],
                             "preserve",row["exact_completion_preserved"],"joint",row["joint_recovery_and_preservation"],
                             "of",a.holdout_samples,"requester_ms",round(row["timing_median_ms"]["requester_ms"],3),
                             "direct_ms",round(row["timing_median_ms"]["direct_control_ms"],3))
        report["status"]="FIXTURE_ONLY" if a.engine=="fixture" else "MEASURED_RECOVERY_RESEARCH_ONLY"
        save(path,report);print("NJLV12",report["status"],"REPORT",path,flush=True);return 0
    except Exception as exc:
        report["status"]="BLOCKED_OR_FAILED";report["error"]=f"{type(exc).__name__}: {exc}"
        save(path,report);print("NJLV12 BLOCKED_OR_FAILED REPORT",path,report["error"],flush=True);return 1

if __name__=="__main__":raise SystemExit(main())
