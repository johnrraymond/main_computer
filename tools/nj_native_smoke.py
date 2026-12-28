"""NJ_VERI12: independent real-model generation, native packet verification, economics.

The only worker payload used by a verifier is a bounded list of token IDs.
Reference row digests stay at the test coordinator and never enter a candidate.
"""
from __future__ import annotations
import argparse, hashlib, json, math, os
from pathlib import Path
import queue, statistics, subprocess, sys, threading, time, uuid

MODEL_SHA="daea797ee6a0390bb39e5326cc8655400d2adaff038a9ef663991723546af1f5"
VOCAB=248320
PROMPT="Write a detailed explanation of how a computer processes information, including memory, arithmetic, instructions, and storage. Write at least 1500 words."

def require(ok,message):
    if not ok: raise RuntimeError(message)

def token_list(values,count):
    require(isinstance(values,list) and len(values)==count and all(type(t) is int and 0<=t<VOCAB for t in values),"invalid token packet")
    return values[:]

def commitment(prompt_ids,tokens):
    return hashlib.sha256(json.dumps([prompt_ids,tokens],separators=(",",":")).encode()).hexdigest()

def compare(claim,ref,candidate,*,audit=True):
    n=len(claim)
    r=token_list(ref["predicted"],n); c=token_list(candidate["predicted"],n)
    bad=[i for i,(a,b) in enumerate(zip(claim,c)) if a!=b]
    rb=[i for i,(a,b) in enumerate(zip(claim,r)) if a!=b]
    result=dict(accepted=not bad,oracle_accepted=not rb,mismatches=bad,oracle_mismatches=rb,
                prediction_exact=r==c)
    if audit:
        for x in (ref,candidate):
            h=x["row_sha256"]
            require(len(h)==n and all(isinstance(s,str) and len(s)==64 and all(k in "0123456789abcdef" for k in s) for s in h),"invalid row digest coverage")
        dif=[i for i,(a,b) in enumerate(zip(ref["row_sha256"],candidate["row_sha256"])) if a!=b]
        result.update(logits_exact=not dif,differing_rows=dif,compared_logit_words=n*VOCAB)
    return result

def cases_for(tokens):
    cases={"honest":tokens[:]}
    for i in sorted({0,len(tokens)//2,len(tokens)-1}):
        a=tokens[:]; a[i]=(a[i]+1)%VOCAB; cases[f"mutation_{i}"]=a
    return cases

def gate(cases,oracle,candidate,production,worker_times,score_times):
    comparisons={key:compare(claim,oracle[key],candidate[key]) for key,claim in cases.items()}
    honest=comparisons["honest"]
    oracle_valid=honest["oracle_accepted"] and all(
        x["oracle_mismatches"] and x["oracle_mismatches"][0]==int(k.split("_")[1])
        for k,x in comparisons.items() if k!="honest")
    production_valid=all(compare(cases["honest"],oracle["honest"],r,audit=False)["prediction_exact"] for r in production)
    exact=all(x["logits_exact"] and x["prediction_exact"] for x in comparisons.values())
    mutations=all(not x["accepted"] and x["mismatches"] and
        x["mismatches"][0]==int(k.split("_")[1]) for k,x in comparisons.items() if k!="honest")
    w=statistics.median(worker_times); v=statistics.median(score_times)
    require(w>0 and v>0 and math.isfinite(w) and math.isfinite(v),"invalid timing")
    economics=v<w
    paths=all(r.get("axis2_graph_builds",0)>0 and r.get("indexed_graph_builds",0)>0 for r in candidate.values())
    gates=dict(oracle_valid=bool(oracle_valid),honest_accepted=honest["accepted"],mutations_rejected=bool(mutations),
               entire_logits_exact=exact,production_predictions_exact=production_valid,
               native_paths_constructed=paths,warm_wall_economics=economics)
    return dict(gates=gates,accepted=all(gates.values()),comparisons=comparisons,
                worker_wall_median=w,verify_wall_median=v,cost_ratio=v/w,speedup=w/v)

def peak_working_set(pid):
    """OS peak resident working set, not GPU VRAM or pagefile usage."""
    try:
        if sys.platform.startswith("win"):
            import ctypes as C
            from ctypes import wintypes as W
            class Counters(C.Structure):
                _fields_=[("cb",W.DWORD),("PageFaultCount",W.DWORD)]+[
                    (k,C.c_size_t) for k in ("PeakWorkingSetSize","WorkingSetSize",
                    "QuotaPeakPagedPoolUsage","QuotaPagedPoolUsage","QuotaPeakNonPagedPoolUsage",
                    "QuotaNonPagedPoolUsage","PagefileUsage","PeakPagefileUsage")]
            kernel=C.WinDLL("kernel32",use_last_error=True)
            kernel.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD]; kernel.OpenProcess.restype=W.HANDLE
            kernel.CloseHandle.argtypes=[W.HANDLE];kernel.CloseHandle.restype=W.BOOL
            fn=C.WinDLL("psapi",use_last_error=True).GetProcessMemoryInfo
            fn.argtypes=[W.HANDLE,C.POINTER(Counters),W.DWORD];fn.restype=W.BOOL
            h=kernel.OpenProcess(0x0410,False,pid)
            if not h:return None
            try:
                c=Counters();c.cb=C.sizeof(c)
                return int(c.PeakWorkingSetSize) if fn(h,C.byref(c),c.cb) else None
            finally:kernel.CloseHandle(h)
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmHWM:"):return int(line.split()[1])*1024
    except (OSError,AttributeError,ValueError):pass
    return None

class Peer:
    """One model-owning OS process. No shared address space or checkpoint handoff."""
    def __init__(self,cmd,prompt,mode,timeout):
        self.q=queue.Queue(); self.timeout=timeout
        env=os.environ.copy()
        env.pop("NJ_NATIVE_VERIFY",None)
        env.pop("GGML_BACKEND_PATH",None)
        if mode: env["NJ_NATIVE_VERIFY"]=str(mode)
        self.proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
            stderr=None,text=True,encoding="utf-8",errors="replace",bufsize=1,env=env)
        def read():
            try:
                for line in self.proc.stdout:
                    if line.startswith("NJ "): self.q.put(line[3:])
            finally: self.q.put(None)
        threading.Thread(target=read,daemon=True).start()
        try:
            self.ready,_=self.request(prompt)
            require(self.ready.get("ready") is True and self.ready.get("vocab")==VOCAB,"invalid peer identity")
        except BaseException: self.close(); raise
    def request(self,line):
        start=time.perf_counter()
        self.proc.stdin.write(line+"\n"); self.proc.stdin.flush()
        try: item=self.q.get(timeout=self.timeout)
        except queue.Empty: raise RuntimeError("peer response timed out")
        require(item is not None,f"peer exited: {self.proc.poll()}")
        data=json.loads(item)
        require(isinstance(data,dict),"peer response malformed")
        wall=time.perf_counter()-start
        data["process_peak_working_set_bytes"]=peak_working_set(self.proc.pid)
        return data,wall
    def close(self):
        if self.proc.poll() is None:
            try:
                self.proc.stdin.write("QUIT\n"); self.proc.stdin.flush()
                self.proc.wait(timeout=15)
            except (OSError,subprocess.TimeoutExpired): self.proc.kill(); self.proc.wait()
        self.proc.stdin.close(); self.proc.stdout.close()
    def __enter__(self):return self
    def __exit__(self,*exc):self.close()

