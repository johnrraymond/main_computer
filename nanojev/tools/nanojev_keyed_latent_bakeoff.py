"""NJLV06: keyed embedding signal in independent noise, native Qwen3-0.6B.

Research-only private detector discrimination, not cryptographic hiding,
execution proof, or fabrication work factor. The worker sees only the
dense marked request and generation budget; it supplies raw committed
full-head evidence. All keys, nuisance baseline, projections and controls
are on the requester side of the simulated protocol.
"""
from __future__ import annotations
import argparse
import hashlib
import itertools
import math
import secrets
import time
import uuid
from dataclasses import dataclass, replace
from pathlib import Path
import numpy as np
from tools import nanojev_private_latent_audit as P
F,A,L=P.F,P.A,P.L
ROOT=L.ROOT/"runtime/reports/nanojev-latent/NJLV06"
P_SHA="3f24ba38009dfa62ec145677bd994973adbbff40afbb88c7e73e849c6a351fd2"


def need(ok,why):
    if not ok:raise ValueError(why)


def rms(x):
    z=np.asarray(x,dtype=np.float64)
    return float(np.sqrt(np.mean(z*z)))


def gaussian(shape,key,domain):
    """Unit-RMS, continuous decoy field from a domain-separated random key.
    Fresh keys come from the OS CSPRNG. No claim of indistinguishability."""
    need(len(key)==32 and len(shape)==2 and all(i>0 for i in shape),"NOISE_SHAPE")
    n=math.prod(shape)
    raw=np.frombuffer(hashlib.shake_256(domain+b"\0"+key).digest(n*16),dtype="<u8").reshape(2,n)
    u=(np.right_shift(raw,11).astype(np.float64)+.5)/2.**53
    x=np.sqrt(-2*np.log(u[0]))*np.cos(2*np.pi*u[1])
    z=rms(x);need(math.isfinite(z) and z>0,"NOISE_RMS")
    return (x/z).reshape(shape)


def signal_field(shape,key,rid):
    return L.sign_bits(shape,key,b"NJLV06/signal/"+rid).astype(np.float64)


@dataclass(frozen=True)
class MarkCase:
    # Private state. This object is never passed to the worker.
    private:P.PrivateRequest
    nuisance:np.ndarray
    equal_noise:np.ndarray
    signal_key:bytes
    gain:float
    noise_ratio:float
    measured:dict


def compose(clean,signal_key,noise_key,equal_key,rid,relative,ratio):
    """Fixed total target RMS. Ratio is nuisance-to-signal RMS, not power."""
    need(0<relative<=.1 and math.isfinite(ratio) and 0<=ratio<=256,"MARK_BOUNDS")
    base=np.asarray(clean,dtype=np.float64);norm=rms(base);need(norm>0,"ZERO_EMBEDDING_NORM")
    gain=norm*relative/math.sqrt(1+ratio*ratio)
    nuisance=(base+gain*ratio*gaussian(base.shape,noise_key,b"NJLV06/background/"+rid)).astype(np.float32)
    marked=(nuisance.astype(np.float64)+gain*signal_field(base.shape,signal_key,rid)).astype(np.float32)
    total=rms(marked.astype(np.float64)-base)
    equal=(base+total*gaussian(base.shape,equal_key,b"NJLV06/equal-energy/"+rid)).astype(np.float32)
    signal=rms(marked.astype(np.float64)-nuisance);noise=rms(nuisance.astype(np.float64)-base)
    need(signal>0 and np.isfinite(marked).all() and np.isfinite(equal).all(),"MARK_REALIZATION")
    measured={"embedding_rms":norm,"signal_rms":signal,"noise_rms":noise,"total_rms":total,
        "total_relative_rms":total/norm,"realized_noise_to_signal":noise/signal,
        "equal_noise_relative_rms":rms(equal.astype(np.float64)-base)/norm}
    return marked,nuisance,equal,gain,measured


def prepare(engine,prompt,relative,ratio):
    tm={}
    ids,tm["tokenize_ms"]=L.timed(lambda:engine.tokenize(prompt))
    need(0<len(ids)<=256,"PROMPT_LENGTH")
    clean,tm["lookup_ms"]=L.timed(lambda:engine.lookup(ids))
    rid=secrets.token_bytes(16);key=secrets.token_bytes(32)
    (marked,nuisance,equal,gain,measured),tm["mark_ms"]=L.timed(
        lambda:compose(clean,key,secrets.token_bytes(32),secrets.token_bytes(32),rid,relative,ratio))
    wire,tm["pack_ms"]=L.timed(lambda:L.pack_request("dense_fp32",ids,engine.width,rid,marked))
    p=P.PrivateRequest(wire,rid,ids,clean,marked,relative,tm)
    return MarkCase(p,nuisance,equal,key,gain,ratio,measured)


