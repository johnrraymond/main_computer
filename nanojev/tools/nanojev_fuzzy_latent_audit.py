"""NJLV03A: full-output fuzzy residual geometry and controlled fault injection.

New research diagnostic, following NanoJev's paired causal activation-fuzz
(0085) and signed reference displacement (0138) methodology. No trained head,
strategic substitution, affine inference or production promotion. Global
sketches are NOT cryptographically proven consistent with Merkle roots.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import secrets
import struct
import time
import uuid
from pathlib import Path

import numpy as np
from tools import nanojev_sparse_latent_audit as A
L=A.L
ROOT=L.ROOT/"runtime/reports/nanojev-latent/NJLV03A"
BASE_SHA="e53194784e49cd1ac8c09d90f6c32bd0329c24775c9d9c2112f2b3e40f377995"
CHALLENGE=struct.Struct("<4s32s32sII") # commitment digest, nonce, buckets, banks
FRAME=struct.Struct("<4s32s32sIII") # commit digest, challenge digest, steps,banks,buckets
CALIBRATION=("Name a fruit that grows on a tree.", "Give a synonym for rapid.",
             "What is the next integer after seven?", "Name a common household pet.")
HOLDOUT=("Explain why the sky appears blue in one short sentence.",
         "What causes tides on Earth?", "Name a color found on grass.",
         "What does a bicycle have two of?")
BANKS=2

def need(ok,why):
    if not ok:raise ValueError(why)


class Geometry:
    """Count-sketch style signed bucket sums, normalized by bucket size.

    All coordinates participate in each independent bank. FP64 sums and wire
    values avoid intentionally adding FP16/FP32 sketch quantization noise.
    """
    def __init__(self,vocab,buckets,nonce,banks=BANKS):
        need(1<=vocab<=L.MAX_VOCAB and 1<=buckets<=4096 and 1<=banks<=8 and len(nonce)==32,"GEOMETRY")
        self.vocab,self.buckets,self.banks=vocab,buckets,banks
        self.index=[];self.sign=[];self.weight=[]
        for b in range(banks):
            raw=hashlib.shake_256(b"NJLV03A/buckets\0"+nonce+struct.pack("<I",b)).digest(8*vocab)
            bits=np.frombuffer(raw,dtype="<u8")
            ix=((bits>>1)%buckets).astype(np.int64)
            sg=np.where(bits&1,1.,-1.)
            counts=np.bincount(ix,minlength=buckets)
            weights=1./np.sqrt(np.maximum(counts,1))
            self.index.append(ix);self.sign.append(sg);self.weight.append(weights)
    def project(self,logits):
        x=np.asarray(logits)
        need(x.ndim==2 and x.shape[1]==self.vocab and np.isfinite(x).all(),"PROJECT_INPUT")
        out=np.empty((len(x),self.banks,self.buckets),dtype=np.float64)
        for t,row in enumerate(x):
            for b,(ix,sg,w) in enumerate(zip(self.index,self.sign,self.weight)):
                out[t,b]=np.bincount(ix,weights=row.astype(np.float64)*sg,minlength=self.buckets)*w
        return out
    def update(self,original,steps,coords,deltas):
        """Exact linear differential in FP64, tested against full recomputation.
        Deltas are actual FP32-representable differences, not proposed changes.
        """
        out=original.copy()
        for b,(ix,sg,w) in enumerate(zip(self.index,self.sign,self.weight)):
            j=ix[coords]
            np.add.at(out[:,b,:],(steps,j),deltas*sg[coords]*w[j])
        return out


def challenge(commit,nonce,buckets):
    return CHALLENGE.pack(b"LFQ3",A.h(commit),nonce,buckets,BANKS)


def pack(commit,q,sketch):
    n,b,k=sketch.shape
    return FRAME.pack(b"LFS3",A.h(commit),A.h(q),n,b,k)+np.asarray(sketch,dtype="<f8").tobytes()


def unpack(commit,q,frame,steps,buckets):
    need(len(q)==CHALLENGE.size and len(frame)>=FRAME.size,"SHORT")
    qm,qc,nonce,k,b=CHALLENGE.unpack(q)
    m,c,d,n,nb,nk=FRAME.unpack_from(frame)
    need(qm==b"LFQ3" and qc==A.h(commit) and k==buckets and b==BANKS
         and m==b"LFS3" and c==A.h(commit) and d==A.h(q) and n==steps
         and nb==b and nk==k and len(frame)==FRAME.size+8*n*nb*nk,"FRAME_BINDING")
    x=np.frombuffer(frame,dtype="<f8",offset=FRAME.size).reshape(n,nb,nk).copy()
    need(np.isfinite(x).all(),"NONFINITE_SKETCH")
    return x


def metrics(actual,expected):
    d=np.asarray(actual,dtype=np.float64)-np.asarray(expected,dtype=np.float64)
    need(d.size>0 and np.isfinite(d).all(),"METRICS")
    return {"max":float(np.max(np.abs(d))),"rms":float(np.sqrt(np.mean(d*d)))}


def watermark_geometry(actual,expected,clean):
    """0085-style paired L2/cosine on matched 0138-style signed displacements.
    Cosine is descriptive: near-parallel shifts can still hide a single upset.
    """
    x=(actual-clean).ravel();y=(expected-clean).ravel()
    xn=float(np.linalg.norm(x));yn=float(np.linalg.norm(y))
    return {"actual_l2":xn,"expected_l2":yn,"l2_residual":float(np.linalg.norm(x-y)),
            "cosine":float(np.clip(np.dot(x,y)/(xn*yn),-1,1)) if xn>0 and yn>0 else None}


def envelope(rows,margin,floor):
    """Freeze max observed honest residuals before evaluation, separately per
    width. This heuristic envelope is not a statistical guarantee."""
    need(len(rows)>0 and margin>=1 and floor>0,"ENVELOPE")
    return {k:max(floor,margin*max(r[k] for r in rows)) for k in ("max","rms")}


def score(actual,expected,limits):
    m=metrics(actual,expected)
    ratio=max(m[k]/limits[k] for k in m)
    return dict(**m,fuzzy_score=ratio,accepted=bool(ratio<=1.))


def prompts(path,defaults,limit):
    if path:
        rows=[json.loads(s) for s in path.read_text(encoding="utf-8-sig").splitlines() if s.strip()]
    else:rows=[{"id":f"p{i}","prompt":t} for i,t in enumerate(defaults)]
    rows=rows[:limit]
    need(bool(rows) and len({r["id"] for r in rows})==len(rows)
         and all(isinstance(r["id"],str) and isinstance(r["prompt"],str) and r["prompt"] for r in rows),"PROMPTS")
    return rows


def fault_specs(shape,counts,amplitudes,repeats,rng):
    """Choose distinct locations before the sketch challenge is sampled."""
    n,v=shape
    for cnt in counts:
        if cnt>n*v:continue
        for amp in amplitudes:
            for rep in range(repeats):
                ix=rng.choice(n*v,size=cnt,replace=False)
                yield cnt,amp,rep,ix,(rng.integers(0,2,cnt)*2-1).astype(np.float64),None
    for rep in range(repeats):
        ix=rng.choice(n*v,size=1,replace=False)
        yield 1,0.,rep,ix,(rng.integers(0,2,1)*2-1).astype(np.float64),None
    for bit in (0,10,20):
        for rep in range(repeats):
            ix=rng.choice(n*v,size=1,replace=False)
            yield 1,0.,rep,ix,np.ones(1),bit


def realized_fault(logits,indices,signs,amplitude,bit=None):
    st,co=np.divmod(indices,logits.shape[1])
    prev=logits[st,co]
    if bit is not None:
        need(0<=bit<=22,"MANTISSA_BIT")
        changed=(prev.astype("<f4").view("<u4")^np.uint32(1<<bit)).view("<f4")
    elif amplitude==0:
        changed=np.nextafter(prev,np.where(signs>0,np.float32(np.inf),np.float32(-np.inf)))
    else:changed=(prev.astype(np.float64)+signs*amplitude).astype(np.float32)
    return st,co,changed.astype(np.float64)-prev.astype(np.float64)


def model_case(engine,prompt,key,relative,budget):
    timing={}
    ids,timing["tokenize_ms"]=L.timed(lambda:engine.tokenize(prompt))
    need(0<len(ids)<=256,"PROMPT_LENGTH")
    rid=A.h(b"NJLV03A/request"+key+ids.tobytes())[:16]
    req,timing["request_pack_ms"]=L.timed(lambda:L.pack_request("token32_seed",ids,engine.width,rid,None,key,relative))
    parsed,timing["worker_unpack_ms"]=L.timed(lambda:L.unpack_request(req,engine.width,engine.vocab))
    x,timing["worker_seed_reconstruct_ms"]=L.timed(lambda:L.worker_input(engine,parsed))
    (emitted,actual,_),timing["worker_generate_ms"]=L.timed(lambda:engine.run(x,budget))
    steps=list(range(len(emitted)))
    marked_x,timing["requester_marked_input_ms"]=L.timed(lambda:L.expected_input(engine,"token32_seed",ids,key,relative))
    clean_x,timing["requester_clean_input_ms"]=L.timed(lambda:engine.lookup(ids))
    marked,timing["requester_marked_batch_ms"]=L.timed(lambda:A.teacher_selected(engine,marked_x,emitted,steps))
    clean,timing["requester_clean_batch_ms"]=L.timed(lambda:A.teacher_selected(engine,clean_x,emitted,steps))
    (base_ids,_,_),timing["diagnostic_base_generate_ms"]=L.timed(lambda:engine.run(clean_x,budget))
    # Same claimed trajectory on clean input for the null numerical envelope.
    (_,clean_seq,_),timing["diagnostic_clean_sequential_ms"]=L.timed(lambda:engine.run(clean_x,len(emitted),emitted))
    need(A.termination_ok(emitted,engine.eos,budget),"TERMINATION")
    tree,timing["worker_merkle_ms"]=L.timed(lambda:A.Tree(actual,64))
    commit,timing["worker_commit_pack_ms"]=L.timed(lambda:A.commit_frame(rid,req,emitted,tree))
    (claimed,root),timing["requester_commit_parse_ms"]=L.timed(lambda:A.parse_commit(commit,rid,req,engine.vocab,budget,64))
    return dict(ids=ids,rid=rid,request=req,emitted=emitted,actual=actual,marked=marked,
                clean=clean,clean_seq=clean_seq,marked_x=marked_x,commit=commit,tree=tree,
                root=root,timings=timing,base_ids=base_ids)


def projection_case(case,width,nonce):
    actual,marked,clean=case["actual"],case["marked"],case["clean"]
    q,qt=L.timed(lambda:challenge(case["commit"],nonce,width))
    g,gt=L.timed(lambda:Geometry(actual.shape[1],width,nonce))
    worker,wt=L.timed(lambda:g.project(actual))
    frame,pt=L.timed(lambda:pack(case["commit"],q,worker))
    received,ut=L.timed(lambda:unpack(case["commit"],q,frame,len(actual),width))
    ref,rt=L.timed(lambda:g.project(marked))
    cleanref,ct=L.timed(lambda:g.project(clean))
    wire=len(case["request"])+len(case["commit"])+len(q)+len(frame)
    # Request header width value does not change wire size; use actual request
    # minus seed+amplitude, preserve actual ordinary completion length.
    ordinary=len(case["request"])-L.MASK.size+len(L.pack_response(case["rid"],case["base_ids"]))
    full=len(case["request"])+len(L.pack_response(case["rid"],case["emitted"],actual))
    return g,received,ref,cleanref,dict(width=width,nonce_hex=nonce.hex(),total_wire_bytes=wire,
             ordinary_token_wire_bytes=ordinary,full_logit_wire_bytes=full,
             wire_ratio_vs_token_only=wire/ordinary,wire_reduction_vs_full=full/wire,
             frame_bytes=len(frame),challenge_bytes=len(q),worker_sketch_ms=wt,
             challenge_pack_ms=qt,geometry_setup_ms=gt,worker_frame_pack_ms=pt,requester_frame_unpack_ms=ut,
             requester_marked_sketch_ms=rt,requester_clean_sketch_ms=ct)


def choose_sparse(case,nonce,k,b):
    q=A.make_challenge(case["commit"],nonce,min(k,len(case["emitted"])),min(b,case["tree"].blocks))
    frame=A.open_frame(case["commit"],q,case["tree"])
    selected,opened=A.parse_openings(case["commit"],q,frame,case["root"],len(case["emitted"]),case["tree"].vocab,64)
    coords=np.concatenate([t*case["tree"].vocab+np.arange(j*64,min((j+1)*64,case["tree"].vocab))
                          for t,bs in selected.items() for j in bs])
    req=case["marked"].ravel()[coords]
    actual=case["actual"].ravel()[coords]
    np.testing.assert_array_equal(actual,np.concatenate([opened[(t,j)] for t,bs in selected.items() for j in bs]))
    return coords,metrics(actual,req),len(q)+len(frame),selected


def summary(rows):
    result={}
    for row in rows:
        for arm in row["widths"]:
            w=str(arm["width"])
            d=result.setdefault(w,{"honest_trials":0,"honest_accepted":0,"fault_groups":{},"input_attacks":{},"sparse_honest_accepted":0})
            d["honest_trials"]+=1;d["honest_accepted"]+=int(arm["honest"]["accepted"])
            d["sparse_honest_accepted"]+=int(row["sparse_honest"]["accepted"])
            for f in arm["output_faults"]:
                name=f'{f["count"]}:{f["amplitude"]}' if f["bit"] is None else f'mantissa_bit_{f["bit"]}'
                gr=d["fault_groups"].setdefault(name,{"trials":0,"sketch_detected":0,"sparse_hits":0,"sparse_detected":0,"combined_detected":0,"full_oracle_detected":0,
                    "eligible_clean_pairs":0,"paired_new_sketch_detection":0})
                gr["trials"]+=1
                gr["eligible_clean_pairs"]+=int(arm["honest"]["accepted"])
                gr["paired_new_sketch_detection"]+=int(arm["honest"]["accepted"] and f["sketch_detected"])
                for key in ("sketch_detected","sparse_hits","sparse_detected","combined_detected","full_oracle_detected"):
                    gr[key]+=int(f[key])
            for f in arm["input_attacks"]:
                g=d["input_attacks"].setdefault(f["attack"],{"trials":0,"detected":0})
                g["trials"]+=1;g["detected"]+=int(not f["accepted"])
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine",choices=("fixture","native"),default="fixture")
    p.add_argument("--device",choices=("cpu","cuda"),default="cpu")
    p.add_argument("--threads",type=int,default=4)
    p.add_argument("--calibration-jsonl",type=Path);p.add_argument("--prompts-jsonl",type=Path)
    p.add_argument("--max-calibration",type=int,default=4);p.add_argument("--max-prompts",type=int,default=2)
    p.add_argument("--max-new-tokens",type=int,default=12)
    p.add_argument("--relative",type=float,default=.001)
    p.add_argument("--widths",nargs="+",type=int,default=[16,64,256])
    p.add_argument("--counts",nargs="+",type=int,default=[1,4,16,64])
    p.add_argument("--amplitudes",nargs="+",type=float,default=[.0001,.001,.01,.1,1.])
    p.add_argument("--fault-repeats",type=int,default=8)
    p.add_argument("--margin",type=float,default=2.)
    p.add_argument("--floor",type=float,default=1e-7)
    p.add_argument("--audit-steps",type=int,default=3);p.add_argument("--audit-blocks",type=int,default=2)
    p.add_argument("--seed",type=int,default=20261219)
    p.add_argument("--output",type=Path)
    a=p.parse_args(argv)
    need(2<=a.max_calibration<=32 and 1<=a.max_prompts<=32 and 1<=a.max_new_tokens<=L.MAX_NEW
         and 1<=a.threads<=64 and 0<a.relative<=.1 and 1<=a.fault_repeats<=128
         and 1<=a.audit_steps<=a.max_new_tokens and 1<=a.audit_blocks<=32
         and 1<=a.margin<=10 and 0<a.floor<=1e-3 and len(set(a.widths))==len(a.widths)<=8
         and all(1<=w<=4096 for w in a.widths) and len(set(a.counts))==len(a.counts)<=8
         and all(1<=n<=1024 for n in a.counts) and len(set(a.amplitudes))==len(a.amplitudes)<=8
         and all(math.isfinite(x) and 0<x<=100 for x in a.amplitudes),"PARAMETERS")
    path=a.output or ROOT/f"run-{time.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"/"report.json"
    need(not path.exists(),"OUTPUT_EXISTS")
    report={"schema":"nanojev.njlv03a.fuzzy-latent-audit.v1","status":"RUNNING","production_admitted":False,
            "source_sha256":L.file_sha(__file__),"base_source_sha256":L.file_sha(A.__file__),
            "method":"PAIRED_CAUSAL_FUZZ_SIGNED_BUCKET_RESIDUAL_GEOMETRY",
            "binding_limit":"GLOBAL_SKETCH_NOT_CRYPTOGRAPHICALLY_BOUND_TO_MERKLE_LOGITS",
            "attack_scope":"CONTROLLED_FAULT_INJECTION_NOT_ADAPTIVE_BYZANTINE_PROOF",
            "engine":a.engine,"device":a.device,"threads":a.threads,"seed":a.seed,"max_new_tokens":a.max_new_tokens,
            "relative":a.relative,"widths":a.widths,"banks":BANKS,
            "calibration_margin":a.margin,"calibration_floor":a.floor,"calibration":[],"rows":[],
            "counts":a.counts,"amplitudes":a.amplitudes,"fault_repeats":a.fault_repeats,"audit_steps":a.audit_steps,"audit_blocks":a.audit_blocks}
    L.save(path,report);print("NJLV03A REPORT",path,flush=True)
    try:
        need(report["base_source_sha256"]==BASE_SHA and L.file_sha(L.__file__)==A.BASE_SHA,"BASE_SOURCE_DRIFT")
        need(a.engine!="fixture" or a.device=="cpu","FIXTURE_CPU_ONLY")
        cal=prompts(a.calibration_jsonl,CALIBRATION,a.max_calibration)
        hold=prompts(a.prompts_jsonl,HOLDOUT,a.max_prompts)
        hashes=lambda rows:{L.sha(r["prompt"].encode()) for r in rows}
        need(len(cal)>=2 and len(hashes(cal))==len(cal) and len(hashes(hold))==len(hold) and not hashes(cal)&hashes(hold),"HOLDOUT_OVERLAP")
        engine,load=L.timed(lambda:L.Fixture(a.seed) if a.engine=="fixture" else L.Native(a.device,a.threads))
        report.update(model=engine.identity,setup_ms=load)
        rawcal={str(w):[] for w in a.widths};fullcal=[];sparsecal=[]
        for row in cal:
            ph=L.sha(row["prompt"].encode());key=A.h(f"NJLV03A/cal/{a.seed}/{ph}".encode())
            print("NJLV03A CALIBRATE",row["id"],flush=True)
            c=model_case(engine,row["prompt"],key,a.relative,a.max_new_tokens)
            fullm=metrics(c["actual"],c["marked"]);fulln=metrics(c["clean_seq"],c["clean"])
            fullcal.extend([fullm,fulln])
            nc=secrets.token_bytes(32)
            coords,sm,_,_=choose_sparse(c,nc,a.audit_steps,a.audit_blocks)
            sn=metrics(c["clean_seq"].ravel()[coords],c["clean"].ravel()[coords])
            sparsecal.extend([sm,sn])
            record={"id":row["id"],"prompt_sha256":ph,"full_marked":fullm,"full_null":fulln,
                    "sparse_marked":sm,"sparse_null":sn,"widths":[]}
            for w in a.widths:
                nonce=secrets.token_bytes(32)
                g,observed,ref,base,wire=projection_case(c,w,nonce)
                m=metrics(observed,ref);n=metrics(g.project(c["clean_seq"]),base)
                rawcal[str(w)].extend([m,n])
                record["widths"].append(dict(width=w,nonce_hex=nonce.hex(),marked=m,null=n))
            report["calibration"].append(record);L.save(path,report)
        limits={w:envelope(m,a.margin,a.floor) for w,m in rawcal.items()}
        full_limit=envelope(fullcal,a.margin,a.floor);sparse_limit=envelope(sparsecal,a.margin,a.floor)
        frozen={"sketch":limits,"full_oracle":full_limit,"sparse":sparse_limit}
        report["frozen_thresholds"]=frozen;report["threshold_sha256"]=A.h(json.dumps(frozen,sort_keys=True).encode()).hex()
        L.save(path,report);print("NJLV03A FROZEN",report["threshold_sha256"],flush=True)
        for row in hold:
            ph=L.sha(row["prompt"].encode());key=A.h(f"NJLV03A/hold/{a.seed}/{ph}".encode())
            print("NJLV03A HOLDOUT",row["id"],flush=True)
            c=model_case(engine,row["prompt"],key,a.relative,a.max_new_tokens)
            actual,marked,clean=c["actual"],c["marked"],c["clean"]
            # Fix all I/O fault locations before drawing challenge nonces.
            rng=np.random.default_rng(int.from_bytes(key[:8],"little"))
            specs=list(fault_specs(actual.shape,a.counts,a.amplitudes,a.fault_repeats,rng))
            realized=[(count,amp,rep,bit,*realized_fault(actual,idx,sg,amp,bit)) for count,amp,rep,idx,sg,bit in specs]
            # Input-side causal interventions: one embedding or 8 embeddings,
            # plus omitted mark and alternative seed. Full model on same
            # claimed token history, not an affine propagation approximation.
            all_steps=list(range(len(actual)))
            wrong=L.expected_input(engine,"token32_seed",c["ids"],A.h(b"wrong"+key),a.relative)
            variants=[("unmodified_input",c["clean_seq"]),("wrong_seed",A.teacher_selected(engine,wrong,c["emitted"],all_steps))]
            for cnt in (1,8):
                x=c["marked_x"].copy();ij=rng.choice(x.size,size=cnt,replace=False)
                # Absolute gain relative to input embedding RMS.
                gain=.02*float(np.sqrt(np.mean(x.astype(np.float64)**2)))
                x.ravel()[ij]+=np.float32(gain)*rng.choice(np.array([-1.,1.],dtype=np.float32),size=cnt)
                variants.append((f"embedding_upset_{cnt}",A.teacher_selected(engine,x,c["emitted"],all_steps)))
            snonce=secrets.token_bytes(32)
            (coords,_,sbytes,selection),sparse_ms=L.timed(lambda:choose_sparse(c,snonce,a.audit_steps,a.audit_blocks))
            sparse_actual=actual.ravel()[coords].astype(np.float64)
            sparse_ref=marked.ravel()[coords].astype(np.float64)
            sparse_pos={int(j):i for i,j in enumerate(coords)}
            sparse_honest=score(sparse_actual,sparse_ref,sparse_limit)
            out={"id":row["id"],"prompt_sha256":ph,"prompt_tokens":len(c["ids"]),"steps":len(actual),
                 "completion_exact_match":bool(np.array_equal(c["base_ids"],c["emitted"])),
                 "greedy_reference_match":bool(np.array_equal(np.argmax(marked,axis=1),c["emitted"])),
                 "timings_ms":c["timings"],"sparse_honest":sparse_honest,"sparse_selection":selection,
                 "sparse_nonce_hex":snonce.hex(),"sparse_additional_wire_bytes":sbytes,
                 "sparse_audit_in_process_ms":sparse_ms,
                 "full_oracle_honest":score(actual,marked,full_limit),"widths":[]}
            # Full oracle uses all coordinates only as an offline comparator.
            # Precompute residual max/RMS after sparse replacements exactly.
            error=(actual.astype(np.float64)-marked.astype(np.float64)).ravel()
            base_sq=float(error@error);ordered=np.argsort(-np.abs(error))
            fixed=[]
            for count,amp,rep,bit,st,co,d in realized:
                flat=st*actual.shape[1]+co
                idxset=set(flat.tolist());other=next((abs(error[i]) for i in ordered if i not in idxset),0.)
                old=error[flat];new=old+d
                fm=max(float(other),float(np.max(np.abs(new))))
                fr=math.sqrt(max(0.,base_sq+float(new@new-old@old))/error.size)
                full_detected=fm>full_limit["max"] or fr>full_limit["rms"]
                changed=sparse_actual.copy();hits=0
                for ix,delta in zip(flat,d):
                    if int(ix) in sparse_pos:
                        changed[sparse_pos[int(ix)]]+=delta;hits+=int(delta!=0)
                sparse_detected=not score(changed,sparse_ref,sparse_limit)["accepted"]
                fixed.append((count,amp,rep,bit,st,co,d,hits,sparse_detected,full_detected))
            for w in a.widths:
                nonce=secrets.token_bytes(32)
                g,observed,ref,base,wire=projection_case(c,w,nonce)
                (honest,extraction,expected_extraction),comp_ms=L.timed(lambda:(score(observed,ref,limits[str(w)]),metrics(observed,base),metrics(ref,base)))
                tm=c["timings"]
                worker_ms=sum(v for k,v in tm.items() if k.startswith("worker_"))+wire["geometry_setup_ms"]+wire["worker_sketch_ms"]+wire["worker_frame_pack_ms"]
                verify_marked_ms=tm["requester_marked_input_ms"]+tm["requester_marked_batch_ms"]+tm["requester_commit_parse_ms"]+wire["geometry_setup_ms"]+wire["challenge_pack_ms"]+wire["requester_frame_unpack_ms"]+wire["requester_marked_sketch_ms"]
                verify_clean_ms=tm["requester_clean_input_ms"]+tm["requester_clean_batch_ms"]+wire["requester_clean_sketch_ms"]
                arm=dict(**wire,honest=honest,transformed_watermark=extraction,expected_watermark=expected_extraction,
                         watermark_geometry=watermark_geometry(observed,ref,base),
                         worker_compute_ms=worker_ms,requester_marked_verify_ms=verify_marked_ms,
                         requester_clean_extraction_ms=verify_clean_ms,requester_total_reference_ms=verify_marked_ms+verify_clean_ms,
                         requester_fuzzy_compare_extract_ms=comp_ms,
                         requester_total_ms=verify_marked_ms+verify_clean_ms+comp_ms,
                         sketch_plus_sparse_wire_bytes=wire["total_wire_bytes"]+sbytes,
                         output_faults=[],input_attacks=[])
                for count,amp,rep,bit,st,co,d,hits,sd,fd in fixed:
                    altered=g.update(observed,st,co,d)
                    # Exact full projection check on the first injection in
                    # each width, not just the analytic update shortcut.
                    if not arm["output_faults"]:
                        changed=actual.copy();changed[st,co]=(changed[st,co].astype(np.float64)+d).astype(np.float32)
                        np.testing.assert_allclose(altered,g.project(changed),atol=1e-11,rtol=1e-11)
                    v=score(altered,ref,limits[str(w)])
                    det=not v["accepted"]
                    arm["output_faults"].append(dict(count=count,amplitude=amp,rep=rep,bit=bit,
                        actual_changed=int(np.count_nonzero(d)),max_realized_abs_delta=float(np.max(np.abs(d))),
                        fuzzy_score=v["fuzzy_score"],watermark_geometry=watermark_geometry(altered,ref,base),
                        sketch_detected=det,sparse_hits=bool(hits),
                        sparse_detected=sd,combined_detected=det or sd,full_oracle_detected=bool(fd)))
                for name,logits in variants:
                    projected=g.project(logits)
                    v=score(projected,ref,limits[str(w)])
                    arm["input_attacks"].append(dict(attack=name,watermark_geometry=watermark_geometry(projected,ref,base),**v))
                # Token-only lies are caught by full-head greedy comparison;
                # this is distinct from a logit-only upset.
                changed_ids=c["emitted"].copy();changed_ids[0]=(int(changed_ids[0])+1)%engine.vocab
                arm["input_attacks"].append(dict(attack="changed_completion_token",accepted=bool(np.array_equal(np.argmax(marked,axis=1),changed_ids))))
                out["widths"].append(arm)
                print("NJLV03A WIDTH",w,"honest",honest["accepted"],"wire",wire["total_wire_bytes"],
                      "single_0.001",sum(f["sketch_detected"] for f in arm["output_faults"] if f["count"]==1 and f["amplitude"]==.001 and f["bit"] is None),
                      flush=True)
            report["rows"].append(out);L.save(path,report)
        report["summary"]=summary(report["rows"])
        ok=all(r["greedy_reference_match"] and r["sparse_honest"]["accepted"] and all(w["honest"]["accepted"] for w in r["widths"]) for r in report["rows"])
        report["status"]="MEASURED_RESEARCH_ONLY" if ok else "HONEST_REFERENCE_MISMATCH"
    except Exception as exc:report.update(status="BLOCKED_OR_FAILED",error=f"{type(exc).__name__}: {exc}")
    L.save(path,report);print("NJLV03A",report["status"],"REPORT",path,report.get("error",""),flush=True)
    return 0 if report["status"]=="MEASURED_RESEARCH_ONLY" else 2

if __name__=="__main__":raise SystemExit(main())