def file_sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda:f.read(8*1024*1024),b""):h.update(block)
    return h.hexdigest()

def evaluate(args,report):
    runner=Path(args.runner).resolve(); model=Path(args.model).resolve()
    require(runner.is_file() and model.is_file(),"runner/model not found")
    require("\n" not in args.prompt and "\r" not in args.prompt,"prompt must be one line")
    start=time.perf_counter()
    require(file_sha(model)==MODEL_SHA,"GGUF SHA-256 differs from qualified qwen4 model")
    report["model_hash_seconds"]=time.perf_counter()-start
    report["runner_sha256"]=file_sha(runner)
    report["model_sha256"]=MODEL_SHA
    report["settings"]={k:getattr(args,k) for k in ("count","chunk","gpu_layers","threads","context","repeats","native_worker")}
    print("MODEL HASH PASS; independent worker",flush=True)
    def peer(role,*,installed=False,mode=0):
        cmd=([sys.executable,"-u","-m","tools.nj_native.installed"] if installed else [str(runner)])
        return Peer(cmd+[str(model),role,str(args.gpu_layers),str(args.threads),str(args.chunk),
                        str(args.context),str(args.count)],args.prompt,mode,args.timeout)
    worker_times=[]; worker_memory=[]; tokens=None
    with peer("worker",installed=not args.native_worker) as w:
        report["worker_identity"]=w.ready
        prompt_ids=w.ready["prompt_ids"]
        require(isinstance(prompt_ids,list) and prompt_ids,"prompt identity absent")
        token_list(prompt_ids,len(prompt_ids))
        for i in range(args.repeats+1):
            row,wall=w.request("GENERATE")
            t=token_list(row["tokens"],args.count)
            require(tokens is None or t==tokens,"worker generation is not repeatable")
            tokens=t
            if i:worker_times.append(wall)
            worker_memory.append(row["process_peak_working_set_bytes"])
            print("WORKER",i,"warm" if i else "first",round(wall,4),flush=True)
        require(w.proc.poll() is None,"worker failed")
    require(w.proc.poll()==0,"worker exit failed")
    report["commitment"]=commitment(prompt_ids,tokens)
    report["worker_wall_samples"]=worker_times
    report["worker_peak_working_set_bytes"]=max((v for v in worker_memory if v is not None),default=None)
    # Mutations are set after the worker exits. No digest or state is sent to any verifier.
    cases=cases_for(tokens)
    def command(kind,token_ids):return kind+" "+" ".join(map(str,token_ids))
    def verify_role(role,*,installed=False,mode=0,score=False):
        results={}; production=[]; times=[]
        with peer(role,installed=installed,mode=mode) as p:
            require(p.ready["prompt_ids"]==prompt_ids,"independent requester tokenization differs")
            for key,claim in cases.items():
                row,wall=p.request(command("VERIFY",claim))
                row["coordinator_wall_seconds"]=wall
                results[key]=row
                print(role,mode,key,round(wall,4),flush=True)
            if score:
                for i in range(args.repeats+1):
                    row,wall=p.request(command("SCORE",tokens))
                    require(not row.get("row_sha256"),"production unexpectedly auditing full logits")
                    if i:production.append(row);times.append(wall)
                    print(role,mode,"PRODUCTION",i,round(wall,4),flush=True)
            identity=p.ready
        require(p.proc.poll()==0,"requester exit failed")
        return results,production,times,identity
    oracle,_,_,identity=verify_role("oracle",installed=not args.native_worker)
    report["oracle_identity"]=identity
    if not args.native_worker:
        native,_,_,native_identity=verify_role("oracle")
        parity={k:compare(claim,oracle[k],native[k]) for k,claim in cases.items()}
        report["native_baseline_identity"]=native_identity
        report["installed_vs_native_serial"]=parity
        report["native_baseline_equal"]=all(x["logits_exact"] and x["prediction_exact"] for x in parity.values())
    else:
        report["native_baseline_equal"]=True
        native=oracle
    report["arms"]={}
    # Ordinary batching is a negative/control arm, never a silent fallback.
    for name,role,mode in [("ordinary","ordinary",0)]+[(str(m),"candidate",m) for m in args.modes]:
        try:
            rows,prods,times,identity=verify_role(role,mode=mode,score=True)
            result=gate(cases,oracle,rows,prods,worker_times,times)
            result["identity"]=identity
            result["warm_wall_samples"]=times
            result["peak_working_set_bytes"]=max((r["process_peak_working_set_bytes"] for r in list(rows.values())+prods if r["process_peak_working_set_bytes"] is not None),default=None)
            result["same_build_comparisons"]={k:compare(claim,native[k],rows[k]) for k,claim in cases.items()}
            result["same_build_exact"]=all(x["logits_exact"] and x["prediction_exact"] for x in result["same_build_comparisons"].values())
            result["native_graph_build_counts"]={k:{x:r[x] for x in ("axis2_graph_builds","indexed_graph_builds")} for k,r in rows.items()}
            report["arms"][name]=result
            print(role,mode,json.dumps(result["gates"]),"RATIO",result["cost_ratio"],flush=True)
        except Exception as exc:
            report["arms"][name]={"accepted":False,"error":f"{type(exc).__name__}: {exc}"}
            print(role,mode,"BLOCKED",report["arms"][name]["error"],flush=True)
    qualified=[k for k,v in report["arms"].items() if k!="ordinary" and v["accepted"]]
    report["qualified_modes"]=qualified
    report["status"]="PASS" if qualified and report["native_baseline_equal"] and not args.native_worker else (
        "NATIVE_ONLY_PASS" if qualified and args.native_worker else "BLOCKED")
    report["scope"]="fixed prompt, deterministic greedy token correctness; not proof of historical execution or device-independent parity"

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--runner",required=True)
    p.add_argument("--model",default=str(Path.home()/".ollama/models/blobs"/("sha256-"+MODEL_SHA)))
    p.add_argument("--live",action="store_true",required=True)
    p.add_argument("--native-worker",action="store_true",help="qualify candidate against its own native baseline only, not installed runtime")
    p.add_argument("--count",type=int,default=128);p.add_argument("--chunk",type=int,default=16)
    p.add_argument("--context",type=int,default=1024);p.add_argument("--gpu-layers",type=int,default=1)
    p.add_argument("--threads",type=int,default=6);p.add_argument("--repeats",type=int,default=2)
    p.add_argument("--timeout",type=float,default=900);p.add_argument("--prompt",default=PROMPT)
    p.add_argument("--modes",nargs="+",type=int,choices=(1,2),default=[2,1])
    a=p.parse_args()
    if not 3<=a.count<=8192 or not 2<=a.chunk<=16 or not a.count+1<a.context<=16384 or not 1<=a.repeats<=5 or a.threads<1 or a.gpu_layers<0 or a.timeout<=0:
        p.error("invalid bounded inference settings")
    path=Path("runtime/reports/ring3-verification/NJ_VERI12")/("run-"+uuid.uuid4().hex[:12])/"report.json"
    report={"status":"BLOCKED"}
    try:evaluate(a,report)
    except Exception as exc:
        report.update(status="BLOCKED",error=f"{type(exc).__name__}: {exc}")
        print("BLOCKED:",report["error"],file=sys.stderr)
    finally:
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(report,indent=2),encoding="utf-8")
        print("NJ_VERI12",report["status"],"REPORT",path,flush=True)
    return 0 if report["status"]=="PASS" else 2
if __name__=="__main__": sys.exit(main())
