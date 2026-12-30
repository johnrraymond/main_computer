"""Bounded Python-first smoke entry point. No native compilation."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--block",action="store_true",help="independent GGUF embedding + zero-state recurrent block")
    ap.add_argument("--captured-control",action="store_true",help="original post-prefill captured-boundary control")
    ap.add_argument("--layers03",action="store_true",help="NJ_PYGRAPH05W live layers0-3 (serial layer3 conventional, axis2 layers0-2 only) vs worker boundaries")
    ap.add_argument("--layers",type=int,default=None,help="NJ_PYGRAPH05Y live generalized chain layers0..N-1 (2..40; recurrent except every 4th conventional serial, PLE pre-block layer1) vs worker boundaries at every layer; default count16, count 2..256 (05AB)")
    ap.add_argument("--final-head",action="store_true",help="NJ_PYGRAPH05Z with --layers 40: final HC mixer + output logits vs oracle result_norm/result_output/decode logits")
    ap.add_argument("--layer3-capture",action="store_true",help="NJ_PYGRAPH05B live layer-3 graph metadata capture via capture_api")
    ap.add_argument("--layers02",action="store_true",help="NJ_PYGRAPH05B live layers0-2 serial+axis2 vs worker boundaries; NJ_PLE_CONTRACT wires validated layer-1 PLE")
    ap.add_argument("--ple-capture",action="store_true",help="NJ_PYGRAPH05C ordered graph capture; emit PLE contract JSON, discovery only")
    ap.add_argument("--full-model",action="store_true",help="independent serial vs ordinary-batch full-model economics")
    ap.add_argument("--count",type=int,default=None)
    ap.add_argument("--repeats",type=int,default=3)
    ap.add_argument("--chunk",type=int,default=8)
    ap.add_argument("--threads",type=int,default=6)
    ap.add_argument("--gpu-layers",type=int,choices=(0,1),default=0)
    ap.add_argument("--context",type=int,default=1024)
    ap.add_argument("--timeout",type=int,default=900)
    ap.add_argument("--model")
    ap.add_argument("--prompt-ids")
    a=ap.parse_args()
    if sum((a.block,a.captured_control,a.full_model,a.layers03,a.layer3_capture,a.layers02,a.ple_capture,a.layers is not None))!=1:ap.error("choose exactly one mode")
    if a.layer3_capture:
        from tools.nj_pygraph import capture_api
        return capture_api.run_layer3_capture(a.count or 2)
    if a.ple_capture:
        from tools.nj_pygraph import capture_api
        return capture_api.run_ple_capture(a.count or 8)
    if a.layers02:
        from tools.nj_pygraph import capture_api
        return capture_api.run_layers02(a.count or 2, a.repeats)
    if a.layers03:
        from tools.nj_pygraph import capture_api
        return capture_api.run_layers03(a.count or 2, a.repeats)
    if a.final_head and a.layers != 40:ap.error("--final-head requires --layers 40")
    if a.layers is not None:
        from tools.nj_pygraph import capture_api
        return capture_api.run_layers(a.layers, a.count or 16, a.repeats, final_head=a.final_head)
    if a.full_model:
        from tools.nj_pygraph import economics
        argv=["--count",str(a.count or 32),"--repeats",str(a.repeats),
              "--chunk",str(a.chunk),"--threads",str(a.threads),"--gpu-layers",str(a.gpu_layers),
              "--context",str(a.context),"--timeout",str(a.timeout)]
        if a.model:argv+=["--model",a.model]
        if a.prompt_ids:argv+=["--prompt-ids",a.prompt_ids]
        sys.argv=[sys.argv[0]]+argv
        return economics.main()
    count=a.count if a.count is not None else 2
    if count not in (1,2,4,8,16) or not 3<=a.repeats<=10 or not 30<=a.timeout<=3600:
        ap.error("block count 1/2/4/8/16, repeats 3..10, timeout 30..3600")
    if a.model is not None or a.prompt_ids is not None:ap.error("block uses pinned manifest and its own bounded prompt")
    d=Path("runtime/reports/ring3-verification/NJ_PYGRAPH04")/("block-"+uuid.uuid4().hex[:12])
    d.mkdir(parents=True,exist_ok=False)
    env=dict(os.environ,NJ_BLOCK_COUNT=str(count),NJ_BLOCK_REPEATS=str(a.repeats),
             NJ_BLOCK_INDEPENDENT="0" if a.captured_control else "1",PYTHONUNBUFFERED="1",
             NJ_BLOCK_RESULT=str((d/"block-result.json").resolve()))
    for k in list(env):
        if k.startswith(("NJ_CAPTURE","NJ_MULMAT","NJ_SIGMOID","NJ_BACKEND","NJ_NATIVE_VERIFY")):
            env.pop(k,None)
    print("BLOCK: installed GPU1 profile; independent input =",not a.captured_control,
          "count",count,"watchdog",a.timeout,"seconds",flush=True)
    # Block output is bounded by <=16 captured tokens. Stream it live to the console;
    # only the final compact JSON line and process exit are persisted.
    t=time.perf_counter()
    p=subprocess.Popen([sys.executable,"-u","-m","tools.nj_pygraph.block_smoke"],env=env)
    try:rc=p.wait(timeout=a.timeout)
    except (subprocess.TimeoutExpired,KeyboardInterrupt):
        print("BLOCKED: stopping diagnostic child",p.pid,flush=True)
        p.kill()
        try:p.wait(timeout=10)
        except subprocess.TimeoutExpired:print("TERMINATION NOT CONFIRMED",flush=True)
        rc=2
    report={"status":"PASS" if rc==0 else "BLOCKED","child_exit":rc,"elapsed_seconds":time.perf_counter()-t,
            "scope":"layer zero only; independent GGUF input and zero-state control when enabled",
            "count":count,"repeats":a.repeats,"independent":not a.captured_control}
    result_path=d/"block-result.json"
    if result_path.is_file():
        report["measurement"]=json.loads(result_path.read_text(encoding="utf-8"))
    elif rc==0:
        rc=2;report["status"]="BLOCKED";report["error"]="missing block evidence"
    path=d/"report.json";path.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print("NJ_PYGRAPH04 BLOCK",report["status"],"REPORT",path,flush=True)
    return 0 if rc==0 else 2
if __name__=="__main__":sys.exit(main())
