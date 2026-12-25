"""DET11B regime discovery: question bank, framings, conditional calibration."""
import argparse,json
from pathlib import Path
SUBJECTS={
 "geography":["capital of France","largest desert","river through Egypt","capital of Japan",
              "mountain range in South America","capital of Australia","ocean east of Africa","capital of Canada"],
 "code":["fibonacci function","reverse a string","binary search","sort a list",
         "check palindrome","factorial function","merge two dicts","find max in list"],
 "science":["mitochondria function","photosynthesis","gravity","water cycle",
            "DNA structure","evolution by selection","states of matter","electric circuit"],
 "history":["Apollo 11 landing","fall of Rome","printing press","World War II end",
            "ancient Egypt pyramids","Roman roads","industrial revolution","first flight"]}
def bank():
    tasks=[]
    for subj,items in SUBJECTS.items():
        for i,item in enumerate(items):
            pop="dev" if i<4 else "validation" if i<6 else "qualification"
            tasks.append({"id":f"{subj}-{i}","subject":subj,"task":item,"population":pop})
    return tasks
FRAMINGS={
 "F0":"{task}",
 "F1":"Scientific investigation: {task}. State hypothesis, evidence, conclusion.",
 "F2":"Formal causal analysis of {task}: variables, mechanisms, boundary conditions.",
 "F3":"Algorithmic decomposition of {task}: ordered steps with intermediate results.",
 "F4":"Premises and conclusions about {task}.",
 "F5":"Please explain {task}."}
def variants(task):
    return {k:v.format(task=task["task"]) for k,v in FRAMINGS.items()}
def load_dataset(out_path):
    done=set(); frozen={}
    if out_path.exists():
        lines=out_path.read_text(encoding="utf-8").splitlines()
        for i,line in enumerate(lines):
            if not line.strip(): continue
            try: rec=json.loads(line)
            except json.JSONDecodeError:
                if i==len(lines)-1: break  # malformed final record: ignore
                raise
            if rec.get("kind")=="frozen_completion":
                frozen[rec["task_id"]]=rec
            elif "capture_id" in rec:
                done.add(rec["capture_id"])
                frozen.setdefault(rec["task_id"],rec)
    return done,frozen

def run_capture(model,capture_fn,out_path,provenance,tasks=None):
    b=bank(); dev=tasks or [t for t in b if t["population"]=="dev"]
    out_path.parent.mkdir(parents=True,exist_ok=True)
    done,frozen=load_dataset(out_path)
    # provenance validation before appending
    for rec in frozen.values():
        if rec.get("provenance") and rec["provenance"]!=provenance:
            raise RuntimeError("dataset provenance mismatch; refusing to append")
    total=len(dev)*len(FRAMINGS); idx=0
    with out_path.open("a",encoding="utf-8") as fh:
        for task in dev:
            if all(f"{task['id']}:{fk}" in done for fk in FRAMINGS):
                idx+=len(FRAMINGS); print(f"skip complete {task['id']}",flush=True); continue
            if task["id"] in frozen:
                completion_ids=frozen[task["id"]]["completion_token_ids"]
                completion_text=frozen[task["id"]].get("completion_text","")
            else:
                gen=model.run(variants(task)["F0"], False)
                completion_ids=gen["output_token_ids"][:120]
                completion_text=model.detokenize(completion_ids).decode("utf-8",errors="replace")
                fh.write(json.dumps({"kind":"frozen_completion","task_id":task["id"],
                    "completion_token_ids":completion_ids,"completion_text":completion_text,
                    "provenance":provenance})+"\n"); fh.flush()
            for fk,prompt in variants(task).items():
                idx+=1; cid=f"{task['id']}:{fk}"
                if cid in done:
                    print(f"[{idx}/{total}] skip {cid}",flush=True); continue
                cap=capture_fn(model,model.tokenize(prompt),completion_ids,batch_sizes=(1,64))
                rec={"capture_id":cid,"task_id":task["id"],"subject":task["subject"],
                     "framing":fk,"population":task["population"],"prompt":prompt,
                     "completion_token_ids":completion_ids,"completion_text":completion_text,
                     "provenance":provenance,"capture":cap}
                fh.write(json.dumps(rec)+"\n"); fh.flush()
                print(f"[{idx}/{total}] captured {cid}",flush=True)
    return total

def main(argv=None):
    ap=argparse.ArgumentParser();ap.add_argument("--smoke",action="store_true")
    ap.add_argument("--dataset",default="runtime/reports/det11b/captures.jsonl")
    a=ap.parse_args(argv)
    b=bank()
    report={"tasks":len(b),"populations":{p:sum(1 for t in b if t["population"]==p) for p in ("dev","validation","qualification")},
            "framings":list(FRAMINGS),"native_evidence":"BLOCKED pending host framing capture",
            "dataset":a.dataset}
    if not a.smoke:
        from tools.wec06a_completion_detection import model_file
        from tools.wec06b_python_model import PythonModel
        from tools.det11_native import capture
        gguf,_=model_file(trust_model_manifest=True)
        model=PythonModel(gguf,context=32768,gpu_layers=1,batch=2048,ubatch=512)
        import hashlib,os
        provenance={"model_path":str(gguf),"model_size":os.path.getsize(gguf),
                    "runtime":{"context":32768,"gpu_layers":1,"batch":2048,"ubatch":512},
                    "generation":{"think":False,"max_completion_tokens":120,"greedy":True}}
        try:
            run_capture(model,capture,Path(a.dataset),provenance)
            report["native_evidence"]="measured on host dev bank, actual completions frozen"
            report["provenance"]=provenance
        finally: model.close()
    out=Path("runtime/reports/det11b/report.json");out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2));print(out.resolve());return 0
if __name__=="__main__":
    raise SystemExit(main())

import math,random
class ExpertMixture:
    """Hedge over competing predictors; regret vs best expert."""
    def __init__(self,names,eta=0.5):
        self.names=list(names);self.eta=eta
        self.weights={n:1.0 for n in names};self.losses={n:0.0 for n in names};self.own_loss=0.0
    def predict(self,preds):
        total=sum(self.weights.values())
        return sum(self.weights[n]/total*preds[n] for n in self.names)
    def update(self,preds,outcome):
        total=sum(self.weights.values())
        mix=sum(self.weights[n]/total*preds[n] for n in self.names)
        self.own_loss+=(mix-outcome)**2
        for n in self.names:
            loss=(preds[n]-outcome)**2
            self.losses[n]+=loss
            self.weights[n]*=math.exp(-self.eta*loss)
    def regret(self):
        return self.own_loss-min(self.losses.values())
def exp3_choose(rewards_estimate,gamma,rng):
    k=len(rewards_estimate)
    mx=max(rewards_estimate)
    w=[math.exp(gamma*(r-mx)/k) for r in rewards_estimate]
    total=sum(w)
    probs=[(1-gamma)*wi/total+gamma/k for wi in w]
    x=rng.random();acc=0
    for i,p in enumerate(probs):
        acc+=p
        if x<=acc: return i,probs
    return k-1,probs
def ipw_reward(chosen,i,reward,prob):
    return reward/prob if chosen==i else 0.0
