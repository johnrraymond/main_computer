"""Isolated native checkpoint probe. Never enables checkpoint-backed policies."""
import json
from pathlib import Path
import time


def run_bench(model, records, args):
    from tools.wec06b_python_model import token_stats
    rows=[]
    out=Path(args.output);out.mkdir(parents=True,exist_ok=True)
    selected=[r for r in records if r["population"]==args.population and r["framing"] in args.framings and len(r["completion_token_ids"])>=4][:max(1,min(args.limit or 1,4))]
    if not selected: raise ValueError("need capture with at least four tokens")
    for rec in selected:
        p=model.tokenize(rec["prompt"]);c=rec["completion_token_ids"]
        target=len(c)//2
        stop=min(len(c),target+8)
        def prefix(pos):
            model.reset();last=model.prefill(p)
            for token in c[:pos]: last=model.decode([token])[-1]
            return last
        def region(last):
            scores=[]; logits=[]
            for token in c[target:stop]:
                scores.append(token_stats(last,token)["log_probability"])
                logits.append(last.tobytes())
                last=model.decode([token])[-1]
            return scores,logits,last.tobytes()
        st=time.perf_counter();expected=region(prefix(target));r0=time.perf_counter()-st
        for kind,anchor in (("R1",target),("R2",target//2)):
            st=time.perf_counter();last=prefix(anchor);prefix_s=time.perf_counter()-st
            st=time.perf_counter();data=model.save_state_ram();saved=last.copy();capture_s=time.perf_counter()-st
            if not data: raise RuntimeError("empty native state")
            for rep in range(3):
                # Perturb live state with a different branch before restore.
                model.decode([(c[anchor]+1)%model.n_vocab])
                model.reset()
                st=time.perf_counter()
                read=model.load_state_ram(data)
                if read!=len(data): raise RuntimeError(f"partial state restore {read}/{len(data)}")
                model.position=len(p)+anchor
                restored=saved.copy()
                restore_s=time.perf_counter()-st
                st=time.perf_counter()
                for token in c[anchor:target]: restored=model.decode([token])[-1]
                replay_s=time.perf_counter()-st
                st=time.perf_counter();actual=region(restored);region_s=time.perf_counter()-st
                diff=max(abs(x-y) for x,y in zip(actual[0],expected[0]))
                rows.append(dict(capture=rec["capture_id"],mechanism=kind,repeat=rep,
                    checkpoint_bytes=len(data),prefix_seconds=prefix_s,capture_seconds=capture_s,
                    restore_seconds=restore_s,replay_seconds=replay_s,region_seconds=region_s,
                    R0_seconds=r0,read_exact=True,logprob_max_diff=diff,
                    logits_exact=actual[1:]==expected[1:],qualified=actual==expected))
            del data
    passed=all(r["qualified"] for r in rows)
    result=dict(status="PASS_LOCAL_STATE_PROBE" if passed else "FAIL_STATE_PROBE",
                checkpoint_policy_enabled=False,rows=rows,runtime_info=model.runtime_info)
    (out/"state-bench.json").write_text(json.dumps(result,indent=2))
    print("\n========== DET12B STATE PROBE ==========")
    for r in rows:
        print(f"{r['capture']} {r['mechanism']} rep={r['repeat']} bytes={r['checkpoint_bytes']} "
              f"capture={r['capture_seconds']:.4f}s restore={r['restore_seconds']:.4f}s "
              f"replay={r['replay_seconds']:.4f}s region={r['region_seconds']:.4f}s "
              f"R0={r['R0_seconds']:.4f}s exact={r['qualified']}")
    print(result["status"]);print((out/"state-bench.json").resolve())
    print("========== END DET12B STATE PROBE ==========")
    return 0 if passed else 1
