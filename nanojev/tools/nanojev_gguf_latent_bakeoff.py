"""NJLV04G: fixed-width full-model GGUF watermark and random fault bakeoff."""
from __future__ import annotations
import argparse
import json
import math
import secrets
import time
import uuid
from pathlib import Path

import numpy as np
from tools import nanojev_fuzzy_latent_audit as F
from tools import nanojev_gguf_latent_engine as G
A,L=F.A,F.L
ROOT=L.ROOT/"runtime/reports/nanojev-latent/NJLV04G"
DECK=Path(__file__).resolve().parents[1]/"fixtures/njlv04_holdout.jsonl"
WIDTH=4096
F_SHA="6b72bfcc2b5f1d565bd1b4e473666ff582888066074835a56d9dbf440ec0411f"


def need(ok,why):
    if not ok:raise ValueError(why)


def case(engine,prompt,key,a):
    if isinstance(engine,L.Fixture):return F.model_case(engine,prompt,key,a.relative,a.max_new_tokens)
    return G.model_case(engine,prompt,key,a.relative,a.max_new_tokens)


def selected(engine,x,ids):
    st=list(range(len(ids)))
    if isinstance(engine,L.Fixture):return A.teacher_selected(engine,x,ids,st)
    return engine.teacher_selected(x,ids,st)


def calibrate(engine,rows,a,report,path):
    sk=[];full=[];sparse=[]
    for row in rows:
        ph=L.sha(row["prompt"].encode());key=A.h(f"NJLV04G/cal/{a.seed}/{ph}".encode())
        print("NJLV04G CALIBRATE",row["id"],flush=True)
        c=case(engine,row["prompt"],key,a)
        m=F.metrics(c["actual"],c["marked"]);n=F.metrics(c["clean_seq"],c["clean"])
        full.extend([m,n])
        coords,sm,_,_=F.choose_sparse(c,secrets.token_bytes(32),a.audit_steps,a.audit_blocks)
        sn=F.metrics(c["clean_seq"].ravel()[coords],c["clean"].ravel()[coords])
        sparse.extend([sm,sn])
        nonce=secrets.token_bytes(32)
        g,obs,ref,base,_=F.projection_case(c,WIDTH,nonce)
        mm=F.metrics(obs,ref);nn=F.metrics(g.project(c["clean_seq"]),base);sk.extend([mm,nn])
        report["calibration"].append({"id":row["id"],"prompt_sha256":ph,
            "full_marked":m,"full_null":n,"sparse_marked":sm,"sparse_null":sn,
            "sketch_marked":mm,"sketch_null":nn,"nonce":nonce.hex()})
        L.save(path,report)
    return {k:F.envelope(v,a.margin,a.floor) for k,v in (("sketch",sk),("full",full),("sparse",sparse))}


