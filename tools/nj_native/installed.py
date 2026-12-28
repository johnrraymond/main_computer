"""Separate process adapter for the installed Ollama binding; no native candidate imports."""
import hashlib
import os
from pathlib import Path
import json
import sys
import time

def send(x):
    print("NJ "+json.dumps(x,separators=(",",":")),flush=True)

def main():
    from tools.wec06b_python_model import PythonModel
    model,role,gpu,threads,chunk,context,count=sys.argv[1:]
    gpu,threads,chunk,context,count=map(int,(gpu,threads,chunk,context,count))
    if role not in ("worker","oracle"):
        raise ValueError("installed adapter role")
    with PythonModel(model,context=context,gpu_layers=gpu,batch=chunk,ubatch=chunk,
                     max_tokens=count,n_threads=threads,n_threads_batch=threads,flash_attn=True) as rt:
        if rt.architecture!="qwen4exp" or rt.n_vocab!=248320:
            raise RuntimeError("wrong model")
        prompt=sys.stdin.readline().rstrip("\r\n")
        p=rt.owner.tokenize(prompt.encode(),add_bos=True,special=True)
        p=[int(t) for t in p]
        if not p or len(p)+count>context:
            raise ValueError("prompt length")
        runtime=dict(rt.runtime_info)
        if sys.platform.startswith("win"):
            import ctypes
            dll=Path(os.environ["LLAMA_CPP_LIB_PATH"])/"ggml-base.dll"
            lib=ctypes.CDLL(str(dll))
            fn=getattr(lib,"ggml_commit",None)
            if fn is not None:
                fn.argtypes=[]; fn.restype=ctypes.c_char_p
                runtime["ggml_commit"]=fn().decode()
            runtime["dll_root"]=str(dll.parent)
        send(dict(ready=True,load_seconds=rt.load_seconds,prompt_ids=p,vocab=rt.n_vocab,
                  architecture=rt.architecture,runtime=runtime))
        for line in sys.stdin:
            fields=line.split()
            if fields==["QUIT"]: return
            if role=="worker" and fields!=["GENERATE"]:
                raise ValueError("worker only generates")
            if role=="oracle" and (len(fields)!=count+1 or fields[0]!="VERIFY"):
                raise ValueError("oracle only verifies")
            claim=[] if role=="worker" else list(map(int,fields[1:]))
            if any(not 0<=t<rt.n_vocab for t in claim): raise ValueError("token range")
            start=time.perf_counter()
            rt.reset(); row=rt.prefill(p); prefill=time.perf_counter()-start
            pred=[]; hashes=[]; hash_s=0.0
            for i in range(count):
                if not rt.np.isfinite(row).all(): raise ValueError("nonfinite logits")
                token=int(row.argmax()); pred.append(token)
                if role=="worker":
                    if i<count-1 and rt.api.llama_vocab_is_eog(rt.vocab,token):
                        raise RuntimeError("early EOS; choose longer prompt")
                    claim.append(token)
                else:
                    t=time.perf_counter()
                    if row.dtype!=rt.np.float32 or row.shape!=(rt.n_vocab,): raise RuntimeError("logit contract")
                    hashes.append(hashlib.sha256(row.tobytes()).hexdigest()); hash_s+=time.perf_counter()-t
                if i+1<count: row=rt.decode([claim[i]])[-1]
            total=time.perf_counter()-start
            result=dict(seconds=total-hash_s,seconds_including_hash=total,
                        hash_seconds=hash_s,prefill_seconds=prefill)
            if role=="worker": result["tokens"]=claim
            else: result.update(predicted=pred,row_sha256=hashes)
            send(result)
if __name__=="__main__": main()
