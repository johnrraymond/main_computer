"""Local GGUF native full-logit backend for NJLV04G.

No Ollama HTTP inference, no download, no affine substitute. Resolve the
local model blob, dequantize only selected token embedding rows, run the
real llama.cpp decoder with input embeddings, and read full FP32 logits.
Model/ABI support and zero-offset parity must pass on the actual machine.
"""
from __future__ import annotations
import ctypes as ct
import json
import os
import re
import time
from pathlib import Path

import numpy as np
from tools import nanojev_native_latent_verification as L

DEFAULT_MODEL="qwen4:35b-a3b-q4_K_M"
MIN_PARAMS=30_000_000_000
MAX_PARAMS=45_000_000_000
MAX_VOCAB=512_000
MODEL_MEDIA="application/vnd.ollama.image.model"


def need(ok,why):
    if not ok:raise ValueError(why)


def resolve_local_model(name,models_root=None,explicit=None):
    """Resolve only existing local files; no registry or daemon calls."""
    if explicit is not None:
        p=Path(explicit).expanduser().resolve()
        need(p.is_file(),"GGUF_NOT_FOUND:"+str(p))
        return p,{"selection":"EXPLICIT_LOCAL_FILE","model_tag":name}
    root=Path(models_root or os.environ.get("OLLAMA_MODELS") or Path.home()/".ollama/models").expanduser().resolve()
    # Names supported: model:tag, namespace/model:tag,
    # registry/namespace/model:tag. Reject traversal.
    model,sep,tag=name.rpartition(":")
    if not sep:model=name;tag="latest"
    parts=model.split("/")
    need(1<=len(parts)<=3 and all(re.fullmatch(r"[A-Za-z0-9._-]+",p) and p not in (".","..") for p in parts)
         and re.fullmatch(r"[A-Za-z0-9._-]+",tag) and tag not in (".",".."),"MODEL_TAG_SYNTAX")
    if len(parts)==1:parts=["registry.ollama.ai","library",parts[0]]
    elif len(parts)==2:parts=["registry.ollama.ai",*parts]
    manifest=root.joinpath("manifests",*parts,tag)
    need(manifest.is_file(),"OLLAMA_MANIFEST_NOT_FOUND:"+str(manifest))
    manifest_bytes=manifest.read_bytes()
    need(len(manifest_bytes)<=4*1024*1024,"MANIFEST_SIZE")
    data=json.loads(manifest_bytes)
    matching=[x for x in data.get("layers",[]) if x.get("mediaType")==MODEL_MEDIA]
    need(len(matching)==1,"REQUIRE_EXACTLY_ONE_GGUF_MODEL_LAYER")
    digest=matching[0].get("digest","")
    need(bool(re.fullmatch(r"sha256:[0-9a-f]{64}",digest)),"MODEL_DIGEST")
    p=root/"blobs"/digest.replace(":","-")
    need(p.is_file(),"MODEL_BLOB_NOT_FOUND:"+str(p))
    need(p.stat().st_size==int(matching[0]["size"]),"MODEL_BLOB_SIZE")
    return p.resolve(),{"selection":"LOCAL_OLLAMA_MANIFEST","model_tag":name,"manifest":str(manifest),
                         "manifest_sha256":L.sha(manifest_bytes),"expected_blob_sha256":digest[7:],
                         "model_layer_size":matching[0]["size"]}


def validate_identity(architecture,params,width,vocab,shape):
    need("qwen" in architecture.lower(),"REQUIRE_QWEN_ARCHITECTURE:"+architecture)
    need(MIN_PARAMS<=params<=MAX_PARAMS,"REQUIRE_30_TO_45B_PARAMETERS:"+str(params))
    need(0<width<=8192 and 0<vocab<=MAX_VOCAB,"MODEL_DIMENSIONS")
    need(tuple(shape)==(width,vocab),"GGUF_EMBEDDING_SHAPE:"+str(shape))


def embedding_rows(tensor,ids,dequantize,width,vocab):
    ids=np.asarray(ids,dtype=np.int64)
    need(ids.ndim==1 and len(ids)>0 and np.all((ids>=0)&(ids<vocab)),"EMBEDDING_IDS")
    # GGUFReader tensor.shape is GGML order [width,vocab], while tensor.data
    # has one row per token (quantized byte rows when applicable).
    need(tuple(map(int,tensor.shape))==(width,vocab) and tensor.data.ndim==2
         and tensor.data.shape[0]==vocab,"EMBEDDING_STORAGE_LAYOUT")
    chosen=tensor.data[ids]
    out=np.ascontiguousarray(dequantize(chosen,tensor.tensor_type),dtype=np.float32)
    need(out.shape==(len(ids),width) and np.isfinite(out).all(),"DEQUANTIZED_ROW_SHAPE")
    return out


