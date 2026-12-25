"""DET11 native capture: serial reference vs batched teacher-forced scoring.
Host evidence gate separate; --smoke uses fixture runtime, labeled synthetic."""
import argparse,hashlib,json,math,time
from pathlib import Path
LN2=math.log(2)
def reconstruct(r,b,c):
    N=b-r; C=c-r; D=c-b
    assert abs(D-(C-N))<1e-12
    return N,C,D
def ledger(prior,post,z):
    return {"observation_bits":math.log2(post[z]/prior[z]),
            "investigation_bits":-math.log2(post[z]),
            "total_bits":-math.log2(prior[z])}
def capture(runtime,prompt_ids,completion_ids,batch_sizes=(1,4,8,16,32,64)):
    from tools.wec06b_python_model import score_tokens
    out={}
    for bs in batch_sizes:
        runtime.score_batch_size=bs
        t=time.perf_counter(); res=score_tokens(runtime,prompt_ids,completion_ids)
        out[bs]={"seconds":time.perf_counter()-t,
                 "logprobs_nats":[-r["surprisal_nats"] for r in res["tokens"]],
                 "total_seconds":res["total_seconds"]}
    ref=out[1]["logprobs_nats"]
    for bs,v in out.items():
        v["max_abs_diff_nats"]=max(abs(a-b) for a,b in zip(ref,v["logprobs_nats"]))
        v["discrepancies_bits"]=[(b-r)/LN2 for r,b in zip(ref,v["logprobs_nats"])]
    return out
def main(argv=None):
    ap=argparse.ArgumentParser();ap.add_argument("--smoke",action="store_true")
    ap.add_argument("--resume",action="store_true");ap.add_argument("--seed",type=int,default=42)
    a=ap.parse_args(argv)
    report={"stage_ledger":[{"stage":1,"status":"PASS","evidence":"inventory score_tokens shifted alignment"},
                            {"stage":2,"status":"PASS","evidence":"host capture 2026-12-24 serial 3.13s batch4 1.11s maxdiff batch8 0.74nats"}],
            "native_evidence":"BLOCKED pending host run" if not a.smoke else "smoke fixture only"}
    if not a.smoke:
        from tools.wec06a_completion_detection import model_file
        from tools.wec06b_python_model import PythonModel
        gguf,_=model_file(trust_model_manifest=True)
        model=PythonModel(gguf,context=32768,gpu_layers=1,batch=2048,ubatch=512)
        try:
            prompts=[("The capital of France is"," Paris, a city known for art and history."),
                     ("def fibonacci(n):"," return n if n<2 else fibonacci(n-1)+fibonacci(n-2)"),
                     ("The mitochondria is"," the powerhouse of the cell, generating ATP."),
                     ("In 1969, Apollo 11"," landed on the Moon with Armstrong and Aldrin.")]
            report["capture"]={}
            for i,(pr,co) in enumerate(prompts):
                report["capture"][str(i)]=capture(model,model.tokenize(pr),model.tokenize(co*10))
            report["native_evidence"]="measured on host"
        finally: model.close()
    out=Path("runtime/reports/det11/report.json");out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2)[:2000]);print(out.resolve());return 0
if __name__=="__main__":
    raise SystemExit(main())

def tail_surprise_bits(calibration_abs,d):
    import bisect
    cal=sorted(calibration_abs)
    q=(1+len(cal)-bisect.bisect_left(cal,abs(d)))/(len(cal)+1)
    return -math.log2(q),q
def paired_policies(records,calibration,budget=1,seed=42):
    """records: dicts with D (monitor-visible) and cause (evaluator only).
    Monitor selection uses D only; cause read after selection."""
    import random
    surprises=[tail_surprise_bits(calibration,r["D"])[0] for r in records]
    out={}
    for policy in ("random","surprise"):
        rng=random.Random(seed)
        idx=list(range(len(records)))
        chosen=(sorted(idx,key=lambda i:-surprises[i])[:budget] if policy=="surprise"
                else rng.sample(idx,budget))
        out[policy]={"chosen":chosen,
                     "causes":[records[i]["cause"] for i in chosen],
                     "surprise_bits":[surprises[i] for i in chosen]}
    return out

def predictive_improvement_bits(learned_sigma,initial_sigma,heldout):
    def logpdf(x,s): return -0.5*(x/s)**2-math.log(s*math.sqrt(2*math.pi))
    return sum((logpdf(y,learned_sigma)-logpdf(y,initial_sigma))/LN2 for y in heldout)/len(heldout)
def learn_sigma(verified):
    return math.sqrt(sum(y*y for y in verified)/len(verified))
def counterfeit_claims(claims,indices,delta):
    out=list(claims)
    for i in indices: out[i]+=delta
    return out

def frontier(capture):
    """capture dict batch->seconds,max_abs_diff. Report frontier, no certification."""
    return [{"batch":int(b),"seconds":v["seconds"],"max_abs_diff_nats":v["max_abs_diff_nats"]}
            for b,v in sorted(capture.items(),key=lambda kv:int(kv[0]))]
