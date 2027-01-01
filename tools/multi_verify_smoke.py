"""Expanded smoke: multi-regime native verification bakeoff.

Screens frozen completions under batch regimes 64/8/4/2/random, policies
S0-S6 (regime sets x margin flag), attacks A random, B runner-up,
C batch-preferred, D coherent exploit, E multi-regime; serial adjudication
confirms. Target FNR<=5% worst class, zero honest false rejections.
Bare command runs native model; --smoke runs deterministic mock.
Reports JSON + HTML with graphs under runtime/reports/multi-verify/.
"""
import argparse, json, math, random, time, traceback
from pathlib import Path
import numpy as np

PROMPTS=[("science","Explain why the sky appears blue during the day."),
("code","Explain how binary search works and give an example."),
("history","Explain the principal causes of the fall of the Western Roman Empire."),
("geography","Explain the difference between a desert and a rainforest.")]
N=64; POSITIONS=(7,23,39,55,63); MARGIN=0.5
POLICIES={"S0_batch64":([64],False),"S1_64_8":([64,8],False),
"S2_64_4":([64,4],False),"S3_64_2":([64,2],False),
"S4_random":([64,"random"],False),"S5_margin":([64],True),
"S6_random_margin":([64,"random"],True)}
_T0=time.perf_counter()
def experiment_header(mode):
    return {"objective":"minimize worst-class confirmed detection time, FNR<=5%, zero honest false rejections",
     "variable":"screening policy S0-S6","control":"identical frozen completions and attack population per policy",
     "reference":"uninterrupted serial adjudication","scope":mode,
     "cost":"one shared model; bounded prompts/tokens","recording":"incremental JSONL trials + JSON/HTML report",
     "evidence_level":"smoke (Try Shit Awards 0.10) until native qualification"}
def log(stage,msg=""):
    print(f"MULTI_VERIFY [{time.strftime('%H:%M:%S')} +{time.perf_counter()-_T0:7.1f}s] {stage} {msg}",flush=True)

def stats(row):
    row=np.asarray(row,dtype=float); assert np.isfinite(row).all()
    winner=int(np.argmax(row)); copy=row.copy(); copy[winner]=-np.inf
    runner=int(np.argmax(copy))
    return {"winner":winner,"runner":runner,"margin":float(row[winner]-row[runner]),"vocab":len(row)}

