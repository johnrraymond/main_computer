"""NJ_VERI12: independent real-model generation, native packet verification, economics.

The only worker payload used by a verifier is a bounded list of token IDs.
Reference row digests stay at the test coordinator and never enter a candidate.
"""
from __future__ import annotations
import argparse, collections, glob, hashlib, json, math, os, urllib.request
from pathlib import Path
import queue, statistics, subprocess, sys, threading, time, uuid

MODEL_SHA="daea797ee6a0390bb39e5326cc8655400d2adaff038a9ef663991723546af1f5"
VOCAB=248320
PROMPT="Write a detailed explanation of how a computer processes information, including memory, arithmetic, instructions, and storage. Write at least 1500 words."
MULTI_PROMPTS=[
 "Write a detailed explanation of how a computer processes information, including memory, arithmetic, instructions, and storage. Write at least 1500 words.",
 "Write a detailed explanation of how photosynthesis works, including light reactions, the Calvin cycle, and why leaves are green. Write at least 1500 words.",
 "Write a detailed explanation of how a bicycle gear system works, including chainrings, cassettes, derailleurs, and gear ratios. Write at least 1500 words.",
 "Write a detailed explanation of how ocean tides work, including the Moon, the Sun, tidal bulges, and spring and neap tides. Write at least 1500 words.",
]
MULTI02_PROMPTS=MULTI_PROMPTS+[
 "Write a detailed explanation of how vaccines train the immune system, including antigens, antibodies, and memory cells. Write at least 1500 words.",
 "Write a detailed explanation of how bridges carry load, including tension, compression, and why triangles are rigid. Write at least 1500 words.",
]


def provision_env(env=None,home=None,cuda_glob=r"C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\*\bin\x64"):
    """Auto-provision CUDA + Ollama library paths for peer processes.

    The native runner needs cuBLAS (CUDA bin\x64) and the installed backend
    DLL needs its Ollama companions (ggml-base/libomp/...) on PATH.  Explicit
    caller settings always win; nothing is invented when dirs are absent.
    Returns (env, info) where info names what was found/set.
    """
    env=dict(os.environ if env is None else env)
    home=Path.home() if home is None else Path(home)
    ollama=home/"AppData/Local/Programs/Ollama/lib/ollama"
    info={"ollama_dir":str(ollama) if ollama.is_dir() else None,"cuda_dir":None,
          "nj_backend_dll_set":False,"llama_cpp_lib_path_set":False}
    prepend=[]
    cuda_dirs=sorted((d for d in glob.glob(cuda_glob)
                      if (Path(d)/"cublas64_13.dll").is_file()),reverse=True)
    if cuda_dirs:
        info["cuda_dir"]=cuda_dirs[0]; prepend.append(cuda_dirs[0])
    if ollama.is_dir():
        prepend.append(str(ollama))
        backend=ollama/"ggml-cpu-alderlake.dll"
        if "NJ_BACKEND_DLL" not in env and backend.is_file():
            env["NJ_BACKEND_DLL"]=str(backend); info["nj_backend_dll_set"]=True
        if "LLAMA_CPP_LIB_PATH" not in env:
            env["LLAMA_CPP_LIB_PATH"]=str(ollama); info["llama_cpp_lib_path_set"]=True
    if prepend:
        seen=set(); parts=[]
        for part in prepend+env.get("PATH","").split(os.pathsep):
            if part and part.lower() not in seen:
                seen.add(part.lower()); parts.append(part)
        env["PATH"]=os.pathsep.join(parts)
    return env,info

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

def process_cpu_seconds(pid):
    """Cumulative user+kernel CPU seconds for a peer, or None. Descriptive
    only: CPU time cannot by itself name a bottleneck."""
    try:
        if sys.platform.startswith("win"):
            import ctypes as C
            from ctypes import wintypes as W
            class FT(C.Structure): _fields_=[("lo",W.DWORD),("hi",W.DWORD)]
            kernel=C.WinDLL("kernel32",use_last_error=True)
            kernel.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD]; kernel.OpenProcess.restype=W.HANDLE
            kernel.CloseHandle.argtypes=[W.HANDLE]; kernel.CloseHandle.restype=W.BOOL
            kernel.GetProcessTimes.argtypes=[W.HANDLE]+[C.POINTER(FT)]*4; kernel.GetProcessTimes.restype=W.BOOL
            h=kernel.OpenProcess(0x0410,False,pid)
            if not h: return None
            try:
                ft=[FT() for _ in range(4)]
                if not kernel.GetProcessTimes(h,*[C.byref(x) for x in ft]): return None
                ticks=sum((x.hi<<32)|x.lo for x in ft[2:])  # kernel+user, 100ns units
                return ticks/1e7
            finally: kernel.CloseHandle(h)
        fields=Path(f"/proc/{pid}/stat").read_text().rsplit(")",1)[1].split()
        return (int(fields[11])+int(fields[12]))/os.sysconf("SC_CLK_TCK")
    except (OSError,AttributeError,ValueError,IndexError): return None

class Peer:
    """One model-owning OS process. No shared address space or checkpoint handoff."""
    def __init__(self,cmd,prompt,mode,timeout,log_path=None,env_extra=None):
        self.q=queue.Queue(); self.timeout=timeout; self.stderr_tail=collections.deque(maxlen=50)
        env,_info=provision_env()
        env.pop("NJ_NATIVE_VERIFY",None)
        env.pop("GGML_BACKEND_PATH",None)
        env.pop("NJ_NSEQ",None); env.pop("NJ_NCTX",None); env.pop("NJ_CTX_SEQUENTIAL",None)
        if mode: env["NJ_NATIVE_VERIFY"]=str(mode)
        if env_extra: env.update(env_extra)
        self.proc=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,text=True,encoding="utf-8",errors="replace",bufsize=1,env=env)
        self._log=open(log_path,"a",encoding="utf-8",errors="replace") if log_path else None
        def drain():
            try:
                for line in self.proc.stderr:
                    self.stderr_tail.append(line.rstrip())
                    if self._log: self._log.write(line); self._log.flush()
            except (OSError,ValueError): pass
        threading.Thread(target=drain,daemon=True).start()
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
        require(item is not None,f"peer exited: {self.proc.poll()}; stderr tail: "+" | ".join(list(self.stderr_tail)[-5:]))
        data=json.loads(item)
        require(isinstance(data,dict),"peer response malformed")
        wall=time.perf_counter()-start
        data["process_peak_working_set_bytes"]=peak_working_set(self.proc.pid)
        data["process_cpu_seconds"]=process_cpu_seconds(self.proc.pid)
        return data,wall
    def close(self):
        if self.proc.poll() is None:
            try:
                self.proc.stdin.write("QUIT\n"); self.proc.stdin.flush()
                self.proc.wait(timeout=15)
            except (OSError,subprocess.TimeoutExpired): self.proc.kill(); self.proc.wait()
        self.proc.stdin.close(); self.proc.stdout.close(); self.proc.stderr.close()
        if getattr(self,"_log",None): self._log.close(); self._log=None
    def __enter__(self):return self
    def __exit__(self,*exc):self.close()

def file_sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda:f.read(8*1024*1024),b""):h.update(block)
    return h.hexdigest()

def evaluate(args,report,log_path=None):
    runner=Path(args.runner).resolve(); model=Path(args.model).resolve()
    require(runner.is_file() and model.is_file(),"runner/model not found")
    require("\n" not in args.prompt and "\r" not in args.prompt,"prompt must be one line")
    start=time.perf_counter()
    require(file_sha(model)==MODEL_SHA,"GGUF SHA-256 differs from qualified qwen4 model")
    report["model_hash_seconds"]=time.perf_counter()-start
    report["runner_sha256"]=file_sha(runner)
    report["model_sha256"]=MODEL_SHA
    report["settings"]={k:getattr(args,k) for k in ("count","chunk","gpu_layers","threads","context","repeats","native_worker")}
    _env,report["provisioned_env"]=provision_env()
    report["peer_log"]=str(log_path) if log_path else None
    print("MODEL HASH PASS; independent worker",flush=True)
    def peer(role,*,installed=False,mode=0):
        cmd=([sys.executable,"-u","-m","tools.nj_native.installed"] if installed else [str(runner)])
        return Peer(cmd+[str(model),role,str(args.gpu_layers),str(args.threads),str(args.chunk),
                        str(args.context),str(args.count)],args.prompt,mode,args.timeout,log_path=log_path)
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

def split_multiseq(row,level,count):
    """Flattened sequence-major candidate row -> per-script response dicts."""
    pred=token_list(row["predicted"],level*count)
    dig=row.get("row_sha256") or []
    require(len(dig) in (0,level*count),"multi-sequence digest coverage")
    return [dict(predicted=pred[s*count:(s+1)*count],
                 row_sha256=dig[s*count:(s+1)*count]) for s in range(level)]

def multiseq_compare(claims,refs,row):
    """Per-script exactness of a shared-model row against serial references."""
    level=len(claims); count=len(claims[0])
    parts=split_multiseq(row,level,count)
    return [compare(claims[s],refs[s],parts[s]) for s in range(level)]

def multiseq_throughput(level,count,wall):
    require(level>=1 and count>=1 and wall>0 and math.isfinite(wall),"invalid throughput inputs")
    return dict(level=level,wall_seconds=wall,scripts_per_min=level/wall*60,
                tokens_per_second=level*count/wall,per_script_seconds=wall/level)

