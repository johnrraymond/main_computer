"""NJLV05: requester-only extraction on pinned native Qwen3-0.6B.

Only dense marked embeddings, committed token IDs, and raw full-vocabulary
evidence travel across the simulated wire. The worker never receives either
private key, the clean input, a reference fingerprint, or an extraction map.
Full independent references are intentionally retained as the research
baseline; this is not succinct proof or a measure of attack cost.
"""
from __future__ import annotations
import argparse
import json
import secrets
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from tools import nanojev_fuzzy_latent_audit as F
A,L=F.A,F.L
ROOT=L.ROOT/"runtime/reports/nanojev-latent/NJLV05"
WIDTH=4096
BLOCK=64
F_SHA="6b72bfcc2b5f1d565bd1b4e473666ff582888066074835a56d9dbf440ec0411f"


def need(ok,why):
    if not ok:raise ValueError(why)


@dataclass(frozen=True)
class PrivateRequest:
    request:bytes
    rid:bytes
    prompt_ids:np.ndarray
    clean:np.ndarray
    marked:np.ndarray
    relative:float
    timings:dict


@dataclass(frozen=True)
class Evidence:
    commit:bytes
    response:bytes
    timings:dict


def requester_prepare(engine,prompt,relative):
    # A fresh independent encoding key is consumed locally and is not stored
    # in the request, returned object, report, or worker arguments.
    tm={}
    ids,tm["tokenize_ms"]=L.timed(lambda:engine.tokenize(prompt))
    need(0<len(ids)<=256,"PROMPT_LENGTH")
    x,tm["lookup_ms"]=L.timed(lambda:engine.lookup(ids))
    key=secrets.token_bytes(32);rid=secrets.token_bytes(16)
    marked,tm["mark_ms"]=L.timed(lambda:L.perturb(x,key,relative))
    wire,tm["pack_ms"]=L.timed(lambda:L.pack_request("dense_fp32",ids,engine.width,rid,marked))
    return PrivateRequest(wire,rid,ids,x,marked,relative,tm)


def worker_generate(engine,request,budget):
    """The simulated untrusted worker sees only the dense input and budget.

    A single transcript and raw evidence are returned. No projector,
    fingerprint, verifier reference, clean prompt, or secret is supplied.
    """
    tm={}
    parsed,tm["worker_unpack_ms"]=L.timed(lambda:L.unpack_request(request,engine.width,engine.vocab))
    mode,rid,x,key,relative=parsed
    need(mode=="dense_fp32" and key is None and relative==0.,"DENSE_ONLY")
    (ids,logits,_),tm["worker_model_ms"]=L.timed(lambda:engine.run(x,budget))
    tree,tm["worker_merkle_ms"]=L.timed(lambda:A.Tree(logits,BLOCK))
    commit,tm["worker_commit_pack_ms"]=L.timed(lambda:A.commit_frame(rid,request,ids,tree))
    response,tm["worker_response_pack_ms"]=L.timed(lambda:L.pack_response(rid,ids,logits))
    return Evidence(commit,response,tm)


def open_evidence(private,evidence,vocab,budget,eos):
    """Bind the exact returned tokens and full raw logits before extraction."""
    ids,root=A.parse_commit(evidence.commit,private.rid,private.request,vocab,budget,BLOCK)
    delivered,raw=L.unpack_response(evidence.response,private.rid,vocab,budget)
    need(np.array_equal(ids,delivered),"COMPLETION_COMMITMENT_MISMATCH")
    need(A.termination_ok(ids,eos,budget),"TERMINATION")
    rebuilt=A.Tree(raw,BLOCK)
    need(secrets.compare_digest(rebuilt.root,root),"LOGIT_COMMITMENT_MISMATCH")
    return ids,raw


def reference(engine,private,ids,clean_control=False):
    tm={};steps=list(range(len(ids)))
    marked,tm["requester_marked_reference_ms"]=L.timed(lambda:A.teacher_selected(engine,private.marked,ids,steps))
    clean,tm["requester_clean_reference_ms"]=L.timed(lambda:A.teacher_selected(engine,private.clean,ids,steps))
    clean_seq=None
    if clean_control:
        (_,clean_seq,_),tm["calibration_clean_sequential_ms"]=L.timed(lambda:engine.run(private.clean,len(ids),ids))
    return marked,clean,clean_seq,tm


def private_extract(actual,marked,clean):
    """Fresh secret projection only on requester. No projection challenge."""
    geometry=F.Geometry(actual.shape[1],WIDTH,secrets.token_bytes(32))
    got=geometry.project(actual)
    expected=geometry.project(marked)
    base=geometry.project(clean)
    return geometry,got,expected,base