def wrong_mark(c,key):
    # Verifier-only control, same nuisance field and signal amplitude,
    # different secret pattern. Never given to the untrusted worker.
    return (c.nuisance.astype(np.float64)+c.gain*signal_field(
        c.nuisance.shape,key,c.private.rid)).astype(np.float32)


def model_reference(engine,x,ids):
    return A.teacher_selected(engine,x,ids,list(range(len(ids))))


def aligned_sequential(engine,x,ids):
    return engine.run(x,len(ids),ids)[1]


def acquire(engine,prompt,relative,ratio,budget):
    c=prepare(engine,prompt,relative,ratio)
    e=P.worker_generate(engine,c.private.request,budget)
    (ids,raw),bind_ms=L.timed(lambda:P.open_evidence(c.private,e,engine.vocab,budget,engine.eos))
    marked,mark_ms=L.timed(lambda:model_reference(engine,c.private.marked,ids))
    noise,noise_ms=L.timed(lambda:model_reference(engine,c.nuisance,ids))
    return c,e,ids,raw,marked,noise,{"bind_ms":bind_ms,"marked_reference_ms":mark_ms,"nuisance_reference_ms":noise_ms}


def condition(relative,ratio):
    return f"{relative:g}/{ratio:g}"


def calibrate(engine,rows,a,path,report):
    pools={}
    for rel,ratio in itertools.product(a.relative,a.noise_ratios):
        name=condition(rel,ratio);full=[];sk={str(w):[] for w in a.widths}
        for row in rows:
            print("NJLV06 CALIBRATE",name,row["id"],flush=True)
            c,e,ids,raw,marked,noise,tm=acquire(engine,row["prompt"],rel,ratio,a.max_new_tokens)
            base_seq=aligned_sequential(engine,c.nuisance,ids)
            mm=F.metrics(raw,marked);nm=F.metrics(base_seq,noise);full.extend([mm,nm])
            rec={"condition":name,"id":row["id"],"prompt_sha256":L.sha(row["prompt"].encode()),
                 "full_marked":mm,"full_noise":nm,"widths":{}}
            # Projection secret is sampled after commitment and never
            # serialized, disclosed or logged.
            projection_nonce=secrets.token_bytes(32)
            for w in a.widths:
                g=F.Geometry(engine.vocab,w,projection_nonce)
                m=F.metrics(g.project(raw),g.project(marked));n=F.metrics(g.project(base_seq),g.project(noise))
                sk[str(w)].extend([m,n]);rec["widths"][str(w)]={"marked":m,"noise":n}
            report["calibration"].append(rec);L.save(path,report)
        pools[name]={"full":F.envelope(full,a.margin,a.floor),
            "sketch":{w:F.envelope(r,a.margin,a.floor) for w,r in sk.items()}}
    return pools