def evaluate(engine,prompt,key,a,limits):
    c=case(engine,prompt,key,a)
    actual,marked,clean=c["actual"],c["marked"],c["clean"]
    # Fix random laboratory interventions independently of projection challenges.
    rng=np.random.default_rng(int.from_bytes(key[:8],"little"))
    specs=list(F.fault_specs(actual.shape,a.counts,a.amplitudes,a.fault_repeats,rng))
    realized=[(cnt,amp,rep,bit,*F.realized_fault(actual,ix,sg,amp,bit)) for cnt,amp,rep,ix,sg,bit in specs]
    controls=[("unmarked_input",c["clean_seq"])]
    for cnt in (1,8):
        x=c["marked_x"].copy();ix=rng.choice(x.size,size=cnt,replace=False)
        gain=.02*float(np.sqrt(np.mean(x.astype(np.float64)**2)))
        x.ravel()[ix]+=np.float32(gain)*rng.choice(np.array([-1.,1.],np.float32),size=cnt)
        controls.append((f"embedding_upset_{cnt}",selected(engine,x,c["emitted"])))
    # Measure the exact full-output reference once for each controlled fault.
    error=(actual.astype(np.float64)-marked.astype(np.float64)).ravel()
    base_sq=float(error@error);ordered=np.argsort(-np.abs(error));fixed=[]
    for cnt,amp,rep,bit,st,co,d in realized:
        flat=st*actual.shape[1]+co;ixset=set(flat.tolist())
        other=next((abs(error[i]) for i in ordered if i not in ixset),0.)
        old=error[flat];new=old+d
        fm=max(float(other),float(np.max(np.abs(new))))
        fr=math.sqrt(max(0.,base_sq+float(new@new-old@old))/error.size)
        fd=fm>limits["full"]["max"] or fr>limits["full"]["rms"]
        fixed.append((cnt,amp,rep,bit,st,co,d,flat,fd))
    out={"prompt_tokens":len(c["ids"]),"steps":len(actual),"vocab":actual.shape[1],
         "completion_exact_match":bool(np.array_equal(c["base_ids"],c["emitted"])),
         "greedy_reference_match":bool(np.array_equal(np.argmax(marked,axis=1),c["emitted"])),
         "full_honest":F.score(actual,marked,limits["full"]),
         "timings_ms":c["timings"],"rounds":[]}
    if a.include_text and not isinstance(engine,L.Fixture):
        out.update(marked_text=engine.text(c["emitted"]),clean_text=engine.text(c["base_ids"]))
    for i in range(a.challenge_repeats):
        nonce=secrets.token_bytes(32);snonce=secrets.token_bytes(32)
        g,obs,ref,base,wire=F.projection_case(c,WIDTH,nonce)
        (coords,_,sbytes,_),sparse_ms=L.timed(lambda:F.choose_sparse(c,snonce,a.audit_steps,a.audit_blocks))
        sa=actual.ravel()[coords].astype(np.float64);sr=marked.ravel()[coords].astype(np.float64)
        sidx={int(x):j for j,x in enumerate(coords)}
        sh=F.score(sa,sr,limits["sparse"]);h=F.score(obs,ref,limits["sketch"])
        extracted=obs-base;expected=ref-base
        geometry=F.watermark_geometry(obs,ref,base)
        r={"repeat":i,"sparse_nonce":snonce.hex(),"honest":h,"sparse_honest":sh,
            "combined_honest":bool(h["accepted"] and sh["accepted"] and out["greedy_reference_match"]),
            "watermark_geometry":geometry,"transformed_watermark":F.metrics(obs,base),
            "expected_watermark":F.metrics(ref,base),
            "transformed_watermark_sha256":L.sha(extracted.astype("<f8").tobytes()),
            "expected_watermark_sha256":L.sha(expected.astype("<f8").tobytes()),
            "wire":dict(wire,sparse_additional_wire_bytes=sbytes,combined_wire_bytes=wire["total_wire_bytes"]+sbytes),
            "sparse_audit_in_process_ms":sparse_ms,"output_faults":[],"input_controls":[]}
        tm=c["timings"]
        r["worker_compute_ms"]=sum(v for k,v in tm.items() if k.startswith("worker_"))+wire["geometry_setup_ms"]+wire["worker_sketch_ms"]+wire["worker_frame_pack_ms"]
        r["requester_marked_reference_ms"]=tm["requester_marked_input_ms"]+tm["requester_marked_batch_ms"]+tm["requester_commit_parse_ms"]+wire["geometry_setup_ms"]+wire["requester_marked_sketch_ms"]+wire["requester_frame_unpack_ms"]+wire["challenge_pack_ms"]
        r["requester_clean_reference_ms"]=tm["requester_clean_input_ms"]+tm["requester_clean_batch_ms"]+wire["requester_clean_sketch_ms"]
        for cnt,amp,rep,bit,st,co,d,flat,fd in fixed:
            changed=g.update(obs,st,co,d)
            if not r["output_faults"]:
                exact=actual.copy();exact[st,co]=(exact[st,co].astype(np.float64)+d).astype(np.float32)
                np.testing.assert_allclose(changed,g.project(exact),atol=1e-11,rtol=1e-11)
            s=sa.copy()
            for ix,delta in zip(flat,d):
                if int(ix) in sidx:s[sidx[int(ix)]]+=delta
            f=F.score(changed,ref,limits["sketch"]);sf=F.score(s,sr,limits["sparse"])
            r["output_faults"].append({"count":cnt,"amplitude":amp,"rep":rep,"bit":bit,
                "actual_changed":int(np.count_nonzero(d)),"max_realized_abs_delta":float(np.max(np.abs(d))),
                "sketch_detected":not f["accepted"],"sparse_detected":not sf["accepted"],
                "combined_detected":not(f["accepted"] and sf["accepted"]),"full_detected":bool(fd),
                "fuzzy_score":f["fuzzy_score"]})
        for name,y in controls:
            v=F.score(g.project(y),ref,limits["sketch"])
            r["input_controls"].append(dict(name=name,**v))
        out["rounds"].append(r)
    return out


