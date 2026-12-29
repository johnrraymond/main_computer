"""Fail-closed whole-model economics, independent model-owning Python processes."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import queue
import statistics
import subprocess
import sys
import threading
import time
import uuid
from .full_peer import ids,VOCAB,require

SHA="daea797ee6a0390bb39e5326cc8655400d2adaff038a9ef663991723546af1f5"
# Authoritative requester token IDs from the earlier installed worker receipt.
PROMPT_IDS=[7734,264,11346,15673,314,1204,264,6165,11036,1928,11,2583,4779,11,33633,11,10895,11,321,5638,13,9357,506,3140,220,16,20,15,15,4105,13]

def hash_file(p):
    h=hashlib.sha256()
    with open(p,"rb") as f:
        for x in iter(lambda:f.read(8*1024**2),b""):h.update(x)
    return h.hexdigest()

def cases(tokens):
    result={"honest":list(tokens)}
    for i in sorted({0,len(tokens)//2,len(tokens)-1}):
        t=list(tokens);t[i]=(t[i]+1)%VOCAB
        result[f"mutation_{i}"]=t
    return result

def inspect(claim,oracle,verification,score):
    n=len(claim)
    rows=[ids(x["predicted"],n) for x in (oracle,verification,score)]
    require(all(len(x)==n for x in rows),"incomplete predictions")
    hashes=[x["row_sha256"] for x in (oracle,verification)]
    require(all(len(h)==n and all(isinstance(v,str) and len(v)==64 and
                all(c in "0123456789abcdef" for c in v) for v in h) for h in hashes),
                "invalid logit digests")
    dif=[i for i,(a,b) in enumerate(zip(*hashes)) if a!=b]
    bad=[[i for i,(t,p) in enumerate(zip(claim,r)) if t!=p] for r in rows]
    return dict(oracle_mismatches=bad[0],verify_mismatches=bad[1],score_mismatches=bad[2],
                logits_exact=not dif,differing_rows=dif,predictions_exact=rows[0]==rows[1]==rows[2])

def qualify(packets,oracle,verify,score,worker_samples,score_samples,warm_predictions,chunk):
    comparison={k:inspect(tokens,oracle[k],verify[k],score[k]) for k,tokens in packets.items()}
    def verdict_good(k,r):
        expected=None if k=="honest" else int(k.split("_")[-1])
        return all((not r[x] if expected is None else bool(r[x] and r[x][0]==expected))
            for x in ("oracle_mismatches","verify_mismatches","score_mismatches"))
    w=statistics.median(worker_samples);v=statistics.median(score_samples)
    require(w>0 and v>0 and math.isfinite(w) and math.isfinite(v),"invalid timing")
    def batch_coverage(x):
        b=x.get("decode_batches")
        return (isinstance(b,list) and bool(b) and all(type(t) is int and 1<=t<=chunk for t in b)
                and sum(b)==len(packets["honest"])-1 and max(b)>1)
    gates={"all_verdicts_correct":all(verdict_good(k,r) for k,r in comparison.items()),
           "all_logits_exact":all(r["logits_exact"] for r in comparison.values()),
           "all_predictions_exact":all(r["predictions_exact"] for r in comparison.values()),
           "warm_score_repeatable":all(r["predicted"]==oracle["honest"]["predicted"] for r in warm_predictions),
           "actual_batched_decode":all(batch_coverage(r) for r in [*verify.values(),*score.values(),*warm_predictions]),
           "warm_wall_economics":v<w}
    return dict(status="PASS" if all(gates.values()) else "BLOCKED",gates=gates,
                comparisons=comparison,worker_wall_median=w,verify_wall_median=v,
                cost_ratio=v/w,speedup=w/v,worker_wall_samples=worker_samples,
                verify_wall_samples=score_samples)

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
    def __init__(self,cmd,log,timeout):
        self.timeout=timeout;self.q=queue.Queue();self.log=open(log,"w",encoding="utf-8")
        env=os.environ.copy()
        for k in list(env):
            if k.startswith(("NJ_CAPTURE","NJ_MULMAT","NJ_SIGMOID","NJ_BACKEND","NJ_NATIVE_VERIFY")):
                env.pop(k,None)
        try:
            self.p=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                text=True,encoding="utf-8",errors="replace",bufsize=1,env=env)
        except BaseException:
            self.log.close();raise
        def read():
            try:
                for line in self.p.stdout:
                    if line.startswith("NJ "):self.q.put(line[3:])
            finally:self.q.put(None)
        threading.Thread(target=read,daemon=True).start()
        def drain():
            left=4*1024*1024
            try:
                for line in self.p.stderr:
                    if left>0:
                        part=line[:left];self.log.write(part);self.log.flush();left-=len(part)
            finally:
                if left<=0:self.log.write("\n[stderr capped; remaining stream drained]\n")
                self.log.flush()
        self.drain_thread=threading.Thread(target=drain,daemon=True);self.drain_thread.start()
        try:
            self.ready,self.startup=self.receive()
            require(self.ready.get("ready") is True and self.ready.get("architecture")=="qwen4exp" and
                self.ready.get("vocab")==VOCAB,"peer identity")
        except BaseException:
            self.close(force=True);raise
    def receive(self):
        t=time.perf_counter()
        try:x=self.q.get(timeout=self.timeout)
        except queue.Empty:raise RuntimeError(f"peer {self.p.pid} timeout")
        require(x is not None,f"peer {self.p.pid} exited: {self.p.poll()}")
        return json.loads(x),time.perf_counter()-t
    def request(self,msg):
        t=time.perf_counter()
        sent=queue.Queue(maxsize=1)
        def write():
            try:
                self.p.stdin.write(json.dumps(msg,separators=(",",":"))+"\n");self.p.stdin.flush()
                sent.put(None)
            except BaseException as e:sent.put(e)
        threading.Thread(target=write,daemon=True).start()
        try:err=sent.get(timeout=min(self.timeout,15))
        except queue.Empty:raise RuntimeError("peer input pipe timed out")
        if err is not None:raise RuntimeError("peer input failed") from err
        d,_=self.receive()
        wall=time.perf_counter()-t
        d["peak_working_set_bytes"]=peak_working_set(self.p.pid)
        return d,wall
    def close(self,force=False):
        try:
            if self.p.poll() is None:
                if force:
                    self.p.kill();self.p.wait(timeout=10)
                else:
                    try:
                        self.p.stdin.write('{"op":"QUIT"}\n');self.p.stdin.flush()
                        self.p.wait(timeout=5)
                    except (OSError,subprocess.TimeoutExpired):
                        self.p.kill();self.p.wait(timeout=10)
        finally:
            self.drain_thread.join(timeout=5)
            self.p.stdin.close();self.p.stdout.close();self.p.stderr.close();self.log.close()
        return self.p.returncode
    def __enter__(self):return self
    def __exit__(self,*exc):
        code=self.close(force=exc[0] is not None)
        if exc[0] is None:require(code==0,f"peer shutdown failed: {code}")

def run(a,report,directory):
    model=Path(a.model).expanduser().resolve()
    require(model.is_file(),"model not found")
    t=time.perf_counter()
    require(hash_file(model)==SHA,"GGUF SHA-256 mismatch")
    report["model_hash_seconds"]=time.perf_counter()-t
    report["model_sha256"]=SHA
    print("MODEL HASH PASS",flush=True)
    def peer(role):
        cmd=[sys.executable,"-u","-m","tools.nj_pygraph.full_peer","--model",str(model),
             "--role",role,"--gpu-layers",str(a.gpu_layers),"--threads",str(a.threads),
             "--chunk",str(a.chunk),"--context",str(a.context),"--count",str(a.count)]
        p=Peer(cmd,directory/(role+".stderr.log"),a.timeout)
        report[role+"_identity"]=p.ready
        report[role+"_startup_seconds"]=p.startup
        if role!="worker" and p.ready["runtime"]!=report["worker_identity"]["runtime"]:
            p.close()
            raise RuntimeError("worker/requester installed runtime fingerprints differ")
        print(role,"READY pid",p.p.pid,flush=True)
        return p
    worker=[];tokens=None
    peaks={"worker":[],"serial":[],"batch":[]}
    def mark(role,r):
        if r.get("peak_working_set_bytes") is not None:peaks[role].append(r["peak_working_set_bytes"])
        report["peak_process_working_set_bytes"]={k:max(v,default=None) for k,v in peaks.items()}
    prompt=ids(json.loads(Path(a.prompt_ids).read_text()) if a.prompt_ids else PROMPT_IDS,a.context)
    require(len(prompt)+a.count<=a.context,"prompt plus completion exceeds context")
    report["authoritative_prompt_ids"]=prompt
    with peer("worker") as p:
        for i in range(a.repeats+1):
            r,wall=p.request({"op":"GENERATE","prompt_ids":prompt})
            mark("worker",r)
            pp=ids(r["prompt_ids"],a.context);tt=ids(r["tokens"],a.count)
            require(len(tt)==a.count,"worker generated wrong count")
            require(pp==prompt,"worker changed requester prompt")
            require(tokens is None or tt==tokens,"worker nondeterminism")
            tokens=tt
            if i:worker.append(wall)
            print("WORKER",i,wall,flush=True)
    # Worker is gone before any verifier loads. Commit before generating controls.
    report["commitment"]=hashlib.sha256(json.dumps([prompt,tokens],separators=(",",":")).encode()).hexdigest()
    report["prompt_tokens"]=len(prompt)
    packets=cases(tokens)
    def request(p,k,op):
        r,wall=p.request({"op":op,"prompt_ids":prompt,"tokens":packets[k]})
        mark(p.ready["role"],r)
        print(p.ready["role"],op,k,round(wall,5),flush=True)
        return r,wall
    oracle={}; serial_score={};serial_samples=[];serial_warm=[]
    with peer("serial") as p:
        for k in packets:
            oracle[k],_=request(p,k,"VERIFY")
            serial_score[k],_=request(p,k,"SCORE")
        for i in range(a.repeats+1):
            r,wall=request(p,"honest","SCORE")
            if i:serial_samples.append(wall);serial_warm.append(r)
    serial_rows={k:inspect(c,oracle[k],oracle[k],serial_score[k]) for k,c in packets.items()}
    def valid_serial(k,r):
        expected=None if k=="honest" else int(k.split("_")[-1])
        return r["predictions_exact"] and all(
            not r[label] if expected is None else bool(r[label] and r[label][0]==expected)
            for label in ("oracle_mismatches","score_mismatches"))
    serial_correct=all(valid_serial(k,r) for k,r in serial_rows.items()) and all(
        r["predicted"]==oracle["honest"]["predicted"] for r in serial_warm)
    sm=statistics.median(serial_samples);wm=statistics.median(worker)
    report["serial_control"]={"correct":serial_correct,"comparisons":serial_rows,
        "wall_samples":serial_samples,"cost_ratio":sm/wm,"speedup":wm/sm}
    require(serial_correct,"independent serial production scoring failed")
    verify={};score={};samples=[];warm=[]
    with peer("batch") as p:
        for k in packets:
            verify[k],_=request(p,k,"VERIFY")
            score[k],_=request(p,k,"SCORE")
        for i in range(a.repeats+1):
            r,wall=request(p,"honest","SCORE")
            if i:samples.append(wall);warm.append(r)
    report.update(qualify(packets,oracle,verify,score,worker,samples,warm,a.chunk))
    report["scope"]="Installed-runtime ordinary batching; NOT reconstructed axis-2 whole-model graph."
    report["identity_scope"]="Model SHA, installed bindings and runtime configuration; not cross-machine qualification."
    report["timing_scope"]="Warm end-to-end reset/prefill/decode/score/IPC; excludes model hash/load, includes in-place score row inspection; no Bastion/market overhead."

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model",default=str(Path(os.environ.get("OLLAMA_MODELS",Path.home()/".ollama/models"))/"blobs"/("sha256-"+SHA)))
    ap.add_argument("--prompt-ids",help="JSON file of requester-authoritative prompt token IDs")
    ap.add_argument("--count",type=int,default=32)
    ap.add_argument("--chunk",type=int,default=8)
    ap.add_argument("--threads",type=int,default=6)
    ap.add_argument("--gpu-layers",type=int,choices=(0,1),default=0)
    ap.add_argument("--repeats",type=int,default=3)
    ap.add_argument("--context",type=int,default=1024)
    ap.add_argument("--timeout",type=int,default=900)
    a=ap.parse_args()
    if sys.platform!="win32":
        ap.error("live benchmark requires the installed Windows Ollama profile")
    if not (3<=a.count<=512 and 2<=a.chunk<=16 and 1<=a.threads<=64 and
            3<=a.repeats<=5 and a.count+32<a.context<=4096 and 10<=a.timeout<=3600):
        ap.error("bounded settings required; count 3..512, chunk 2..16, repeats 3..5, context <=4096")
    directory=Path("runtime/reports/ring3-verification/NJ_PYGRAPH04")/("full-"+uuid.uuid4().hex[:12])
    directory.mkdir(parents=True,exist_ok=False)
    report={"annotation":"NJ_PYGRAPH04_FULL","status":"BLOCKED","settings":vars(a),
            "scope":"Full-model ordinary batch control, not reconstructed whole-model axis2."}
    try:run(a,report,directory)
    except (Exception,KeyboardInterrupt) as exc:report["error"]=repr(exc)
    path=directory/"report.json"
    path.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2),flush=True)
    print("NJ_PYGRAPH04 FULL",report["status"],"REPORT",path,flush=True)
    return 0 if report["status"]=="PASS" else 2
if __name__=="__main__":sys.exit(main())
