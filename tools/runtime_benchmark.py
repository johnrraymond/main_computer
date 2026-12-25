"""Standalone production-evaluator benchmark: controlled workload exactly."""
import argparse, ctypes, json, os, statistics
from pathlib import Path
def memory_bytes():
    if os.name=="nt":
        class PMC(ctypes.Structure):
            _fields_=[("cb",ctypes.c_uint32),("PageFaultCount",ctypes.c_uint32),
                      ("PeakWorkingSetSize",ctypes.c_size_t),("WorkingSetSize",ctypes.c_size_t),
                      ("QuotaPeakPagedPoolUsage",ctypes.c_size_t),("QuotaPagedPoolUsage",ctypes.c_size_t),
                      ("QuotaPeakNonPagedPoolUsage",ctypes.c_size_t),("QuotaNonPagedPoolUsage",ctypes.c_size_t),
                      ("PagefileUsage",ctypes.c_size_t),("PeakPagefileUsage",ctypes.c_size_t)]
        pmc=PMC(); pmc.cb=ctypes.sizeof(PMC)
        kernel=ctypes.WinDLL("kernel32",use_last_error=True)
        psapi=ctypes.WinDLL("psapi",use_last_error=True)
        kernel.GetCurrentProcess.restype=ctypes.c_void_p
        psapi.GetProcessMemoryInfo.argtypes=[ctypes.c_void_p,ctypes.POINTER(PMC),ctypes.c_uint32]
        psapi.GetProcessMemoryInfo.restype=ctypes.c_int
        if psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(),ctypes.byref(pmc),pmc.cb):
            return {"working_set_bytes":pmc.WorkingSetSize,"peak_working_set_bytes":pmc.PeakWorkingSetSize}
        return None
    import resource
    return {"max_rss_kb":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}
def main(argv=None):
    ap=argparse.ArgumentParser()
    ap.add_argument("--model",default="qwen4:35b-a3b-q4_K_M")
    ap.add_argument("--repeats",type=int,default=3)
    ap.add_argument("--generation-threads",type=int,default=6)
    ap.add_argument("--batch-threads",type=int,default=6)
    ap.add_argument("--affinity",default="P")
    ap.add_argument("--poll",type=int,default=50)
    args=ap.parse_args(argv)
    from tools.wec_guest import default_runtime
    from tools.runtime_calibration import NativeEvaluator,cpu_topology,affinity_cpus
    rt=default_runtime(model_tag=args.model)
    try:
        config={"generation_threads":args.generation_threads,
                "batch_threads":args.batch_threads,
                "affinity":args.affinity,"poll":args.poll}
        reference={"generation_threads":6,"batch_threads":6,"affinity":"ANY","poll":50}
        evaluator=NativeEvaluator(rt.model)
        rows=[]; refs=[]
        for i in range(args.repeats):
            refs.append(evaluator.evaluate(reference))
            rows.append(evaluator.evaluate(config))
        effective={"generation_threads":config["generation_threads"],
                   "batch_threads":config["batch_threads"],
                   "affinity_cpus":affinity_cpus(cpu_topology(),config["affinity"]),
                   "poll":config["poll"],
                   "active_cpu_backend":rt.model.runtime_info.get("active_cpu_backend"),
                   "gpu_layers":1,"context":32768,"batch":2048,"ubatch":512}
        result={"requested":config,"reference":reference,"effective":effective,
                "runtime_info":rt.model.runtime_info,"topology":cpu_topology(),
                "memory":memory_bytes(),"rows":rows,"reference_rows":refs,
                "median_prefill_tps":statistics.median(r["prefill_tps"] for r in rows),
                "median_decode_tps":statistics.median(r["decode_tps"] for r in rows),
                "reference_median_decode_tps":statistics.median(r["decode_tps"] for r in refs)}
        out=Path("runtime/reports/runtime-calibration/benchmark.json")
        out.parent.mkdir(parents=True,exist_ok=True)
        out.write_text(json.dumps(result,indent=2,default=str),encoding="utf-8")
        print(json.dumps(result,indent=2,default=str)); print(out.resolve())
        return 0
    finally:
        rt.close()
if __name__=="__main__":
    raise SystemExit(main())