def summarize(rows):
    results={}
    for row in rows:
        for r in row["rounds"]:
            for f in r["output_faults"]:
                key=f'{f["count"]}/{f["amplitude"]}/bit={f["bit"]}'
                d=results.setdefault(key,{"trials":0,"honest_eligible":0,"sketch_detected":0,
                    "sparse_detected":0,"combined_detected":0,"full_detected":0})
                d["trials"]+=1
                if r["combined_honest"]:
                    d["honest_eligible"]+=1
                    for k in ("sketch_detected","sparse_detected","combined_detected","full_detected"):d[k]+=int(f[k])
    for d in results.values():
        n=d["honest_eligible"];d["observed_combined_miss_fraction"]=(1-d["combined_detected"]/n) if n else None
    return results


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine",choices=("gguf","fixture"),default="gguf")
    p.add_argument("--device",choices=("cpu","cuda"),default="cpu")
    p.add_argument("--threads",type=int,default=4)
    p.add_argument("--ollama-model",default=G.DEFAULT_MODEL)
    p.add_argument("--ollama-models-root",type=Path);p.add_argument("--gguf-path",type=Path)
    p.add_argument("--gguf-gpu-layers",type=int,default=0);p.add_argument("--gguf-context",type=int,default=512)
    p.add_argument("--gguf-prompt-format",choices=("gguf-chat","raw"),default="gguf-chat")
    p.add_argument("--gguf-probe-only",action="store_true")
    p.add_argument("--gguf-parity-max",type=float,default=.001);p.add_argument("--gguf-parity-rms",type=float,default=.0001)
    p.add_argument("--calibration-jsonl",type=Path);p.add_argument("--prompts-jsonl",type=Path)
    p.add_argument("--max-calibration",type=int,default=2);p.add_argument("--max-prompts",type=int,default=1)
    p.add_argument("--max-new-tokens",type=int,default=12);p.add_argument("--relative",type=float,default=.001)
    p.add_argument("--challenge-repeats",type=int,default=4);p.add_argument("--fault-repeats",type=int,default=4)
    p.add_argument("--counts",nargs="+",type=int,default=[1,4,16,64])
    p.add_argument("--amplitudes",nargs="+",type=float,default=[.0001,.001,.01,.1,1.])
    p.add_argument("--audit-steps",type=int,default=3);p.add_argument("--audit-blocks",type=int,default=2)
    p.add_argument("--margin",type=float,default=2.);p.add_argument("--floor",type=float,default=1e-7)
    p.add_argument("--seed",type=int,default=20261219);p.add_argument("--output",type=Path)
    p.add_argument("--include-text",action="store_true")
    a=p.parse_args(argv)
    need(2<=a.max_calibration<=4 and 1<=a.max_prompts<=100 and 1<=a.max_new_tokens<=L.MAX_NEW
         and 1<=a.threads<=64 and 0<a.relative<=.1 and 1<=a.challenge_repeats<=128
         and 1<=a.fault_repeats<=32 and 1<=a.audit_steps<=a.max_new_tokens and 1<=a.audit_blocks<=32
         and 1<=a.margin<=10 and 0<a.floor<=1e-3 and len(a.counts)<=8 and len(a.amplitudes)<=8
         and all(1<=j<=1024 for j in a.counts) and all(0<j<=10 for j in a.amplitudes)
         and 256+a.max_new_tokens<=a.gguf_context<=4096 and 0<=a.gguf_gpu_layers<=999
         and 0<a.gguf_parity_max<=.01 and 0<a.gguf_parity_rms<=a.gguf_parity_max,"PARAMETERS")
    need(a.engine!="fixture" or (a.device=="cpu" and not a.gguf_probe_only),"FIXTURE_POLICY")
    path=a.output or ROOT/f"run-{time.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"/"report.json"
    need(not path.exists(),"REPORT_EXISTS")
    report={"schema":"nanojev.njlv04g.gguf-fixed-width-bakeoff.v1","status":"RUNNING","stage":"configuration",
        "production_admitted":False,"security_qualified":False,"engine":a.engine,"device":a.device,
        "scope":"FULL_MODEL_WATERMARK_AND_RANDOM_CONTROLLED_FAULTS_NOT_PROOF",
        "native_layer_hooks":"UNAVAILABLE_NOT_SUBSTITUTED","privileged_fingerprint_grant":False,
        "economic_hardness_measured":False,"random_fault_trials_not_adversarial_success_probabilities":True,
        "width":WIDTH,"banks":F.BANKS,"relative":a.relative,"seed":a.seed,"threads":a.threads,
        "challenge_repeats":a.challenge_repeats,"fault_repeats":a.fault_repeats,"counts":a.counts,"amplitudes":a.amplitudes,
        "max_new_tokens":a.max_new_tokens,"audit_steps":a.audit_steps,"audit_blocks":a.audit_blocks,
        "margin":a.margin,"floor":a.floor,"parity_limits":{"max":a.gguf_parity_max,"rms":a.gguf_parity_rms},
        "ollama_model_requested":a.ollama_model,"source_sha256":L.file_sha(__file__),
        "adapter_sha256":L.file_sha(G.__file__),"fuzzy_sha256":L.file_sha(F.__file__),
        "sparse_sha256":L.file_sha(A.__file__),"native_sha256":L.file_sha(L.__file__),
        "calibration":[],"parity_controls":[],"rows":[]}
    L.save(path,report);print("NJLV04G REPORT",path,flush=True)
    engine=None;original_cap=L.MAX_VOCAB
    try:
        need(report["fuzzy_sha256"]==F_SHA and report["sparse_sha256"]==F.BASE_SHA and report["native_sha256"]==A.BASE_SHA,"BASE_SOURCE_DRIFT")
        cal=F.prompts(a.calibration_jsonl,F.CALIBRATION,a.max_calibration)
        hold=F.prompts(a.prompts_jsonl or DECK,(),a.max_prompts)
        hashes=lambda rs:{L.sha(r["prompt"].encode()) for r in rs}
        need(len(cal)==a.max_calibration and len(hold)==a.max_prompts and len(hashes(cal))==len(cal)
             and len(hashes(hold))==len(hold) and not hashes(cal)&hashes(hold),"HOLDOUT_OVERLAP_OR_COUNT")
        report["holdout_file_sha256"]=L.file_sha(a.prompts_jsonl or DECK)
        report["stage"]="model_load";L.save(path,report)
        def identity(info):
            report["model"]=dict(info);L.save(path,report)
        engine,ms=L.timed(lambda:L.Fixture(a.seed) if a.engine=="fixture" else G.GGUFNative(a,identity))
        report.update(model=engine.identity,setup_ms=ms)
        L.MAX_VOCAB=max(original_cap,engine.vocab)
        report.update(original_vocab_cap=original_cap,effective_vocab_cap=L.MAX_VOCAB)
        if a.engine=="gguf":
            report["stage"]="parity";L.save(path,report)
            for row in cal[:2]:
                parity=engine.parity(row["prompt"],a.relative,a.gguf_parity_max,a.gguf_parity_rms)
                report["parity_controls"].append(dict(id=row["id"],**parity));L.save(path,report)
                print("NJLV04G PARITY",row["id"],parity["accepted"],"null",parity["null_max"],"batch",parity["batch_null_max"],flush=True)
            need(all(r["accepted"] for r in report["parity_controls"]),"GGUF_ZERO_PERTURBATION_PARITY")
        if a.gguf_probe_only:
            report.update(status="GGUF_PREFLIGHT_PASSED_RESEARCH_ONLY",stage="complete")
        else:
            report["stage"]="calibration";L.save(path,report)
            limits=calibrate(engine,cal,a,report,path)
            report["frozen_thresholds"]=limits
            report["threshold_sha256"]=A.h(json.dumps(limits,sort_keys=True).encode()).hex()
            report["stage"]="holdout";L.save(path,report)
            for row in hold:
                ph=L.sha(row["prompt"].encode());key=A.h(f"NJLV04G/hold/{a.seed}/{ph}".encode())
                print("NJLV04G HOLDOUT",row["id"],flush=True)
                r=evaluate(engine,row["prompt"],key,a,limits);r.update(id=row["id"],prompt_sha256=ph)
                report["rows"].append(r);L.save(path,report)
                print("NJLV04G HONEST",sum(x["combined_honest"] for x in r["rounds"]),"/",len(r["rounds"]),flush=True)
            report["fault_summary"]=summarize(report["rows"])
            ok=all(x["combined_honest"] for r in report["rows"] for x in r["rounds"])
            report.update(status=("MEASURED_RESEARCH_ONLY" if a.engine=="gguf" else "FIXTURE_ONLY") if ok else "HONEST_REFERENCE_MISMATCH",stage="complete")
    except Exception as exc:report.update(status="BLOCKED_OR_FAILED",error=f"{type(exc).__name__}: {exc}")
    finally:
        L.MAX_VOCAB=original_cap
        if engine is not None and a.engine=="gguf":
            try:engine.close()
            except Exception as exc:report.update(status="BLOCKED_OR_FAILED",cleanup_error=f"{type(exc).__name__}: {exc}")
    L.save(path,report);print("NJLV04G",report["status"],"REPORT",path,report.get("error",""),flush=True)
    return 0 if report["status"] in ("MEASURED_RESEARCH_ONLY","FIXTURE_ONLY","GGUF_PREFLIGHT_PASSED_RESEARCH_ONLY") else 2


if __name__=="__main__":raise SystemExit(main())
