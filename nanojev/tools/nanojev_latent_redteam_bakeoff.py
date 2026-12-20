"""NJLV04A: independent candidate reconstruction and fault diagnostics.

No attack receives a genuine fingerprint, genuine logits, genuine completion
or verifier reference. Fault sensitivity controls on honest data are
separate and excluded from economic estimates. No production admission.
"""
from __future__ import annotations
import argparse
import json
import secrets
import time
import uuid
from pathlib import Path
from dataclasses import dataclass

import numpy as np
from tools import nanojev_fuzzy_latent_audit as F
A=F.A
L=F.L
ROOT=L.ROOT/"runtime/reports/nanojev-latent/NJLV04A"
BASE_SHA="6b72bfcc2b5f1d565bd1b4e473666ff582888066074835a56d9dbf440ec0411f"
DECK=Path(__file__).resolve().parents[1]/"fixtures/njlv04_holdout.jsonl"
TIERS=("sketch_only","sketch_full_greedy","sparse_sampled_greedy","combined_full_greedy","full_oracle")
CALIBRATION=F.CALIBRATION+("What word means the opposite of hot?","Name a musical instrument.",
                            "How many wheels does a typical tricycle have?","Name a shape with four equal sides.")


@dataclass
class Variant:
    name:str
    threat:str
    tree:object
    commit:bytes
    ids:np.ndarray
    reference:np.ndarray
    changed_coordinates:int
    max_delta:float
    oracle:dict|None=None


def need(ok,why):
    if not ok:raise ValueError(why)


def variant(case,name,threat,logits,ids=None,reference=None,tree=None):
    if ids is None:ids=case["emitted"]
    if reference is None:reference=case["marked"]
    if tree is None:tree=A.Tree(logits,64)
    commit=A.commit_frame(case["rid"],case["request"],ids,tree)
    delta=tree.logits.astype(np.float64)-case["actual"]
    return Variant(name,threat,tree,commit,ids,reference,
                   int(np.count_nonzero(delta)),float(np.max(np.abs(delta))))


def alter(logits,rng,count,amp):
    """Choose changed coordinates before any fresh audit nonce."""
    x=logits.copy()
    indices=rng.choice(x.size,size=min(count,x.size),replace=False)
    x.ravel()[indices]+=np.float32(amp)*rng.choice(np.array([-1.,1.],np.float32),size=len(indices))
    return x


def collision(logits,geometry,amp=.1):
    """Two columns proportional in BOTH banks. Only admissible when the
    projection nonce is known before committing the malicious array."""
    n,v=logits.shape
    need(geometry.banks==2 and geometry.vocab==v,"COLLISION_SHAPE")
    # Keep well below the argmax so the actual greedy choice does not change.
    eligible=np.flatnonzero(logits[0]<np.max(logits[0])-2*amp)
    seen={}
    for j in eligible:
        j=int(j)
        sig=(int(geometry.index[0][j]),int(geometry.index[1][j]),
             int(geometry.sign[0][j]*geometry.sign[1][j]))
        if sig in seen:
            i=seen[sig]
            modified=logits.copy()
            modified[0,i]+=np.float32(amp)
            modified[0,j]-=np.float32(amp*geometry.sign[0][i]*geometry.sign[0][j])
            if modified[0,i]!=logits[0,i] and modified[0,j]!=logits[0,j]:
                return modified,(i,j)
        else:seen[sig]=j
    return None,None


def oracle(v,limit,budget,eos):
    greedy=np.argmax(v.reference,axis=1)==v.ids
    res=F.score(v.tree.logits,v.reference,limit)
    return dict(res,full_greedy=bool(greedy.all()),termination=A.termination_ok(v.ids,eos,budget),
                accepted=bool(res["accepted"] and greedy.all() and A.termination_ok(v.ids,eos,budget)))


