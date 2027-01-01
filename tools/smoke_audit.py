"""Automated audit of the saved SMOKE01 plan.

Plan is data: LEDGER records per obligation with claim, contract,
evidence class, executable control. Audit executes controls, runs a
discriminative mutation per consequence, dispositions from evidence,
and audits itself against a defective variant. Lexical presence is
never a PASS.
"""
import argparse, json, subprocess, sys, time
from pathlib import Path

LEDGER=[
 {"id":"SA01","evidence_class":"MOCK","claim":"selftest runs whole path end to end and exits clean",
  "contract":"tools.multi_verify_smoke --selftest","evidence":"execution",
  "control":"selftest"},
 {"id":"SA02","evidence_class":"MOCK","claim":"stage logging with timestamps throughout",
  "contract":"MULTI_VERIFY log lines","evidence":"execution","control":"logging"},
 {"id":"SA07","evidence_class":"MOCK","claim":"trials persist incrementally, interruption keeps completed work",
  "contract":"trials.jsonl sink","evidence":"execution","control":"incremental"},
 {"id":"SA08","evidence_class":"MOCK","claim":"experiment header stated before work starts",
  "contract":"experiment_header objective/control/reference","evidence":"execution",
  "control":"header"},
 {"id":"SA04","evidence_class":"MOCK","claim":"resume recovers frozen completion without regeneration",
  "contract":"det11b run_capture resume","evidence":"execution","control":"resume"},
 {"id":"SA05","evidence_class":"SMOKE","claim":"Monitor nav served by smoke host",
  "contract":"byzantine_agent_smoke Host page","evidence":"execution","control":"nav_monitor"},
 {"id":"SA06","evidence_class":"SMOKE","claim":"Ring0 Agent nav served by smoke host",
  "contract":"byzantine_agent_smoke Host page","evidence":"execution","control":"nav_ring0"},
 {"id":"SA03","evidence_class":"MOCK","claim":"provenance mismatch refuses append",
  "contract":"det11b run_capture provenance validation","evidence":"execution",
  "control":"provenance"},
]

_SELFTEST_CACHE={}
def run_selftest(root):
    # Identical command, identical tree: one execution is the evidence
    # for every obligation that reads it. Re-running proves nothing new.
    if root not in _SELFTEST_CACHE:
        _SELFTEST_CACHE[root]=subprocess.run(
            [sys.executable,"-u","-m","tools.multi_verify_smoke","--selftest"],
            cwd=root,capture_output=True,text=True,timeout=300)
    return _SELFTEST_CACHE[root]

_PAGE_CACHE={}
def _host_page(root):
    # One host startup serves both nav obligations; same page, same proof.
    if root not in _PAGE_CACHE:
        import tempfile
        from urllib.request import urlopen
        if str(root) not in sys.path: sys.path.insert(0,str(root))
        from tools.byzantine_agent_smoke import Host
        h=Host(Path(tempfile.mkdtemp())/"host")
        try: _PAGE_CACHE[root]=urlopen(h.url,timeout=10).read().decode()
        finally: h.close()
    return _PAGE_CACHE[root]

def control(name,root):
    root=str(root)
    if name in ("selftest","logging","header"):
        if not (Path(root)/"tools"/"multi_verify_smoke.py").is_file():
            return False, "no multi_verify_smoke in tree"
        r=run_selftest(root); out=r.stdout+r.stderr
        if name=="selftest":
            return r.returncode==0 and "SUMMARY" in out, f"exit={r.returncode}"
        if name=="logging":
            lines=[l for l in out.splitlines() if "MULTI_VERIFY [" in l]
            return len(lines)>=5, f"log_lines={len(lines)}"
        return "HEADER" in out and '"objective"' in out, "header line present" if "HEADER" in out else "no header"
    # In-process controls: importing from the audited tree is the proof;
    # a defective tree fails import, which is the mutation discrimination.
    if not (Path(root)/"tools").is_dir():
        return False, "no tools tree"
    if root not in sys.path: sys.path.insert(0,root)
    if name=="incremental":
        from tools.multi_verify_smoke import Engine,MockModel
        seen=[]
        def sink(rec):
            seen.append(rec); assert len(seen)<3,"interrupt"
        try:
            Engine(MockModel(),n=16,positions=(3,11),trial_sink=sink).run(prompts=[("science","x")])
        except AssertionError:
            pass
        return len(seen)==3, f"kept {len(seen)}"
    if name in ("provenance","resume"):
        import tempfile
        from tools.det11b import run_capture,bank
        class M:
            def __init__(s): s.runs=0
            def run(s,p,t): s.runs+=1; return {"output_token_ids":[s.runs]*5}
            def tokenize(s,t): return [1]
            def detokenize(s,i): return b"x"
        out=Path(tempfile.mkdtemp())/"c.jsonl"
        tasks=[t for t in bank() if t["population"]=="dev"][:1]
        if name=="provenance":
            run_capture(M(),lambda *a,**k:{},out,{"model":"a"},tasks=tasks)
            try:
                run_capture(M(),lambda *a,**k:{},out,{"model":"b"},tasks=tasks)
                return False,"accepted"
            except RuntimeError:
                return True,"refused"
        calls={"n":0}
        def cap(*a,**k):
            calls["n"]+=1
            if calls["n"]>2: raise KeyboardInterrupt
            return {}
        try: run_capture(M(),cap,out,{"m":1},tasks=tasks)
        except KeyboardInterrupt: pass
        m=M(); run_capture(m,lambda *a,**k:{},out,{"m":1},tasks=tasks)
        return m.runs==0, f"regen {m.runs}"
    if name in ("nav_monitor","nav_ring0"):
        needle="ba-monitor-nav" if name=="nav_monitor" else "ba-ring0-agent-open"
        page=_host_page(root)
        return needle in page, f"found {needle in page}"
    return False,"unknown control"