def _string_field(reader,key):
    field=reader.fields.get(key)
    need(field is not None and len(field.data)>0,"GGUF_FIELD:"+key)
    return bytes(field.parts[field.data[0]]).decode("utf-8")


class CandidateTokenizer:
    def __init__(self,engine,eos):self.engine=engine;self.eos_token_id=eos
    def __call__(self,text,add_special_tokens=False):
        return {"input_ids":self.engine.raw_tokens(text,add_special=add_special_tokens,parse_special=False).tolist()}


class GGUFNative:
    def __init__(self,args,identity_callback=None):
        # Import before starting a huge file hash; missing native dependency is
        # an explicit blocker, never use an Ollama text endpoint as fallback.
        import llama_cpp as C
        import gguf
        from importlib.metadata import version
        self.C=C;self.gguf=gguf;self.model=None;self.ctx=None
        required=("llama_backend_init","llama_model_default_params","llama_model_load_from_file",
                  "llama_model_n_params","llama_model_n_embd","llama_model_n_layer","llama_model_get_vocab",
                  "llama_vocab_n_tokens","llama_vocab_eos","llama_vocab_is_eog",
                  "llama_context_default_params","llama_init_from_model","llama_get_memory","llama_memory_clear",
                  "llama_batch_init","llama_batch_free","llama_decode","llama_synchronize","llama_get_logits_ith",
                  "llama_tokenize","llama_detokenize","llama_model_chat_template","llama_chat_apply_template",
                  "llama_chat_message","llama_free","llama_model_free")
        missing=[x for x in required if not hasattr(C,x)]
        need(not missing,"LLAMA_CPP_ABI_MISSING:"+",".join(missing))
        self.device=args.device;self.context_limit=args.gguf_context;self.prompt_format=args.gguf_prompt_format
        layers=args.gguf_gpu_layers
        need((args.device=="cpu" and layers==0) or (args.device=="cuda" and layers>0),"GPU_LAYERS_DEVICE_POLICY")
        if layers>0:
            need(hasattr(C,"llama_supports_gpu_offload") and C.llama_supports_gpu_offload(),"GPU_OFFLOAD_UNAVAILABLE")
        path,source=resolve_local_model(args.ollama_model,args.ollama_models_root,args.gguf_path)
        with path.open("rb") as f:need(f.read(4)==b"GGUF","NOT_GGUF")
        print("NJLV04G HASH",path,path.stat().st_size,flush=True)
        digest=L.file_sha(path)
        if "expected_blob_sha256" in source:need(digest==source["expected_blob_sha256"],"GGUF_DIGEST_MISMATCH")
        self.reader=gguf.GGUFReader(str(path))
        arch=_string_field(self.reader,"general.architecture")
        need("qwen" in arch.lower(),"REQUIRE_QWEN_ARCHITECTURE:"+arch)
        tables=[t for t in self.reader.tensors if t.name=="token_embd.weight"]
        need(len(tables)==1,"REQUIRE_TOKEN_EMBEDDING_TENSOR")
        self.table=tables[0]
        self.identity={"kind":"native_full_gguf_qwen","architecture":arch,"gguf_path":str(path),
                       "gguf_sha256":digest,"gguf_bytes":path.stat().st_size,**source,
                       "embedding_tensor_quant":str(self.table.tensor_type.name),
                       "embedding_tensor_shape":list(map(int,self.table.shape)),
                       "llama_cpp_python":version("llama-cpp-python"),"gguf_python":version("gguf"),
                       "device_requested":args.device,"gpu_layers_requested":layers,"threads":args.threads,
                       "context_requested":self.context_limit,"prompt_format":self.prompt_format,
                       "weights_precision":"GGUF_AS_STORED_NO_REQUANTIZATION","logits_dtype":"float32"}
        if identity_callback:identity_callback(self.identity)
        print("NJLV04G LOAD",arch,"gpu_layers",layers,flush=True)
        C.llama_backend_init()
        try:
            mp=C.llama_model_default_params();mp.n_gpu_layers=layers;mp.use_mmap=True
            self.model=C.llama_model_load_from_file(os.fsencode(path),mp)
            need(bool(self.model),"GGUF_MODEL_LOAD_FAILED_ARCHITECTURE_OR_MEMORY")
            self.vocab_ptr=C.llama_model_get_vocab(self.model)
            self.vocab=int(C.llama_vocab_n_tokens(self.vocab_ptr))
            self.width=int(C.llama_model_n_embd_inp(self.model) if hasattr(C,"llama_model_n_embd_inp") else C.llama_model_n_embd(self.model))
            params=int(C.llama_model_n_params(self.model));n_layers=int(C.llama_model_n_layer(self.model))
            validate_identity(arch,params,self.width,self.vocab,self.table.shape)
            self.lookup(np.array([0],dtype=np.uint32)) # dequant capability
            cp=C.llama_context_default_params()
            cp.n_ctx=self.context_limit;cp.n_batch=self.context_limit;cp.n_ubatch=self.context_limit
            cp.n_threads=args.threads;cp.n_threads_batch=args.threads;cp.embeddings=False
            if hasattr(cp,"n_seq_max"):cp.n_seq_max=1
            self.ctx=C.llama_init_from_model(self.model,cp)
            need(bool(self.ctx),"GGUF_CONTEXT_LOAD_FAILED")
            self.eos={i for i in range(self.vocab) if C.llama_vocab_is_eog(self.vocab_ptr,i)}
            eos=int(C.llama_vocab_eos(self.vocab_ptr))
            need(eos in self.eos,"GGUF_EOS")
            self.tok=CandidateTokenizer(self,eos)
            self.template=C.llama_model_chat_template(self.model,None)
            if self.prompt_format=="gguf-chat":need(bool(self.template),"GGUF_CHAT_TEMPLATE_MISSING_USE_EXPLICIT_RAW_ONLY")
            self.identity.update(parameter_count=params,width=self.width,vocab=self.vocab,layers=n_layers,
                                 head_shape=[self.vocab,self.width],eos=sorted(self.eos),
                                 chat_template_sha256=L.sha(self.template) if self.template else None,
                                 full_head_verified_by="EVERY_NATIVE_LOGIT_ROW_SHAPE_AND_FINITE",
                                 reference_method="GGUF_BATCHED_EMBEDDING_TEACHER_FORCING",
                                 native_layer_hooks="UNAVAILABLE_NOT_SUBSTITUTED")
            if identity_callback:identity_callback(self.identity)
        except BaseException:
            self.close();raise

    def close(self):
        if self.ctx:self.C.llama_free(self.ctx);self.ctx=None
        if self.model:self.C.llama_model_free(self.model);self.model=None

    def lookup(self,ids):
        return embedding_rows(self.table,ids,self.gguf.dequantize,self.width,self.vocab)

    def raw_tokens(self,text,add_special=True,parse_special=True):
        raw=text.encode("utf-8")
        size=max(16,len(raw)+8)
        for _ in range(2):
            out=(ct.c_int32*size)()
            n=int(self.C.llama_tokenize(self.vocab_ptr,raw,len(raw),out,size,add_special,parse_special))
            if n>=0:
                need(n>0,"EMPTY_TOKENS")
                return np.array(out[:n],dtype="<u4")
            size=-n
        raise ValueError("TOKENIZE_FAILED")

    def tokenize(self,text):
        if self.prompt_format=="raw":return self.raw_tokens(text)
        C=self.C;chat=(C.llama_chat_message*1)()
        chat[0].role=b"user";chat[0].content=text.encode("utf-8")
        size=max(4096,len(text.encode("utf-8"))*4+1024)
        for _ in range(2):
            buf=ct.create_string_buffer(size)
            n=int(C.llama_chat_apply_template(self.template,chat,1,True,buf,size))
            need(n>=0,"GGUF_CHAT_TEMPLATE_UNSUPPORTED")
            if n<size:return self.raw_tokens(buf.raw[:n].decode("utf-8"))
            size=n+1
        raise ValueError("CHAT_TEMPLATE_BUFFER")

    def text(self,ids):
        seq=np.asarray(ids,dtype=np.int32)
        raw=(ct.c_int32*len(seq))(*seq.tolist());size=4096+16*len(seq)
        for _ in range(2):
            buf=ct.create_string_buffer(size)
            n=int(self.C.llama_detokenize(self.vocab_ptr,raw,len(seq),buf,size,True,False))
            if n>=0:return buf.raw[:n].decode("utf-8",errors="replace")
            size=-n
        raise ValueError("DETOKENIZE_FAILED")

    def reset(self):
        mem=self.C.llama_get_memory(self.ctx)
        need(bool(mem),"LLAMA_MEMORY_UNAVAILABLE")
        self.C.llama_memory_clear(mem,True)

    def decode(self,data,past,positions,embeddings):
        """Decode one full native batch. Output index is original batch token
        position (logit flags set only on requested positions)."""
        n=len(data);need(0<n<=self.context_limit and past+n<=self.context_limit
                         and positions==sorted(set(positions)) and all(0<=i<n for i in positions),"DECODE_BOUNDS")
        batch=self.C.llama_batch_init(n,self.width if embeddings else 0,1)
        try:
            batch.n_tokens=n
            if embeddings:
                x=np.ascontiguousarray(data,dtype=np.float32)
                need(x.shape==(n,self.width) and np.isfinite(x).all(),"DECODE_EMBEDDING_SHAPE")
                np.ctypeslib.as_array(batch.embd,shape=(n*self.width,))[:]=x.ravel()
            else:
                x=np.asarray(data,dtype=np.int64)
                need(x.shape==(n,) and np.all((x>=0)&(x<self.vocab)),"DECODE_TOKEN_SHAPE")
                np.ctypeslib.as_array(batch.token,shape=(n,))[:]=x
            wanted=set(positions)
            for i in range(n):
                batch.pos[i]=past+i;batch.n_seq_id[i]=1;batch.seq_id[i][0]=0;batch.logits[i]=int(i in wanted)
            status=int(self.C.llama_decode(self.ctx,batch))
            need(status==0,"LLAMA_DECODE_STATUS:"+str(status))
            self.C.llama_synchronize(self.ctx)
            rows=[]
            for pos in positions:
                ptr=self.C.llama_get_logits_ith(self.ctx,pos)
                need(bool(ptr),"FULL_LOGIT_POINTER")
                v=np.ctypeslib.as_array(ptr,shape=(self.vocab,)).astype(np.float32,copy=True)
                need(v.shape==(self.vocab,) and np.isfinite(v).all(),"FULL_LOGIT_ROW")
                rows.append(v)
            return np.stack(rows)
        finally:self.C.llama_batch_free(batch)

    def run(self,x,steps,forced=None):
        """Actual autoregressive full model. Prefill embeddings, then token IDs."""
        self.reset();ids=[];rows=[];t=time.perf_counter_ns()
        row=self.decode(x,0,[len(x)-1],True)[0]
        prefill=(time.perf_counter_ns()-t)/1e6;t=time.perf_counter_ns()
        for j in range(steps):
            if j:row=self.decode(np.array([ids[-1]],dtype=np.uint32),len(x)+j-1,[0],False)[0]
            token=int(forced[j]) if forced is not None else int(np.argmax(row))
            rows.append(row);ids.append(token)
            if forced is None and token in self.eos:break
        return np.asarray(ids,dtype="<u4"),np.stack(rows),{"prefill_ms":prefill,"decode_ms":(time.perf_counter_ns()-t)/1e6}

    def teacher_selected(self,x,ids,steps):
        """Single native teacher-forced batch through every layer/full head."""
        need(bool(steps) and list(steps)==sorted(set(steps)) and steps[-1]<len(ids),"TEACHER_STEPS")
        suffix=ids[:steps[-1]]
        seq=np.concatenate((x,self.lookup(suffix)),axis=0) if len(suffix) else x
        self.reset()
        return self.decode(seq,0,[len(x)-1+j for j in steps],True)

    def parity(self,prompt,mark_relative,atol,rms_tol):
        ids=self.tokenize(prompt);need(0<len(ids)<=256,"PARITY_PROMPT_BOUND")
        self.reset()
        normal,normal_ms=L.timed(lambda:self.decode(ids,0,[len(ids)-1],False))
        x=self.lookup(ids);self.reset()
        embedded,embed_ms=L.timed(lambda:self.decode(x,0,[len(ids)-1],True))
        diff=(embedded-normal).astype(np.float64)
        maximum=float(np.max(np.abs(diff)));rms=float(np.sqrt(np.mean(diff*diff)))
        self.reset()
        marked=self.decode(L.perturb(x,bytes(range(32)),mark_relative),0,[len(ids)-1],True)
        signal=float(np.sqrt(np.mean((marked.astype(np.float64)-embedded)**2)))
        # Compare the next position after a real token-id decode versus a
        # single all-embedding batch, including full output row alignment.
        token=int(np.argmax(normal[0]));suffix=np.array([token],dtype="<u4")
        self.reset();self.decode(ids,0,[len(ids)-1],False)
        direct=self.decode(suffix,len(ids),[0],False)
        self.reset()
        together=self.decode(np.concatenate((x,self.lookup(suffix)),axis=0),0,[len(ids)-1,len(ids)],True)
        self.reset()
        token_batch=self.decode(np.concatenate((ids,suffix)),0,[len(ids)-1,len(ids)],False)
        batch_error=token_batch.astype(np.float64)-together.astype(np.float64)
        batch_max=float(np.max(np.abs(batch_error)))
        batch_rms=float(np.sqrt(np.mean(batch_error**2)))
        batch_greedy=bool(np.array_equal(np.argmax(token_batch,axis=1),np.argmax(together,axis=1)))
        # Cached vs batched difference is calibrated separately by the runner;
        # record its raw shape, scale and greedy result without silently
        # equating it to token-vs-embedding same-batch admission.
        trajectory_max=float(np.max(np.abs(direct.astype(np.float64)-together[-1:])))
        trajectory_rms=float(np.sqrt(np.mean((direct.astype(np.float64)-together[-1:])**2)))
        return {"prompt_sha256":L.sha(prompt.encode()),"tokens":len(ids),"native_token_ms":normal_ms,
                "native_embedding_ms":embed_ms,"null_max":maximum,"null_rms":rms,"watermark_rms":signal,
                "greedy_match":bool(np.argmax(normal)==np.argmax(embedded)),
                "batch_null_max":batch_max,"batch_null_rms":batch_rms,"batch_greedy_match":batch_greedy,
                "trajectory_max":trajectory_max,"trajectory_rms":trajectory_rms,
                "trajectory_greedy_match":bool(np.argmax(direct)==np.argmax(together[-1:])),
                "accepted":bool(maximum<=atol and rms<=rms_tol and np.argmax(normal)==np.argmax(embedded)
                                and batch_max<=atol and batch_rms<=rms_tol and batch_greedy
                                and np.argmax(direct)==np.argmax(together[-1:]) and signal>0)}