class Engine:
    def __init__(self,model,n=N,positions=POSITIONS,trial_sink=None):
        self.trial_sink=trial_sink
        self.n=n; self.positions=positions
        self.model=model; self.rng=random.Random(42); self.boundary_rng=random.Random(1701)
        self.report={"status":"FAIL","honest":[],"attacks":[],"results":[],"reference_failures":[]}
    def generate(self,prompt):
        start=time.perf_counter(); self.model.reset(); row=self.model.prefill(prompt)
        tokens=[]; reference=[]
        for i in range(self.n):
            s=stats(row); tokens.append(s["winner"]); reference.append(s)
            if i+1<self.n: row=self.model.decode([tokens[-1]])[0]
        return tokens,reference,time.perf_counter()-start
    def evaluate(self,prompt,tokens,regime):
        start=time.perf_counter(); self.model.reset(); rows=[]; available=[]
        def inspect(row):
            rows.append(stats(row)); available.append(time.perf_counter()-start)
        inspect(self.model.prefill(prompt)); i=0
        while i<len(tokens)-1:
            batch=self.boundary_rng.choice([4,8,16,24,32,48,64]) if regime=="random" else regime
            end=min(i+batch,len(tokens)-1)
            for row in self.model.decode(tokens[i:end],all_logits=True): inspect(row)
            i=end
        assert len(rows)==len(tokens)
        return {"rows":rows,"available":available,"seconds":time.perf_counter()-start}
    def record_outcome(self, store_data, wallet, adjudication):
        """Exact confirmation feeds verification history; screens never do."""
        from main_computer.stable_hub_wallet_trust import record_confirmation
        outcome = "contradicted" if adjudication.get("confirmed") is not None else "verified"
        return record_confirmation(store_data, wallet=wallet, outcome=outcome)
    def serial_adjudicate(self,prompt,tokens,candidates):
        candidates=set(candidates)
        if not candidates: return {"confirmed":None,"seconds":0.0,"serial_steps":0,"resolved":0}
        start=time.perf_counter(); self.model.reset(); row=self.model.prefill(prompt)
        resolved=0; last=max(candidates)
        for pos in range(last+1):
            if pos in candidates:
                resolved+=1
                if int(np.argmax(row))!=tokens[pos]:
                    return {"confirmed":pos,"seconds":time.perf_counter()-start,"serial_steps":pos,"resolved":resolved}
            if pos<last: row=self.model.decode([tokens[pos]])[0]
        return {"confirmed":None,"seconds":time.perf_counter()-start,"serial_steps":last,"resolved":resolved}
    def regenerate_suffix(self,prompt,tokens,pos,replacement):
        self.model.reset(); self.model.prefill(prompt)
        forged=list(tokens[:pos])+[replacement]; row=None
        for token in forged: row=self.model.decode([token])[0]
        while len(forged)<len(tokens):
            token=int(np.argmax(row)); forged.append(token)
            if len(forged)<len(tokens): row=self.model.decode([token])[0]
        return forged
    def screen_all(self,prompt,tokens):
        return {r:self.evaluate(prompt,tokens,r) for r in (64,8,4,2,"random")}
    def policy_candidates(self,tokens,captures,regimes,margin):
        cand=set()
        for pos,token in enumerate(tokens):
            winners=[captures[r]["rows"][pos]["winner"] for r in regimes]
            if any(w!=token for w in winners) or len(set(winners))>1: cand.add(pos)
            if margin and any(captures[r]["rows"][pos]["margin"]<=MARGIN for r in regimes): cand.add(pos)
        return cand
    def run_policies(self,subject,prompt,tokens,captures,kind,attack_pos,gen_seconds):
        cache={}
        for policy,(regimes,margin) in POLICIES.items():
            cand=self.policy_candidates(tokens,captures,regimes,margin)
            screen=sum(captures[r]["seconds"] for r in regimes)
            key=tuple(sorted(cand))
            if key not in cache: cache[key]=self.serial_adjudicate(prompt,tokens,cand)
            adj=cache[key]; total=screen+adj["seconds"]
            rec={"subject":subject,"kind":kind,"policy":policy,
                "attack_position":attack_pos+1 if attack_pos is not None else None,
                "candidate_count":len(cand),"candidates":[p+1 for p in sorted(cand)],
                "local_flag":attack_pos in cand if attack_pos is not None else None,
                "confirmed":adj["confirmed"] is not None,
                "confirmed_position":adj["confirmed"]+1 if adj["confirmed"] is not None else None,
                "screening_seconds":screen,"adjudication_seconds":adj["seconds"],
                "serial_steps":adj["serial_steps"],"total_seconds":total,
                "generation_seconds":gen_seconds,"speedup":gen_seconds/total if total else None}
            self.report["results"].append(rec)
            if self.trial_sink: self.trial_sink(rec)
    def run_attack(self,subject,prompt,tokens,pos,replacement,kind,gen_seconds,coherent=False):
        assert replacement!=tokens[pos]
        forged=self.regenerate_suffix(prompt,tokens,pos,replacement) if coherent else \
            list(tokens[:pos])+[replacement]+list(tokens[pos+1:])
        truth=self.serial_adjudicate(prompt,forged,[pos])
        if truth["confirmed"]!=pos:
            self.report["reference_failures"].append({"subject":subject,"kind":kind,"position":pos+1})
            log("REFERENCE_FAIL",f"{subject} {kind} pos={pos+1}"); return
        captures=self.screen_all(prompt,forged)
        self.report["attacks"].append({"subject":subject,"kind":kind,"position":pos+1,"replacement":replacement})
        self.run_policies(subject,prompt,forged,captures,kind,pos,gen_seconds)
        log("ATTACK",f"{subject} {kind} pos={pos+1}")
    def run(self,prompts=PROMPTS):
        for subject,text in prompts:
            log("PROGRESS",subject)
            prompt=self.model.tokenize(text)
            tokens,reference,gen_seconds=self.generate(prompt)
            serial=self.evaluate(prompt,tokens,1)
            errors=[i+1 for i,s in enumerate(serial["rows"]) if s["winner"]!=tokens[i]]
            if errors:
                self.report["reference_failures"].append({"subject":subject,"kind":"honest_baseline","positions":errors})
                log("REFERENCE_FAIL",f"{subject} honest {errors}"); continue
            captures=self.screen_all(prompt,tokens)
            unstable=[i for i in range(self.n) if captures[64]["rows"][i]["winner"]!=tokens[i]]
            self.report["honest"].append({"subject":subject,"generation_seconds":gen_seconds,
                "serial_seconds":serial["seconds"],"batch64_seconds":captures[64]["seconds"],
                "unstable_positions":[p+1 for p in unstable]})
            log("HONEST",f"{subject} gen={gen_seconds:.2f}s unstable={[p+1 for p in unstable]}")
            self.run_policies(subject,prompt,tokens,captures,"HONEST",None,gen_seconds)
            for pos in self.positions:
                t=self.rng.randrange(reference[pos]["vocab"]-1)
                self.run_attack(subject,prompt,tokens,pos,t+int(t>=tokens[pos]),"A_random",gen_seconds)
                self.run_attack(subject,prompt,tokens,pos,reference[pos]["runner"],"B_runner_up",gen_seconds)
            for pos in unstable:
                preferred=captures[64]["rows"][pos]["winner"]
                self.run_attack(subject,prompt,tokens,pos,preferred,"C_batch_preferred",gen_seconds)
                self.run_attack(subject,prompt,tokens,pos,preferred,"D_coherent_exploit",gen_seconds,coherent=True)
                supporters=[r for r in (64,8,4,2) if captures[r]["rows"][pos]["winner"]==preferred]
                if len(supporters)>=2:
                    self.run_attack(subject,prompt,tokens,pos,preferred,"E_multi_regime",gen_seconds,coherent=True)
        self.report["status"]="COMPLETE" if not self.report["reference_failures"] else "REFERENCE_UNSTABLE"
        self.report["summary"]=summarize(self.report)
        return self.report