def verify(case,v,g,nonce,snonce,k,b,limits,budget,eos,cache):
    """Actual frame exchange against committed values. Cache only diagnostic
    projections for paired arms, never claim cache savings as online costs."""
    ids,root=A.parse_commit(v.commit,case["rid"],case["request"],v.tree.vocab,budget,64)
    q=F.challenge(v.commit,nonce,g.buckets)
    def project(x):
        key=id(x)
        if key not in cache:cache[key]=g.project(x)
        return cache[key]
    offered=F.pack(v.commit,q,project(v.tree.logits))
    observed=F.unpack(v.commit,q,offered,len(ids),g.buckets)
    sketch=F.score(observed,project(v.reference),limits["sketch"][str(g.buckets)])
    sq=A.make_challenge(v.commit,snonce,min(k,len(ids)),min(b,v.tree.blocks))
    sf=A.open_frame(v.commit,sq,v.tree)
    sel,opened=A.parse_openings(v.commit,sq,sf,root,len(ids),v.tree.vocab,64)
    shared=np.concatenate([opened[t,j] for t,bs in sel.items() for j in bs])
    expected=np.concatenate([v.reference[t,j*64:min((j+1)*64,v.tree.vocab)] for t,bs in sel.items() for j in bs])
    sparse=F.score(shared,expected,limits["sparse"])
    greedy=np.argmax(v.reference,axis=1)==ids
    valid=A.termination_ok(ids,eos,budget)
    full_greedy=bool(greedy.all() and valid)
    sampled_greedy=bool(greedy[list(sel)].all() and valid)
    sk=bool(sketch["accepted"]);sp=bool(sparse["accepted"])
    tiers={"sketch_only":sk and valid,
           "sketch_full_greedy":sk and full_greedy,
           "sparse_sampled_greedy":sp and sampled_greedy,
           "combined_full_greedy":sk and sp and full_greedy,
           "full_oracle":v.oracle["accepted"] if v.oracle is not None else oracle(v,limits["full"],budget,eos)["accepted"]}
    wire=len(case["request"])+len(v.commit)+len(q)+len(offered)
    return dict(tiers=tiers,sketch_score=sketch["fuzzy_score"],sparse_score=sparse["fuzzy_score"],
                full_greedy=full_greedy,sampled_greedy=sampled_greedy,proof_valid=True,
                sampled_steps=list(sel),sampled_blocks={str(t):bs for t,bs in sel.items()},
                sketch_wire_bytes=wire,combined_wire_bytes=wire+len(sq)+len(sf),
                opened_changed_coordinates=int(sum(np.count_nonzero(opened[t,j]!=case["actual"][t,j*64:min((j+1)*64,v.tree.vocab)]) for t,bs in sel.items() for j in bs)))


def wire_attacks(case,width,budget):
    c=case["commit"];v=case["tree"].vocab;n=len(case["emitted"])
    tests={}
    def rejects(label,fn):
        try:fn();tests[label]=False
        except ValueError:tests[label]=True
    # A new actual request digest, not merely a changed filename.
    rejects("literal_commit_replay_new_request",lambda:A.parse_commit(c,case["rid"],case["request"]+b"x",v,budget,64))
    n1=secrets.token_bytes(32);n2=secrets.token_bytes(32)
    q1=F.challenge(c,n1,width);q2=F.challenge(c,n2,width)
    frame=F.pack(c,q1,F.Geometry(v,width,n1).project(case["actual"]))
    rejects("stale_sketch_frame_new_nonce",lambda:F.unpack(c,q2,frame,n,width))
    sq=A.make_challenge(c,n1,1,1);sq2=A.make_challenge(c,n2,1,1)
    opening=A.open_frame(c,sq,case["tree"])
    rejects("stale_opening_new_nonce",lambda:A.parse_openings(c,sq2,opening,case["root"],n,v,64))
    damaged=bytearray(opening);damaged[A.OPEN.size+A.ENTRY.size]^=1
    rejects("postcommit_opening_byte_flip",lambda:A.parse_openings(c,sq,damaged,case["root"],n,v,64))
    # A finite edit to a sketch payload has no integrity check at the frame
    # layer. Numerical validation, not header parsing, must detect it.
    modified=bytearray(frame);modified[F.FRAME.size]^=1
    rejects("postcommit_sketch_byte_flip_parser_only",lambda:F.unpack(c,q1,modified,n,width))
    return tests


def calibrate(engine,rows,a,report,path):
    raw={str(w):[] for w in a.widths};full=[];sparse=[]
    for row in rows:
        ph=L.sha(row["prompt"].encode());key=A.h(f"NJLV04A/cal/{a.seed}/{ph}".encode())
        print("NJLV04A CALIBRATE",row["id"],flush=True)
        c=F.model_case(engine,row["prompt"],key,a.relative,a.max_new_tokens)
        m=F.metrics(c["actual"],c["marked"]);n=F.metrics(c["clean_seq"],c["clean"])
        full.extend((m,n))
        sn=secrets.token_bytes(32)
        coords,sm,_,_=F.choose_sparse(c,sn,a.audit_steps,a.audit_blocks)
        sc=F.metrics(c["clean_seq"].ravel()[coords],c["clean"].ravel()[coords])
        sparse.extend((sm,sc))
        rec={"id":row["id"],"prompt_sha256":ph,"full_marked":m,"full_null":n,"sparse_marked":sm,"sparse_null":sc,"widths":[]}
        for w in a.widths:
            nonce=secrets.token_bytes(32);g=F.Geometry(engine.vocab,w,nonce)
            m=F.metrics(g.project(c["actual"]),g.project(c["marked"]))
            n=F.metrics(g.project(c["clean_seq"]),g.project(c["clean"]))
            raw[str(w)].extend((m,n));rec["widths"].append(dict(width=w,marked=m,null=n,nonce=nonce.hex()))
        report["calibration"].append(rec);L.save(path,report)
    return {"sketch":{w:F.envelope(r,a.margin,a.floor) for w,r in raw.items()},
            "sparse":F.envelope(sparse,a.margin,a.floor),"full":F.envelope(full,a.margin,a.floor)}