def evaluate(engine,prompt,rel,ratio,a,limits):
    c,e,ids,raw,marked,noise,tm=acquire(engine,prompt,rel,ratio,a.max_new_tokens)
    # These are requester-only negative controls on the same causal token
    # history, not worker attempts or fingerprint fabrication methods.
    controls={};diag={}
    for name,x in (("unmarked",c.private.clean),("background_only",c.nuisance),("equal_energy_noise",c.equal_noise)):
        controls[name],diag[name+"_ms"]=L.timed(lambda:aligned_sequential(engine,x,ids))
    wrong=[]
    for j in range(a.wrong_keys):
        key=secrets.token_bytes(32)
        need(key!=c.signal_key,"RANDOM_KEY_COLLISION")
        x=wrong_mark(c,key)
        y,diag[f"unrelated_key_{j}_ms"]=L.timed(lambda:model_reference(engine,x,ids))
        wrong.append(y)
    (base_ids,_,_),diag["clean_generation_ms"]=L.timed(lambda:engine.run(c.private.clean,a.max_new_tokens))
    raw_greedy=bool(np.array_equal(np.argmax(raw,axis=1),ids))
    reference_greedy=bool(np.array_equal(np.argmax(marked,axis=1),ids))
    preserved=bool(np.array_equal(base_ids,ids))
    # Defensive transcript consistency control; only the final ID is
    # changed so every preceding causal input remains identical. Check
    # canonical raw frame binding and independently computed greedy
    # relation. No genuine fingerprint is handed to any worker.
    inconsistent=ids.copy();inconsistent[-1]=(int(ids[-1])+1)%engine.vocab
    damaged=P.L.pack_response(c.private.rid,inconsistent,raw)
    try:
        P.open_evidence(c.private,replace(e,response=damaged),engine.vocab,a.max_new_tokens,engine.eos)
        frame_rejected=False
    except ValueError as exc:
        need(str(exc)=="COMPLETION_COMMITMENT_MISMATCH","UNEXPECTED_BINDING_ERROR")
        frame_rejected=True
    relation_rejected=not bool(np.array_equal(np.argmax(marked,axis=1),inconsistent))
    full=F.score(raw,marked,limits["full"])
    wire=len(c.private.request)+len(e.commit)+len(e.response)
    ordinary=len(L.pack_request("token32",c.private.prompt_ids,engine.width,c.private.rid))+len(L.pack_response(c.private.rid,base_ids))
    out={"condition":condition(rel,ratio),"relative":rel,"noise_ratio":ratio,**c.measured,
         "steps":len(ids),"prompt_tokens":len(c.private.prompt_ids),"vocab":engine.vocab,
         "preserved_completion":preserved,"raw_greedy_match":raw_greedy,
         "independent_greedy_match":reference_greedy,"full_score":full,
         "inconsistent_frame_rejected":frame_rejected,"inconsistent_token_relation_rejected":relation_rejected,
         "wire_bytes":wire,"ordinary_token_wire_bytes":ordinary,"wire_ratio":wire/ordinary,
         "worker_fingerprint_bytes":0,"private_keys_transmitted":0,
         "worker_ms":sum(e.timings.values()),"worker_timings_ms":e.timings,
         "requester_base_ms":sum(c.private.timings.values())+sum(tm.values()),
         "requester_base_timings_ms":dict(c.private.timings,**tm),
         "diagnostic_timings_ms":diag,"widths":[]}
    projection_nonce=secrets.token_bytes(32)
    for w in a.widths:
        lim=limits["sketch"][str(w)]
        t=time.perf_counter_ns()
        g=F.Geometry(engine.vocab,w,projection_nonce)
        got=g.project(raw);expected=g.project(marked);base=g.project(noise)
        actual_signal=got-base;expected_signal=expected-base
        legitimate=F.score(actual_signal,expected_signal,lim)
        geo=F.watermark_geometry(got,expected,base)
        online_ms=(time.perf_counter_ns()-t)/1e6
        t=time.perf_counter_ns()
        neg={name:F.score(g.project(y)-base,expected_signal,lim) for name,y in controls.items()}
        # Wrong-key control: comparator generates a different *encoding*,
        # with the same nuisance baseline and same private projection.
        # Merely changing the projection of two matching arrays would not
        # be a detector-discrimination test.
        wrong_scores=[F.score(actual_signal,g.project(y)-base,lim) for y in wrong]
        wrong_accepted=sum(s["accepted"] for s in wrong_scores)
        diag_ms=(time.perf_counter_ns()-t)/1e6
        qualified=bool(full["accepted"] and legitimate["accepted"] and raw_greedy and reference_greedy
                       and preserved and frame_rejected and relation_rejected
                       and not any(s["accepted"] for s in neg.values()) and wrong_accepted==0)
        out["widths"].append({"buckets_per_bank":w,"banks":F.BANKS,
            "legitimate":legitimate,"negative_controls":neg,"unrelated_key_scores":wrong_scores,
            "unrelated_key_accepted":wrong_accepted,"unrelated_key_trials":len(wrong_scores),
            "private_signal_rms":rms(actual_signal),"expected_signal_rms":rms(expected_signal),
            "watermark_geometry":geo,"signal_to_honest_residual_rms_ratio":rms(expected_signal)/max(legitimate["rms"],1e-30),
            "fingerprint_sha256":L.sha(actual_signal.astype("<f8").tobytes()),
            "requester_projection_compare_ms":online_ms,"diagnostic_projection_ms":diag_ms,
            "requester_total_ms":out["requester_base_ms"]+online_ms,
            "qualified_control_region":qualified})
    if a.include_text and not isinstance(engine,L.Fixture):
        out["marked_completion"]=engine.text(ids)
        out["clean_completion"]=engine.text(base_ids)
    return out