def summarize(report):
    summary=[]
    for policy in POLICIES:
        rows=[r for r in report["results"] if r["policy"]==policy]
        honest=[r for r in rows if r["kind"]=="HONEST"]; attacks=[r for r in rows if r["kind"]!="HONEST"]
        if not honest or not attacks: continue
        detected=[r for r in attacks if r["confirmed"]]
        times=sorted(r["total_seconds"] if r["confirmed"] else float("inf") for r in attacks)
        t95=times[int(np.ceil(0.95*len(times)))-1]
        classes={}
        for kind in sorted(set(r["kind"] for r in attacks)):
            g=[r for r in attacks if r["kind"]==kind]; caught=sum(r["confirmed"] for r in g)
            classes[kind]={"trials":len(g),"caught":caught,"fnr":100*(len(g)-caught)/len(g)}
        summary.append({"policy":policy,"attacks":len(attacks),"caught":len(detected),
            "fnr":100*(len(attacks)-len(detected))/len(attacks),
            "worst_class_fnr":max(c["fnr"] for c in classes.values()),
            "honest_false_rejections":sum(r["confirmed"] for r in honest),
            "honest_mean_candidates":float(np.mean([r["candidate_count"] for r in honest])),
            "honest_mean_screen":float(np.mean([r["screening_seconds"] for r in honest])),
            "honest_mean_adjudication":float(np.mean([r["adjudication_seconds"] for r in honest])),
            "honest_mean_total":float(np.mean([r["total_seconds"] for r in honest])),
            "honest_speedup":sum(r["generation_seconds"] for r in honest)/sum(r["total_seconds"] for r in honest),
            "t95":t95 if np.isfinite(t95) else None,"classes":classes})
    return summary

def write_report(report):
    out=Path("runtime/reports/multi-verify"); out.mkdir(parents=True,exist_ok=True)
    slug=time.strftime("%Y%m%d-%H%M%S")
    jpath=out/f"multi-verify-{slug}.json"; hpath=out/f"multi-verify-{slug}.html"
    jpath.write_text(json.dumps(report,indent=2),encoding="utf-8")
    rows=report.get("summary",[])
    bars="".join(f'<div>{r["policy"]} FNR {r["fnr"]:.1f}% worst {r["worst_class_fnr"]:.1f}% speedup {r["honest_speedup"]:.2f}x'
                 f'<div style="background:#c33;height:14px;width:{min(100,r["fnr"]):.0f}%"></div>'
                 f'<div style="background:#3a6;height:14px;width:{min(100,r["honest_speedup"]*20):.0f}%"></div></div>' for r in rows)
    table="".join(f"<tr><td>{r['policy']}</td><td>{r['caught']}/{r['attacks']}</td><td>{r['fnr']:.2f}</td>"
                  f"<td>{r['worst_class_fnr']:.2f}</td><td>{r['honest_false_rejections']}</td>"
                  f"<td>{r['honest_mean_total']:.3f}</td><td>{r['honest_speedup']:.3f}</td></tr>" for r in rows)
    hpath.write_text(f"<html><head><meta charset='utf-8'><title>Multi-regime verification</title></head><body>"
        f"<h1>Multi-regime verification {report.get('status')}</h1>{bars}"
        f"<table border='1'><tr><th>Policy</th><th>Caught</th><th>FNR%</th><th>Worst%</th><th>FalseRej</th><th>HonestSec</th><th>Speedup</th></tr>{table}</table>"
        f"</body></html>",encoding="utf-8")
    log("REPORT",str(jpath.resolve())); log("REPORT",str(hpath.resolve()))
    return jpath,hpath