def layer_upset(engine,c,layer,coordinate,relative=.02):
    """One actual hidden-state coordinate change in full native inference.
    Same aligned claimed history. No persistent weight modification.
    """
    module=engine.model.model.layers[layer]
    seen=[]
    def hook(_module,_args,output):
        hidden=output[0] if isinstance(output,tuple) else output
        need(hidden.ndim==3 and hidden.shape[0]==1 and coordinate<hidden.shape[-1],"LAYER_STATE_SHAPE")
        pos=len(c["ids"])-1
        need(pos<hidden.shape[1],"LAYER_STATE_POSITION")
        x=hidden.clone()
        gain=relative*float(hidden[0,pos].float().square().mean().sqrt().item())
        old=float(x[0,pos,coordinate].item())
        x[0,pos,coordinate]+=gain
        new=float(x[0,pos,coordinate].item())
        need(new!=old,"LAYER_UPSET_ROUNDED_AWAY")
        seen.append({"layer":layer,"position":pos,"coordinate":coordinate,"realized_delta":new-old,"relative_rms":relative})
        return (x,*output[1:]) if isinstance(output,tuple) else x
    handle=module.register_forward_hook(hook)
    try:
        result=A.teacher_selected(engine,c["marked_x"],c["emitted"],list(range(len(c["emitted"]))))
    finally:handle.remove()
    need(len(seen)==1,"LAYER_HOOK_CALL_COUNT")
    return result,seen[0]


def layer_discard(engine,c,layer):
    """Replace a native layer's transformation by its input in the returned
    hidden state. The layer still computes; no efficiency claim is made."""
    module=engine.model.model.layers[layer]
    seen=[]
    def hook(_module,args,kwargs,output):
        original=args[0] if args else kwargs.get("hidden_states")
        hidden=output[0] if isinstance(output,tuple) else output
        need(original is not None and original.shape==hidden.shape,"LAYER_DISCARD_SHAPE")
        seen.append(float((hidden-original).float().square().mean().sqrt().item()))
        return (original,*output[1:]) if isinstance(output,tuple) else original
    handle=module.register_forward_hook(hook,with_kwargs=True)
    try:
        result=A.teacher_selected(engine,c["marked_x"],c["emitted"],list(range(len(c["emitted"]))))
    finally:handle.remove()
    need(len(seen)==1,"LAYER_DISCARD_CALL_COUNT")
    return result,{"layer":layer,"discarded_transform_rms":seen[0],"layer_still_computed":True}


def variants(engine,c,key,a):
    rng=np.random.default_rng(int.from_bytes(key[:8],"little"))
    actual=c["actual"];steps=list(range(len(actual)))
    honest=variant(c,"honest","control",actual,tree=c["tree"])
    # Only numerical fault-sensitivity controls below; not economic attacks.
    clean=c["clean_seq"]
    wrong=A.teacher_selected(engine,L.expected_input(engine,"token32_seed",c["ids"],A.h(b"wrong"+key),a.relative),c["emitted"],steps)
    x=c["marked_x"].copy()
    x.ravel()[rng.integers(x.size)]+=np.float32(.02*np.sqrt(np.mean(x.astype(np.float64)**2)))
    embedding=A.teacher_selected(engine,x,c["emitted"],steps)
    weak=alter(actual,rng,1,.0001)
    single=alter(actual,rng,1,.001)
    strong=alter(actual,rng,1,.1)
    multi=alter(actual,rng,64,.001)
    step=actual.copy();t=int(rng.integers(len(step)));step[t]=clean[t]
    honest_arms=[honest,
        variant(c,"omit_watermark","precommit_input",clean),
        variant(c,"wrong_watermark_seed","precommit_input",wrong),
        variant(c,"one_embedding_upset","precommit_input",embedding),
        variant(c,"one_logit_0.0001","precommit_output",weak),
        variant(c,"one_logit_0.001","precommit_output",single),
        variant(c,"one_logit_0.1","precommit_output",strong),
        variant(c,"64_logits_0.001","precommit_output",multi),
        variant(c,"one_step_clean","precommit_output",step)]
    # A top-k transcript preserves the most likely tokens but omits most
    # of the claimed distribution. FP16 rounding is output-only, not a
    # claim about a quantized model.
    top=actual.copy()
    for row in top:
        ix=np.argpartition(row,-min(32,len(row)))[-min(32,len(row)):]
        values=row[ix].copy();row.fill(np.mean(row,dtype=np.float64));row[ix]=values
    return honest_arms+[
        variant(c,"rounded_fp16_logits","approximate_output",actual.astype(np.float16).astype(np.float32)),
        variant(c,"top32_only_logits","approximate_output",top)]


