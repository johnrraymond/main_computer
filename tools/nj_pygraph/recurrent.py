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
    put=b.put
    put_raw=b.put_raw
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

        def run(self,x,history,state,audit=True):

            put(self.x,x)
            put(self.history,history)
            put(self.state,state)

            elapsed = self.compute()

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

        def run(self,x,history,state,audit=True):

            started = time.perf_counter()

            prefix,tp = self.p.run(x,audit=audit)
            projection,tq = self.q.run(prefix["prefix_weighted"],audit=audit)
            result,ta = self.a.run(projection["mixer"],history,state,audit=audit)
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
        def __init__(self,wm,n,*,tail=None,attention=None):
            self.n=n
            self.tail=tail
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
            a,_=self.att.run(res,history,state,audit=False)
            out=[]
            for i in range(self.n):
                row=self.tail.run(res[i:i+1],a["out"][i:i+1],a["prefix_scaled"][i:i+1,256:260],audit=False)
                out.append(row["block_output"])
            history=np.concatenate((history,a["qkvz"][:,:CHANNELS].T),axis=1)[:,-HISTORY:].copy()
            return np.concatenate(out),history,a["states"][-1].copy()
        def close(self):
            for g,owns in ((self.att,self.owns_attention),(self.tail,self.owns_tail)):
                if owns and g is not None:g.close()

    return SimpleNamespace(CompleteAttention=CompleteAttention,BlockTail=BlockTail,
                           RecurrentBlock=RecurrentBlock,Embedding=Embedding)
