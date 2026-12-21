"""Worker QoS calibration smoke.

Measures decode time-per-token t(C) and prefill latency against context
size C on a local Ollama model, fits t(C)=t0+alpha*C, and derives a
margined QoS advertisement (lease, context window, speed floor, rent
beta) so an honest worker auto-populates QoS it can actually keep.

Default model qwen3:0.6b (the NanoJev model): small, calibrates fast.
--fake uses a deterministic synthetic timing source (backend proof).
"""
from __future__ import annotations
import argparse, json, statistics, sys, time, urllib.request

def fit_quadratic(xs, ys):
    # least squares y = a*x + b*x^2 (no intercept: zero context, zero prefill)
    sxx=sum(x*x for x in xs); sx3=sum(x**3 for x in xs); sx4=sum(x**4 for x in xs)
    sxy=sum(x*y for x,y in zip(xs,ys)); sx2y=sum(x*x*y for x,y in zip(xs,ys))
    det=sxx*sx4-sx3*sx3
    if det==0: return (sxy/sxx if sxx else 0.0), 0.0
    return (sxy*sx4-sx2y*sx3)/det, (sxx*sx2y-sx3*sxy)/det

def fit_line(xs, ys):
    n=len(xs); mx=sum(xs)/n; my=sum(ys)/n
    den=sum((x-mx)**2 for x in xs)
    slope=sum((x-mx)*(y-my) for x,y in zip(xs,ys))/den if den else 0.0
    return my-slope*mx, slope

def fake_measure(context_tokens, decode_tokens):
    # t0=8ms, alpha=0.15us/token-context, prefill 4000 tok/s
    t_per=0.008+1.5e-7*context_tokens
    return {"context_tokens":context_tokens,
            "prefill_s":context_tokens/4000.0,
            "decode_s":t_per*decode_tokens,
            "decode_tokens":decode_tokens}

_NONCE=[0]
def ollama_measure(model, context_tokens, decode_tokens, base="http://127.0.0.1:11434"):
    # Unique nonce prefix per call defeats Ollama prefix/KV cache reuse;
    # without it reps 1+ report cached prefill (~0s), not real prefill.
    _NONCE[0]+=1
    prompt=(f"calibration nonce {_NONCE[0]} {time.time_ns()}. "
            + "The quick brown fox jumps over the lazy dog. "*(context_tokens//9+1))
    body=json.dumps({"model":model,"prompt":prompt,"stream":False,
        "options":{"num_predict":decode_tokens,"temperature":0}}).encode()
    req=urllib.request.Request(base+"/api/generate",data=body,
        headers={"Content-Type":"application/json"})
    t0=time.time()
    with urllib.request.urlopen(req,timeout=600) as r:
        data=json.loads(r.read())
    wall=time.time()-t0
    eval_count=data.get("eval_count",decode_tokens)
    eval_s=data.get("eval_duration",0)/1e9
    prompt_count=data.get("prompt_eval_count",context_tokens)
    prompt_s=data.get("prompt_eval_duration",0)/1e9
    return {"context_tokens":prompt_count,"prefill_s":prompt_s,
            "decode_s":eval_s or wall,"decode_tokens":eval_count}

def calibrate(measure, contexts=(512,2048,8192,16384,32768), decode_tokens=64,
              reps=3, margin=1.25, lease_seconds=900, log=print):
    rows=[]
    for c in contexts:
        log(f"CALIBRATION context={c} reps={reps} measuring...", flush=True)
        samples=[measure(c,decode_tokens) for _ in range(reps)]
        for i,s in enumerate(samples):
            log(f"CALIBRATION context={c} rep={i} prompt_tokens={s['context_tokens']} "
                f"prefill_s={s['prefill_s']:.4f} decode_s={s['decode_s']:.4f} "
                f"decode_tokens={s['decode_tokens']}", flush=True)
        rows.append({
            "context_tokens":int(statistics.median(s["context_tokens"] for s in samples)),
            "prefill_s":statistics.median(s["prefill_s"] for s in samples),
            "decode_s_per_token":statistics.median(
                s["decode_s"]/max(1,s["decode_tokens"]) for s in samples)})
    xs=[r["context_tokens"] for r in rows]
    t0,alpha=fit_line(xs,[r["decode_s_per_token"] for r in rows])
    pa,pb=fit_quadratic(xs,[r["prefill_s"] for r in rows])
    # t0 stabilization: refit intercept from smallest-context rows only,
    # alpha held from full fit (alpha is the robust parameter).
    small=[r for r in rows if r["context_tokens"]<=4096] or rows[:1]
    t0=sum(r["decode_s_per_token"]-alpha*r["context_tokens"] for r in small)/len(small)
    max_ctx=max(xs)
    adv_alpha=alpha*margin; adv_t0=t0*margin
    def speed_floor(c): return 1.0/(adv_t0+adv_alpha*c)
    qos={
        "lease_seconds":lease_seconds,
        "max_context_tokens":int(max_ctx*0.8),
        "decode_t0_s":adv_t0,"decode_alpha_s_per_context_token":adv_alpha,
        "speed_floor_tok_s_at_max_context":speed_floor(int(max_ctx*0.8)),
        "prefill_a_s_per_token":pa*margin,"prefill_b_s_per_token2":pb*margin,
        "prefill_s_at_max_context":(pa*int(max_ctx*0.8)+pb*int(max_ctx*0.8)**2)*margin,
        "rent_beta_s_per_token":adv_alpha,
        "rent_beta_credits_per_gen_token_at_100cr_gpu_s":adv_alpha*100.0,
        "worker_rev_per_gpu_s_at_max_context":100.0,
        "economics_note":"beta proportional to alpha => worker revenue/GPU-s "
                         "roughly constant in context; staying beats jumping "
                         "(jump pays prefill); requester jump saves no rent",
        "margin":margin}
    return {"rows":rows,"fit":{"t0_s":t0,"alpha_s_per_context_token":alpha,
            "prefill_a_s_per_token":pa,"prefill_b_s_per_token2":pb},"qos":qos}

def main(argv=None):
    ap=argparse.ArgumentParser()
    ap.add_argument("--model",default="qwen3:0.6b")
    ap.add_argument("--fake",action="store_true")
    ap.add_argument("--reps",type=int,default=3)
    ap.add_argument("--lease-seconds",type=int,default=900)
    args=ap.parse_args(argv)
    if args.fake:
        result=calibrate(fake_measure,reps=args.reps,lease_seconds=args.lease_seconds)
        source="fake-synthetic"
    else:
        try:
            # Warmup: force model load + kernel warmup so first measured
            # row is warm-time compute, not load time.
            print(f"CALIBRATION warmup model={args.model} ...", flush=True)
            w=ollama_measure(args.model,128,8)
            print(f"CALIBRATION warmup done prefill_s={w['prefill_s']:.4f} "
                  f"decode_s={w['decode_s']:.4f}", flush=True)
            result=calibrate(lambda c,d: ollama_measure(args.model,c,d),
                             reps=args.reps,lease_seconds=args.lease_seconds)
            source=f"ollama:{args.model}"
        except Exception as e:
            print(json.dumps({"ok":False,"verdict":"SMOKE","source":args.model,
                              "error":str(e)})); return 2
    ok=result["fit"]["alpha_s_per_context_token"]>0 and result["fit"]["t0_s"]>0
    print(json.dumps({"ok":ok,"verdict":"PASS" if ok else "FAIL",
                      "source":source,**result},indent=2))
    return 0 if ok else 1

if __name__=="__main__":
    sys.exit(main())
