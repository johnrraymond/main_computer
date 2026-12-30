"""Reusable axis-2 recurrent block, source-derived FFN and embedding gather.
Only the layer-zero profile has prior arithmetic evidence. Other layers require qualification.
"""
import time, struct
from types import SimpleNamespace
import numpy as np
from .gguf import require,adapt_hc_shape
from .backend import WIDTH,D,KH,H,CHANNELS,QKVZ,HISTORY,STATE_SIZE

def bits_float(bits): return struct.unpack("<f",struct.pack("<I",bits & 0xffffffff))[0]

# Observed pinned GPU1 layer-zero profile from NJ_PYGRAPH03A.
# This is configuration, not a packet field. The live oracle must match it.
LAYER_ZERO_PROFILE={
    "prefix_eps":9.999999974752427e-7,
    "prefix_norm_backend":"CUDA_Host",
    "prefix_scale":0.25,"mixer_scale":0.25,
    "q":{"epsilon":7.812499980275334e-9,"scale":0.0883883461356163},
    "k":{"epsilon":7.812499980275334e-9,"scale":0.0883883461356163},
    "attn_epsilon":9.999999974752427e-7,"expert_count":8,
    "expert_norm":("CLAMP",(947912704,2139095040)),
}
WEIGHT_NAMES={"prefix_gamma":"hc_attn_norm.weight","prefix_down":"hc_attn_down_inject.weight","prefix_up":"hc_attn_up.weight","qkvz":"attn_qkv_gate.weight","conv":"ssm_conv1d.weight","beta_alpha":"ssm_beta_alpha.weight","ssm_a":"ssm_a","dt_bias":"ssm_dt.bias","gamma":"ssm_norm.weight","out":"ssm_out.weight"}

def lean_readback_plan(n):
    """NJ_PYGRAPH05AD: exact segments consumed from CPUAttention.

    qkvz is token-major with QKVZ floats per token; only the first
    CHANNELS floats of the last min(n,HISTORY) tokens enter the next
    history.  The recurrence result holds n*D*H attention floats
    followed by n states in reverse token order, so the final state
    is the first STATE_SIZE floats after the attention region.
    """
    require(type(n) is int and n>=1,f"Lean readback count {n!r}")
    k=min(n,HISTORY)
    return {"history_offsets":tuple(i*QKVZ for i in range(n-k,n)),
            "history_count":CHANNELS,
            "state_offset":n*D*H,"state_count":STATE_SIZE,
            "qkvz_extent":n*QKVZ,
            "result_extent":n*D*H+n*STATE_SIZE}

def lean_history_state(qkvz_flat,result_flat,n):
    """Apply lean_readback_plan to flat buffers (unit-testable)."""
    plan=lean_readback_plan(n)
    q=np.asarray(qkvz_flat,np.float32).reshape(-1)
    r=np.asarray(result_flat,np.float32).reshape(-1)
    require(q.size>=plan["qkvz_extent"],"Lean qkvz buffer short")
    require(r.size>=plan["result_extent"],"Lean result buffer short")
    cols=[q[o:o+plan["history_count"]]
          for o in plan["history_offsets"]]
    history=np.stack(cols,axis=1).copy()
    state=r[plan["state_offset"]:
            plan["state_offset"]+plan["state_count"]].copy()
    return history,state

GROUPED_TAIL_CHUNK=4

def grouped_tail_topk(probs,k):
    """NJ_PYGRAPH05AE: grouped argsort_top_k is broken beyond the
    first axis-2 slice (live: ids exact token0 only, probs exact
    all tokens); numpy top-k of exact probs matched per-token
    ggml ids on 128/128 tokens. Same expression as twiddle."""
    probs=np.asarray(probs,np.float32)
    require(probs.ndim==2 and type(k) is int and 0<k<=probs.shape[1],
            "Grouped tail topk shape")
    require(np.isfinite(probs).all(),"Grouped tail probs nonfinite")
    ids=np.argsort(-probs,axis=1)[:,:k].astype(np.int32)
    w=probs[np.arange(probs.shape[0])[:,None],ids].astype(np.float32)
    return ids,w

def grouped_tail_pad(rows,chunk=GROUPED_TAIL_CHUNK):
    """Pad token rows to a chunk multiple by repeating last row;
    caller slices back to original count. Chunk 4 exact live at
    count128; chunk 8 inexact, do not raise without re-proof."""
    rows=np.asarray(rows,np.float32)
    require(rows.ndim==2 and rows.shape[0]>=1 and chunk==4,
            "Grouped tail pad shape/chunk")
    pad=(-rows.shape[0])%chunk
    if pad:
        rows=np.concatenate((rows,np.repeat(rows[-1:],pad,axis=0)))
    return rows,pad

