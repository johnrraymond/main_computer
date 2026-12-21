"""NJLV11A: bounded exact kernels and transport codec, research only."""
from __future__ import annotations
import ctypes
import struct
from pathlib import Path

import numpy as np
from tools import nanojev_qwen_private_verification as N

def split_gemv(w,x,block_rows):
    """Compute the exact integer dot via two binary32 limbs (no reduced precision).
    Each inner dot has absolute sum < 2**24, so any partial sum fits binary32.
    Inputs are canonical signed W8/A16, as produced by NJLV10A.
    """
    N.need(w.dtype==np.int8 and w.ndim==2 and x.shape==(w.shape[1],)
           and np.all((x>=-N.A)&(x<=N.A)),"SPLIT_INPUT")
    hi=x//256;lo=x-256*hi
    rhs=np.stack((lo,hi),axis=1).astype(np.float32)
    out=np.zeros(len(w),np.int64)
    inner=512
    N.need(inner*N.W*255<2**24,"SPLIT_RANGE")
    for i in range(0,len(w),block_rows):
        end=min(i+block_rows,len(w))
        for j in range(0,w.shape[1],inner):
            k=min(j+inner,w.shape[1])
            y=w[i:end,j:k].astype(np.float32)@rhs[j:k]
            N.need(np.isfinite(y).all() and np.array_equal(y,np.rint(y)),"SPLIT_INTEGER")
            v=y.astype(np.int64)
            out[i:end]+=v[:,0]+256*v[:,1]
    return out

def fp64_gemv(w,x,block_rows):
    out=np.empty(len(w),np.int64)
    for i in range(0,len(w),block_rows):
        j=min(i+block_rows,len(w))
        out[i:j]=N.exact_fp64(w[i:j],x,N.W,N.A)
    return out

def project_fused(w,rs,block_rows):
    """Fuse both public-weight conversions, not the independent projections."""
    banks=rs[0].shape[1]
    N.need(len(rs)==2 and all(r.shape==(len(w),banks) for r in rs),"PROJECTION_SHAPE")
    both=np.concatenate(rs,axis=1)
    mods=np.repeat(np.array(N.PRIMES,np.int64),banks)
    out=np.zeros((w.shape[1],2*banks),np.int64)
    for i in range(0,len(w),block_rows):
        j=min(i+block_rows,len(w))
        y=N.exact_fp64(w[i:j].T,both[i:j],N.W,max(N.PRIMES)-1)
        out=(out+y%mods)%mods
    return out[:,:banks].copy(),out[:,banks:].copy()