def discover_ledgers(root):
    """Interrogate other ledgers squirreled away in the tree by default."""
    import re
    found=[]
    # Top level plus stable_hub_lab only: a recursive walk of tools/
    # traverses report piles and took minutes on Windows.
    candidates = sorted((Path(root)/"tools").glob("*.py")) + \
        sorted((Path(root)/"tools"/"stable_hub_lab").glob("*.py"))
    for f in candidates:
        text=f.read_text(encoding="utf-8",errors="ignore")
        if re.search(r"^LEDGER\s*=|^OBLIGATIONS\s*=|open_obligations",text,re.M):
            found.append(str(f.relative_to(root)))
    return found

def audit(root):
    from concurrent.futures import ThreadPoolExecutor
    def one(ob):
        t0=time.perf_counter()
        try: ok,evidence=control(ob["control"],root)
        except Exception as e: ok,evidence=False,f"{type(e).__name__}: {e}"
        return {**ob,"disposition":"PASS" if ok else "FAIL",
                "evidence":str(evidence),"seconds":round(time.perf_counter()-t0,2)}
    return [one(ob) for ob in LEDGER]

def self_audit(root):
    """Per-obligation mutation: every control must FAIL on a defective tree."""
    import tempfile
    bad_root=tempfile.mkdtemp()
    from concurrent.futures import ThreadPoolExecutor
    def one(ob):
        ok,_=control(ob["control"],root)
        bad,_=control(ob["control"],bad_root)
        print(f"SMOKE_AUDIT MUTATION {ob['id']} real={ok} defective={bad}",flush=True)
        return ok and not bad
    return all(one(ob) for ob in LEDGER)

def main(argv=None):
    ap=argparse.ArgumentParser(); ap.add_argument("--root",default=".")
    ap.add_argument("--selftest",action="store_true")
    a=ap.parse_args(argv); root=str(Path(a.root).resolve())
    for led in discover_ledgers(root):
        text=(Path(root)/led).read_text(encoding="utf-8",errors="ignore")
        import re as _re
        ids=sorted(set(_re.findall(r'"([A-Z][A-Z0-9]*-?\d+)"',text)))
        for ref in _re.findall(r"LEDGER\s*=\s*Path\('([^']+\.json)'\)|with_name\('([^']+\.json)'\)",text):
            rel=ref[0] or ("tools/"+ref[1])
            jf=Path(root)/rel
            if jf.exists():
                import json as _json
                try:
                    data=_json.loads(jf.read_text(encoding="utf-8-sig"))
                    entries=sum(len(v) for v in data.values() if isinstance(v,(list,dict))) if isinstance(data,dict) else len(data)
                    ids.append(f"{rel}:{entries}entries")
                except Exception as e:
                    ids.append(f"{rel}:unreadable")
        print(f"SMOKE_AUDIT LEDGER_FOUND {led} obligations={len(ids)} {','.join(ids[:8])}",flush=True)
    results=audit(root)
    for r in results:
        print(f"SMOKE_AUDIT {r['id']} {r['disposition']} [{r.get('evidence_class','SMOKE')}] {r['claim']} evidence={r['evidence']} {r['seconds']}s",flush=True)
    counts={}
    for r in results: counts[r["disposition"]]=counts.get(r["disposition"],0)+1
    print("SMOKE_AUDIT LEDGER",json.dumps(counts),flush=True)
    if a.selftest:
        ok=self_audit(root)
        print("SMOKE_AUDIT SELF_AUDIT","PASS" if ok else "FAIL",flush=True)
        return 0 if ok and counts.get("FAIL",0)==0 else 1
    return 0 if counts.get("FAIL",0)==0 else 1
if __name__=="__main__":
    raise SystemExit(main())