def mapped_weights(wm,layer):
    result={key:wm.item(f"blk.{layer}.{name}") for key,name in WEIGHT_NAMES.items()}
    result["prefix_gamma"]=adapt_hc_shape(result["prefix_gamma"],(2048,4,1,1))
    return result

def make_graphs(b,cpu,cuda,weights,contracts,layer=0):
    P=b.P
    I=b.I
    L=b.L
    Z=b.Z
    F=b.F
    g=b.g
    init=b.init
    free=b.free
    InitParams=b.InitParams
    new_tensor=b.new_tensor
    new_graph=b.new_graph
    expand=b.expand
    mul_mat=b.mul_mat
    mul=b.mul
    add=b.add
    ssm_conv=b.ssm_conv
    unary=b.unary
    rms_norm=b.rms_norm
    scale=b.scale
    view_3d=b.view_3d
    reshape_3d=b.reshape_3d
    reshape_4d=g("ggml_reshape_4d",[P,P,L,L,L,L],P)
    view_4d=g("ggml_view_4d",[P,P,L,L,L,L,Z,Z,Z,Z],P)
    cont=b.cont
    transpose=b.transpose
    concat=b.concat
    gdn=b.gdn
    set_output=b.set_output
    backend_alloc=b.backend_alloc
    backend_compute=b.backend_compute
    backend_sync=b.backend_sync
    buffer_free=b.buffer_free
    supports_op=b.supports_op
    shape=b.shape
    strides=b.strides
    operation=b.operation
    read=b.read
    tensor_get=b.tensor_get
    header=b.header
    nbytes=b.nbytes
    put=b.put
    put_raw=b.put_raw
    def read_segment(tensor,offset_floats,count_floats,label):
        require(header(tensor).type==0,
                f"Lean segment expected F32: {label}")
        require(offset_floats>=0 and count_floats>0,
                f"Lean segment bounds: {label}")
        require((offset_floats+count_floats)*4<=int(nbytes(tensor)),
                f"Lean segment exceeds tensor: {label}")
        out=np.empty(count_floats,np.float32)
        tensor_get(tensor,P(out.ctypes.data),
                   offset_floats*4,count_floats*4)
        require(np.isfinite(out).all(),
                f"Nonfinite lean segment: {label}")
        return out
    class Graph:

        def __init__(self,backend):

            self.backend = backend

            self.ctx = init(
                InitParams(32*1024**2,None,True)
            )

            require(
                bool(self.ctx),
                "Graph context allocation failed"
            )

            self.buffer = None
            self.graph = None
            self.weight_tensors = {}
            self.outputs = {}

        def tensor(self,*dims):

            require(
                len(dims) == 4,
                "Expected four dimensions"
            )

            return new_tensor(
                self.ctx,0,*dims
            )

        def weight(self,key):

            item = weights[key]

            tensor = new_tensor(
                self.ctx,
                item["type"],
                *item["shape"]
            )

            require(
                strides(tensor) == item["strides"],
                f"Weight stride mismatch: {key}"
            )

            self.weight_tensors[key] = tensor

            return tensor

        def finish(self,roots):

            self.graph = new_graph(self.ctx)

            for label,tensor in self.outputs.items():

                require(
                    supports_op(self.backend,tensor),
                    f"Unsupported output operation: "
                    f"{label} {operation(tensor)}"
                )

                set_output(tensor)

            for tensor in roots:

                expand(self.graph,tensor)

            self.buffer = backend_alloc(
                self.ctx,self.backend
            )

            require(
                bool(self.buffer),
                "Backend tensor allocation failed"
            )

            for key,tensor in self.weight_tensors.items():

                put_raw(
                    tensor,weights[key]["raw"]
                )

        def compute(self):

            started = time.perf_counter()

            rc = backend_compute(
                self.backend,self.graph
            )

            backend_sync(self.backend)

            elapsed = time.perf_counter()-started

            require(
                rc == 0,
                f"Graph computation failed: {rc}"
            )

            return elapsed

        def close(self):

            if self.buffer:

                buffer_free(self.buffer)
                self.buffer = None

            if self.ctx:

                free(self.ctx)
                self.ctx = None

    # -------------------------------------------------
    # Graph A: CPU projections, convolution, recurrence.
    # -------------------------------------------------

    class CPUAttention(Graph):

        def __init__(self,n):

            super().__init__(cpu)

            self.n = n

            try:

                c = self.ctx

                self.x = self.tensor(
                    WIDTH,1,n,1
                )

                self.history = self.tensor(
                    HISTORY,CHANNELS,1,1
                )

                self.state = self.tensor(
                    D,D,H,1
                )

                w_qkvz = self.weight("qkvz")
                w_conv = self.weight("conv")
                w_ba = self.weight("beta_alpha")
                w_a = self.weight("ssm_a")
                w_bias = self.weight("dt_bias")

                # Axis2 preserves the single-token
                # projection arithmetic.

                qkvz = mul_mat(
                    c,w_qkvz,self.x
                )

                require(
                    shape(qkvz) == (QKVZ,1,n,1),
                    "QKVZ projection shape mismatch"
                )

                qkvz_token_stride = strides(qkvz)[2]

                qkv_view = view_3d(
                    c,qkvz,
                    CHANNELS,1,n,
                    strides(qkvz)[1],
                    qkvz_token_stride,
                    0
                )

                qkv_cont = cont(c,qkv_view)

                qkv_columns = reshape_3d(
                    c,qkv_cont,
                    CHANNELS,n,1
                )

                qkv_transposed = transpose(
                    c,qkv_columns
                )

                qkv_history_rows = cont(
                    c,qkv_transposed
                )

                joined = concat(
                    c,self.history,
                    qkv_history_rows,0
                )

                require(
                    shape(joined)
                    == (n+HISTORY,CHANNELS,1,1),
                    "Connected history shape mismatch"
                )

                cv = ssm_conv(
                    c,joined,w_conv
                )

                silu = unary(c,cv,10)

                require(
                    shape(silu) == (CHANNELS,n,1,1),
                    "Convolution output mismatch"
                )

                token_stride = strides(silu)[1]

                q_view = view_3d(
                    c,silu,
                    D,KH,n,
                    D*4,token_stride,0
                )

                k_view = view_3d(
                    c,silu,
                    D,KH,n,
                    D*4,token_stride,D*KH*4
                )

                v_view = view_3d(
                    c,silu,
                    D,H,n,
                    D*4,token_stride,2*D*KH*4
                )

                q = scale(
                    c,
                    rms_norm(
                        c,q_view,
                        F(contracts["q"]["epsilon"])
                    ),
                    F(contracts["q"]["scale"])
                )

                k = scale(
                    c,
                    rms_norm(
                        c,k_view,
                        F(contracts["k"]["epsilon"])
                    ),
                    F(contracts["k"]["scale"])
                )

                v = cont(c,v_view)

                # Independent beta-alpha projection.

                ba = mul_mat(c,w_ba,self.x)

                require(
                    shape(ba) == (2*H,1,n,1),
                    "Beta-alpha projection mismatch"
                )

                ba_stride = strides(ba)[2]

                beta_view = view_3d(
                    c,ba,
                    H,1,n,
                    strides(ba)[1],
                    ba_stride,0
                )

                alpha_view = view_3d(
                    c,ba,
                    H,1,n,
                    strides(ba)[1],
                    ba_stride,H*4
                )

                beta_columns = reshape_3d(
                    c,cont(c,beta_view),
                    H,n,1
                )

                alpha_columns = reshape_3d(
                    c,cont(c,alpha_view),
                    H,n,1
                )

                gate_columns = mul(
                    c,
                    unary(
                        c,
                        add(c,alpha_columns,w_bias),
                        15
                    ),
                    w_a
                )

                beta_columns = unary(
                    c,beta_columns,7
                )

                gate = reshape_3d(
                    c,gate_columns,1,H,n
                )

                beta = reshape_3d(
                    c,beta_columns,1,H,n
                )

                result = gdn(
                    c,q,k,v,gate,beta,
                    self.state,n
                )

                require(
                    int(np.prod(shape(result)))
                    == n*D*H+n*STATE_SIZE,
                    "Recurrence output mismatch"
                )

                attention = view_3d(
                    c,result,
                    D,H,n,
                    D*4,D*H*4,0
                )

                norm = rms_norm(
                    c,attention,
                    F(contracts["attn_epsilon"])
                )

                z_view = view_3d(
                    c,qkvz,
                    D,H,n,
                    D*4,
                    qkvz_token_stride,
                    CHANNELS*4
                )

                z = cont(c,z_view)

                self.result = result

                self.outputs = {
                    "qkvz":qkvz,
                    "conv_raw":cv,
                    "conv_silu":silu,
                    "q":q,
                    "k":k,
                    "v":v,
                    "beta_alpha":ba,
                    "gate":gate,
                    "beta":beta,
                    "attention":attention,
                    "attn_norm":norm,
                    "z":z,
                    "recurrence_raw":result
                }

                self.finish([norm,z,result])

            except Exception:

                self.close()
                raise

        def run(self,x,history,state,audit=True,lean=False):
            require(not (lean and audit),
                    "Lean readback is not an audit path")
            put(self.x,x)
            put(self.history,history)
            put(self.state,state)

            elapsed = self.compute()
            if lean:
                plan=lean_readback_plan(self.n)
                qkvz=self.outputs["qkvz"]
                require(shape(qkvz)==(QKVZ,1,self.n,1),
                        "Lean qkvz shape mismatch")
                require(strides(qkvz)[0]==4 and
                        strides(qkvz)[2]==QKVZ*4,
                        "Lean qkvz layout mismatch")
                require(int(nbytes(qkvz))>=plan["qkvz_extent"]*4,
                        "Lean qkvz extent mismatch")
                require(int(nbytes(self.result))>=
                        plan["result_extent"]*4,
                        "Lean result extent mismatch")
                cols=[read_segment(qkvz,o,plan["history_count"],
                                   "qkvz history")
                      for o in plan["history_offsets"]]
                return {"attn_norm":read(
                            self.outputs["attn_norm"]
                        ).reshape(self.n,-1),
                        "z":read(self.outputs["z"]).reshape(self.n,-1),
                        "history_cols":np.stack(cols,axis=1).copy(),
                        "final_state":read_segment(
                            self.result,plan["state_offset"],
                            plan["state_count"],"final state")},elapsed
            result = {}

            for label,tensor in self.outputs.items():

                if label == "recurrence_raw" or (not audit and label not in ("qkvz","attn_norm","z")):
                    continue

                result[label] = read(
                    tensor
                ).reshape(self.n,-1)

            raw = read(self.result)

            result["states"] = (
                raw[self.n*D*H:]
                .reshape(self.n,STATE_SIZE)[::-1]
                .copy()
            )

            return result,elapsed

    # -------------------------------------------------
    # Graph B: CUDA normalization weights and Z gating.
    # -------------------------------------------------

    class CUDAGating(Graph):

        def __init__(self,n):

            super().__init__(cuda)

            self.n = n

            try:

                c = self.ctx

                self.norm = self.tensor(
                    D,H,n,1
                )

                self.z = self.tensor(
                    D,H,n,1
                )

                gamma = self.weight("gamma")

                weighted = mul(
                    c,self.norm,gamma
                )

                sigmoid = unary(
                    c,self.z,7
                )

                gated = mul(
                    c,weighted,sigmoid
                )

                self.outputs = {
                    "weighted_norm":weighted,
                    "z_sigmoid":sigmoid,
                    "gated":gated
                }

                self.finish([gated])

            except Exception:

                self.close()
                raise

        def run(self,norm,z,audit=True):

            put(self.norm,norm)
            put(self.z,z)

            elapsed = self.compute()

            result = {
                label:read(tensor).reshape(self.n,-1)
                for label,tensor in self.outputs.items()
                if audit or label=="gated"
            }

            return result,elapsed

    # -------------------------------------------------
    # Graph C: CPU final output projection.
    # -------------------------------------------------

    class CPUOutput(Graph):

        def __init__(self,n):

            super().__init__(cpu)

            self.n = n

            try:

                c = self.ctx

                self.x = self.tensor(
                    D*H,1,n,1
                )

                weight = self.weight("out")

                out = mul_mat(
                    c,weight,self.x
                )

                require(
                    shape(out) == (WIDTH,1,n,1),
                    "Final projection shape mismatch"
                )

                self.outputs = {"out":out}

                self.finish([out])

            except Exception:

                self.close()
                raise

        def run(self,x):

            put(self.x,x)

            elapsed = self.compute()

            result = read(
                self.outputs["out"]
            ).reshape(self.n,WIDTH)

            return result,elapsed

    # -------------------------------------------------
    # Complete CPU -> CUDA -> CPU execution.
    # -------------------------------------------------

    hc_pre = g("ggml_dsv4_hc_pre_gated",[P,P,P,F],P)

    class PrefixNorm(Graph):
        def __init__(self,n):
            super().__init__(cuda if contracts["prefix_norm_backend"]=="CUDA0" else cpu)
            self.n=n
            self.x=self.tensor(2048,4,n,1)
            norm=rms_norm(self.ctx,self.x,contracts["prefix_eps"])
            weighted=mul(self.ctx,norm,self.weight("prefix_gamma"))
            self.outputs={"prefix_norm":norm,"prefix_weighted":weighted}
            self.finish([weighted])
        def run(self,x,audit=True):
            put(self.x,x)
            t=self.compute()
            return {k:read(v).reshape(self.n,-1) for k,v in self.outputs.items() if audit or k=="prefix_weighted"},t

    class PrefixProjection(Graph):
        def __init__(self,n):
            super().__init__(cpu)
            self.n=n
            c=self.ctx
            self.x=self.tensor(8192,1,n,1)
            down=mul_mat(c,self.weight("prefix_down"),self.x)
            scaled=scale(c,down,contracts["prefix_scale"])
            v=view_3d(c,scaled,256,1,n,strides(scaled)[1],strides(scaled)[2],0)
            act=unary(c,cont(c,v),10)
            gate=mul_mat(c,self.weight("prefix_up"),act)
            norm3=reshape_3d(c,self.x,2048,4,n)
            gate3=reshape_3d(c,gate,2048,4,n)
            mixed=hc_pre(c,norm3,gate3,contracts["mixer_scale"])
            require(shape(mixed)==(2048,n,1,1),f"Mixer shape {shape(mixed)}")
            self.outputs={"prefix_down":down,"prefix_scaled":scaled,"prefix_gate":gate,"mixer":mixed}
            self.finish([mixed])
        def run(self,x,audit=True):
            put(self.x,x)
            t=self.compute()
            return {k:read(v).reshape(self.n,-1) for k,v in self.outputs.items() if audit or k in ("prefix_scaled","mixer")},t

    class CompleteAttention:

        def __init__(self,n):

            self.n = n

            self.p = None
            self.q = None
            self.a = None
            self.b = None
            self.c = None

            try:

                self.p = PrefixNorm(n)
                self.q = PrefixProjection(n)
                self.a = CPUAttention(n)
                self.b = CUDAGating(n)
                self.c = CPUOutput(n)

            except Exception:

                self.close()
                raise

        def run(self,x,history,state,audit=True,lean=False):

            started = time.perf_counter()

            prefix,tp = self.p.run(x,audit=audit)
            projection,tq = self.q.run(prefix["prefix_weighted"],audit=audit)
            result,ta = self.a.run(projection["mixer"],history,state,audit=audit,lean=lean)
            result.update(prefix)
            result.update(projection)

            gated,tb = self.b.run(
                result["attn_norm"],
                result["z"],audit=audit
            )

            result.update(gated)

            out,tc = self.c.run(
                result["gated"]
            )

            result["out"] = out

            return result,{
                "cpu_attention":ta,
                "cuda_gating":tb,
                "cpu_output":tc,
                "compute":tp+tq+ta+tb+tc,
                "wall":time.perf_counter()-started
            }

        def close(self):

            for graph in (
                self.c,self.b,self.a,self.q,self.p
            ):

                if graph is not None:
                    graph.close()
    hc_post=g("ggml_dsv4_hc_post",[P,P,P,P,P],P)
    reshape_2d=g("ggml_reshape_2d",[P,P,L,L],P)
    view_2d=g("ggml_view_2d",[P,P,L,L,Z,Z],P)
    swiglu=g("ggml_swiglu_split",[P,P,P],P)
    softmax=g("ggml_soft_max",[P,P],P)
    argsort_topk=g("ggml_argsort_top_k",[P,P,I],P)
    get_rows=g("ggml_get_rows",[P,P,P],P)
    sum_rows=g("ggml_sum_rows",[P,P],P)
    div=g("ggml_div",[P,P,P],P)
    clamp=g("ggml_clamp",[P,P,F,F],P)
    scale_bias=g("ggml_scale_bias",[P,P,F,F],P)
    mm_id=g("ggml_mul_mat_id",[P,P,P,P],P)

    class BlockTail(Graph):
        def __init__(self,wm):
            super().__init__(cpu)
            c=self.ctx
            def has(k): return f"blk.{layer}."+k+".weight" in wm.index
            def W(k):
                key="tail:"+k
                if key not in weights:
                    item=wm.item(f"blk.{layer}."+k+".weight")
                    if k=="hc_ffn_norm":
                        item=adapt_hc_shape(item,(2048,4,1,1))
                    weights[key]=item
                return self.weight(key)
            def combine(x,res,inj):
                return hc_post(c,x,res,scale(c,unary(c,inj,7),2.0),None)
            def dense(x,suffix):
                u=mul_mat(c,W("ffn_up"+suffix),x)
                v=mul_mat(c,W("ffn_gate"+suffix),x)
                return mul_mat(c,W("ffn_down"+suffix),swiglu(c,v,u))
            self.res=self.tensor(2048,4,1,1)
            self.att=self.tensor(2048,1,1,1)
            self.inj=self.tensor(4,1,1,1)
            res=combine(self.att,self.res,self.inj)
            norm=rms_norm(c,res,contracts["prefix_eps"])
            norm=mul(c,norm,W("hc_ffn_norm"))
            flat=reshape_2d(c,norm,8192,1)
            down=scale(c,mul_mat(c,W("hc_ffn_down_inject"),flat),0.25)
            require(shape(down)==(260,1,1,1),"Unexpected FFN mixer width")
            lo=view_2d(c,down,256,1,strides(down)[1],0)
            inj=view_2d(c,down,4,1,strides(down)[1],256*4)
            gate=mul_mat(c,W("hc_ffn_up"),unary(c,lo,10))
            mixed=hc_pre(c,reshape_3d(c,flat,2048,4,1),
                         reshape_3d(c,gate,2048,4,1),0.25)
            self.outputs={"first_combine":res,"second_inject":inj,"tail_mixed":mixed}
            if not has("ffn_gate_inp"):
                print("FFN VARIANT: DENSE")
                ffn=dense(mixed,"")
            else:
                print("FFN VARIANT: ROUTED MOE")
                logits=mul_mat(c,W("ffn_gate_inp"),mixed)
                n_exp=shape(logits)[0]
                k=contracts.get("expert_count")
                require(isinstance(k,int) and 0<k<=n_exp,"Missing observed router top-k")
                probs=softmax(c,logits)
                ids=argsort_topk(c,probs,k)
                w=get_rows(c,reshape_3d(c,probs,1,n_exp,1),ids)
                w=reshape_2d(c,w,k,1)
                ws=sum_rows(c,w)
                op,params=contracts["expert_norm"]
                if op=="CLAMP":
                    ws=clamp(c,ws,bits_float(params[0]),bits_float(params[1]))
                elif op=="SCALE":
                    ws=scale_bias(c,ws,bits_float(params[0]),bits_float(params[1]))
                else: raise RuntimeError("Unsupported router normalization: "+op)
                w=reshape_3d(c,div(c,w,ws),1,k,1)
                if "expert_scale" in contracts:
                    w=scale(c,w,contracts["expert_scale"])
                x=reshape_3d(c,mixed,2048,1,1)
                if has("ffn_gate_up_exps"):
                    gu=mm_id(c,W("ffn_gate_up_exps"),x,ids)
                    width=shape(gu)[0]//2
                    v=view_3d(c,gu,width,k,1,strides(gu)[1],strides(gu)[2],0)
                    u=view_3d(c,gu,width,k,1,strides(gu)[1],strides(gu)[2],width*4)
                else:
                    u=mm_id(c,W("ffn_up_exps"),x,ids)
                    v=mm_id(c,W("ffn_gate_exps"),x,ids)
                experts=mm_id(c,W("ffn_down_exps"),swiglu(c,v,u),ids)
                experts=mul(c,experts,w)
                views=[view_2d(c,experts,2048,1,strides(experts)[2],i*strides(experts)[1])
                       for i in range(k)]
                ffn=views[0]
                for v in views[1:]: ffn=add(c,ffn,v)
                if k==1: ffn=cont(c,ffn)
                if has("ffn_up_shexp"):
                    shared=dense(mixed,"_shexp")
                    gate=unary(c,mul_mat(c,W("ffn_gate_inp_shexp"),mixed),7)
                    ffn=add(c,ffn,mul(c,shared,gate))
            final=combine(ffn,res,inj)
            self.outputs.update(ffn_result=ffn,block_output=final)
            # Keep explicit output roots to detect all boundaries.
            self.finish(list(self.outputs.values()))
        def run(self,res,att,inj,audit=True):
            put(self.res,res);put(self.att,att);put(self.inj,inj)
            self.compute()
            return {k:read(v).reshape(1,-1) for k,v in self.outputs.items() if audit or k=="block_output"}

    class _GroupedTailPass(Graph):
        pass

    class GroupedBlockTail:
        """NJ_PYGRAPH05AE: recurrent tail in chunks of 4, batched
        mode only. Twiddle-proven exact vs per-token BlockTail at
        layer0 count128 (chunk4 exact, chunk8 inexact in grouped
        mul_mat_id). Two passes: grouped front+router probs, numpy
        top-k (grouped argsort broken past first slice), grouped
        experts with ggml sum_rows/clamp/div weight normalization.
        Serial BlockTail retained as audit/reference path."""
        def __init__(self,wm,chunk=GROUPED_TAIL_CHUNK):
            require(chunk==4,"Grouped tail chunk must be 4 (8 inexact live)")
            self.chunk=chunk
            self.passes=[]
            try:
                self._build(wm)
            except BaseException:
                self.close(); raise
        def _build(self,wm):
            n=self.chunk
            def has(k): return f"blk.{layer}."+k+".weight" in wm.index
            require(has("ffn_gate_inp"),
                    "Grouped tail requires routed MoE; dense not wired")
            k=contracts.get("expert_count")
            require(isinstance(k,int) and k>0,"Missing router top-k")
            self.k=k
            op,params=contracts["expert_norm"]
            require(op=="CLAMP","Grouped tail expert_norm must be CLAMP")
            def W(graph,name):
                key="tail:"+name
                if key not in weights:
                    item=wm.item(f"blk.{layer}."+name+".weight")
                    if name=="hc_ffn_norm":
                        item=adapt_hc_shape(item,(2048,4,1,1))
                    weights[key]=item
                return graph.weight(key)
            # Pass 1: hc_post dim1, rest axis-2, router probs.
            g1=_GroupedTailPass(cpu); self.passes.append(g1); c=g1.ctx
            def combine1(x,res,inj):
                return hc_post(c,x,res,scale(c,unary(c,inj,7),2.0),None)
            self.res=g1.tensor(2048,4,n,1)
            self.att=g1.tensor(2048,n,1,1)
            self.inj=g1.tensor(4,n,1,1)
            first=combine1(self.att,self.res,self.inj)
            norm=mul(c,rms_norm(c,first,contracts["prefix_eps"]),
                     W(g1,"hc_ffn_norm"))
            flat=reshape_4d(c,cont(c,norm),8192,1,n,1)
            down=scale(c,mul_mat(c,W(g1,"hc_ffn_down_inject"),flat),0.25)
            require(shape(down)==(260,1,n,1),"Grouped FFN mixer width")
            nb=strides(down)
            lo=view_4d(c,down,256,1,n,1,nb[1],nb[2],nb[3],0)
            inj2=view_4d(c,down,4,1,n,1,nb[1],nb[2],nb[3],256*4)
            gate=mul_mat(c,W(g1,"hc_ffn_up"),unary(c,cont(c,lo),10))
            mixed=hc_pre(c,reshape_4d(c,flat,2048,4,n,1),
                         reshape_4d(c,cont(c,gate),2048,4,n,1),0.25)
            mixed_ax=reshape_4d(c,cont(c,mixed),2048,1,n,1)
            logits=mul_mat(c,W(g1,"ffn_gate_inp"),mixed_ax)
            self.n_exp=shape(logits)[0]
            require(k<=self.n_exp,"Router top-k exceeds experts")
            probs=softmax(c,logits)
            g1.outputs={"first":first,"inj2":inj2,
                        "mixed":mixed_ax,"probs":probs}
            g1.finish(list(g1.outputs.values()))
            # Pass 2: ggml wn normalization + grouped experts.
            g2=_GroupedTailPass(cpu); self.passes.append(g2); c=g2.ctx
            def combine2(x,res,inj):
                return hc_post(c,x,res,scale(c,unary(c,inj,7),2.0),None)
            def dense(x,suffix):
                u=mul_mat(c,W(g2,"ffn_up"+suffix),x)
                v=mul_mat(c,W(g2,"ffn_gate"+suffix),x)
                return mul_mat(c,W(g2,"ffn_down"+suffix),swiglu(c,v,u))
            self.first_in=g2.tensor(2048,4,n,1)
            self.inj2_in=g2.tensor(4,1,n,1)
            self.mixed_in=g2.tensor(2048,1,n,1)
            self.ids_in=new_tensor(c,26,k,n,1,1)
            self.w_in=g2.tensor(k,1,n,1)
            wn=reshape_4d(c,div(c,self.w_in,
                          clamp(c,sum_rows(c,self.w_in),
                                bits_float(params[0]),
                                bits_float(params[1]))),1,k,n,1)
            if "expert_scale" in contracts:
                wn=scale(c,wn,contracts["expert_scale"])
            if has("ffn_gate_up_exps"):
                gu=mm_id(c,W(g2,"ffn_gate_up_exps"),self.mixed_in,self.ids_in)
                width=shape(gu)[0]//2; nb=strides(gu)
                v=view_4d(c,gu,width,k,n,1,nb[1],nb[2],nb[3],0)
                u=view_4d(c,gu,width,k,n,1,nb[1],nb[2],nb[3],width*4)
            else:
                u=mm_id(c,W(g2,"ffn_up_exps"),self.mixed_in,self.ids_in)
                v=mm_id(c,W(g2,"ffn_gate_exps"),self.mixed_in,self.ids_in)
            experts=mm_id(c,W(g2,"ffn_down_exps"),swiglu(c,v,u),self.ids_in)
            experts=mul(c,experts,wn); nb=strides(experts)
            ffn=view_4d(c,experts,2048,1,n,1,nb[1],nb[2],nb[3],0)
            for i in range(1,k):
                ffn=add(c,ffn,view_4d(c,experts,2048,1,n,1,
                                      nb[1],nb[2],nb[3],i*nb[1]))
            ffn=cont(c,ffn)
            if has("ffn_up_shexp"):
                shared=dense(self.mixed_in,"_shexp")
                sgate=unary(c,mul_mat(c,W(g2,"ffn_gate_inp_shexp"),
                                      self.mixed_in),7)
                ffn=add(c,ffn,mul(c,shared,sgate))
            ffn=cont(c,ffn)
            final=combine2(reshape_4d(c,cont(c,ffn),2048,n,1,1),
                           self.first_in,
                           reshape_4d(c,cont(c,self.inj2_in),4,n,1,1))
            g2.outputs={"ffn_result":ffn,"block_output":final}
            g2.finish(list(g2.outputs.values()))
        def run(self,res,att,inj):
            """res (n,8192), att (n,2048), inj (n,4) -> (n,8192)."""
            res=np.asarray(res,np.float32); att=np.asarray(att,np.float32)
            inj=np.asarray(inj,np.float32)
            require(res.ndim==2 and res.shape[1]==8192 and
                    att.shape==(res.shape[0],2048) and
                    inj.shape==(res.shape[0],4),"Grouped tail shapes")
            count=res.shape[0]
            res_p,pad=grouped_tail_pad(res,self.chunk)
            att_p,_=grouped_tail_pad(att,self.chunk)
            inj_p,_=grouped_tail_pad(inj,self.chunk)
            g1,g2=self.passes; outs=[]
            for s in range(0,res_p.shape[0],self.chunk):
                put(self.res,res_p[s:s+self.chunk])
                put(self.att,att_p[s:s+self.chunk])
                put(self.inj,inj_p[s:s+self.chunk])
                g1.compute()
                probs=np.asarray(read(g1.outputs["probs"]),np.float32)
                probs=probs.reshape(self.chunk,self.n_exp)
                ids,w=grouped_tail_topk(probs,self.k)
                put(self.first_in,read(g1.outputs["first"]))
                put(self.inj2_in,read(g1.outputs["inj2"]))
                put(self.mixed_in,read(g1.outputs["mixed"]))
                put_raw(self.ids_in,np.ascontiguousarray(ids))
                put(self.w_in,w)
                g2.compute()
                outs.append(np.asarray(read(g2.outputs["block_output"]),
                                       np.float32).reshape(self.chunk,8192))
            return np.concatenate(outs)[:count].copy()
        def close(self):
            for g in self.passes:
                g.close()
            self.passes=[]

    class Embedding(Graph):
        """Gather only requested quantized rows from the read-only GGUF mapping."""
        def __init__(self,wm,n):
            super().__init__(cpu)
            try:
                self.n=n
                self.item=wm.item("token_embd.weight")
                require(self.item["shape"]==(2048,248320,1,1),"Embedding contract")
                self.rowbytes=self.item["strides"][1]
                self.packed=new_tensor(self.ctx,self.item["type"],2048,n,1,1)
                self.ids=new_tensor(self.ctx,26,n,1,1,1) # GGML_TYPE_I32
                self.out=get_rows(self.ctx,self.packed,self.ids)
                self.outputs={"embedding":self.out}
                self.finish([self.out])
            except BaseException:
                self.close(); raise
        def run(self,ids):
            require(len(ids)==self.n and all(type(t) is int and 0<=t<248320 for t in ids),"Invalid token IDs")
            rows=np.stack([self.item["raw"][t*self.rowbytes:(t+1)*self.rowbytes] for t in ids])
            put_raw(self.packed,rows)
            put_raw(self.ids,np.arange(self.n,dtype=np.int32))
            self.compute()
            return np.tile(read(self.out).reshape(self.n,2048),(1,4))

    class RecurrentBlock:
        """Candidate state is provided by the caller, never acquired from the worker."""
        def __init__(self,wm,n,*,tail=None,attention=None,lean=False,
                     grouped_tail=None):
            self.n=n
            self.lean=lean
            self.tail=tail
            self.grouped_tail=grouped_tail
            self.att=attention
            self.owns_tail=tail is None
            self.owns_attention=attention is None
            try:
                if self.tail is None:self.tail=BlockTail(wm)
                if self.att is None:self.att=CompleteAttention(n)
            except BaseException:
                self.close(); raise
        def run(self,res,history,state):
            require(res.shape==(self.n,8192),"Residual shape")
            require(history.shape==(CHANNELS,HISTORY) and state.size==STATE_SIZE,"State shape")
            a,_=self.att.run(res,history,state,audit=False,lean=self.lean)
            if self.grouped_tail is not None:
                out=[self.grouped_tail.run(
                    res,a["out"],a["prefix_scaled"][:,256:260])]
            else:
                out=[]
                for i in range(self.n):
                    row=self.tail.run(res[i:i+1],a["out"][i:i+1],a["prefix_scaled"][i:i+1,256:260],audit=False)
                    out.append(row["block_output"])
            if self.lean:
                history=np.concatenate((history,a["history_cols"]),axis=1)[:,-HISTORY:].copy()
                return np.concatenate(out),history,a["final_state"].copy()
            history=np.concatenate((history,a["qkvz"][:,:CHANNELS].T),axis=1)[:,-HISTORY:].copy()
            return np.concatenate(out),history,a["states"][-1].copy()
        def close(self):
            for g,owns in ((self.att,self.owns_attention),(self.tail,self.owns_tail)):
                if owns and g is not None:g.close()

    return SimpleNamespace(CompleteAttention=CompleteAttention,BlockTail=BlockTail,
                           GroupedBlockTail=GroupedBlockTail,
                           RecurrentBlock=RecurrentBlock,Embedding=Embedding)