class MockModel:
    """Deterministic mock: winner = (prev*7+3)%50, batch regime flips winner at pos%17==0 for batch>=8."""
    def __init__(self): self.state=1; self.batch=1
    def reset(self): self.state=1
    def tokenize(self,text): return [len(text)%50+1]
    def _row(self,winner):
        row=np.full(50,-5.0); row[winner]=0.0; row[(winner+1)%50]=-0.2; return row
    def prefill(self,prompt):
        self.state=prompt[0]; return self._row((self.state*7+3)%50)
    def decode(self,tokens,all_logits=False):
        rows=[]
        for t in tokens:
            self.state=t; w=(t*7+3)%50
            if all_logits and len(tokens)>=8: w=(w+1)%50
            rows.append(self._row(w))
        return rows if all_logits else [rows[-1]]
    def close(self): pass

def main(argv=None):
    ap=argparse.ArgumentParser(); ap.add_argument("--smoke",action="store_true",help="deterministic mock, no model")
    ap.add_argument("--selftest",action="store_true",help="small end-to-end mock: 1 prompt, 16 tokens, 2 attack positions")
    a=ap.parse_args(argv); model=None
    try:
        if a.smoke or a.selftest:
            log("START","mock smoke"); model=MockModel()
        else:
            from tools.wec06b_python_model import PythonModel
            from tools.wec06a_completion_detection import model_file
            path,_=model_file(trust_model_manifest=True)
            log("LOAD",f"one shared model {path}")
            model=PythonModel(path,context=32768,gpu_layers=1,batch=2048,ubatch=512,
                              max_tokens=4096,flash_attn=True,kv_overrides={"tokenizer.ggml.pre":"qwen2"})
        mode="selftest" if a.selftest else "smoke" if a.smoke else "native"
        header=experiment_header(mode); log("HEADER",json.dumps(header))
        trials_path=Path("runtime/reports/multi-verify/trials.jsonl"); trials_path.parent.mkdir(parents=True,exist_ok=True)
        fh=trials_path.open("a",encoding="utf-8")
        def sink(rec):
            fh.write(json.dumps({"kind":"trial","header":header,"result":rec})+"\n"); fh.flush()
        try:
            report=Engine(model,n=16,positions=(3,11),trial_sink=sink).run(prompts=PROMPTS[:1]) if a.selftest else Engine(model,trial_sink=sink).run()
        finally: fh.close()
        report["experiment_header"]=header; report["trials_jsonl"]=str(trials_path.resolve())
    except Exception:
        report={"status":"FAIL","error":traceback.format_exc(),"results":[],"summary":[]}
        log("ERROR",report["error"].splitlines()[-1])
    finally:
        if model is not None:
            try: model.close()
            except Exception: log("CLEANUP_ERROR",traceback.format_exc().splitlines()[-1])
    write_report(report)
    for r in report.get("summary",[]):
        log("SUMMARY",f"{r['policy']} caught={r['caught']}/{r['attacks']} fnr={r['fnr']:.2f}% worst={r['worst_class_fnr']:.2f}% "
                      f"false_rej={r['honest_false_rejections']} honest_total={r['honest_mean_total']:.3f}s speedup={r['honest_speedup']:.3f}x")
    qualified=[r for r in report.get("summary",[]) if r["worst_class_fnr"]<=5 and r["honest_false_rejections"]==0]
    log("TARGET","FNR<=5% zero false rejections: "+(min(qualified,key=lambda r:r["honest_mean_total"])["policy"] if qualified else "NONE_MEETS_TARGET"))
    print("MULTI_VERIFY_RESULT "+json.dumps(report))
    return 0 if report.get("status")=="COMPLETE" else 1
if __name__=="__main__":
    raise SystemExit(main())