def summarize(rows):
    groups={}
    for row in rows:
        for w in row["widths"]:
            k=f'{row["condition"]}/{w["buckets_per_bank"]}'
            d=groups.setdefault(k,{"relative":row["relative"],"noise_ratio":row["noise_ratio"],
                "buckets_per_bank":w["buckets_per_bank"],"holdouts":0,"preserved":0,"legitimate_accepted":0,
                "full_reference_accepted":0,"unmarked_rejected":0,"background_only_rejected":0,
                "equal_energy_noise_rejected":0,"unrelated_keys_rejected":0,"unrelated_key_trials":0,
                "inconsistent_completion_rejected":0,"qualified_control_regions":0,
                "signal_rms":[],"signal_to_residual":[],"requester_ms":[],"worker_ms":[],"wire_bytes":[]})
            d["holdouts"]+=1;d["preserved"]+=int(row["preserved_completion"])
            d["legitimate_accepted"]+=int(w["legitimate"]["accepted"])
            d["full_reference_accepted"]+=int(row["full_score"]["accepted"] and row["independent_greedy_match"])
            for name,v in w["negative_controls"].items():d[name+"_rejected"]+=int(not v["accepted"])
            d["unrelated_key_trials"]+=w["unrelated_key_trials"]
            d["unrelated_keys_rejected"]+=w["unrelated_key_trials"]-w["unrelated_key_accepted"]
            d["inconsistent_completion_rejected"]+=int(row["inconsistent_frame_rejected"] and row["inconsistent_token_relation_rejected"])
            d["qualified_control_regions"]+=int(w["qualified_control_region"])
            for name,value in (("signal_rms",w["private_signal_rms"]),("signal_to_residual",w["signal_to_honest_residual_rms_ratio"]),
                               ("requester_ms",w["requester_total_ms"]),("worker_ms",row["worker_ms"]),("wire_bytes",row["wire_bytes"])):
                d[name].append(value)
    for d in groups.values():
        d["all_holdouts_qualified"]=d["qualified_control_regions"]==d["holdouts"]
        for name in ("signal_rms","signal_to_residual","requester_ms","worker_ms","wire_bytes"):
            vals=d.pop(name);d[name+"_median"]=float(np.median(vals));d[name+"_min"]=min(vals);d[name+"_max"]=max(vals)
    return groups


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine",choices=("native","fixture"),default="native")
    p.add_argument("--device",choices=("cpu","cuda"),default="cpu");p.add_argument("--threads",type=int,default=4)
    p.add_argument("--calibration-jsonl",type=Path);p.add_argument("--prompts-jsonl",type=Path)
    p.add_argument("--max-calibration",type=int,default=2);p.add_argument("--max-prompts",type=int,default=2)
    p.add_argument("--max-new-tokens",type=int,default=12)
    p.add_argument("--relative",type=float,nargs="+",default=[.001])
    p.add_argument("--noise-ratios",type=float,nargs="+",default=[0.,1.,4.,16.,64.])
    p.add_argument("--widths",type=int,nargs="+",default=[256,1024,4096])
    p.add_argument("--wrong-keys",type=int,default=4)
    p.add_argument("--margin",type=float,default=2.);p.add_argument("--floor",type=float,default=1e-7)
    p.add_argument("--seed",type=int,default=20261219);p.add_argument("--include-text",action="store_true")
    p.add_argument("--output",type=Path)
    a=p.parse_args(argv)
    need(2<=a.max_calibration<=16 and 1<=a.max_prompts<=32 and 1<=a.max_new_tokens<=L.MAX_NEW
         and 1<=a.threads<=64 and 1<=a.wrong_keys<=16 and 1<=a.margin<=10 and 0<a.floor<=1e-3
         and 1<=len(set(a.relative))==len(a.relative)<=8 and all(math.isfinite(r) and 0<r<=.1 for r in a.relative)
         and 1<=len(set(a.noise_ratios))==len(a.noise_ratios)<=12 and all(math.isfinite(r) and 0<=r<=256 for r in a.noise_ratios)
         and 1<=len(set(a.widths))==len(a.widths)<=8 and all(1<=w<=4096 for w in a.widths),"BOUNDS")
    need(len({condition(rel,ratio) for rel,ratio in itertools.product(a.relative,a.noise_ratios)})==len(a.relative)*len(a.noise_ratios),"CONDITION_LABEL_COLLISION")
    need(a.engine!="fixture" or a.device=="cpu","FIXTURE_CPU_ONLY")
    path=a.output or ROOT/f"run-{time.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"/"report.json"
    need(not path.exists(),"REPORT_EXISTS")
    report={"schema":"nanojev.njlv06.keyed-latent-discrimination.v1","status":"RUNNING","production_admitted":False,
        "security_qualified":False,"execution_proof":False,"cryptographic_hiding_measured":False,"economic_hardness_measured":False,
        "scope":"CONTROLLED_KEY_DISCRIMINATION_AND_NOISE_TOLERANCE_NOT_ADVERSARIAL_WORK_FACTOR",
        "engine":a.engine,"device":a.device,"threads":a.threads,"fixture_seed":a.seed,
        "relative":a.relative,"noise_ratios":a.noise_ratios,"widths":a.widths,"banks":F.BANKS,
        "wrong_keys":a.wrong_keys,"max_new_tokens":a.max_new_tokens,"margin":a.margin,"floor":a.floor,
        "noise_definition":"GAUSSIAN_NUISANCE_TO_KEYED_RADEMACHER_SIGNAL_RMS_RATIO_FIXED_TARGET_TOTAL_RMS",
        "detector_definition":"PRIVATE_DIFFERENCE_FROM_REQUESTER_NOISE_BASELINE_SAME_TRANSCRIPT",
        "worker_supplies_fingerprint":False,"request_contains_seed":False,"wire_scope":"FULL_RAW_EVIDENCE_IN_PROCESS",
        "source_sha256":L.file_sha(__file__),"prior_sha256":{"private":L.file_sha(P.__file__),
            "fuzzy":L.file_sha(F.__file__),"sparse":L.file_sha(A.__file__),"native":L.file_sha(L.__file__)},
        "calibration":[],"rows":[]}
    L.save(path,report);print("NJLV06 REPORT",path,flush=True)
    try:
        need(report["prior_sha256"]=={"private":P_SHA,"fuzzy":P.F_SHA,"sparse":F.BASE_SHA,"native":A.BASE_SHA},"BASE_SOURCE_DRIFT")
        cal=F.prompts(a.calibration_jsonl,F.CALIBRATION,a.max_calibration)
        hold=F.prompts(a.prompts_jsonl,F.HOLDOUT,a.max_prompts)
        if a.calibration_jsonl is None:cal=[dict(r,id="cal-"+r["id"]) for r in cal]
        if a.prompts_jsonl is None:hold=[dict(r,id="hold-"+r["id"]) for r in hold]
        hashes=lambda rs:{L.sha(r["prompt"].encode()) for r in rs}
        need(len(cal)==a.max_calibration and len(hold)==a.max_prompts and len(hashes(cal))==len(cal)
             and len(hashes(hold))==len(hold) and not hashes(cal)&hashes(hold),"HOLDOUT_OVERLAP_OR_COUNT")
        engine,ms=L.timed(lambda:L.Fixture(a.seed) if a.engine=="fixture" else L.Native(a.device,a.threads))
        report.update(model=engine.identity,setup_ms=ms);L.save(path,report)
        limits=calibrate(engine,cal,a,path,report)
        report.update(frozen_thresholds=limits,threshold_sha256=L.digest(limits));L.save(path,report)
        for rel,ratio in itertools.product(a.relative,a.noise_ratios):
            name=condition(rel,ratio)
            for row in hold:
                print("NJLV06 HOLDOUT",name,row["id"],flush=True)
                result=evaluate(engine,row["prompt"],rel,ratio,a,limits[name])
                result.update(id=row["id"],prompt_sha256=L.sha(row["prompt"].encode()))
                report["rows"].append(result);report["summary"]=summarize(report["rows"]);L.save(path,report)
                for w in result["widths"]:
                    print("NJLV06 RESULT",name,row["id"],"width",w["buckets_per_bank"],
                        "honest",w["legitimate"]["accepted"],"wrong_keys_accepted",w["unrelated_key_accepted"],
                        "qualified",w["qualified_control_region"],flush=True)
        report["status"]="MEASURED_RESEARCH_ONLY" if a.engine=="native" else "FIXTURE_ONLY"
    except Exception as exc:report.update(status="BLOCKED_OR_FAILED",error=f"{type(exc).__name__}: {exc}")
    L.save(path,report);print("NJLV06",report["status"],"REPORT",path,report.get("error",""),flush=True)
    return 0 if report["status"] in ("MEASURED_RESEARCH_ONLY","FIXTURE_ONLY") else 2


if __name__=="__main__":raise SystemExit(main())