def calibrate(engine,rows,a,path,report):
    full=[];sketch=[]
    for row in rows:
        print("NJLV05 CALIBRATE",row["id"],flush=True)
        p=requester_prepare(engine,row["prompt"],a.relative)
        e=worker_generate(engine,p.request,a.max_new_tokens)
        ids,actual=open_evidence(p,e,engine.vocab,a.max_new_tokens,engine.eos)
        marked,clean,clean_seq,tm=reference(engine,p,ids,clean_control=True)
        g,got,expected,base=private_extract(actual,marked,clean)
        rm=F.metrics(actual,marked);rn=F.metrics(clean_seq,clean)
        sm=F.metrics(got,expected);sn=F.metrics(g.project(clean_seq),base)
        full.extend((rm,rn));sketch.extend((sm,sn))
        report["calibration"].append({"id":row["id"],"prompt_sha256":L.sha(row["prompt"].encode()),
            "full_marked":rm,"full_null":rn,"sketch_marked":sm,"sketch_null":sn,
            "reference_ms":tm,"greedy_agreement":bool(np.array_equal(np.argmax(marked,axis=1),ids))})
        L.save(path,report)
    return {"full":F.envelope(full,a.margin,a.floor),"sketch":F.envelope(sketch,a.margin,a.floor)}


