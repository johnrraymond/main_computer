"""Position-by-position batched vs sequential diagnostic."""
import argparse, json
from pathlib import Path
def main(argv=None):
    ap=argparse.ArgumentParser(); ap.add_argument("--model",default="qwen4:35b-a3b-q4_K_M")
    args=ap.parse_args(argv)
    from tools.wec_guest import default_runtime
    from tools.runtime_calibration import NativeEvaluator,apply_config
    rt=default_runtime(model_tag=args.model)
    try:
        ev=NativeEvaluator(rt.model); prompt=ev.prompt[:64]; targets=ev.continuation[:8]
        config={"generation_threads":6,"batch_threads":6,"affinity":"P","poll":50}
        with apply_config(rt.model,config):
            batched=rt.model.score(prompt,targets)
            rt.model.score_batch_size=1
            serial=rt.model.score(prompt,targets)
            del rt.model.score_batch_size
            rows=[]
            for i,tok in enumerate(targets):
                b=batched["tokens"][i]; s=serial["tokens"][i]
                rows.append({"position":i,"sequence_position":len(prompt)+i,
                    "token_id":tok,"batched_logprob":b["log_probability"],
                    "sequential_logprob":s["log_probability"],
                    "diff_nats":abs(b["log_probability"]-s["log_probability"]),
                    "batched_top1":b["preferred_id"],"sequential_top1":s["preferred_id"]})
            # repeat batched after reset to test context state
            again=rt.model.score(prompt,targets)
            repeat_diff=max(abs(a["log_probability"]-b["log_probability"])
                            for a,b in zip(batched["tokens"],again["tokens"]))
            by_batch={}
            for bs in (1,2,4,8):
                rt.model.score_batch_size=bs
                scored=rt.model.score(prompt,targets)
                by_batch[str(bs)]=max(abs(a["log_probability"]-r["sequential_logprob"])
                                      for a,r in zip(scored["tokens"],rows))
            del rt.model.score_batch_size
        result={"prompt_ids":prompt,"target_ids":targets,"config":config,
                "active_cpu_backend":rt.model.runtime_info.get("active_cpu_backend"),
                "gpu_layers":1,"batch":2048,"ubatch":512,
                "scoring_batch_size":batched.get("scoring_batch_size"),
                "scoring_batches":batched.get("scoring_batches"),
                "rows":rows,"repeat_batched_max_diff":repeat_diff,
                "max_diff_nats":max(r["diff_nats"] for r in rows),"max_diff_by_score_batch":by_batch}
        out=Path("runtime/reports/runtime-calibration/correctness-diagnostic.json")
        out.parent.mkdir(parents=True,exist_ok=True)
        out.write_text(json.dumps(result,indent=2),encoding="utf-8")
        print(json.dumps(result,indent=2)); print(out.resolve())
        return 0
    finally:
        rt.close()
if __name__=="__main__":
    raise SystemExit(main())
