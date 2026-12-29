"""DET-PROD-MUT-01: corrupted completions through VERIFY and SCORE.
Reuses tools.nj_native_smoke Peer/cases_for/compare; no new inference code.
Fail-closed: nonzero exit unless all eight verdicts match the oracle.
"""
import glob as _glob, os as _os
for _b in _glob.glob(r"C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\*\bin\x64"):
    if _os.path.exists(_os.path.join(_b,"cublas64_13.dll")) and _b not in _os.environ.get("PATH",""):
        _os.environ["PATH"]=_b+";"+_os.environ.get("PATH","")
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path.home() / "main_computer"))
from tools.nj_native_smoke import Peer, cases_for, compare, commitment, file_sha, MODEL_SHA, PROMPT, token_list, require

COUNT, CHUNK, GPU, THREADS, CONTEXT, TIMEOUT = 32, 8, 0, 6, 1024, 900

def main():
    receipt = json.loads((Path.home()/"nj-native-veri12-lf"/"build-receipt.json").read_text())
    runner = Path(receipt["runner"])
    require(runner.is_file(), "runner missing")
    print("RUNNER_SHA256", file_sha(runner), "receipt", receipt.get("sha256"))
    require(receipt.get("cuda") is True, "not a CUDA-qualified build")
    model = Path.home()/".ollama/models/blobs"/("sha256-"+MODEL_SHA)
    require(model.is_file() and file_sha(model)==MODEL_SHA, "model identity failure")
    def peer(role):
        # worker + oracle: installed sequential runtime; candidate: native runner, qualified mode 1
        cmd = ([str(runner)] if role=="candidate"
               else [sys.executable,"-u","-m","tools.nj_native.installed"])
        return Peer(cmd+[str(model),role,str(GPU),str(THREADS),str(CHUNK),str(CONTEXT),str(COUNT)],
                    PROMPT, 1 if role=="candidate" else 0, TIMEOUT)
    with peer("worker") as w:
        prompt_ids = w.ready["prompt_ids"]
        row,_ = w.request("GENERATE")
        tokens = token_list(row["tokens"], COUNT)
    print("COMMITMENT", commitment(prompt_ids, tokens), flush=True)
    cases = cases_for(tokens)  # honest, mutation_0, mutation_16, mutation_31
    def packets(role, kind):
        out={}
        with peer(role) as p:
            require(p.ready["prompt_ids"]==prompt_ids, f"{role} tokenization differs")
            for key,claim in cases.items():
                t=time.perf_counter()
                row,_=p.request(kind+" "+" ".join(map(str,claim)))
                out[key]=row
                print(role,kind,key,round(time.perf_counter()-t,4),flush=True)
        return out
    oracle = packets("oracle","VERIFY")       # independent sequential oracle
    verify = packets("candidate","VERIFY")    # diagnostic path
    score  = packets("candidate","SCORE")     # production path
    rows=[]; ok=True
    for key,claim in cases.items():
        pos = None if key=="honest" else int(key.split("_")[1])
        for path,cand in (("VERIFY",verify[key]),("SCORE",score[key])):
            c = compare(claim, oracle[key], cand, audit=False)
            expect_accept = pos is None
            first = c["mismatches"][0] if c["mismatches"] else None
            good = (c["accepted"]==expect_accept and c["oracle_accepted"]==expect_accept
                    and c["prediction_exact"] and (expect_accept or first==pos))
            ok &= good
            rows.append(dict(case=key,path=path,accepted=c["accepted"],
                             oracle_accepted=c["oracle_accepted"],first_mismatch=first,
                             corrupted_position=pos,prediction_exact=c["prediction_exact"],
                             disposition="PASS" if good else "FAIL"))
            print(key,path,"accepted" if c["accepted"] else f"rejected@{first}",
                  "PASS" if good else "FAIL",flush=True)
    print(json.dumps({"annotation":"DET-PROD-MUT-01","rows":rows,
                      "status":"PASS" if ok else "FAIL"},indent=2))
    return 0 if ok else 2

if __name__=="__main__":
    try: sys.exit(main())
    except Exception as exc:
        print(f"BLOCKED: {type(exc).__name__}: {exc}",file=sys.stderr); sys.exit(2)