def field_trusted(a,b,p):
    """b is generated and reduced locally by the requester; never from wire."""
    x=np.asarray(a,dtype=np.int64)%p
    N.need(x.ndim==1 and b.ndim==2 and len(x)==len(b) and b.dtype==np.int64,"FIELD_SHAPE")
    block=(np.iinfo(np.int64).max//2)//((p-1)**2)
    out=np.zeros(b.shape[1],np.int64)
    for i in range(0,len(x),block):
        j=min(i+block,len(x));out=(out+(x[i:j]@b[i:j])%p)%p
    return out

class Kernels:
    def __init__(self,kind,block_rows,library=None,threads=4,cache_mib=0):
        self.kind=kind;self.block_rows=block_rows;self.lib=None;self.identity=None
        self.cache={};self.cache_mib=cache_mib;self.cache_bytes=0
        N.need(kind in ("fp64","split","native","cached-fp64"),"KERNEL")
        N.need((kind=="cached-fp64" and 1<=cache_mib<=8192) or
               (kind!="cached-fp64" and cache_mib==0),"CACHE_BUDGET")
        if kind=="native":
            N.need(library is not None,"NATIVE_LIBRARY_REQUIRED")
            path=Path(library).resolve(strict=True)
            self.identity=N.L.file_sha(path)
            self.lib=ctypes.CDLL(str(path))
            self.lib.njlv_set_threads.argtypes=[ctypes.c_int]
            self.lib.njlv_set_threads.restype=ctypes.c_int
            N.need(self.lib.njlv_set_threads(threads)==0,"NATIVE_THREAD_CONFIG")
            def ptr(dt):return np.ctypeslib.ndpointer(dtype=dt,flags="C_CONTIGUOUS")
            self.gemv=self.lib.w8a16_gemv;self.gemv.argtypes=[ptr(np.int8),ptr(np.int16),ptr(np.int64),ctypes.c_size_t,ctypes.c_size_t]
            self.gemv.restype=ctypes.c_int
            self.dot=self.lib.private_field_dot;self.dot.argtypes=[ptr(np.int64),ptr(np.int32),ptr(np.int64),ctypes.c_size_t,ctypes.c_size_t,ctypes.c_int32]
            self.dot.restype=ctypes.c_int
        else:
            N.need(library is None,"UNUSED_NATIVE_LIBRARY")
    def prepare_model(self,m):
        if self.kind!="cached-fp64":return 0
        N.need(not self.cache,"CACHE_ALREADY_PREPARED")
        required=sum(w.q.size*8 for w in m.weights.values())
        N.need(required<=self.cache_mib*1024**2,"FP64_CACHE_BUDGET")
        # A worker-only, explicit one-time cache. No cached model transmitted.
        self.cache={id(w.q):(w.q,np.ascontiguousarray(w.q,dtype=np.float64)) for w in m.weights.values()}
        self.cache_bytes=required
        return required
    def linear(self,w,x):
        if self.kind=="cached-fp64":
            item=self.cache.get(id(w))
            N.need(item is not None and item[0] is w,"FP64_CACHE_MISSING")
            return N.exact_fp64(item[1],x,N.W,N.A)
        if self.kind=="fp64":return fp64_gemv(w,x,self.block_rows)
        if self.kind=="split":return split_gemv(w,x,self.block_rows)
        y=np.empty(len(w),np.int64)
        N.need(self.gemv(np.ascontiguousarray(w),np.ascontiguousarray(x,dtype=np.int16),y,*w.shape)==0,"NATIVE_GEMV")
        return y
    def store(self,r):
        # Native ABI requires a contiguous bank-major array of int32 residues.
        return np.ascontiguousarray(r.T,dtype=np.int32) if self.lib else np.ascontiguousarray(r,dtype=np.int64)
    def field(self,a,r,p):
        if not self.lib:return field_trusted(a,r,p)
        y=np.empty(r.shape[0],np.int64)
        N.need(self.dot(np.ascontiguousarray(a,dtype=np.int64),r,y,len(a),len(r),p)==0,"NATIVE_FIELD")
        return y
    def check(self):
        # Deterministic startup cross-check including extreme values and AVX2 tails.
        rng=np.random.default_rng(1101)
        for n in (1,15,16,17,512,1024,1025,3072):
            w=rng.integers(-127,128,(7,n),dtype=np.int8)
            x=rng.integers(-N.A,N.A+1,n,dtype=np.int64)
            w[0]=N.W;x[::2]=N.A;x[1::2]=-N.A
            if self.kind=="cached-fp64":self.cache[id(w)]=(w,w.astype(np.float64))
            N.need(np.array_equal(self.linear(w,x),w.astype(np.int64)@x),"KERNEL_SELF_TEST")
            if self.kind=="cached-fp64":del self.cache[id(w)]
        for p in N.PRIMES:
            for n in (1,35,1024,16385,40000):
                a=rng.integers(-2**40,2**40,n,dtype=np.int64)
                b=rng.integers(0,p,(n,6),dtype=np.int64)
                N.need(np.array_equal(self.field(a,self.store(b),p),N.fvec(a,b,p)),"FIELD_SELF_TEST")

def max_trace_bytes(m,prompt,budget):
    """Conservative per-request limit using every frame's maximum-width encoding."""
    pos=prompt+budget-1
    fixed=sum(7+len(name)+8*w.q.shape[0] for name,w in m.weights.items() if name!="head")
    att=0
    for l in range(m.layers):
        for h in range(m.heads):
            att+=pos*(14+len(f"{l}/{h}/score")+len(f"{l}/{h}/att")+8*m.head_dim)+8*pos*(pos+1)//2
    head=budget*(7+4+8*m.vocab+7+5+8)
    return pos*fixed+att+head

def shuffle(wire,reverse=False):
    out=bytearray();i=0
    while i<len(wire):
        N.need(i+7<=len(wire),"CODEC_HEADER")
        nt,n,s=struct.unpack_from("<HIB",wire,i)
        start=i+7+nt;end=start+n*s
        N.need(1<=nt<=128 and 0<n<=200000 and s in (4,8) and end<=len(wire),"CODEC_FRAME")
        out.extend(wire[i:start])
        v=np.frombuffer(wire,dtype=np.uint8,count=n*s,offset=start)
        out.extend(v.reshape((s,n) if reverse else (n,s)).T.copy().tobytes());i=end
    return bytes(out)

def encode(wire,codec):
    if codec=="none":return wire
    N.need(codec=="shuffle-zstd","CODEC")
    import zstandard as zstd
    return zstd.ZstdCompressor(level=3,write_content_size=True).compress(shuffle(wire))

def decode(data,codec,raw_size,limit):
    N.need(0<raw_size<=limit and len(data)<=limit+limit//128+65536,"CODEC_LIMIT")
    if codec=="none":
        N.need(len(data)==raw_size,"CODEC_SIZE");return data
    N.need(codec=="shuffle-zstd","CODEC")
    import zstandard as zstd
    # The content size must be explicit and bounded BEFORE decompression.
    params=zstd.get_frame_parameters(data)
    N.need(params.content_size==raw_size and params.window_size<=limit and params.dict_id==0,"CODEC_ZSTD_FRAME")
    unpacked=zstd.ZstdDecompressor().decompress(data,max_output_size=raw_size,allow_extra_data=False)
    N.need(len(unpacked)==raw_size,"CODEC_SIZE")
    return shuffle(unpacked,True)
