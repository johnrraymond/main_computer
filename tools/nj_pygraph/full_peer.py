"""Model-owning process for the Python full-model benchmark.

The installed worker path is not patched. Requesters use authoritative prompt IDs.
No captured intermediate tensors, reference logits or reference hashes enter a requester.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time

VOCAB=248320

def require(ok,msg):
    if not ok: raise RuntimeError(msg)

def ids(v,limit):
    require(isinstance(v,list) and 0<len(v)<=limit and
            all(type(t) is int and 0<=t<VOCAB for t in v),"malformed token IDs")
    return list(v)

def send(d):
    print("NJ "+json.dumps(d,separators=(",",":")),flush=True)

def score_decode(rt,tokens,consume):
    """Borrow each synchronized logit row until the next decode; no model-state sharing."""
    n=len(tokens)
    require(1<=n<=rt.batch_size and rt.position+n<=rt.context,"decode bounds")
    b=rt.batch;b.n_tokens=n
    for i,t in enumerate(tokens):
        b.token[i]=t;b.pos[i]=rt.position+i;b.n_seq_id[i]=1
        b.seq_id[i][0]=0;b.logits[i]=1
    rc=rt.api.llama_decode(rt.ctx,b)
    require(rc==0,f"score decode failed: {rc}")
    rt.api.llama_synchronize(rt.ctx)
    for i in range(n):
        ptr=rt.api.llama_get_logits_ith(rt.ctx,i)
        require(bool(ptr),"missing score row")
        consume(rt.np.ctypeslib.as_array(ptr,shape=(VOCAB,)))
    rt.position+=n

def evaluate(rt,prompt,claim,chunk,audit):
    """Teacher force exactly the claim prefix; do not feed the token being predicted."""
    t=time.perf_counter()
    rt.reset()
    row=rt.prefill(prompt)
    pred=[]; hashes=[]; batches=[]
    def score(row):
        require(row.shape==(VOCAB,) and row.dtype==rt.np.float32 and
                rt.np.isfinite(row).all(),"invalid logit row")
        pred.append(int(row.argmax()))
        if audit: hashes.append(hashlib.sha256(row.tobytes()).hexdigest())
    score(row)
    for i in range(0,len(claim)-1,chunk):
        data=claim[i:min(i+chunk,len(claim)-1)]
        if audit:
            rows=rt.decode(data,all_logits=True) if len(data)>1 else rt.decode(data)
            require(len(rows)==len(data),"missing prediction rows")
            for row in rows:score(row)
        else:
            score_decode(rt,data,score)
        batches.append(len(data))
    require(len(pred)==len(claim),"prediction coverage")
    result={"predicted":pred,"decode_batches":batches,"seconds":time.perf_counter()-t}
    if audit: result["row_sha256"]=hashes
    return result

def runtime_identity(rt,gpu_layers):
    identity=dict(rt.runtime_info)
    if sys.platform=="win32":
        root=Path(os.environ["LLAMA_CPP_LIB_PATH"])
        files=[root/"ggml-base.dll",root/"ggml.dll",root/identity["active_cpu_backend"]]
        llama=[root/n for n in ("llama.dll","libllama.dll") if (root/n).is_file()]
        require(bool(llama),"installed llama library fingerprint missing")
        files.extend(llama)
        cuda=sorted(root.glob("cuda_v*"),reverse=True)
        if gpu_layers:require(bool(cuda),"CUDA backend path missing")
        if cuda and (cuda[0]/"ggml-cuda.dll").is_file():
            files.append(cuda[0]/"ggml-cuda.dll")
        elif gpu_layers:raise RuntimeError("CUDA backend DLL absent")
        digests={}
        for f in files:
            h=hashlib.sha256()
            with f.open("rb") as stream:
                for chunk in iter(lambda:stream.read(4*1024**2),b""):h.update(chunk)
            digests[str(f)]=h.hexdigest()
        identity["dll_file_sha256"]=digests
    return identity

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--model",required=True)
    ap.add_argument("--role",choices=("worker","serial","batch"),required=True)
    ap.add_argument("--gpu-layers",type=int,required=True)
    ap.add_argument("--threads",type=int,required=True)
    ap.add_argument("--chunk",type=int,required=True)
    ap.add_argument("--context",type=int,required=True)
    ap.add_argument("--count",type=int,required=True)
    a=ap.parse_args()
    from tools.wec06b_python_model import PythonModel
    with PythonModel(a.model,context=a.context,gpu_layers=a.gpu_layers,batch=a.chunk,
        ubatch=a.chunk,max_tokens=a.count,n_threads=a.threads,n_threads_batch=a.threads,
        flash_attn=True) as rt:
        require(rt.architecture=="qwen4exp" and rt.n_vocab==VOCAB,"unexpected model")
        send({"ready":True,"vocab":rt.n_vocab,"architecture":rt.architecture,
              "role":a.role,"runtime":runtime_identity(rt,a.gpu_layers),"load_seconds":rt.load_seconds})
        for line in sys.stdin:
            msg=json.loads(line); op=msg["op"]
            if op=="QUIT": return
            if a.role=="worker":
                require(op=="GENERATE" and set(msg)=={"op","prompt_ids"},"worker protocol")
                p=ids(msg["prompt_ids"],a.context)
                require(len(p)+a.count<=a.context,"context exceeded")
                t=time.perf_counter();rt.reset();row=rt.prefill(p);tokens=[]
                for i in range(a.count):
                    require(rt.np.isfinite(row).all(),"nonfinite worker logits")
                    token=int(row.argmax());tokens.append(token)
                    if i+1<a.count:
                        require(not rt.api.llama_vocab_is_eog(rt.vocab,token),"early EOS")
                        row=rt.decode([token])[-1]
                send({"prompt_ids":p,"tokens":tokens,"seconds":time.perf_counter()-t})
            else:
                require(op in ("VERIFY","SCORE") and set(msg)=={"op","prompt_ids","tokens"},"requester protocol")
                p=ids(msg["prompt_ids"],a.context)
                claim=ids(msg["tokens"],a.count)
                require(len(claim)==a.count and len(p)+len(claim)<=a.context,"claim length")
                send(evaluate(rt,p,claim,1 if a.role=="serial" else a.chunk,op=="VERIFY"))
if __name__=="__main__": main()