def evaluate_multiseq(args,report,log_path=None):
    """NJ_MULTI01: shared-model multi-sequence exact verification.

    One runner process, one loaded model, up to 4 sequences verified in mixed
    chunks (mode 3 expert grouping inside each sequence block). Exactness is
    judged per script against a serial oracle reference; throughput at
    1/2/4 scripts is reported, not gated, because machine load confounds it.
    """
    runner=Path(args.runner).resolve(); model=Path(args.model).resolve()
    require(runner.is_file() and model.is_file(),"runner/model not found")
    mode=args.modes[0]
    require(mode in (1,3),"multi-sequence requires mode 1 or 3")
    start=time.perf_counter()
    require(file_sha(model)==MODEL_SHA,"GGUF SHA-256 differs from qualified qwen4 model")
    report["model_hash_seconds"]=time.perf_counter()-start
    report["runner_sha256"]=file_sha(runner); report["model_sha256"]=MODEL_SHA
    report["settings"]={k:getattr(args,k) for k in ("count","chunk","gpu_layers","threads","context","repeats")}
    report["mode"]=mode
    _env,report["provisioned_env"]=provision_env()
    report["peer_log"]=str(log_path) if log_path else None
    print("MODEL HASH PASS; multi-sequence exact verification",flush=True)
    def peer(role,prompt,mode=0,nseq=1):
        cmd=[str(runner),str(model),role,str(args.gpu_layers),str(args.threads),
             str(args.chunk),str(args.context),str(args.count)]
        return Peer(cmd,prompt,mode,args.timeout,log_path=log_path,
                    env_extra={"NJ_NSEQ":str(nseq)} if nseq>1 else None)
    def command(kind,token_ids):return kind+" "+" ".join(map(str,token_ids))
    scripts=[]; gen_times=[]
    for i,prompt in enumerate(MULTI_PROMPTS):
        with peer("worker",prompt) as w:
            row,wall=w.request("GENERATE")
        scripts.append(token_list(row["tokens"],args.count)); gen_times.append(wall)
        print("GEN script",i,round(wall,4),flush=True)
    refs=[]
    for i,prompt in enumerate(MULTI_PROMPTS):
        with peer("oracle",prompt) as o:
            row,wall=o.request(command("VERIFY",scripts[i]))
        require(compare(scripts[i],row,row)["accepted"],"serial oracle rejects honest script")
        refs.append(row)
        print("REF script",i,"serial",round(wall,4),flush=True)
    report["generation_wall_seconds"]=gen_times
    report["levels"]={}
    for level in (1,2,4):
        claims=scripts[:level]
        flat=[t for c in claims for t in c]
        prompts="\n".join(MULTI_PROMPTS[:level])
        entry={}
        with peer("candidate",prompts,mode=mode,nseq=level) as cand:
            require(cand.ready.get("nseq",1)==level,"candidate sequence count mismatch")
            row,wall=cand.request(command("VERIFY",flat))
            entry["verify_wall_seconds"]=wall
            entry["prefill_seconds"]=row.get("prefill_seconds")
            entry["axis2_graph_builds"]=row.get("axis2_graph_builds")
            entry["indexed_graph_builds"]=row.get("indexed_graph_builds")
            comps=multiseq_compare(claims,refs[:level],row)
            entry["comparisons"]=comps
            entry["exact"]=all(c["logits_exact"] and c["prediction_exact"] and c["accepted"] for c in comps)
            entry["native_paths_constructed"]=bool(row.get("axis2_graph_builds",0)>0
                                                   and row.get("indexed_graph_builds",0)>0)
            # Discriminative mutation: one flipped token per script at a
            # distinct position; each script must reject at exactly its own
            # position, proving no cross-sequence contamination.
            mut_claims=[]; mut_pos=[]
            for s in range(level):
                pos=(args.count//2+s)%args.count; mut_pos.append(pos)
                m=claims[s][:]; m[pos]=(m[pos]+1)%VOCAB; mut_claims.append(m)
            mrow,_=cand.request(command("VERIFY",[t for c in mut_claims for t in c]))
            mcomps=multiseq_compare(mut_claims,refs[:level],mrow)
            entry["mutation_positions"]=mut_pos
            entry["mutation_comparisons"]=mcomps
            entry["mutations_rejected"]=all(
                not c["accepted"] and c["mismatches"] and c["mismatches"][0]==mut_pos[s]
                for s,c in enumerate(mcomps))
            times=[]
            for i in range(args.repeats+1):
                srow,swall=cand.request(command("SCORE",flat))
                require(not srow.get("row_sha256"),"production unexpectedly auditing full logits")
                if i:times.append(swall)
                print("MULTI level",level,"PRODUCTION",i,round(swall,4),flush=True)
            entry["score_wall_samples"]=times
            entry["throughput"]=multiseq_throughput(level,args.count,statistics.median(times))
            entry["peak_working_set_bytes"]=row["process_peak_working_set_bytes"]
        report["levels"][str(level)]=entry
        print("MULTI level",level,"exact",entry["exact"],
              "mutations_rejected",entry["mutations_rejected"],
              "scripts_per_min",round(entry["throughput"]["scripts_per_min"],3),
              "tokens_per_s",round(entry["throughput"]["tokens_per_second"],2),
              "per_script_s",round(entry["throughput"]["per_script_seconds"],4),flush=True)
    base=report["levels"]["1"]["throughput"]["scripts_per_min"]
    for entry in report["levels"].values():
        entry["throughput_vs_level1"]=entry["throughput"]["scripts_per_min"]/base
    gates=dict(
        exact_all_levels=all(e["exact"] for e in report["levels"].values()),
        mutations_rejected_all_levels=all(e["mutations_rejected"] for e in report["levels"].values()),
        native_paths_constructed=all(e["native_paths_constructed"] for e in report["levels"].values()),
    )
    report["gates"]=gates
    report["status"]="PASS" if all(gates.values()) else "BLOCKED"
    report["scope"]="shared-model multi-sequence exactness vs serial oracle per script; throughput descriptive, machine-load confounded"


def multi02_matrix(total_threads=6):
    """NJ_MULTI02 controls matrix A-I.

    Sequential controls run the same independent contexts one after another
    in one process at the same per-context thread count, isolating
    concurrency itself. A/C/E/G hold total threads fixed. H oversubscribes.
    I is the single-thread reference. No configuration assumes a bottleneck.
    """
    require(total_threads==6,"NJ_MULTI02 matrix is defined for a 6-thread budget")
    return [
        dict(id="A",kind="sequential",contexts=1,threads_per_context=6),
        dict(id="B",kind="sequential",contexts=2,threads_per_context=3),
        dict(id="C",kind="concurrent",contexts=2,threads_per_context=3),
        dict(id="D",kind="sequential",contexts=3,threads_per_context=2),
        dict(id="E",kind="concurrent",contexts=3,threads_per_context=2),
        dict(id="F",kind="sequential",contexts=6,threads_per_context=1),
        dict(id="G",kind="concurrent",contexts=6,threads_per_context=1),
        dict(id="H",kind="concurrent",contexts=2,threads_per_context=6),
        dict(id="I",kind="sequential",contexts=1,threads_per_context=1),
    ]

def overlap_stats(intervals,wall):
    """Verify actual overlap from per-context [start,end] offsets.

    Returns common-overlap seconds (all contexts simultaneously active),
    max simultaneous contexts, and overlap fraction of wall. Sequential
    controls must show max_concurrent==1; concurrent configs must show
    common overlap > 0, otherwise 'parallel' was serialization in disguise.
    """
    require(intervals and wall>0,"overlap inputs")
    starts=[a for a,_ in intervals]; ends=[b for _,b in intervals]
    common=max(0.0,min(ends)-max(starts))
    events=[]
    for a,b in intervals: events += [(a,1),(b,-1)]
    events.sort(key=lambda e:(e[0],e[1]))  # ends before starts at a tie
    cur=mx=0
    for _,d in events: cur+=d; mx=max(mx,cur)
    return dict(common_overlap_seconds=common,max_concurrent=mx,
                overlap_fraction=common/wall)

def evaluate_multictx(args,report,log_path=None,gpu02=False):
    """NJ_MULTI02: one model allocation, independent contexts/threads.

    Audit correction recorded: NJ_MULTI01 (mixed-sequence batching, expert
    grouping never crossing sequence boundaries) does NOT establish memory
    bandwidth saturation. This model is sparse MoE (~35B total, ~3B active
    per token, 8 of 256 experts), the benchmark ran gpu_layers=0 (CPU), and
    no DRAM counters were measured. Bottleneck therefore stays
    UNDETERMINED here unless counters exist; this test separates concurrent
    execution, throughput scaling, and exactness, and names no mechanism.
    """
    runner=Path(args.runner).resolve(); model=Path(args.model).resolve()
    require(runner.is_file() and model.is_file(),"runner/model not found")
    mode=args.modes[0]
    require(mode in (1,3),"multi-context requires mode 1 or 3")
    if gpu02:
        require(args.modes==[3],"NJ_GPU02 requires --modes 3")
        require(args.gpu_layers>=1,"NJ_GPU02 requires --gpu-layers >=1 (GPU placement, no CPU reference)")
    matrix=multi02_matrix(args.threads)
    start=time.perf_counter()
    require(file_sha(model)==MODEL_SHA,"GGUF SHA-256 differs from qualified qwen4 model")
    report["model_hash_seconds"]=time.perf_counter()-start
    report["runner_sha256"]=file_sha(runner); report["model_sha256"]=MODEL_SHA
    report["settings"]={k:getattr(args,k) for k in ("count","chunk","gpu_layers","threads","context","repeats")}
    report["mode"]=mode; report["matrix"]=matrix
    report["suite"]="NJ_GPU02" if gpu02 else "NJ_MULTI02"
    if gpu02:
        report["experiment_header"]=GPU02_HEADER
        report["mathematics"]=dict(
            equation="R(c)=r_s(c)+[(1-pi)*alpha(c)+pi*(1-beta)]*r_c, minimize subject to beta<=beta_max",
            measured=["r_s(c) screen cost vs concurrency","alpha(c) honest-screen disagreement rate"],
            owed=["beta forgery sensitivity (corpus)","pi deployment forgery prevalence","r_c confirm cost at scale"])
    report["bottleneck"]=dict(status="undetermined",
        reason="no DRAM bandwidth counters collected; scaling alone does not "
               "distinguish bandwidth, CPU saturation, scheduler serialization, "
               "expert-grouping inefficiency, or cache contention")
    _env,report["provisioned_env"]=provision_env()
    report["peer_log"]=str(log_path) if log_path else None
    print("MODEL HASH PASS;","NJ_GPU02 parallel GPU verification" if gpu02 else
          "NJ_MULTI02 independent contexts","bottleneck undetermined",flush=True)
    log_dir=Path(log_path).parent if log_path else Path(".")
    arm_logs={}
    def peer(role,prompt,threads,mode=0,env_extra=None,arm=None):
        cmd=[str(runner),str(model),role,str(args.gpu_layers),str(threads),
             str(args.chunk),str(args.context),str(args.count)]
        lp=log_path
        if gpu02 and arm:
            lp=str(log_dir/f"peer-gpu02-{arm}.log"); arm_logs[arm]=lp
        return Peer(cmd,prompt,mode,args.timeout,log_path=lp,env_extra=env_extra)
    def command(kind,token_ids):return kind+" "+" ".join(map(str,token_ids))
    scripts=[]; gen_times=[]
    gen_sampler=GpuSampler() if gpu02 else None
    if gen_sampler: gen_sampler.start()
    try:
        for i,prompt in enumerate(MULTI02_PROMPTS):
            with peer("worker",prompt,args.threads,arm=f"worker{i}") as w:
                row,wall=w.request("GENERATE")
            scripts.append(token_list(row["tokens"],args.count)); gen_times.append(wall)
            print("GEN script",i,round(wall,4),flush=True)
    finally:
        if gen_sampler: report["gpu_sampling_generation"]=gen_sampler.stop()
    refs=[]
    for i,prompt in enumerate(MULTI02_PROMPTS):
        with peer("oracle",prompt,args.threads,arm=f"oracle{i}") as o:
            row,wall=o.request(command("VERIFY",scripts[i]))
        require(compare(scripts[i],row,row)["accepted"],"serial oracle rejects honest script")
        refs.append(row)
        print("REF script",i,"serial",round(wall,4),flush=True)
    if gpu02:
        report["native_generation_median_seconds"]=statistics.median(gen_times)
    report["generation_wall_seconds"]=gen_times
    report["configs"]={}
    for cfg in matrix:
        n=cfg["contexts"]; claims=scripts[:n]
        flat=[t for c in claims for t in c]
        prompts="\n".join(MULTI02_PROMPTS[:n])
        env_extra=None
        if n>1:
            env_extra={"NJ_NCTX":str(n)}
            if cfg["kind"]=="sequential": env_extra["NJ_CTX_SEQUENTIAL"]="1"
        entry=dict(cfg,completed=False)
        try:
         with peer("candidate",prompts,cfg["threads_per_context"],mode=mode,env_extra=env_extra,arm=f"candidate{cfg['id']}") as cand:
            if n>1:
                require(cand.ready.get("nctx")==n,"candidate context count mismatch")
                require(cand.ready.get("sequential")==(cfg["kind"]=="sequential"),
                        "candidate sequential/concurrent mismatch")
            entry["load_seconds"]=cand.ready.get("load_seconds")
            entry["context_create_seconds"]=cand.ready.get("context_create_seconds")
            row,wall=cand.request(command("VERIFY",flat))
            entry["verify_wall_seconds"]=wall
            comps=multiseq_compare(claims,refs[:n],row)
            entry["comparisons"]=comps
            entry["exact"]=all(c["logits_exact"] and c["prediction_exact"] and c["accepted"] for c in comps)
            entry["native_paths_constructed"]=bool(row.get("axis2_graph_builds",0)>0
                                                   and row.get("indexed_graph_builds",0)>0)
            per=row.get("per_context"); prefills.append(row.get("prefill_seconds") or ([x.get("prefill_seconds") for x in per] if per else None)) or [dict(start_offset_s=0.0,end_offset_s=wall)]
            entry["per_context"]=per
            entry["overlap"]=overlap_stats(
                [(x["start_offset_s"],x["end_offset_s"]) for x in per],wall)
            mut_claims=[]; mut_pos=[]
            for si in range(n):
                pos=(args.count//2+si)%args.count; mut_pos.append(pos)
                mm=claims[si][:]; mm[pos]=(mm[pos]+1)%VOCAB; mut_claims.append(mm)
            mrow,_=cand.request(command("VERIFY",[t for c in mut_claims for t in c]))
            mcomps=multiseq_compare(mut_claims,refs[:n],mrow)
            entry["mutation_positions"]=mut_pos
            entry["mutation_comparisons"]=mcomps
            entry["mutations_rejected"]=all(
                not c["accepted"] and c["mismatches"] and c["mismatches"][0]==mut_pos[si]
                for si,c in enumerate(mcomps))
            times=[]; cpu_cores=[]; score_rows=[]
            prev_cpu=mrow.get("process_cpu_seconds")
            sampler=GpuSampler() if gpu02 else None
            if sampler: sampler.start()
            try:
             for i in range(args.repeats+1):
                srow,swall=cand.request(command("SCORE",flat)); score_rows.append(srow)
                require(not srow.get("row_sha256"),"production unexpectedly auditing full logits")
                cpu=srow.get("process_cpu_seconds")
                if i:
                    times.append(swall)
                    if cpu is not None and prev_cpu is not None and swall>0:
                        cpu_cores.append((cpu-prev_cpu)/swall)
                prev_cpu=cpu
                print("GPU02" if gpu02 else "MULTI02",cfg["id"],cfg["kind"],f"{n}x{cfg['threads_per_context']}",
                      "PRODUCTION",i,round(swall,4),flush=True)
            finally:
                if sampler: entry["gpu_sampling_score"]=sampler.stop()
            entry["score_wall_samples"]=times
            entry["throughput"]=multiseq_throughput(n,args.count,statistics.median(times))
            entry["cpu_avg_cores_score"]=statistics.median(cpu_cores) if cpu_cores else None
            entry["peak_working_set_bytes"]=row["process_peak_working_set_bytes"]
            entry["production_predictions_exact"]=production_exact_multi(claims,refs[:n],score_rows)
            entry["alpha_honest_disagreement"]=(
                sum(1 for c in comps if not c["accepted"])/len(comps) if comps else None)
            if gpu02:
                entry["screen_cost_ratio_r_s"]=screen_cost_ratio(
                    statistics.median(times),n,statistics.median(gen_times))
            entry["completed"]=True
        except Exception as exc:
            entry["error"]=f"{type(exc).__name__}: {exc}"
            tails=""
            arm_path=arm_logs.get(f"candidate{cfg['id']}")
            if arm_path:
                try: tails="\n".join(Path(arm_path).read_text(encoding="utf-8",errors="replace").splitlines()[-50:])
                except OSError: pass
            entry["failure_category"]=classify_exception(exc,tails)
            print("GPU02" if gpu02 else "MULTI02",cfg["id"],"FAILED",
                  entry["failure_category"],entry["error"],flush=True)
            if not gpu02: raise
        report["configs"][cfg["id"]]=entry
        if entry.get("completed"):
            print("GPU02" if gpu02 else "MULTI02",cfg["id"],cfg["kind"],f"{n}x{cfg['threads_per_context']}",
                  "exact",entry["exact"],"mutations_rejected",entry["mutations_rejected"],
                  "production_exact",entry["production_predictions_exact"],
                  "scripts_per_min",round(entry["throughput"]["scripts_per_min"],3),
                  "r_s",entry.get("screen_cost_ratio_r_s"),
                  "alpha",entry["alpha_honest_disagreement"],
                  "max_concurrent",entry["overlap"]["max_concurrent"],
                  "common_overlap_s",round(entry["overlap"]["common_overlap_seconds"],3),
                  "cpu_cores",entry["cpu_avg_cores_score"],flush=True)
    base_entry=report["configs"].get("A") or {}
    base=(base_entry.get("throughput") or {}).get("scripts_per_min")
    base_mem=base_entry.get("peak_working_set_bytes")
    for entry in report["configs"].values():
        if base and entry.get("throughput"):
            entry["throughput_vs_A"]=entry["throughput"]["scripts_per_min"]/base
        mem=entry.get("peak_working_set_bytes")
        entry["incremental_memory_vs_A_bytes"]=(mem-base_mem) if (mem is not None and base_mem is not None) else None
        if entry["contexts"]>1 and entry["incremental_memory_vs_A_bytes"] is not None:
            entry["incremental_memory_per_extra_context_bytes"]=(
                entry["incremental_memory_vs_A_bytes"]/(entry["contexts"]-1))
    if gpu02:
        placements={}
        for arm,path in arm_logs.items():
            try: text=Path(path).read_text(encoding="utf-8",errors="replace")
            except OSError: text=""
            placements[arm]=parse_placement(text)
        report["placements"]=placements
        report["placement"]=placement_equivalence(
            placements,args.gpu_layers,expected_arms=tuple(arm_logs))
        report["placement_equivalent"]=report["placement"]["placement_equivalent"]
        gates=gpu02_gates(report["configs"],matrix,report["placement_equivalent"])
    else:
        gates=dict(
            exact_all_configs=all(e.get("exact") for e in report["configs"].values()),
            mutations_rejected_all_configs=all(e.get("mutations_rejected") for e in report["configs"].values()),
            native_paths_constructed=all(e.get("native_paths_constructed") for e in report["configs"].values()),
            concurrent_overlap_verified=all(
                e["overlap"]["common_overlap_seconds"]>0 and e["overlap"]["max_concurrent"]==e["contexts"]
                for e in report["configs"].values() if e["kind"]=="concurrent"),
            sequential_controls_disjoint=all(
                e["overlap"]["max_concurrent"]==1
                for e in report["configs"].values() if e["kind"]=="sequential"),
        )
    report["gates"]=gates
    report["status"]="PASS" if all(gates.values()) else "BLOCKED"
    report["scope"]=(("NJ_GPU02 hybrid GPU offload, native runtime only, one placement, "
                      "independent contexts vs sequential identical-allocation controls; "
                      "exactness/production/mutations/placement/overlap gated; "
                      "throughput/r_s/alpha/GPU sampling descriptive; beta owed; "
                      "bottleneck undetermined without counters") if gpu02 else
                     ("one model allocation, independent contexts, exactness vs serial oracle; "
                      "throughput/memory/CPU descriptive; bottleneck undetermined without DRAM counters"))

GPU02_HEADER=dict(
    question="Does concurrent GPU verification raise aggregate throughput while preserving exactness?",
    variable="independent contexts concurrently, matrix A-I, one fixed GPU placement",
    control="same contexts/threads/scripts/placement executed sequentially",
    reference="native serial oracle + native generation, identical placement; no installed/CPU arm",
    outcomes="scale+exact establishes parallel screening at scope; flat establishes poor scaling only; inexact measures alpha for screen/confirm; none establishes beta",
    scope_label="hybrid offload RTX 3060 Laptop, native runtime, gpu_layers as run, count as run",
    cost="harness-only, no rebuild; 21 model loads",
    recording="NJ_GPU02 report.json + per-arm peer logs")

def production_exact_multi(claims,refs,score_rows):
    """Per-script production exactness for flattened multi-context SCORE rows."""
    if not claims or not score_rows: return False
    count=len(claims[0]); n=len(claims)
    for row in score_rows:
        if row.get("row_sha256"): return False
        try: parts=split_multiseq(row,n,count)
        except Exception: return False
        for si in range(n):
            if not production_exact(claims[si],refs[si],
                                    [dict(predicted=parts[si]["predicted"])]):
                return False
    return True

def screen_cost_ratio(score_median,contexts,generation_median):
    """r_s(c): per-script screen wall / native per-script generation wall."""
    require(score_median>0 and contexts>=1 and generation_median>0
            and math.isfinite(score_median) and math.isfinite(generation_median),
            "invalid screen cost inputs")
    return (score_median/contexts)/generation_median

def gpu02_gates(configs,matrix,placement_equivalent):
    """PASS only if every matrix config completed exact/production/mutation/
    overlap gates at equivalent placement. Missing fields block, not crash.
    Throughput, r_s, alpha, GPU sampling descriptive, never gated."""
    entries=[configs.get(c["id"]) or {} for c in matrix]
    done=[e for e in entries if e.get("completed")]
    def every(key): return len(done)==len(matrix) and all(bool(e.get(key)) for e in done)
    return dict(
        matrix_completed=len(done)==len(matrix),
        placement_equivalent=bool(placement_equivalent),
        exact_all_configs=every("exact"),
        production_predictions_exact=every("production_predictions_exact"),
        mutations_rejected_all_configs=every("mutations_rejected"),
        native_paths_constructed=every("native_paths_constructed"),
        concurrent_overlap_verified=bool(done) and all(
            (e.get("overlap") or {}).get("common_overlap_seconds",0)>0
            and (e.get("overlap") or {}).get("max_concurrent")==e.get("contexts")
            for e in done if e.get("kind")=="concurrent"),
        sequential_controls_disjoint=bool(done) and all(
            (e.get("overlap") or {}).get("max_concurrent")==1
            for e in done if e.get("kind")=="sequential"),
    )

def evaluate_gpu02(args,report,log_path=None):
    """NJ_GPU02: parallel GPU verification, native runtime only.

    Reuses NJ_MULTI02 matrix/overlap/mutation core at one GPU placement,
    plus NJ_GPU01 placement equivalence, GPU sampling during timed
    intervals, production-exact gating, and failure classification.
    Screen/confirm framing: inexactness measures alpha and BLOCKs exact
    qualification; it never condemns a worker without serial confirm.
    """
    return evaluate_multictx(args,report,log_path=log_path,gpu02=True)

GPUPERF_HEADER=dict(
    question="Which GPU placement, chunk, and independent-context concurrency give best detector verification economics, arithmetic recorded but non-gating exploratory?",
    variable="factorial sweep: gpu_layers placement x chunk x concurrent contexts sharing one model; mode3/count/scripts/thread budget fixed",
    control="eta vs n=1 same placement+chunk; R vs native generation same placement+runtime; same scripts all configs",
    reference="native generation denominator and native serial oracle at same placement/runtime; no installed/CPU arm",
    outcomes="R<=0.5 promising exploratory config not qualification; Q/eta scaling at scope not bottleneck; inexact performance-reported, exact distinguished; none establishes forgery sensitivity",
    scope_label="hybrid offload RTX 3060 Laptop, native runtime, placements/chunks/contexts/count as run, exploratory",
    cost="harness only no rebuild; full default about 60 model loads, plausibly 20-60 min at count128",
    recording="NJ_GPUPERF01 report.json + per-arm peer logs")

def parse_int_list(text,lo,hi,name):
    try: vals=[int(x) for x in str(text).split(",") if x.strip()!=""]
    except ValueError: raise RuntimeError(f"{name} must be comma-separated integers")
    require(vals and all(lo<=v<=hi for v in vals),f"{name} values must be in {lo}..{hi}")
    require(vals==sorted(set(vals)),f"{name} values must be strictly ascending, no repeats")
    return vals

def perf_metrics(score_median,contexts,count,generation_median):
    """R per-script SCORE/native generation; Q aggregate tokens/second."""
    require(score_median>0 and contexts>=1 and count>=1 and generation_median>0
            and math.isfinite(score_median) and math.isfinite(generation_median),
            "invalid perf metric inputs")
    per_script=score_median/contexts
    return dict(score_wall_median_seconds=score_median,
                per_script_seconds=per_script,
                native_generation_median_seconds=generation_median,
                R=per_script/generation_median,
                R_target=0.5,R_target_met=per_script/generation_median<=0.5,
                Q_tokens_per_second=contexts*count/score_median,
                scripts_per_min=contexts/score_median*60)

def scaling_efficiency(q_n,contexts,q_1):
    require(q_n>0 and contexts>=1 and q_1>0,"invalid scaling inputs")
    return q_n/(contexts*q_1)

def arithmetic_result(entry):
    if entry.get("arithmetic_measured") is not True: return "NOT_TESTED"
    return "EXACT" if (entry.get("exact") and entry.get("production_predictions_exact")
                       and entry.get("mutations_rejected")) else "INEXACT"

def gpuperf_status(configs):
    """Performance completion only; arithmetic never gates this status."""
    if configs and all(c.get("performance_result")=="COMPLETED" for c in configs):
        return "PERF_COMPLETE"
    if any(c.get("performance_result")=="COMPLETED" for c in configs):
        return "PERF_PARTIAL"
    return "BLOCKED"

def evaluate_gpuperf(args,report,log_path=None):
    """NJ_GPUPERF01 exploratory GPU speed/parallelism sweep.

    Arithmetic is recorded per config (EXACT/INEXACT/NOT_TESTED) and never
    stops the performance sweep. Only explicit CUDA OOM stops upward sweep.
    No production qualification is implied by PERF_COMPLETE.
    """
    runner=Path(args.runner).resolve(); model=Path(args.model).resolve()
    require(runner.is_file() and model.is_file(),"runner/model not found")
    require(args.modes==[3],"NJ_GPUPERF01 requires --modes 3")
    placements=parse_gpu_sweep(args.gpu_sweep)
    chunks=parse_int_list(args.perf_chunks,2,512,"perf chunks")
    contexts_list=parse_int_list(args.perf_contexts,1,len(MULTI02_PROMPTS),"perf contexts")
    require(1 in contexts_list,"perf contexts must include 1 (eta denominator)")
    require(all(args.threads%n==0 for n in contexts_list),
            "threads budget must divide evenly across every context count")
    start=time.perf_counter()
    require(file_sha(model)==MODEL_SHA,"GGUF SHA-256 differs from qualified qwen4 model")
    report.update(suite="NJ_GPUPERF01",experiment_header=GPUPERF_HEADER,
        model_hash_seconds=time.perf_counter()-start,runner_sha256=file_sha(runner),
        model_sha256=MODEL_SHA,mode=3,
        settings=dict(count=args.count,threads=args.threads,context=args.context,
                      repeats=args.repeats,placements=placements,chunks=chunks,
                      contexts=contexts_list),
        mathematics=dict(
            R="T_verify_per_script/T_native_generation_same_placement, target <=0.5 descriptive",
            Q="Q(n)=total tokens verified/elapsed SCORE wall",
            eta="eta(n)=Q(n)/(n*Q(1)) same placement+chunk",
            owed=["arithmetic remediation","forgery sensitivity beta",
                  "production qualification","bottleneck counters"]),
        bottleneck=dict(status="undetermined",
            reason="no counters collected; scaling/utilization alone do not name mechanism"),
        scope="exploratory hybrid GPU offload, native runtime only; performance and arithmetic reported separately; PERF_COMPLETE is not detector qualification")
    _env,report["provisioned_env"]=provision_env()
    report["peer_log"]=str(log_path) if log_path else None
    print("MODEL HASH PASS; NJ_GPUPERF01 exploratory GPU performance sweep, arithmetic non-gating",flush=True)
    log_dir=Path(log_path).parent if log_path else Path(".")
    max_n=max(contexts_list); scripts=None; configs=[]; placement_rows=[]
    stop_upward=False
    def command(kind,ids): return kind+" "+" ".join(map(str,ids))
    for placement in placements:
        prow=dict(gpu_layers=placement,completed=False,arms={})
        placement_rows.append(prow)
        if stop_upward:
            prow["skipped_reason"]="explicit CUDA OOM at lower placement; higher offload needs at least as much VRAM"
            for chunk in chunks:
                for n in contexts_list:
                    configs.append(dict(gpu_layers=placement,chunk=chunk,contexts=n,
                        performance_result="SKIPPED_OOM",arithmetic_result="NOT_TESTED"))
            continue
        arm_logs={}
        def peer(role,prompt,threads,chunk,mode=0,env_extra=None,arm="arm"):
            lp=str(log_dir/f"peer-gpuperf-g{placement}-{arm}.log"); arm_logs[arm]=lp
            cmd=[str(runner),str(model),role,str(placement),str(threads),
                 str(chunk),str(args.context),str(args.count)]
            return Peer(cmd,prompt,mode,args.timeout,log_path=lp,env_extra=env_extra)
        try:
            # Native generation denominator at this placement, warm repeats.
            gen_times=[]; gen_sampler=GpuSampler(); gen_sampler.start()
            try:
                with peer("worker",MULTI02_PROMPTS[0],args.threads,chunks[0],arm="worker0") as w:
                    prow["worker_load_seconds"]=w.ready.get("load_seconds")
                    for i in range(args.repeats+1):
                        row,wall=w.request("GENERATE")
                        toks=token_list(row["tokens"],args.count)
                        if scripts is None and i==0: first_script=toks
                        if i: gen_times.append(wall)
                        prow["generation_matches_script0"]=(scripts is None or toks==scripts[0])
                        print("GPUPERF g",placement,"GEN",i,round(wall,4),flush=True)
            finally: prow["gpu_sampling_generation"]=gen_sampler.stop()
            gen_median=statistics.median(gen_times)
            prow["native_generation_wall_samples"]=gen_times
            prow["native_generation_median_seconds"]=gen_median
            if scripts is None:
                scripts=[first_script]
                for i in range(1,max_n):
                    with peer("worker",MULTI02_PROMPTS[i],args.threads,chunks[0],arm=f"worker{i}") as w:
                        row,wall=w.request("GENERATE")
                    scripts.append(token_list(row["tokens"],args.count))
                    print("GPUPERF script",i,"generated at g",placement,round(wall,4),flush=True)
            # Native serial oracle refs at this placement, arithmetic only.
            refs=[]; oracle_accepted=[]
            for i in range(max_n):
                with peer("oracle",MULTI02_PROMPTS[i],args.threads,chunks[0],arm=f"oracle{i}") as o:
                    row,wall=o.request(command("VERIFY",scripts[i]))
                refs.append(row)
                try: oracle_accepted.append(bool(compare(scripts[i],row,row)["accepted"]))
                except Exception: oracle_accepted.append(False)
                print("GPUPERF g",placement,"REF",i,round(wall,4),"accepted",oracle_accepted[-1],flush=True)
            prow["oracle_accepted"]=oracle_accepted
            placement_oom=False
            for chunk in chunks:
                for n in contexts_list:
                    entry=dict(gpu_layers=placement,chunk=chunk,contexts=n,
                               threads_per_context=args.threads//n,
                               performance_result="FAILED",arithmetic_result="NOT_TESTED",
                               arithmetic_measured=False)
                    configs.append(entry)
                    if placement_oom:
                        entry["performance_result"]="SKIPPED_OOM"; continue
                    claims=scripts[:n]; flat=[t for c in claims for t in c]
                    prompts="\n".join(MULTI02_PROMPTS[:n])
                    env_extra={"NJ_NCTX":str(n)} if n>1 else None
                    try:
                        with peer("candidate",prompts,args.threads//n,chunk,mode=3,
                                  env_extra=env_extra,arm=f"c{chunk}n{n}") as cand:
                            if n>1:
                                require(cand.ready.get("nctx")==n,"candidate context count mismatch")
                                require(cand.ready.get("sequential") is False,
                                        "candidate sequential/concurrent mismatch")
                            entry["load_seconds"]=cand.ready.get("load_seconds")
                            entry["vram_loaded"]=sample_vram()
                            # Arithmetic audit; failure/malformation recorded, never stops SCORE.
                            try:
                                row,wall=cand.request(command("VERIFY",flat))
                                entry["verify_wall_seconds"]=wall
                                comps=multiseq_compare(claims,refs[:n],row)
                                entry["comparisons"]=comps
                                entry["exact"]=all(c["logits_exact"] and c["prediction_exact"]
                                                   and c["accepted"] for c in comps)
                                entry["native_paths_constructed"]=bool(
                                    row.get("axis2_graph_builds",0)>0 and row.get("indexed_graph_builds",0)>0)
                                entry["peak_working_set_bytes"]=row.get("process_peak_working_set_bytes")
                                mut=[]; pos=[]
                                for si in range(n):
                                    p=(args.count//2+si)%args.count; pos.append(p)
                                    m=claims[si][:]; m[p]=(m[p]+1)%VOCAB; mut.append(m)
                                mrow,_=cand.request(command("VERIFY",[t for c in mut for t in c]))
                                mcomps=multiseq_compare(mut,refs[:n],mrow)
                                entry["mutation_positions"]=pos
                                entry["mutation_comparisons"]=mcomps
                                entry["mutations_rejected"]=all(
                                    not c["accepted"] and c["mismatches"] and c["mismatches"][0]==pos[si]
                                    for si,c in enumerate(mcomps))
                                entry["arithmetic_measured"]=True
                            except Exception as exc:
                                entry["arithmetic_error"]=f"{type(exc).__name__}: {exc}"
                                entry["arithmetic_failure_category"]=classify_exception(
                                    exc,Path(arm_logs.get(f"c{chunk}n{n}","")).read_text(
                                        encoding="utf-8",errors="replace")[-4000:]
                                    if arm_logs.get(f"c{chunk}n{n}") and Path(arm_logs[f"c{chunk}n{n}"]).is_file() else "")
                                if entry["arithmetic_failure_category"]=="vram_exhaustion": raise
                            # Timed production SCORE; overlap measured here, not VERIFY.
                            times=[]; score_rows=[]; overlaps=[]
                            sampler=GpuSampler(); sampler.start()
                            try:
                                for i in range(args.repeats+1):
                                    srow,swall=cand.request(command("SCORE",flat))
                                    score_rows.append(srow)
                                    per=srow.get("per_context")
                                    if per:
                                        overlaps.append(overlap_stats(
                                            [(x["start_offset_s"],x["end_offset_s"]) for x in per],swall))
                                    if i: times.append(swall)
                                    print("GPUPERF g",placement,"chunk",chunk,"n",n,
                                          "SCORE",i,round(swall,4),flush=True)
                            finally: entry["gpu_sampling_score"]=sampler.stop()
                            entry["score_wall_samples"]=times
                            entry["score_overlap"]=overlaps or None; entry["prefill_seconds_samples"]=prefills
                            entry["score_overlap_status"]=("OBSERVED" if overlaps else
                                "NOT_TESTED: SCORE row carried no per_context intervals")
                            if entry["arithmetic_measured"]:
                                entry["production_predictions_exact"]=production_exact_multi(
                                    claims,refs[:n],score_rows)
                            entry.update(perf_metrics(statistics.median(times),n,args.count,gen_median))
                            entry["performance_result"]="COMPLETED"
                    except Exception as exc:
                        tails=""
                        ap=arm_logs.get(f"c{chunk}n{n}")
                        if ap and Path(ap).is_file():
                            tails="\n".join(Path(ap).read_text(encoding="utf-8",errors="replace").splitlines()[-50:])
                        entry["error"]=f"{type(exc).__name__}: {exc}"
                        entry["failure_category"]=classify_exception(exc,tails)
                        print("GPUPERF g",placement,"chunk",chunk,"n",n,"FAILED",
                              entry["failure_category"],entry["error"],flush=True)
                        if entry["failure_category"]=="vram_exhaustion":
                            placement_oom=True; stop_upward=True
                    entry["arithmetic_result"]=arithmetic_result(entry)
                    if entry["performance_result"]=="COMPLETED":
                        print("GPUPERF g",placement,"chunk",chunk,"n",n,
                              "R",round(entry["R"],4),"Q",round(entry["Q_tokens_per_second"],2),
                              "arithmetic",entry["arithmetic_result"],flush=True)
            prow["completed"]=True
        except Exception as exc:
            tails=""
            for ap in arm_logs.values():
                if Path(ap).is_file():
                    tails+="\n".join(Path(ap).read_text(encoding="utf-8",errors="replace").splitlines()[-20:])
            prow["error"]=f"{type(exc).__name__}: {exc}"
            prow["failure_category"]=classify_exception(exc,tails)
            print("GPUPERF g",placement,"PLACEMENT FAILED",prow["failure_category"],prow["error"],flush=True)
            if prow["failure_category"]=="vram_exhaustion": stop_upward=True
            # Any configs not yet appended for this placement are named failed.
            have={(c["chunk"],c["contexts"]) for c in configs if c["gpu_layers"]==placement}
            for chunk in chunks:
                for n in contexts_list:
                    if (chunk,n) not in have:
                        configs.append(dict(gpu_layers=placement,chunk=chunk,contexts=n,
                            performance_result="FAILED",arithmetic_result="NOT_TESTED",
                            failure_category=prow["failure_category"],error=prow["error"]))
        # Placement evidence descriptive, not a performance gate.
        pls={}
        for arm,path in arm_logs.items():
            try: text=Path(path).read_text(encoding="utf-8",errors="replace")
            except OSError: text=""
            pls[arm]=parse_placement(text)
        prow["placements"]=pls
        prow["placement"]=placement_equivalence(pls,placement,expected_arms=tuple(arm_logs)) if arm_logs else None
    # eta against n=1 same placement+chunk.
    bases={(c["gpu_layers"],c["chunk"]):c.get("Q_tokens_per_second") for c in configs
           if c["contexts"]==1 and c.get("performance_result")=="COMPLETED"}
    for c in configs:
        q1=bases.get((c["gpu_layers"],c["chunk"]))
        c["eta"]=scaling_efficiency(c["Q_tokens_per_second"],c["contexts"],q1) if (
            q1 and c.get("performance_result")=="COMPLETED") else None
    done=[c for c in configs if c["performance_result"]=="COMPLETED"]
    exact_done=[c for c in done if c["arithmetic_result"]=="EXACT"]
    report["placements"]=placement_rows; report["configs"]=configs
    report["summary"]=dict(
        configs_total=len(configs),performance_completed=len(done),
        arithmetic_exact=sum(c["arithmetic_result"]=="EXACT" for c in configs),
        arithmetic_inexact=sum(c["arithmetic_result"]=="INEXACT" for c in configs),
        arithmetic_not_tested=sum(c["arithmetic_result"]=="NOT_TESTED" for c in configs),
        best_R=min(done,key=lambda c:c["R"]) if done else None,
        best_R_exact_only=min(exact_done,key=lambda c:c["R"]) if exact_done else None,
        best_Q=max(done,key=lambda c:c["Q_tokens_per_second"]) if done else None,
        R_target_met_configs=[dict(gpu_layers=c["gpu_layers"],chunk=c["chunk"],
                                   contexts=c["contexts"],R=c["R"],
                                   arithmetic_result=c["arithmetic_result"])
                              for c in done if c["R_target_met"]])
    report["status"]=gpuperf_status(configs)
    print("GPUPERF summary",json.dumps({k:v for k,v in report["summary"].items()
          if not k.startswith("best_")}),flush=True)



def parse_architectures(text):
    vals=[x.strip() for x in str(text).split(",") if x.strip()]
    require(vals and all(v in ("nctx","nseq") for v in vals),"architectures must be nctx/nseq")
    require(len(vals)==len(set(vals)),"architectures must not repeat")
    return vals

def architecture_env(architecture,scripts):
    # Inactive variable absent: Peer strips inherited NJ_NCTX/NJ_NSEQ.
    if scripts==1: return None
    if architecture=="nctx": return {"NJ_NCTX":str(scripts)}
    if architecture=="nseq": return {"NJ_NSEQ":str(scripts)}
    raise RuntimeError("unknown architecture")

def lean_claims(count,contexts):
    """Deterministic SCORE packets; performance only, no generation/reference."""
    return [[1000+((i*7919+j*104729)%100000) for j in range(count)] for i in range(contexts)]

def evaluate_leanperf(args,report,log_path=None):
    """NJ_LEANPERF01: minutes-scale detector SCORE timing only.

    No script generation, serial oracle, VERIFY, mutation, or arithmetic.
    One candidate load per cell, one warm SCORE, then timed SCORE repeats.
    Optional --gen-seconds supplies an externally measured production
    generation denominator (for example Ollama) for descriptive R only.
    """
    runner=Path(args.runner).resolve(); model=Path(args.model).resolve()
    require(runner.is_file() and model.is_file(),"runner/model not found")
    require(args.modes and all(m in (1,2,3,4,5) for m in args.modes),"lean modes must be 1..5")
    placements=parse_gpu_sweep(args.gpu_sweep)
    chunks=parse_int_list(args.perf_chunks,2,512,"perf chunks")
    contexts_list=parse_int_list(args.perf_contexts,1,len(MULTI02_PROMPTS),"perf contexts")
    thread_budgets=parse_int_list(args.perf_threads,1,64,"perf threads")
    architectures=parse_architectures(getattr(args,"perf_architectures","nctx"))
    require("nseq" not in architectures or max(contexts_list)<=4,"NJ_NSEQ runner supports at most 4 sequences")
    require(all(t%n==0 for t in thread_budgets for n in contexts_list),
            "every thread budget must divide evenly across every context count")
    require(args.gen_seconds is None or args.gen_seconds>0,"gen seconds must be positive")
    start=time.perf_counter(); require(file_sha(model)==MODEL_SHA,"GGUF SHA-256 differs")
    cells=len(placements)*len(chunks)*len(contexts_list)*len(thread_budgets)*len(architectures)*len(args.modes)
    report.update(suite="NJ_LEANPERF01",model_hash_seconds=time.perf_counter()-start,
        runner_sha256=file_sha(runner),model_sha256=MODEL_SHA,mode=3,
        settings=dict(count=args.count,context=args.context,repeats=args.repeats,
            placements=placements,chunks=chunks,contexts=contexts_list,
            thread_budgets=thread_budgets,architectures=architectures,gen_seconds=args.gen_seconds,cells=cells),
        scope="SCORE timing only; arithmetic NOT_TESTED; R descriptive only when gen_seconds supplied",
        bottleneck=dict(status="undetermined",reason="timing/utilization do not name mechanism"))
    _env,report["provisioned_env"]=provision_env(); report["peer_log"]=str(log_path) if log_path else None
    print(f"LEANPERF cells={cells} count={args.count} warm=1 timed={args.repeats} arithmetic=NOT_TESTED",flush=True)
    log_dir=Path(log_path).parent if log_path else Path("."); configs=[]
    for placement in placements:
      for chunk in chunks:
       for total_threads in thread_budgets:
        for architecture in architectures:
         for mode in args.modes:
          for n in contexts_list:
            entry=dict(mode=mode,architecture=architecture,gpu_layers=placement,chunk=chunk,contexts=n,total_threads=total_threads,
                threads_per_context=(total_threads//n if architecture=="nctx" else total_threads),performance_result="FAILED",arithmetic_result="NOT_TESTED")
            configs.append(entry); claims=lean_claims(args.count,n); flat=[t for c in claims for t in c]
            prompts="\n".join(MULTI02_PROMPTS[:n]); env_extra=architecture_env(architecture,n)
            lp=str(log_dir/f"peer-lean-m{mode}-{architecture}-g{placement}-c{chunk}-t{total_threads}-n{n}.log")
            runner_threads=total_threads//n if architecture=="nctx" else total_threads
            cmd=[str(runner),str(model),"candidate",str(placement),str(runner_threads),str(chunk),str(args.context),str(args.count)]
            try:
                sampler=GpuSampler(); sampler.start()
                try:
                    with Peer(cmd,prompts,mode,args.timeout,log_path=lp,env_extra=env_extra) as cand:
                        if n>1 and architecture=="nctx":
                            require(cand.ready.get("nctx")==n,"candidate context count mismatch")
                            require(cand.ready.get("sequential") is False,"candidate sequential mismatch")
                        if n>1 and architecture=="nseq":
                            require(cand.ready.get("nseq")==n,"candidate sequence count mismatch")
                        entry["load_seconds"]=cand.ready.get("load_seconds")
                        warm_row,_=cand.request("SCORE "+" ".join(map(str,flat))); require(len(warm_row.get("predicted",[]))==n*args.count,"warm SCORE prediction count mismatch")
                        times=[]; overlaps=[]; prefills=[]
                        for _ in range(args.repeats):
                            row,wall=cand.request("SCORE "+" ".join(map(str,flat))); require(len(row.get("predicted",[]))==n*args.count,"SCORE prediction count mismatch"); times.append(wall)
                            per=row.get("per_context"); prefills.append(row.get("prefill_seconds") or ([x.get("prefill_seconds") for x in per] if per else None))
                            if per: overlaps.append(overlap_stats([(x["start_offset_s"],x["end_offset_s"]) for x in per],wall))
                finally: entry["gpu_sampling_score"]=samp_stop(sampler)
                med=statistics.median(times); entry["score_wall_samples"]=times
                entry["score_wall_median_seconds"]=med; entry["per_script_seconds"]=med/n
                entry["Q_tokens_per_second"]=n*args.count/med; entry["scripts_per_min"]=n/med*60
                entry["score_overlap"]=overlaps or None; entry["prefill_seconds_samples"]=prefills
                if args.gen_seconds:
                    entry["R_vs_supplied_generation"]=(med/n)/args.gen_seconds
                    entry["R_target_met"]=entry["R_vs_supplied_generation"]<=0.5
                entry["performance_result"]="COMPLETED"
                print("LEANPERF mode",mode,architecture,"g",placement,"chunk",chunk,"threads",total_threads,"n",n,
                      "Q",round(entry["Q_tokens_per_second"],2),"per_script",round(med/n,3),flush=True)
            except Exception as exc:
                entry["error"]=f"{type(exc).__name__}: {exc}"
                tails=Path(lp).read_text(encoding="utf-8",errors="replace")[-4000:] if Path(lp).is_file() else ""
                entry["failure_category"]=classify_exception(exc,tails)
                print("LEANPERF FAILED mode",mode,architecture,"g",placement,"chunk",chunk,"threads",total_threads,"n",n,entry["error"],flush=True)
    bases={(c["mode"],c["architecture"],c["gpu_layers"],c["chunk"],c["total_threads"]):c.get("Q_tokens_per_second") for c in configs if c["contexts"]==1 and c["performance_result"]=="COMPLETED"}
    for c in configs:
        q1=bases.get((c["mode"],c["architecture"],c["gpu_layers"],c["chunk"],c["total_threads"]))
        c["eta"]=scaling_efficiency(c["Q_tokens_per_second"],c["contexts"],q1) if q1 and c["performance_result"]=="COMPLETED" else None
    done=[c for c in configs if c["performance_result"]=="COMPLETED"]; report["configs"]=configs
    report["summary"]=dict(cells=cells,completed=len(done),baseline_architecture="nctx",best_Q=max(done,key=lambda c:c["Q_tokens_per_second"]) if done else None)
    report["status"]="PERF_COMPLETE" if done and len(done)==cells else "PERF_PARTIAL" if done else "BLOCKED"
    print("LEANPERF summary completed",len(done),"/",cells,flush=True)

def samp_stop(sampler):
    try: return sampler.stop()
    except Exception as exc: return dict(available=False,error=f"{type(exc).__name__}: {exc}")


def evaluate_quick(args,report,log_path=None):
    """NJ_QUICK01: exactly 2 installed generations + 1 concurrent SCORE of both."""
    runner=Path(args.runner).resolve(); model=Path(args.model).resolve()
    require(runner.is_file() and model.is_file(),"runner/model not found")
    require(len(args.modes)==1,"quick requires one mode")
    mode=args.modes[0]; start=time.perf_counter(); require(file_sha(model)==MODEL_SHA,"model hash mismatch")
    report.update(suite="NJ_QUICK01",model_hash_seconds=time.perf_counter()-start,model_sha256=MODEL_SHA,
      settings=dict(mode=mode,gpu_layers=args.gpu_layers,chunk=args.chunk,contexts=2,total_threads=args.threads,count=args.count,context=args.context),
      scope="2 installed generations, 1 concurrent native SCORE; no warmup/sweep/arithmetic")
    _e,report["provisioned_env"]=provision_env()
    scripts=[]; gen_times=[]; loads=[]; ollama_rows=[]
    if args.gen_backend=="ollama":
        texts=[]
        for i in range(2):
            payload=dict(model=args.ollama_model,prompt=MULTI02_PROMPTS[i],raw=True,stream=False,think=False,logprobs=True,options=dict(num_predict=args.count,temperature=0,seed=42,num_ctx=args.context))
            req=urllib.request.Request(args.ollama_url.rstrip("/")+"/api/generate",data=json.dumps(payload).encode(),headers={"Content-Type":"application/json"})
            t0=time.perf_counter()
            with urllib.request.urlopen(req,timeout=args.timeout) as resp: row=json.loads(resp.read())
            wall=time.perf_counter()-t0; texts.append(row.get("response","")); gen_times.append(wall); loads.append((row.get("load_duration") or 0)/1e9)
            ollama_rows.append({k:row.get(k) for k in ("eval_count","eval_duration","prompt_eval_count","prompt_eval_duration","load_duration","total_duration","done_reason")})
            print("QUICK GEN ollama",i,round(wall,4),"eval_count",row.get("eval_count"),flush=True)
        # Exact token reconstruction via same GGUF tokenizer; load separate.
        from tools.wec06b_python_model import PythonModel
        with PythonModel(model,context=args.context,gpu_layers=0,batch=args.chunk,ubatch=args.chunk,max_tokens=args.count,n_threads=args.threads,n_threads_batch=args.threads,flash_attn=True) as rt:
            for i,text in enumerate(texts):
                prompt_ids=[int(t) for t in rt.owner.tokenize(MULTI02_PROMPTS[i].encode(),add_bos=True,special=True)]
                full=[int(t) for t in rt.owner.tokenize((MULTI02_PROMPTS[i]+text).encode(),add_bos=True,special=True)]
                require(full[:len(prompt_ids)]==prompt_ids,"ollama token prefix alignment failed")
                toks=full[len(prompt_ids):]
                require(len(toks)==args.count,f"ollama token reconstruction count {len(toks)} != {args.count}; unqualified")
                scripts.append(token_list(toks,args.count))
        report["ollama"]=ollama_rows; report["token_reconstruction"]="prompt-prefix retokenization exact count"
    else:
        for i in range(2):
            cmd=[sys.executable,"-u","-m","tools.nj_native.installed",str(model),"worker",str(args.gpu_layers),str(args.threads),str(args.chunk),str(args.context),str(args.count)]
            with Peer(cmd,MULTI02_PROMPTS[i],0,args.timeout,log_path=str(Path(log_path).parent/f"peer-quick-gen{i}.log") if log_path else None) as w:
                loads.append(w.ready.get("load_seconds")); row,wall=w.request("GENERATE")
            scripts.append(token_list(row["tokens"],args.count)); gen_times.append(wall)
            print("QUICK GEN",i,round(wall,4),"tokens",len(scripts[-1]),flush=True)
    flat=[t for c in scripts for t in c]; prompts="\n".join(MULTI02_PROMPTS[:2])
    cmd=[str(runner),str(model),"candidate",str(args.gpu_layers),str(args.threads//2),str(args.chunk),str(args.context),str(args.count)]
    with Peer(cmd,prompts,mode,args.timeout,log_path=str(Path(log_path).parent/"peer-quick-detector.log") if log_path else None,env_extra={"NJ_NCTX":"2"}) as cand:
        require(cand.ready.get("nctx")==2,"detector context mismatch")
        det_load=cand.ready.get("load_seconds"); row,det_wall=cand.request("SCORE "+" ".join(map(str,flat)))
    require(len(row.get("predicted",[]))==2*args.count,"scored token count mismatch")
    gen_total=sum(gen_times); ratio=det_wall/gen_total
    report.update(generation_seconds=gen_times,generation_total_seconds=gen_total,generation_load_seconds=loads,
      detection_wall_seconds=det_wall,detection_load_seconds=det_load,generated_tokens=2*args.count,scored_tokens=len(row["predicted"]),
      generation_Q=2*args.count/gen_total,detection_Q=2*args.count/det_wall,cost_ratio=ratio,speed_multiplier=gen_total/det_wall,status="PERF_COMPLETE")
    print("QUICK DETECT",round(det_wall,4),"gen_total",round(gen_total,4),"ratio",round(ratio,4),"multiplier",round(gen_total/det_wall,3),flush=True)


def parse_gpu_sweep(text):
    """Offload levels for NJ_GPU01. GPU only: no CPU (0) reference arm."""
    try: vals=[int(x) for x in str(text).split(",") if x.strip()!=""]
    except ValueError: raise RuntimeError("gpu sweep must be comma-separated integers")
    require(vals and all(1<=v<=42 for v in vals),"gpu sweep levels must be in 1..42 (0 is CPU, not a reference here)")
    require(vals==sorted(set(vals)),"gpu sweep levels must be strictly ascending, no repeats")
    return vals

def parse_nvidia_smi(text):
    """Parse 'name, memory.used, memory.total, utilization.gpu' CSV rows (MiB, %)."""
    rows=[]
    for line in str(text).splitlines():
        parts=[p.strip() for p in line.split(",")]
        if len(parts)!=4: continue
        try: used,total,util=(float(parts[i].split()[0]) for i in (1,2,3))
        except (ValueError,IndexError): continue
        rows.append(dict(name=parts[0],memory_used_mib=used,memory_total_mib=total,
                         utilization_gpu_pct=util))
    return rows

def sample_vram():
    """Best-effort VRAM snapshot; absence is named, never invented."""
    try:
        out=subprocess.run(["nvidia-smi","--query-gpu=name,memory.used,memory.total,utilization.gpu",
                            "--format=csv,noheader,nounits"],capture_output=True,text=True,timeout=15)
        rows=parse_nvidia_smi(out.stdout) if out.returncode==0 else []
        return rows or None
    except (OSError,subprocess.SubprocessError):
        return None

def parse_placement(log_text):
    """Placement evidence from peer stderr: devices, offload counts, buffers.

    Raw lines are kept verbatim and the structured fields (actual offloaded
    layer count, model layer count, CUDA buffer devices) are parsed from
    them. Missing evidence parses as None/empty, never as an invented value.
    """
    import re as _re
    text=str(log_text or "")
    grab=lambda pat:[m.strip() for m in _re.findall(pat,text)]
    buffers=grab(r".*CUDA\d* (?:model|KV|compute|output) buffer size.*")
    counts=[(int(a),int(b)) for a,b in
            _re.findall(r"offloaded (\d+)/(\d+) layers to GPU",text)]
    return dict(
        devices=grab(r"NJ_DEVICE .*"),
        devices_forced=grab(r"NJ_DEVICES_FORCED .*"),
        offloaded=grab(r".*offloaded \d+/\d+ layers to GPU.*"),
        offloading=grab(r".*offloading (?:output layer|\d+ repeating layers) to GPU.*"),
        cuda_buffers=buffers,
        backend_loaded=grab(r"NJ_BACKEND_LOADED .*"),
        offloaded_counts=[list(c) for c in counts],
        offloaded_layers=counts[-1][0] if counts else None,
        model_layers=counts[-1][1] if counts else None,
        offloaded_consistent=len(set(counts))<=1,
        cuda_buffer_present=bool(buffers),
        cuda_buffer_devices=sorted(set(_re.findall(r"\bCUDA\d+\b","\n".join(buffers)))),
    )

GPU01_ARMS=("worker","oracle","native_serial","ordinary","candidate")

def placement_equivalence(placements,requested,expected_arms=GPU01_ARMS):
    """Gate: every arm actually placed the same layers on the same CUDA device.

    Each arm's actual offloaded count must equal the requested level, capped
    at the model layer count parsed from its own log (requesting more layers
    than the model has cannot offload more than exist). All arms must agree
    on the offloaded count, the model layer count, and the CUDA buffer
    device set, and each must show a CUDA buffer. Missing evidence is a
    named reason and placement_equivalent=False, never a crash and never
    assumed equivalent.
    """
    placements=placements or {}
    arms={}; reasons=[]
    if not (isinstance(requested,int) and requested>0):
        reasons.append(f"requested gpu_layers {requested!r} is not a positive level")
    for arm in expected_arms:
        pl=placements.get(arm)
        if not isinstance(pl,dict):
            arms[arm]=dict(offloaded_layers=None,model_layers=None,
                           cuda_buffer_present=False,cuda_buffer_devices=[],
                           evidence_complete=False,matches_expected=False)
            reasons.append(f"{arm}: arm did not run or its log is missing")
            continue
        off=pl.get("offloaded_layers"); model=pl.get("model_layers")
        buf=bool(pl.get("cuda_buffer_present"))
        devices=list(pl.get("cuda_buffer_devices") or [])
        expected=(min(requested,model) if isinstance(requested,int)
                  and isinstance(model,int) else requested)
        matches=bool(isinstance(off,int) and off>0 and off==expected)
        arms[arm]=dict(offloaded_layers=off,model_layers=model,
                       cuda_buffer_present=buf,cuda_buffer_devices=devices,
                       evidence_complete=bool(isinstance(off,int) and buf),
                       matches_expected=matches)
        if not isinstance(off,int):
            reasons.append(f"{arm}: no 'offloaded N/M layers to GPU' evidence in log")
        elif off<=0:
            reasons.append(f"{arm}: offloaded {off} layers, not a GPU placement")
        elif not matches:
            reasons.append(f"{arm}: offloaded {off} layers, expected {expected} "
                           f"(requested {requested}, model layers {model})")
        if pl.get("offloaded_consistent") is False:
            reasons.append(f"{arm}: inconsistent offloaded counts in log "
                           f"{pl.get('offloaded_counts')}")
        if not buf:
            reasons.append(f"{arm}: no CUDA buffer line in log")
    present=[arms[a] for a in expected_arms if arms[a]["evidence_complete"]]
    if len(present)==len(expected_arms) and present:
        if len({a["offloaded_layers"] for a in present})>1:
            reasons.append("arms disagree on offloaded layer count: "+
                           ", ".join(f"{a}={arms[a]['offloaded_layers']}"
                                     for a in expected_arms))
        if len({a["model_layers"] for a in present})>1:
            reasons.append("arms disagree on model layer count: "+
                           ", ".join(f"{a}={arms[a]['model_layers']}"
                                     for a in expected_arms))
        if len({tuple(a["cuda_buffer_devices"]) for a in present})>1:
            reasons.append("arms disagree on CUDA buffer devices: "+
                           ", ".join(f"{a}={arms[a]['cuda_buffer_devices']}"
                                     for a in expected_arms))
    expected_values={min(requested,arms[a]["model_layers"])
                     for a in expected_arms
                     if isinstance(requested,int)
                     and isinstance(arms[a]["model_layers"],int)}
    return dict(placement_equivalent=not reasons,
                requested_gpu_layers=requested,
                expected_offloaded_layers=(expected_values.pop()
                                           if len(expected_values)==1 else None),
                arms=arms,reasons=reasons)

def production_exact(tokens,oracle_row,score_rows):
    """Production SCORE predictions must equal the oracle's and the claim.

    Every SCORE row (warm or first) is checked: predicted == oracle
    predicted == tokens, and no full-logit row hashes (production must not
    audit). Malformed or absent rows are False, not an exception.
    """
    try:
        oracle_pred=token_list(oracle_row["predicted"],len(tokens))
    except Exception:
        return False
    if oracle_pred!=list(tokens) or not score_rows:
        return False
    for row in score_rows:
        try:
            if row.get("row_sha256"): return False
            if token_list(row["predicted"],len(tokens))!=oracle_pred: return False
        except Exception:
            return False
    return True

def classify_exception(exc,log_text=""):
    """Name a sweep failure from explicit evidence only.

    vram_exhaustion requires explicit CUDA out-of-memory evidence in the
    exception or the arm log tail; an arbitrary failure, a host-side
    'out of memory' with no CUDA context, or a peer exit is never read as
    VRAM exhaustion. Exactness failures are comparisons, not exceptions,
    so 'arithmetic' covers only real arithmetic exceptions.
    """
    import re as _re
    msg=f"{type(exc).__name__}: {exc}"
    low=msg.lower()
    hay=(msg+"\n"+str(log_text or "")).lower()
    if _re.search(r"cuda[^\n]*out of memory|out of memory[^\n]*cuda"
                  r"|cudaerrormemoryallocation"
                  r"|ggml_backend_cuda[^\n]*(alloc[^\n]*fail|out of memory)"
                  r"|failed to allocate[^\n]*cuda|cuda[^\n]*failed to allocate",hay):
        return "vram_exhaustion"
    if isinstance(exc,(TimeoutError,subprocess.TimeoutExpired)) \
            or "timed out" in low or "timeout" in low:
        return "timeout"
    if isinstance(exc,(FileNotFoundError,ImportError)) or _re.search(
            r"dll load failed|\.dll[^\n]*(not found|cannot|failed to load)"
            r"|winerror 12[67]|cannot open shared object"
            r"|no such file or directory|runner/model not found"
            r"|module not found|no module named",hay):
        return "missing_dependency"
    if isinstance(exc,(BrokenPipeError,ConnectionError,EOFError,
                       json.JSONDecodeError)) or any(s in low for s in (
            "peer exited","peer response malformed","invalid peer identity",
            "prompt identity absent","tokenization differs")):
        return "protocol"
    if isinstance(exc,AssertionError) or any(s in low for s in (
            "rejects","unexpectedly auditing","not repeatable",
            "no cuda backend","invalid token packet","invalid row digest",
            "invalid timing","requires --modes","gpu sweep",
            "invalid bounded","sequence count mismatch",
            "context count mismatch")):
        return "assertion"
    if isinstance(exc,ArithmeticError):
        return "arithmetic"
    return "unknown"

class GpuSampler:
    """Poll nvidia-smi during an inference interval (descriptive, not gated).

    A background thread samples every interval seconds while the wrapped
    requests run, so utilization/memory describe the inference itself, not
    an idle snapshot between arms. If nvidia-smi is absent or returns no
    rows, stats() names that unavailable state instead of inventing zeros.
    sample_fn is injectable for tests; it returns sample_vram()-style rows.
    """
    def __init__(self,sample_fn=None,interval=0.2):
        self.sample_fn=sample_fn or sample_vram
        self.interval=interval
        self.samples=[]; self.attempts=0
        self._stop=threading.Event(); self._thread=None
    def poll_once(self):
        self.attempts+=1
        try: rows=self.sample_fn()
        except Exception: rows=None
        if rows:
            self.samples.append(rows[0]); return True
        return False
    def _run(self):
        while not self._stop.is_set():
            self.poll_once()
            self._stop.wait(self.interval)
    def start(self):
        self._thread=threading.Thread(target=self._run,daemon=True)
        self._thread.start(); return self
    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=max(1.0,self.interval*5))
            self._thread=None
        return self.stats()
    def __enter__(self): return self.start()
    def __exit__(self,*exc): self.stop()
    def stats(self):
        samples=list(self.samples)
        if not samples:
            return dict(available=False,samples=0,attempts=self.attempts,
                        interval_seconds=self.interval,device=None,
                        mean_utilization_gpu_pct=None,
                        max_utilization_gpu_pct=None,
                        max_memory_used_mib=None,memory_total_mib=None,
                        unavailable_reason="nvidia-smi absent or returned no "
                        "GPU rows during the interval; descriptive only, not gated")
        utils=[s["utilization_gpu_pct"] for s in samples
               if isinstance(s.get("utilization_gpu_pct"),(int,float))]
        mems=[s["memory_used_mib"] for s in samples
              if isinstance(s.get("memory_used_mib"),(int,float))]
        return dict(available=True,samples=len(samples),attempts=self.attempts,
                    interval_seconds=self.interval,
                    device=samples[0].get("name"),
                    mean_utilization_gpu_pct=(statistics.fmean(utils) if utils else None),
                    max_utilization_gpu_pct=(max(utils) if utils else None),
                    max_memory_used_mib=(max(mems) if mems else None),
                    memory_total_mib=samples[0].get("memory_total_mib"),
                    unavailable_reason=None)

def gpu01_gates(entries,requested):
    """PASS only if every requested level completed with equivalent placement,
    mode3 exact against BOTH the installed serial oracle and the native
    serial control, production predictions exact, repeatable, and
    mutation-rejecting. Ordinary batching and GPU sampling are descriptive
    controls and never gate. A truncated or failed level is BLOCKED, with
    completed levels still reported; ratio/VRAM stay descriptive."""
    done=[e for e in entries if e.get("completed")]
    def every(key):
        return bool(done) and all(bool(e.get(key)) for e in done)
    return dict(
        sweep_completed=len(done)==len(requested),
        placement_equivalent=every("placement_equivalent"),
        exact_mode3_vs_installed=every("exact_mode3_vs_installed"),
        exact_mode3_vs_native_serial=every("exact_mode3_vs_native_serial"),
        exact_native_serial_vs_installed=every("exact_native_serial_vs_installed"),
        honest_accepted=every("honest_accepted"),
        production_predictions_exact=every("production_predictions_exact"),
        repeatable=every("repeatable"),
        mutations_rejected=every("mutations_rejected"),
        native_paths_constructed=every("native_paths_constructed"),
    )


def evaluate_gpu01(args,report,log_path=None):
    """NJ_GPU01: same-device GPU exactness across an offload sweep.

    No engine change. At each gpu_layers level G>=1, five arms share the
    SAME device placement (placement equivalence is parsed from each arm's
    log and gated, not assumed): installed worker generates, installed
    serial oracle verifies one token at a time, native candidate mode 3
    verifies in exact batches, native serial control (runner oracle role,
    mode 0) isolates batching from build/runtime differences, and ordinary
    native batching (mode 0) is a descriptive control expected to be
    inexact and never gated. Mode3 exactness is gated separately against
    the installed oracle and against the native serial control; production
    SCORE predictions are gated against the oracle and the claim. There is
    deliberately no CPU (gpu_layers=0) reference: the question is whether
    GPU checking matches GPU serial truth, not whether either matches CPU
    arithmetic. Known prior: GPU1 mode1 diverged from installed at node_77
    (UNARY sigmoid, 2026-12-28); operand equality and isolated-kernel
    parity were never established, so that remains a suspect, not a proven
    cause. Cost: five model loads per level. A failure stops the sweep
    only on explicit CUDA out-of-memory evidence (higher offload needs at
    least as much VRAM); any other failure is classified, recorded, and
    the sweep continues to the next level with gates failing.
    """
    runner=Path(args.runner).resolve(); model=Path(args.model).resolve()
    require(runner.is_file() and model.is_file(),"runner/model not found")
    require(args.modes==[3],"NJ_GPU01 requires --modes 3")
    levels=parse_gpu_sweep(args.gpu_sweep)
    start=time.perf_counter()
    require(file_sha(model)==MODEL_SHA,"GGUF SHA-256 differs from qualified qwen4 model")
    report["model_hash_seconds"]=time.perf_counter()-start
    report["runner_sha256"]=file_sha(runner); report["model_sha256"]=MODEL_SHA
    report["settings"]=dict(count=args.count,chunk=args.chunk,threads=args.threads,
                            context=args.context,repeats=args.repeats,mode=3,
                            gpu_sweep=levels)
    report["scope"]=("same-device GPU at each gpu_layers level: installed worker + "
                     "installed serial oracle + native mode3 candidate + native "
                     "serial control + ordinary batch control (descriptive); "
                     "placement equivalence and production predictions gated; "
                     "no CPU reference; ratio/VRAM/GPU sampling descriptive")
    report["failure_policy"]=("sweep stops only on explicit CUDA out-of-memory "
                              "evidence; other failures are classified, recorded, "
                              "and the sweep continues")
    _env,report["provisioned_env"]=provision_env()
    report["peer_log"]=str(log_path) if log_path else None
    log_dir=Path(log_path).parent if log_path else Path(".")
    print("MODEL HASH PASS; NJ_GPU01 same-device GPU sweep",levels,
          "(5 model loads per level)",flush=True)
    def command(kind,token_ids):return kind+" "+" ".join(map(str,token_ids))
    entries=[]
    for g in levels:
        entry=dict(gpu_layers=g,completed=False)
        entries.append(entry)
        arm_logs={}
        def arm_log(arm):
            path=log_dir/f"peer-gpu{g}-{arm}.log"
            arm_logs[arm]=path
            return str(path)
        def installed(role,arm):
            cmd=[sys.executable,"-u","-m","tools.nj_native.installed",str(model),role,
                 str(g),str(args.threads),str(args.chunk),str(args.context),str(args.count)]
            return Peer(cmd,args.prompt,0,args.timeout,log_path=arm_log(arm))
        def native(role,mode,arm):
            cmd=[str(runner),str(model),role,str(g),str(args.threads),
                 str(args.chunk),str(args.context),str(args.count)]
            return Peer(cmd,args.prompt,mode,args.timeout,log_path=arm_log(arm))
        def record_placements():
            placements={}
            for arm,path in arm_logs.items():
                try: text=Path(path).read_text(encoding="utf-8",errors="replace")
                except OSError: text=""
                placements[arm]=parse_placement(text)
            entry["placements"]=placements
            for arm,pl in placements.items():
                entry[f"{arm}_placement"]=pl
            entry["placement"]=placement_equivalence(placements,g)
            entry["placement_equivalent"]=entry["placement"]["placement_equivalent"]
        def log_tails():
            tails=[]
            for path in arm_logs.values():
                try:
                    lines=Path(path).read_text(encoding="utf-8",
                                               errors="replace").splitlines()
                    tails.extend(lines[-50:])
                except OSError: pass
            return "\n".join(tails)
        try:
            entry["vram_before"]=sample_vram()
            entry["gpu_sampling"]={}
            # Worker: installed generation on this device placement, GPU
            # utilization sampled during the generation requests.
            gen_times=[]; tokens=None; gen_repeatable=True; prompt_ids=None
            with installed("worker","worker") as w:
                entry["worker_identity"]=w.ready
                prompt_ids=w.ready["prompt_ids"]
                require(isinstance(prompt_ids,list) and prompt_ids,
                        "prompt identity absent")
                entry["vram_worker_loaded"]=sample_vram()
                sampler=GpuSampler()
                with sampler:
                    for i in range(args.repeats+1):
                        row,wall=w.request("GENERATE")
                        t=token_list(row["tokens"],args.count)
                        if tokens is not None and t!=tokens: gen_repeatable=False
                        tokens=t
                        if i: gen_times.append(wall)
                        print(f"GPU{g} WORKER",i,"warm" if i else "first",
                              round(wall,4),flush=True)
                entry["gpu_sampling"]["worker_generation"]=sampler.stats()
            entry["generation_repeatable"]=gen_repeatable
            entry["worker_wall_samples"]=gen_times
            cases=cases_for(tokens)
            # Oracle: installed serial verification, same placement, twice.
            oracle_rows=[]
            with installed("oracle","oracle") as o:
                entry["oracle_identity"]=o.ready
                require(o.ready["prompt_ids"]==prompt_ids,
                        "independent requester tokenization differs")
                for i in range(2):
                    row,wall=o.request(command("VERIFY",tokens))
                    oracle_rows.append(row)
                    print(f"GPU{g} ORACLE serial",i,round(wall,4),flush=True)
                entry["vram_oracle_loaded"]=sample_vram()
            oracle=oracle_rows[0]
            oracle_repeatable=(oracle_rows[0]["predicted"]==oracle_rows[1]["predicted"]
                               and oracle_rows[0]["row_sha256"]==oracle_rows[1]["row_sha256"])
            require(compare(tokens,oracle,oracle)["accepted"],
                    "serial oracle rejects its own device's honest script")
            # Candidate: native mode3, same placement. Run before the
            # controls so a control failure cannot destroy candidate evidence.
            cand_rows=[]; mut_comps={}; score_times=[]; score_rows=[]
            with native("candidate",3,"candidate") as cand:
                entry["candidate_identity"]=cand.ready
                require(cand.ready["prompt_ids"]==prompt_ids,
                        "independent requester tokenization differs")
                require(cand.ready.get("cuda_available") is True,
                        "candidate reports no CUDA backend at gpu_layers>=1")
                entry["vram_candidate_loaded"]=sample_vram()
                for i in range(2):
                    row,wall=cand.request(command("VERIFY",tokens))
                    cand_rows.append(row)
                    print(f"GPU{g} CANDIDATE mode3 honest",i,round(wall,4),flush=True)
                for name,claim in cases.items():
                    if name=="honest": continue
                    row,wall=cand.request(command("VERIFY",claim))
                    mut_comps[name]=compare(claim,oracle,row)
                    print(f"GPU{g} CANDIDATE mode3",name,round(wall,4),
                          "first_mismatch",(mut_comps[name]["mismatches"] or [None])[0],
                          flush=True)
                sampler=GpuSampler()
                with sampler:
                    for i in range(args.repeats+1):
                        row,wall=cand.request(command("SCORE",tokens))
                        require(not row.get("row_sha256"),
                                "production unexpectedly auditing full logits")
                        score_rows.append(row)
                        if i: score_times.append(wall)
                        print(f"GPU{g} CANDIDATE PRODUCTION",i,round(wall,4),flush=True)
                entry["gpu_sampling"]["candidate_production"]=sampler.stats()
                entry["vram_candidate_after"]=sample_vram()
                entry["candidate_peak_working_set_bytes"]=cand_rows[0]["process_peak_working_set_bytes"]
            # Native serial control: same build as candidate, one token at
            # a time (runner oracle role, mode 0). Isolates batching: if
            # mode3 diverges from installed but matches native serial, the
            # divergence is build/runtime, not batching, and vice versa.
            serial_rows=[]
            with native("oracle",0,"native_serial") as ns:
                entry["native_serial_identity"]=ns.ready
                require(ns.ready["prompt_ids"]==prompt_ids,
                        "independent requester tokenization differs")
                require(ns.ready.get("cuda_available") is True,
                        "native serial reports no CUDA backend at gpu_layers>=1")
                for i in range(2):
                    row,wall=ns.request(command("VERIFY",tokens))
                    serial_rows.append(row)
                    print(f"GPU{g} NATIVE SERIAL honest",i,round(wall,4),flush=True)
            serial=serial_rows[0]
            serial_repeatable=(serial_rows[0]["predicted"]==serial_rows[1]["predicted"]
                               and serial_rows[0]["row_sha256"]==serial_rows[1]["row_sha256"])
            # Ordinary native batch control (mode 0): descriptive only,
            # expected inexact, never a gate and never a fallback.
            with native("ordinary",0,"ordinary") as od:
                entry["ordinary_identity"]=od.ready
                require(od.ready["prompt_ids"]==prompt_ids,
                        "independent requester tokenization differs")
                require(od.ready.get("cuda_available") is True,
                        "ordinary reports no CUDA backend at gpu_layers>=1")
                ordinary_row,wall=od.request(command("VERIFY",tokens))
                print(f"GPU{g} ORDINARY batch honest",round(wall,4),flush=True)
            record_placements()
            comparisons=dict(
                mode3_vs_installed=compare(tokens,oracle,cand_rows[0]),
                native_serial_vs_mode3=compare(tokens,serial,cand_rows[0]),
                installed_vs_native_serial=compare(tokens,oracle,serial),
                ordinary_vs_native_serial=compare(tokens,serial,ordinary_row),
            )
            honest=comparisons["mode3_vs_installed"]
            def exact_of(comp):
                return bool(comp["logits_exact"] and comp["prediction_exact"])
            cand_repeatable=(cand_rows[0]["predicted"]==cand_rows[1]["predicted"]
                             and cand_rows[0]["row_sha256"]==cand_rows[1]["row_sha256"])
            entry.update(
                completed=True,
                comparisons=comparisons,
                honest_comparison=honest,
                exact=exact_of(honest),
                exact_mode3_vs_installed=exact_of(honest),
                exact_mode3_vs_native_serial=exact_of(
                    comparisons["native_serial_vs_mode3"]),
                exact_native_serial_vs_installed=exact_of(
                    comparisons["installed_vs_native_serial"]),
                ordinary_exact_vs_native_serial=exact_of(
                    comparisons["ordinary_vs_native_serial"]),
                ordinary_first_differing_logit_row=(
                    comparisons["ordinary_vs_native_serial"]["differing_rows"]
                    or [None])[0],
                ordinary_differing_logit_rows=len(
                    comparisons["ordinary_vs_native_serial"]["differing_rows"]),
                honest_accepted=bool(honest["accepted"]),
                first_differing_logit_row=(honest["differing_rows"] or [None])[0],
                differing_logit_rows=len(honest["differing_rows"]),
                first_prediction_mismatch=(honest["mismatches"] or [None])[0],
                oracle_repeatable=oracle_repeatable,
                candidate_repeatable=cand_repeatable,
                native_serial_repeatable=serial_repeatable,
                repeatable=bool(gen_repeatable and oracle_repeatable
                                and cand_repeatable and serial_repeatable),
                mutation_comparisons=mut_comps,
                mutations_rejected=all(
                    not c["accepted"] and c["mismatches"]
                    and c["mismatches"][0]==int(name.split("_")[1])
                    for name,c in mut_comps.items()),
                production_predictions_exact=production_exact(
                    tokens,oracle,score_rows),
                production_rows_checked=len(score_rows),
                native_paths_constructed=bool(
                    cand_rows[0].get("axis2_graph_builds",0)>0
                    and cand_rows[0].get("indexed_graph_builds",0)>0),
                score_wall_samples=score_times,
            )
            wmed=statistics.median(gen_times); smed=statistics.median(score_times)
            entry["worker_wall_median"]=wmed; entry["verify_wall_median"]=smed
            entry["cost_ratio"]=smed/wmed; entry["speedup"]=wmed/smed
            vram=(entry.get("vram_candidate_loaded") or [{}])[0]
            samp=entry["gpu_sampling"]["candidate_production"]
            print(f"GPU{g} placement",entry["placement_equivalent"],
                  "exact_vs_installed",entry["exact_mode3_vs_installed"],
                  "exact_vs_native_serial",entry["exact_mode3_vs_native_serial"],
                  "native_serial_vs_installed",
                  entry["exact_native_serial_vs_installed"],
                  "ordinary_exact(descriptive)",
                  entry["ordinary_exact_vs_native_serial"],
                  "production_exact",entry["production_predictions_exact"],
                  "honest",entry["honest_accepted"],
                  "repeatable",entry["repeatable"],
                  "mutations",entry["mutations_rejected"],
                  "first_diff_row",entry["first_differing_logit_row"],
                  "ratio",round(entry["cost_ratio"],4),
                  "vram_used_mib",vram.get("memory_used_mib"),
                  "gpu_samples",samp["samples"],
                  "gpu_max_util_pct",samp["max_utilization_gpu_pct"],flush=True)
            if not entry["placement_equivalent"]:
                print(f"GPU{g} PLACEMENT NOT EQUIVALENT:",
                      "; ".join(entry["placement"]["reasons"]),flush=True)
        except Exception as exc:
            entry["error"]=f"{type(exc).__name__}: {exc}"
            entry["failure_category"]=classify_exception(exc,log_tails())
            try: record_placements()
            except Exception: pass
            print(f"GPU{g} BLOCKED [{entry['failure_category']}]",
                  entry["error"],flush=True)
            if entry["failure_category"]=="vram_exhaustion":
                print("sweep stops: explicit CUDA out-of-memory evidence; "
                      "higher offload needs at least as much VRAM; "
                      "completed levels above stand",flush=True)
                break
            print("sweep continues: failure is not explicit VRAM exhaustion; "
                  "this level fails its gates",flush=True)
    report["levels"]=entries
    gates=gpu01_gates(entries,levels)
    report["gates"]=gates
    report["status"]="PASS" if all(gates.values()) else "BLOCKED"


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
    p.add_argument("--modes",nargs="+",type=int,choices=(1,2,3,4,5),default=[2,1])
    p.add_argument("--multiseq",action="store_true",
                   help="NJ_MULTI01 shared-model multi-sequence exact verification at 1/2/4 scripts (mode 1 or 3)")
    p.add_argument("--multictx",action="store_true",
                   help="NJ_MULTI02 one model, independent contexts/threads, controls matrix A-I (mode 1 or 3, --threads 6)")
    p.add_argument("--gpusweep",action="store_true",
                   help="NJ_GPU01 same-device GPU serial oracle vs mode3 across --gpu-sweep levels (no CPU reference)")
    p.add_argument("--gpu-sweep",default="1,2,3,4,6,8",
                   help="comma-separated gpu_layers levels >=1, ascending (NJ_GPU01)")
    p.add_argument("--gpuparallel",action="store_true",
                   help="NJ_GPU02 parallel GPU verification: matrix A-I at --gpu-layers, native only, mode 3")
    p.add_argument("--gpuperf",action="store_true",
                   help="NJ_GPUPERF01 exploratory GPU placement x chunk x contexts sweep, arithmetic non-gating, native denominator")
    p.add_argument("--perf-chunks",default="4,8",help="comma-separated chunk sizes (NJ_GPUPERF01)")
    p.add_argument("--perf-contexts",default="1,2,3",help="comma-separated independent context counts incl 1 (NJ_GPUPERF01)")
    p.add_argument("--gen-backend",choices=("installed","ollama"),default="ollama")
    p.add_argument("--ollama-url",default="http://127.0.0.1:11434")
    p.add_argument("--ollama-model",default="qwen4:35b-a3b-q4_K_M")
    p.add_argument("--quick",action="store_true",help="NJ_QUICK01 two generations + one concurrent detection")
    p.add_argument("--leanperf",action="store_true",help="NJ_LEANPERF01 SCORE-only minutes-scale timing; no generation/oracle/arithmetic")
    p.add_argument("--perf-threads",default="6",help="comma-separated total thread budgets (NJ_LEANPERF01)")
    p.add_argument("--perf-architectures",default="nctx",help="comma-separated nctx,nseq existing architectures (NJ_SHARED02)")
    p.add_argument("--gen-seconds",type=float,default=None,help="externally measured production generation seconds/script for descriptive R")
    a=p.parse_args()
    if not 3<=a.count<=8192 or not 2<=a.chunk<=512 or not a.count+1<a.context<=16384 or not 1<=a.repeats<=5 or a.threads<1 or a.gpu_layers<0 or a.timeout<=0:
        p.error("invalid bounded inference settings")
    if sum(bool(x) for x in (a.gpusweep,a.gpuparallel,a.gpuperf,a.leanperf,a.quick,a.multictx,a.multiseq))>1:
        p.error("choose one suite: --gpusweep, --gpuparallel, --gpuperf, --multictx, or --multiseq")
    suite="NJ_QUICK01" if a.quick else "NJ_LEANPERF01" if a.leanperf else "NJ_GPUPERF01" if a.gpuperf else "NJ_GPU02" if a.gpuparallel else "NJ_GPU01" if a.gpusweep else "NJ_MULTI02" if a.multictx else "NJ_MULTI01" if a.multiseq else "NJ_VERI12"
    path=Path("runtime/reports/ring3-verification")/suite/("run-"+uuid.uuid4().hex[:12])/"report.json"
    path.parent.mkdir(parents=True,exist_ok=True)
    log_path=path.parent/"peer.log"
    report={"status":"BLOCKED"}
    try:(evaluate_quick if a.quick else evaluate_leanperf if a.leanperf else evaluate_gpuperf if a.gpuperf else evaluate_gpu02 if a.gpuparallel else evaluate_gpu01 if a.gpusweep else evaluate_multictx if a.multictx else evaluate_multiseq if a.multiseq else evaluate)(a,report,log_path=log_path)
    except Exception as exc:
        report.update(status="BLOCKED",error=f"{type(exc).__name__}: {exc}")
        print("BLOCKED:",report["error"],file=sys.stderr)
    finally:
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(report,indent=2),encoding="utf-8")
        print(suite,report["status"],"REPORT",path,"LOG",log_path,flush=True)
    return 0 if report["status"] in ("PASS","PERF_COMPLETE") else 2
if __name__=="__main__": sys.exit(main())