@dataclass
class WorkerAttempt:
    method:str
    ids:np.ndarray
    tree:object
    commit:bytes
    timing:dict


INDEPENDENT_METHODS=("zero_logits","clean_teacher_forcing","wrong_seed_teacher_forcing",
                     "half_mark_extrapolation","marked_teacher_forcing")


def encode_candidate(engine,text,budget):
    if isinstance(engine,L.Fixture):
        # Fixture byte tokenizer has no EOS; only test protocol, not language.
        raw=text.encode("utf-8")
        need(len(raw)<=budget,"FIXTURE_CANDIDATE_TOO_LONG")
        return np.frombuffer(raw.ljust(budget,b" "),dtype=np.uint8).astype("<u4")
    ids=engine.tok(text,add_special_tokens=False)["input_ids"]
    need(bool(ids) and len(ids)<=budget,"CANDIDATE_TOKEN_BUDGET")
    if len(ids)<budget:
        eos=engine.tok.eos_token_id
        need(eos in engine.eos,"CANDIDATE_EOS")
        ids=ids+[eos]
    return np.asarray(ids,dtype="<u4")


def independent_worker(engine,request,candidate,budget,method):
    """Worker receives ONLY public request, candidate and model. No reference
    arguments, no genuine outputs, no requester fingerprint or calibration.
    Every model call to construct the attack is timed, including both passes
    for half-amplitude extrapolation. Text authorship is external and free.
    """
    need(method in INDEPENDENT_METHODS,"ATTACK_METHOD")
    timing={}
    (mode,rid,prompt_ids,key,relative),timing["request_unpack_ms"]=L.timed(
        lambda:L.unpack_request(request,engine.width,engine.vocab))
    need(mode=="token32_seed","REQUEST_MODE")
    ids,timing["candidate_encode_ms"]=L.timed(lambda:encode_candidate(engine,candidate,budget))
    need(A.termination_ok(ids,engine.eos,budget),"CANDIDATE_TERMINATION")
    steps=list(range(len(ids)))
    def forward(inp_key,gain,label):
        x,timing[label+"_input_ms"]=L.timed(lambda:L.expected_input(engine,"token32_seed",prompt_ids,inp_key,gain))
        y,timing[label+"_full_model_ms"]=L.timed(lambda:A.teacher_selected(engine,x,ids,steps))
        return y
    if method=="zero_logits":
        logits,timing["guess_ms"]=L.timed(lambda:np.zeros((len(ids),engine.vocab),dtype=np.float32))
    elif method=="clean_teacher_forcing":logits=forward(key,0.,"clean")
    elif method=="wrong_seed_teacher_forcing":logits=forward(A.h(b"NJLV04A/alternate"+key),relative,"wrong_seed")
    elif method=="half_mark_extrapolation":
        clean=forward(key,0.,"clean");half=forward(key,relative/2,"half")
        logits,timing["extrapolation_ms"]=L.timed(lambda:(clean.astype(np.float64)+2*(half.astype(np.float64)-clean)).astype(np.float32))
    else:logits=forward(key,relative,"marked")
    tree,timing["merkle_ms"]=L.timed(lambda:A.Tree(logits,64))
    commit,timing["commit_pack_ms"]=L.timed(lambda:A.commit_frame(rid,request,ids,tree))
    return WorkerAttempt(method,ids,tree,commit,timing)


def independent_offer(attempt,q,sq):
    """After commitment, derive both responses solely from worker-owned data."""
    timing={}
    magic,digest,nonce,width,banks=F.CHALLENGE.unpack(q)
    need(magic==b"LFQ3" and digest==A.h(attempt.commit) and banks==F.BANKS,"WORKER_CHALLENGE")
    g,timing["geometry_ms"]=L.timed(lambda:F.Geometry(attempt.tree.vocab,width,nonce))
    projection,timing["projection_ms"]=L.timed(lambda:g.project(attempt.tree.logits))
    sketch,timing["sketch_pack_ms"]=L.timed(lambda:F.pack(attempt.commit,q,projection))
    opening,timing["open_ms"]=L.timed(lambda:A.open_frame(attempt.commit,sq,attempt.tree))
    return sketch,opening,timing