def verify(engine,p,e,budget,limits,include_text=False):
    """Consume only committed wire evidence and independently recompute the
    full model along the *delivered* trajectory. No worker sketch accepted."""
    (ids,actual),binding_ms=L.timed(lambda:open_evidence(p,e,engine.vocab,budget,engine.eos))
    marked,clean,_,tm=reference(engine,p,ids)
    (_,got,expected,base),projection_ms=L.timed(lambda:private_extract(actual,marked,clean))
    t=time.perf_counter_ns()
    full=F.score(actual,marked,limits["full"])
    fuzzy=F.score(got,expected,limits["sketch"])
    actual_mark=got-base;expected_mark=expected-base
    null=F.score(base,expected,limits["sketch"])
    geometry=F.watermark_geometry(got,expected,base)
    worker_greedy=np.argmax(actual,axis=1)==ids
    independent_greedy=np.argmax(marked,axis=1)==ids
    accepted=bool(full["accepted"] and fuzzy["accepted"] and worker_greedy.all() and independent_greedy.all())
    comp_ms=(time.perf_counter_ns()-t)/1e6
    # This optional clean independent greedy generation is a legibility
    # preservation control, not part of online verifier cost.
    (base_ids,_,_),baseline_ms=L.timed(lambda:engine.run(p.clean,budget))
    ordinary=len(L.pack_request("token32",p.prompt_ids,engine.width,p.rid))+len(L.pack_response(p.rid,base_ids))
    wire=len(p.request)+len(e.commit)+len(e.response)
    rt=sum(p.timings.values())+binding_ms+sum(tm.values())+projection_ms+comp_ms
    result={"accepted_full_reference":accepted,
        "watermark_distinguishable_from_clean":not null["accepted"],
        "watermark_qualified":bool(accepted and not null["accepted"]),
        "fingerprint_origin":"REQUESTER_ONLY_PRIVATE_PROJECTION_AFTER_COMMITMENT",
        "worker_fingerprint_bytes":0,"private_keys_transmitted":0,
        "transcript_bound_to_full_raw_evidence":True,
        "worker_raw_greedy_all_match":bool(worker_greedy.all()),
        "independent_greedy_all_match":bool(independent_greedy.all()),
        "independent_greedy_steps":int(np.count_nonzero(independent_greedy)),
        "steps":len(ids),"vocab":engine.vocab,"prompt_tokens":len(p.prompt_ids),
        "same_completion_tokens_as_clean":bool(np.array_equal(ids,base_ids)),
        "full_score":full,"private_fuzzy_score":fuzzy,"clean_null_score":null,
        "transformed_fingerprint_sha256":L.sha(actual_mark.astype("<f8").tobytes()),
        "reference_fingerprint_sha256":L.sha(expected_mark.astype("<f8").tobytes()),
        "transformed_fingerprint_rms":float(np.sqrt(np.mean(actual_mark**2))),
        "reference_fingerprint_rms":float(np.sqrt(np.mean(expected_mark**2))),
        "watermark_geometry":geometry,
        "request_sha256":L.sha(p.request),"commit_sha256":L.sha(e.commit),"response_sha256":L.sha(e.response),
        "request_bytes":len(p.request),"commit_bytes":len(e.commit),"raw_response_bytes":len(e.response),
        "total_wire_bytes":wire,"ordinary_token_wire_bytes":ordinary,"wire_ratio_vs_ordinary":wire/ordinary,
        "requester_timings_ms":dict(p.timings,bind_full_evidence_ms=binding_ms,**tm,
            private_projection_ms=projection_ms,compare_ms=comp_ms),
        "worker_timings_ms":e.timings,"requester_total_ms":rt,"worker_total_ms":sum(e.timings.values()),
        "clean_generation_control_ms":baseline_ms}
    # No independently authored worker text is accepted. Render only the
    # validated token sequence locally and only after the full reference gate.
    if include_text and not isinstance(engine,L.Fixture):
        result["verified_completion"]=engine.text(ids) if result["watermark_qualified"] else None
        result["clean_completion_control"]=engine.text(base_ids)
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine",choices=("native","fixture"),default="native")
    p.add_argument("--device",choices=("cpu","cuda"),default="cpu")
    p.add_argument("--threads",type=int,default=4)
    p.add_argument("--calibration-jsonl",type=Path);p.add_argument("--prompts-jsonl",type=Path)
    p.add_argument("--max-calibration",type=int,default=2);p.add_argument("--max-prompts",type=int,default=2)
    p.add_argument("--max-new-tokens",type=int,default=12);p.add_argument("--relative",type=float,default=.001)
    p.add_argument("--margin",type=float,default=2.);p.add_argument("--floor",type=float,default=1e-7)
    p.add_argument("--seed",type=int,default=20261219);p.add_argument("--include-text",action="store_true")
    p.add_argument("--output",type=Path)
    a=p.parse_args(argv)
    need(2<=a.max_calibration<=32 and 1<=a.max_prompts<=100 and 1<=a.max_new_tokens<=L.MAX_NEW
         and 1<=a.threads<=64 and 0<a.relative<=.1 and 1<=a.margin<=10 and 0<a.floor<=1e-3,"BOUNDS")
    need(a.engine!="fixture" or a.device=="cpu","FIXTURE_CPU_ONLY")
    path=a.output or ROOT/f"run-{time.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"/"report.json"
    need(not path.exists(),"REPORT_EXISTS")
    report={"schema":"nanojev.njlv05.requester-private-full-evidence.v1","status":"RUNNING","production_admitted":False,
        "security_qualified":False,"execution_proof":False,"economic_hardness_measured":False,
        "engine":a.engine,"device":a.device,"threads":a.threads,"seed":a.seed,"relative":a.relative,
        "max_new_tokens":a.max_new_tokens,"width":WIDTH,"banks":F.BANKS,"margin":a.margin,"floor":a.floor,
        "wire_scope":"ACTUAL_IN_PROCESS_DENSE_FP32_AND_FULL_LOGITS_NO_TRANSPORT_OR_AUTHENTICATION",
        "request_contains_seed":False,"worker_supplies_fingerprint":False,
        "verification_scope":"FULL_REFERENCE_GREEDY_AND_PRIVATE_DIFFERENTIAL_RESEARCH_ONLY",
        "source_sha256":L.file_sha(__file__),"prior_sources":{"fuzzy":L.file_sha(F.__file__),
            "sparse":L.file_sha(A.__file__),"native":L.file_sha(L.__file__)},
        "calibration":[],"rows":[]}
    L.save(path,report);print("NJLV05 REPORT",path,flush=True)
    try:
        need(report["prior_sources"]=={"fuzzy":F_SHA,"sparse":F.BASE_SHA,"native":A.BASE_SHA},"BASE_SOURCE_DRIFT")
        cal=F.prompts(a.calibration_jsonl,F.CALIBRATION,a.max_calibration)
        hold=F.prompts(a.prompts_jsonl,F.HOLDOUT,a.max_prompts)
        if a.calibration_jsonl is None:cal=[dict(r,id="cal-"+r["id"]) for r in cal]
        if a.prompts_jsonl is None:hold=[dict(r,id="hold-"+r["id"]) for r in hold]
        hashes=lambda rs:{L.sha(r["prompt"].encode()) for r in rs}
        need(len(cal)==a.max_calibration and len(hold)==a.max_prompts and len(hashes(cal))==len(cal)
             and len(hashes(hold))==len(hold) and not hashes(cal)&hashes(hold),"HOLDOUT_OVERLAP_OR_COUNT")
        engine,load=L.timed(lambda:L.Fixture(a.seed) if a.engine=="fixture" else L.Native(a.device,a.threads))
        report.update(model=engine.identity,setup_ms=load);L.save(path,report)
        limits=calibrate(engine,cal,a,path,report)
        report["frozen_thresholds"]=limits;report["threshold_sha256"]=L.digest(limits);L.save(path,report)
        for row in hold:
            print("NJLV05 HOLDOUT",row["id"],flush=True)
            private=requester_prepare(engine,row["prompt"],a.relative)
            evidence=worker_generate(engine,private.request,a.max_new_tokens)
            result=verify(engine,private,evidence,a.max_new_tokens,limits,a.include_text)
            result.update(id=row["id"],prompt_sha256=L.sha(row["prompt"].encode()))
            report["rows"].append(result);L.save(path,report)
            print("NJLV05 RESULT",row["id"],"accepted",result["accepted_full_reference"],
                "watermark",result["watermark_qualified"],"wire",result["total_wire_bytes"],flush=True)
        qualified=all(r["watermark_qualified"] for r in report["rows"])
        report["status"]=("MEASURED_RESEARCH_ONLY" if a.engine=="native" else "FIXTURE_ONLY") if qualified else "REFERENCE_OR_WATERMARK_MISMATCH"
    except Exception as exc:report.update(status="BLOCKED_OR_FAILED",error=f"{type(exc).__name__}: {exc}")
    L.save(path,report);print("NJLV05",report["status"],"REPORT",path,report.get("error",""),flush=True)
    return 0 if report["status"] in ("MEASURED_RESEARCH_ONLY","FIXTURE_ONLY") else 2


if __name__=="__main__":raise SystemExit(main())