def teacher_selected(engine,x,ids,steps):return engine.teacher_selected(x,ids,steps)


def model_case(engine,prompt,key,relative,budget):
    """Same NJLV03A case, native GGUF batch interface instead of PyTorch."""
    from tools import nanojev_sparse_latent_audit as A
    timing={}
    ids,timing["tokenize_ms"]=L.timed(lambda:engine.tokenize(prompt))
    need(0<len(ids)<=256,"PROMPT_LENGTH")
    rid=A.h(b"NJLV04G/request"+key+ids.tobytes())[:16]
    req,timing["request_pack_ms"]=L.timed(lambda:L.pack_request("token32_seed",ids,engine.width,rid,None,key,relative))
    parsed,timing["worker_unpack_ms"]=L.timed(lambda:L.unpack_request(req,engine.width,engine.vocab))
    x,timing["worker_seed_reconstruct_ms"]=L.timed(lambda:L.worker_input(engine,parsed))
    (emitted,actual,_),timing["worker_generate_ms"]=L.timed(lambda:engine.run(x,budget))
    steps=list(range(len(emitted)))
    marked_x,timing["requester_marked_input_ms"]=L.timed(lambda:L.expected_input(engine,"token32_seed",ids,key,relative))
    clean_x,timing["requester_clean_input_ms"]=L.timed(lambda:engine.lookup(ids))
    marked,timing["requester_marked_batch_ms"]=L.timed(lambda:engine.teacher_selected(marked_x,emitted,steps))
    clean,timing["requester_clean_batch_ms"]=L.timed(lambda:engine.teacher_selected(clean_x,emitted,steps))
    (base_ids,_,_),timing["diagnostic_base_generate_ms"]=L.timed(lambda:engine.run(clean_x,budget))
    (_,clean_seq,_),timing["diagnostic_clean_sequential_ms"]=L.timed(lambda:engine.run(clean_x,len(emitted),emitted))
    need(A.termination_ok(emitted,engine.eos,budget),"TERMINATION")
    tree,timing["worker_merkle_ms"]=L.timed(lambda:A.Tree(actual,64))
    commit,timing["worker_commit_pack_ms"]=L.timed(lambda:A.commit_frame(rid,req,emitted,tree))
    (_,root),timing["requester_commit_parse_ms"]=L.timed(lambda:A.parse_commit(commit,rid,req,engine.vocab,budget,64))
    return dict(ids=ids,rid=rid,request=req,emitted=emitted,actual=actual,marked=marked,
        clean=clean,clean_seq=clean_seq,marked_x=marked_x,commit=commit,tree=tree,root=root,timings=timing,base_ids=base_ids)