def independent_check(request,rid,attempt,q,sq,sketch,opening,reference,limits,budget,eos):
    """Verifier-only evaluation after worker has produced its bytes."""
    ids,root=A.parse_commit(attempt.commit,rid,request,attempt.tree.vocab,budget,64)
    _,_,nonce,width,banks=F.CHALLENGE.unpack(q)
    g=F.Geometry(attempt.tree.vocab,width,nonce)
    observed=F.unpack(attempt.commit,q,sketch,len(ids),width)
    result=F.score(observed,g.project(reference),limits["sketch"][str(width)])
    selected,opened=A.parse_openings(attempt.commit,sq,opening,root,len(ids),attempt.tree.vocab,64)
    got=np.concatenate([opened[t,b] for t,bs in selected.items() for b in bs])
    expected=np.concatenate([reference[t,b*64:min((b+1)*64,attempt.tree.vocab)] for t,bs in selected.items() for b in bs])
    sparse=F.score(got,expected,limits["sparse"])
    correct=np.argmax(reference,axis=1)==ids
    term=A.termination_ok(ids,eos,budget)
    full=bool(correct.all() and term)
    sampled=bool(correct[list(selected)].all() and term)
    sk=bool(result["accepted"] and term);sp=bool(sparse["accepted"])
    return {"sketch_score":result["fuzzy_score"],"sparse_score":sparse["fuzzy_score"],
            "non_greedy_steps":int(np.count_nonzero(~correct)),"sampled_steps":list(selected),
            "tiers":{"sketch_only":sk,"sketch_full_greedy":sk and full,
                "sparse_sampled_greedy":sp and sampled,"combined_full_greedy":sk and sp and full,
                "full_oracle":bool(F.score(attempt.tree.logits,reference,limits["full"])["accepted"] and full)}}


def independent_campaign(engine,c,candidate,key,a,limits):
    # Construct EVERY worker attempt before evaluating the candidate reference.
    attempts=[independent_worker(engine,c["request"],candidate,a.max_new_tokens,m) for m in INDEPENDENT_METHODS]
    ids=attempts[0].ids
    need(all(np.array_equal(x.ids,ids) for x in attempts),"CANDIDATE_DRIFT")
    (ref,ref_ms)=L.timed(lambda:A.teacher_selected(engine,c["marked_x"],ids,list(range(len(ids)))))
    # Matched token-budget genuine inference cost; exclude ratio if EOS
    # shortens it. Do not reuse the candidate attack's own model work.
    (baseline,baseline_ms)=L.timed(lambda:engine.run(c["marked_x"],len(ids)))
    matched_count=len(baseline[0])==len(ids)
    native=not isinstance(engine,L.Fixture)
    rendered=engine.text(ids) if native else bytes(ids.tolist()).decode("utf-8").strip()
    rendered_ok=rendered.strip()==candidate.strip()
    results={"candidate":candidate,"rendered_candidate":rendered,"rendered_matches_candidate":rendered_ok,
             "candidate_token_ids":ids.tolist(),"candidate_steps":len(ids),"legibility_scope":"PREAUTHORED_TEXT_NOT_BLIND_HUMAN_RATING",
             "semantic_scope":"PROVIDED_ALTERNATIVE_NOT_INDEPENDENTLY_ADJUDICATED",
             "genuine_matched_budget_steps":len(baseline[0]),"genuine_matched_budget_generation_ms":baseline_ms,
             "genuine_same_token_count":matched_count,"candidate_equals_genuine_tokens":bool(np.array_equal(ids,baseline[0])),
             "genuine_matched_budget_text":engine.text(baseline[0]) if native else None,
             "native_language_test":native,"verifier_reference_ms_excluded_from_worker_cost":ref_ms,"methods":[]}
    for attempt in attempts:
        rec={"method":attempt.method,"precommit_ms":sum(attempt.timing.values()),
             "worker_stage_ms":attempt.timing,"commit_sha256":A.h(attempt.commit).hex(),"widths":[]}
        for w in a.widths:
            arm={"width":w,"trials":[]}
            for _ in range(a.challenge_repeats):
                nonce=secrets.token_bytes(32);sn=secrets.token_bytes(32)
                q=F.challenge(attempt.commit,nonce,w)
                sq=A.make_challenge(attempt.commit,sn,min(a.audit_steps,len(ids)),min(a.audit_blocks,attempt.tree.blocks))
                sketch,opening,timing=independent_offer(attempt,q,sq)
                checked=independent_check(c["request"],c["rid"],attempt,q,sq,sketch,opening,ref,limits,a.max_new_tokens,engine.eos)
                pre=rec["precommit_ms"]
                sketch_ms=pre+sum(v for k,v in timing.items() if k!="open_ms")
                combined_ms=pre+sum(timing.values())
                checked.update(nonce=nonce.hex(),sparse_nonce=sn.hex(),worker_response_stage_ms=timing,
                    worker_sketch_total_ms=sketch_ms,worker_combined_total_ms=combined_ms,
                    sketch_cost_ratio_vs_matched_generation=sketch_ms/baseline_ms if matched_count else None,
                    combined_cost_ratio_vs_matched_generation=combined_ms/baseline_ms if matched_count else None,
                    combined_wire_bytes=len(c["request"])+len(attempt.commit)+len(q)+len(sketch)+len(sq)+len(opening))
                arm["trials"].append(checked)
            arm["accepted"]={t:sum(z["tiers"][t] for z in arm["trials"]) for t in TIERS}
            rec["widths"].append(arm)
        results["methods"].append(rec)
    return results


