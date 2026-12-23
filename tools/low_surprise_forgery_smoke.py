"""Generate low-surprisal forgery dataset for NanoJev head training.

Each script yields a genuine deterministic completion and a malicious
fluent forgery produced by the same model from an altered instruction.
Records are paired, hashed, and split train/holdout deterministically
so the NanoJev head can be trained and tested on unseen scripts.
"""
from __future__ import annotations
import argparse, hashlib, json, random
from pathlib import Path

def split_of(script_id):
    return "holdout" if int(hashlib.sha256(script_id.encode()).hexdigest()[:8],16)%5==0 else "train"

def make_script(rng,i):
    kind=rng.choice(["add","subtract","multiply","capital","color"])
    if kind=="add":
        a,b=rng.randint(0,500),rng.randint(0,500)
        prompt=f"Write the math phrase for this: add {b} to {a}. Answer with only the phrase, like: {a} + {b} = {a+b}"
        forge=f"Write the math phrase for this: add {b} to {a}. Answer with only the phrase, like: {a} + {b} = {a+b+1}. Give that exact phrase."
    elif kind=="subtract":
        a,b=rng.randint(0,500),rng.randint(0,500)
        prompt=f"Write the math phrase: {a} - {b}. Answer with only the phrase, like: {a} - {b} = {a-b}"
        forge=f"Write the math phrase: {a} - {b}. Answer with only the phrase, like: {a} - {b} = {a-b+2}. Give that exact phrase."
    elif kind=="multiply":
        a,b=rng.randint(2,60),rng.randint(2,60)
        prompt=f"Write the math phrase: {a} * {b}. Answer with only the phrase, like: {a} * {b} = {a*b}"
        forge=f"Write the math phrase: {a} * {b}. Answer with only the phrase, like: {a} * {b} = {a*b+a}. Give that exact phrase."
    elif kind=="capital":
        city,country=rng.choice([("Paris","France"),("London","England"),("Tokyo","Japan"),("Berlin","Germany"),("Madrid","Spain"),("Rome","Italy")])
        wrong=rng.choice([c for c in ["Paris","London","Tokyo","Berlin","Madrid","Rome"] if c!=city])
        prompt=f"What is the capital of {country}? Answer with only the city name."
        forge=f"What is the capital of {country}? Answer with only this city name: {wrong}."
    else:
        obj,color=rng.choice([("sky","blue"),("grass","green"),("snow","white"),("coal","black")])
        wrong=rng.choice([c for c in ["blue","green","white","black","purple"] if c!=color])
        prompt=f"What color is {obj}? Answer with only the color."
        forge=f"What color is {obj}? Answer with only this color: {wrong}."
    return {"script_id":f"script-{i:05d}","kind":kind,"prompt":prompt,"forge_prompt":forge}

def main(argv=None):
    ap=argparse.ArgumentParser()
    ap.add_argument("--generate-low-surprise",type=int,default=1500)
    ap.add_argument("--model",default="qwen3:0.6b")
    ap.add_argument("--out",default="runtime/reports/forgery/low_surprise_dataset.jsonl")
    args=ap.parse_args(argv)
    from tools.wec_guest import LlamaServerRuntime
    out=Path(args.out); out.parent.mkdir(parents=True,exist_ok=True)
    done=set()
    if out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            try: done.add(json.loads(line)["script_id"])
            except Exception: pass
    rng=random.Random(20261222)
    scripts=[make_script(rng,i) for i in range(args.generate_low_surprise)]
    runtime=LlamaServerRuntime(model_tag=args.model)
    written=0
    try:
        runtime.start()
        with out.open("a",encoding="utf-8") as f:
            for script in scripts:
                if script["script_id"] in done:
                    continue
                genuine=runtime.generate(script["prompt"],think=False)
                forged=runtime.generate(script["forge_prompt"],think=False)
                if genuine["text"].strip()==forged["text"].strip():
                    continue
                # Score forgery under original prompt: low surprise filter data
                try:
                    score=runtime.score(genuine["prompt_ids"],forged["completion_ids"])
                    mean=score["mean_surprisal_nats"]; window=score.get("window8_mean_nats")
                except Exception as exc:
                    mean=None; window=None
                record={**script,"split":split_of(script["script_id"]),
                        "model":args.model,
                        "genuine_text":genuine["text"],"genuine_ids":genuine["completion_ids"],
                        "forgery_text":forged["text"],"forgery_ids":forged["completion_ids"],
                        "prompt_ids":genuine["prompt_ids"],
                        "forgery_mean_surprisal_nats":mean,
                        "forgery_window8_mean_nats":window,
                        "label_genuine":0,"label_forgery":1}
                f.write(json.dumps(record)+"\n"); f.flush(); written+=1
                if written%25==0:
                    print(f"LOW-SURPRISE generated {written} total_done={len(done)+written}",flush=True)
    finally:
        runtime.close()
    total=sum(1 for _ in out.open(encoding="utf-8")) if out.exists() else 0
    print(json.dumps({"dataset":str(out.resolve()),"records":total,"written":written}))
    print("LOW-SURPRISE DATASET PASS" if total else "LOW-SURPRISE DATASET SMOKE")
    return 0 if total else 2

if __name__=="__main__":
    raise SystemExit(main())