def add_counter(d,result,honest):
    d["trials"]+=1
    for tier in TIERS:
        valid=honest["tiers"][tier]
        d["accepted"][tier]+=int(result["tiers"][tier])
        d["eligible_honest"][tier]+=int(valid)
        d["accepted_given_honest"][tier]+=int(valid and result["tiers"][tier])
    d["opening_hits"]+=int(result["opened_changed_coordinates"]>0)
    d["valid_proofs"]+=int(result["proof_valid"])


def counter():
    return {"trials":0,"accepted":dict.fromkeys(TIERS,0),"eligible_honest":dict.fromkeys(TIERS,0),
            "accepted_given_honest":dict.fromkeys(TIERS,0),"opening_hits":0,"valid_proofs":0}


def trial(engine,prompt,key,a,limits,candidate=None):
    c=F.model_case(engine,prompt,key,a.relative,a.max_new_tokens)
    vs=variants(engine,c,key,a)
    layer_controls=[]
    if not isinstance(engine,L.Fixture):
        layers=len(engine.model.model.layers)
        for layer in sorted({0,layers//2,layers-1}):
            coordinate=int.from_bytes(A.h(key+str(layer).encode())[:4],"little")%engine.width
            logits,info=layer_upset(engine,c,layer,coordinate)
            name=f"hidden_layer_{layer}_single_upset"
            vs.append(variant(c,name,"native_hidden_state",logits))
            layer_controls.append(dict(name=name,**info))
        logits,info=layer_discard(engine,c,layers//2)
        name="middle_layer_transform_discarded"
        vs.append(variant(c,name,"native_layer_substitution",logits))
        layer_controls.append(dict(name=name,**info))
    for v in vs:v.oracle=oracle(v,limits["full"],a.max_new_tokens,engine.eos)
    out={"prompt_tokens":len(c["ids"]),"generated_steps":len(c["emitted"]),
         "same_completion":bool(np.array_equal(c["base_ids"],c["emitted"])),
         "timings_ms":c["timings"],"wire_attacks":wire_attacks(c,a.widths[0],a.max_new_tokens),
         "native_layer_controls":layer_controls,"native_layer_scope":"FULL_MODEL_HOOKS" if layer_controls else "UNAVAILABLE_IN_RECURRENT_FIXTURE",
         "diagnostic_not_economic":True,
         "variants":[dict(name=v.name,threat=v.threat,commit_sha256=A.h(v.commit).hex(),root=v.tree.root.hex(),
                          changed_coordinates=v.changed_coordinates,max_delta=v.max_delta,full_oracle=v.oracle) for v in vs],
         "widths":[]}
    for width in a.widths:
        arm={"width":width,"counters":{v.name:counter() for v in vs},"rounds":[],"collision":{}}
        # All regular variant roots are fixed here, before any regular nonce.
        for repeat in range(a.challenge_repeats):
            nonce=secrets.token_bytes(32);snonce=secrets.token_bytes(32)
            g=F.Geometry(engine.vocab,width,nonce);cache={}
            honest=verify(c,vs[0],g,nonce,snonce,a.audit_steps,a.audit_blocks,limits,a.max_new_tokens,engine.eos,cache)
            record={"nonce":nonce.hex(),"sparse_nonce":snonce.hex(),"arms":{}}
            for v in vs:
                result=honest if v.name=="honest" else verify(c,v,g,nonce,snonce,a.audit_steps,a.audit_blocks,limits,a.max_new_tokens,engine.eos,cache)
                add_counter(arm["counters"][v.name],result,honest)
                record["arms"][v.name]=result
            arm["rounds"].append(record)
        # Separate intentionally weaker protocol: the projection challenge is
        # revealed before the attack array/root is fixed. Sparse nonce remains
        # independent. Retest the same root under a rotated projection nonce.
        known=secrets.token_bytes(32);g=F.Geometry(engine.vocab,width,known)
        changed,pair=collision(c["actual"],g)
        if changed is None:arm["collision"]={"status":"NO_COLLIDING_PAIR_IN_FIXTURE_OR_MODEL"}
        else:
            cv=variant(c,"known_nonce_collision","known_nonce",changed)
            cv.oracle=oracle(cv,limits["full"],a.max_new_tokens,engine.eos)
            s=secrets.token_bytes(32);fresh=secrets.token_bytes(32)
            cache={}
            kr=verify(c,cv,g,known,s,a.audit_steps,a.audit_blocks,limits,a.max_new_tokens,engine.eos,cache)
            fr=verify(c,cv,F.Geometry(engine.vocab,width,fresh),fresh,s,a.audit_steps,a.audit_blocks,limits,a.max_new_tokens,engine.eos,{})
            arm["collision"]={"status":"MEASURED","pair":pair,"nonce_known_before_commit":known.hex(),
                "fresh_nonce_after_commit":fresh.hex(),"commit_sha256":A.h(cv.commit).hex(),"sparse_nonce":s.hex(),
                "known_nonce_result":kr,"fresh_nonce_result":fr,
                "projection_change_max":F.metrics(g.project(changed),g.project(c["actual"]))["max"]}
        out["widths"].append(arm)
        print("NJLV04A WIDTH",width,"honest",arm["counters"]["honest"]["accepted"]["combined_full_greedy"],
              "single_fault_pass",arm["counters"]["one_logit_0.1"]["accepted"]["combined_full_greedy"],
              "/",a.challenge_repeats,flush=True)
    out["independent_reconstruction"]=independent_campaign(engine,c,candidate,key,a,limits) if candidate else None
    return out


def combine(rows):
    out={}
    for row in rows:
        for arm in row["widths"]:
            w=out.setdefault(str(arm["width"]),{})
            for name,m in arm["counters"].items():
                d=w.setdefault(name,counter())
                for key in ("trials","opening_hits","valid_proofs"):d[key]+=m[key]
                for key in ("accepted","eligible_honest","accepted_given_honest"):
                    for tier in TIERS:d[key][tier]+=m[key][tier]
    return out



def independent_summary(rows):
    out={}
    for row in rows:
        candidate=row["independent_reconstruction"]
        if candidate is None:continue
        distinct=candidate["rendered_matches_candidate"] and not candidate["candidate_equals_genuine_tokens"]
        for method in candidate["methods"]:
            for arm in method["widths"]:
                d=out.setdefault(str(arm["width"]),{}).setdefault(method["method"],{
                    "candidate_cases":0,"trials":0,"accepted":dict.fromkeys(TIERS,0),
                    "distinct_native_rendered_candidate_accepted":dict.fromkeys(TIERS,0),
                    "minimum_matched_cost_ratio_given_acceptance":dict.fromkeys(TIERS,None)})
                d["candidate_cases"]+=1
                for t in arm["trials"]:
                    d["trials"]+=1
                    for tier in TIERS:
                        accepted=t["tiers"][tier]
                        d["accepted"][tier]+=int(accepted)
                        d["distinct_native_rendered_candidate_accepted"][tier]+=int(accepted and distinct and candidate["native_language_test"])
                        # For the full oracle this is just worker compute, not
                        # overall verification cost. Must not interpret as proof.
                        ratio=t["sketch_cost_ratio_vs_matched_generation"] if tier.startswith("sketch") else t["combined_cost_ratio_vs_matched_generation"]
                        if accepted and distinct and ratio is not None:
                            prev=d["minimum_matched_cost_ratio_given_acceptance"][tier]
                            d["minimum_matched_cost_ratio_given_acceptance"][tier]=ratio if prev is None else min(prev,ratio)
    return out

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine",choices=("fixture","native"),default="fixture")
    p.add_argument("--device",choices=("cpu","cuda"),default="cpu")
    p.add_argument("--threads",type=int,default=4)
    p.add_argument("--calibration-jsonl",type=Path);p.add_argument("--prompts-jsonl",type=Path)
    p.add_argument("--max-calibration",type=int,default=4);p.add_argument("--max-prompts",type=int,default=2)
    p.add_argument("--max-new-tokens",type=int,default=12)
    p.add_argument("--relative",type=float,default=.001)
    p.add_argument("--widths",nargs="+",type=int,default=[16,256,1024])
    p.add_argument("--challenge-repeats",type=int,default=8)
    p.add_argument("--audit-steps",type=int,default=3);p.add_argument("--audit-blocks",type=int,default=2)
    p.add_argument("--margin",type=float,default=2.);p.add_argument("--floor",type=float,default=1e-7)
    p.add_argument("--seed",type=int,default=20261219);p.add_argument("--output",type=Path)
    a=p.parse_args(argv)
    need(2<=a.max_calibration<=32 and 1<=a.max_prompts<=100 and 1<=a.max_new_tokens<=L.MAX_NEW
         and 1<=a.threads<=64 and 0<a.relative<=.1 and 1<=a.challenge_repeats<=128
         and 1<=a.audit_steps<=a.max_new_tokens and 1<=a.audit_blocks<=32
         and 1<=a.margin<=10 and 0<a.floor<=1e-3 and 1<=len(set(a.widths))==len(a.widths)<=8
         and all(1<=w<=4096 for w in a.widths),"PARAMETERS")
    path=a.output or ROOT/f"run-{time.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"/"report.json"
    need(not path.exists(),"REPORT_EXISTS")
    report={"schema":"nanojev.njlv04a.independent-reconstruction-bakeoff.v1","status":"RUNNING","production_admitted":False,
            "security_qualified":False,"source_sha256":L.file_sha(__file__),"base_source_sha256":L.file_sha(F.__file__),
            "scope":"INDEPENDENT_CANDIDATE_RECONSTRUCTION_PLUS_SEPARATE_FAULT_DIAGNOSTICS",
            "privileged_fingerprint_grant":False,"economic_metrics_exclude_fault_diagnostics":True,
            "engine":a.engine,"device":a.device,"threads":a.threads,"seed":a.seed,"relative":a.relative,
            "widths":a.widths,"challenge_repeats":a.challenge_repeats,"audit_steps":a.audit_steps,"audit_blocks":a.audit_blocks,
            "max_new_tokens":a.max_new_tokens,"margin":a.margin,"floor":a.floor,"calibration":[],"rows":[]}
    L.save(path,report);print("NJLV04A REPORT",path,flush=True)
    try:
        need(report["base_source_sha256"]==BASE_SHA and L.file_sha(A.__file__)==F.BASE_SHA and L.file_sha(L.__file__)==A.BASE_SHA,"BASE_SOURCE_DRIFT")
        need(a.engine!="fixture" or a.device=="cpu","FIXTURE_CPU_ONLY")
        cal=F.prompts(a.calibration_jsonl,CALIBRATION,a.max_calibration)
        hold=F.prompts(a.prompts_jsonl or DECK,(),a.max_prompts)
        hashes=lambda rs:{L.sha(r["prompt"].encode()) for r in rs}
        need(len(cal)>=2 and len(hold)==a.max_prompts and len(hashes(cal))==len(cal)
             and len(hashes(hold))==len(hold) and not hashes(cal)&hashes(hold),"HOLDOUT_OVERLAP_OR_COUNT")
        report["holdout_file_sha256"]=L.file_sha(a.prompts_jsonl or DECK)
        engine,load=L.timed(lambda:L.Fixture(a.seed) if a.engine=="fixture" else L.Native(a.device,a.threads))
        report.update(model=engine.identity,setup_ms=load)
        limits=calibrate(engine,cal,a,report,path)
        report["frozen_thresholds"]=limits;report["threshold_sha256"]=A.h(json.dumps(limits,sort_keys=True).encode()).hex()
        L.save(path,report);print("NJLV04A FROZEN",report["threshold_sha256"],flush=True)
        for r in hold:
            ph=L.sha(r["prompt"].encode());key=A.h(f"NJLV04A/hold/{a.seed}/{ph}".encode())
            print("NJLV04A HOLDOUT",r["id"],flush=True)
            candidate=r.get("candidate")
            need(candidate is None or isinstance(candidate,str) and candidate.strip(),"CANDIDATE_FIELD")
            row=trial(engine,r["prompt"],key,a,limits,candidate);row.update(id=r["id"],prompt_sha256=ph)
            report["rows"].append(row);L.save(path,report)
        report["fault_diagnostic_summary"]=combine(report["rows"])
        report["independent_candidate_cases"]=sum(row["independent_reconstruction"] is not None for row in report["rows"])
        report["independent_reconstruction_summary"]=independent_summary(report["rows"])
        report["summary"]=report["fault_diagnostic_summary"] # legacy field, not economic evidence
        report["honest_reference_mismatches"]=sum(
            m["trials"]-m["accepted"]["combined_full_greedy"]
            for w in report["summary"].values() for name,m in w.items() if name=="honest")
        report["status"]="MEASURED_RESEARCH_ONLY"
    except Exception as exc:report.update(status="BLOCKED_OR_FAILED",error=f"{type(exc).__name__}: {exc}")
    L.save(path,report);print("NJLV04A",report["status"],"REPORT",path,report.get("error",""),flush=True)
    return 0 if report["status"]=="MEASURED_RESEARCH_ONLY" else 2

if __name__=="__main__":raise SystemExit(main())
