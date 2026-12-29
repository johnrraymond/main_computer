import ctypes as C
import os
import sys
import json
import time
import struct
from pathlib import Path

import numpy as np

from tools.wec06b_python_model import (
    PythonModel, load_binding
)

NAME = "NJ_PYGRAPH04_BLOCK"

import statistics
import mmap
import hashlib
import math
SIZES = [1,2,4,8,16,32,64,128,256,512]
LIMIT = int(os.environ.get("NJ_BLOCK_COUNT","2"))
REPEATS = int(os.environ.get("NJ_BLOCK_REPEATS","5"))
if LIMIT not in (1,2,4,8,16) or not 3<=REPEATS<=10:
    raise ValueError("Use count 1/2/4/8/16 and 3..10 repeats")
# Conservative host-memory budget for captured records, graph and comparison copies.
class MemoryStatus(C.Structure):
    _fields_ = [("length", C.c_uint32), ("load", C.c_uint32)] + [(k,C.c_uint64) for k in ("total","available","page_total","page_available","virtual_total","virtual_available","extended")]
def memory_guard(stage, needed):
    if os.name != "nt":
        raise RuntimeError("Windows memory guard required")
    ms = MemoryStatus(); ms.length = C.sizeof(ms)
    if not C.windll.kernel32.GlobalMemoryStatusEx(C.byref(ms)):
        raise RuntimeError("Cannot establish available physical memory")
    print("MEMORY",stage,"available GiB",round(ms.available/2**30,2),"required GiB",round(needed/2**30,2),flush=True)
    if ms.available < needed:
        raise RuntimeError("Physical memory safety threshold: stopping without disk spill")
memory_guard("preflight", 3*2**30 + LIMIT*32*2**20)
SIZES = [n for n in SIZES if n <= LIMIT]
N = max(SIZES)
print("BATCH SIZES", SIZES, "REPEATS", REPEATS, flush=True)
WIDTH = 2048
D = 128
KH = 16
H = 32
CHANNELS = 8192
QKVZ = 12288
HISTORY = 3
STATE_SIZE = D*D*H

def require(ok, message):
    if not ok:
        raise RuntimeError(message)

def exact(a,b):
    return (
        a.shape == b.shape
        and np.array_equal(
            a.view(np.uint32),
            b.view(np.uint32)
        )
    )

def compare(a,b):

    require(
        a.shape == b.shape,
        f"Shape mismatch: {a.shape} vs {b.shape}"
    )

    delta = (
        a.astype(np.float64)
        - b.astype(np.float64)
    )

    return {
        "exact": exact(a,b),
        "different_words": int(np.count_nonzero(
            a.view(np.uint32) != b.view(np.uint32)
        )),
        "elements": int(a.size),
        "relative_error": float(
            np.linalg.norm(delta)
            / max(
                np.linalg.norm(b.astype(np.float64)),
                1e-30
            )
        ),
        "max_absolute_error": float(
            np.max(np.abs(delta))
        )
    }

def bits_float(bits):
    return struct.unpack(
        "<f",
        struct.pack("<I",bits & 0xffffffff)
    )[0]

print("=====",NAME,"=====",flush=True)


from tools.nj_pygraph.backend import bind
from tools.nj_pygraph.gguf import WeightMap, HC_RESHAPE_NAMES, adapt_hc_shape, qualify_mapped_weight
from tools.nj_pygraph.recurrent import make_graphs, mapped_weights, LAYER_ZERO_PROFILE
binding=bind(N)
globals().update(vars(binding))
INDEPENDENT=os.environ.get("NJ_BLOCK_INDEPENDENT","1")=="1"
models = Path(os.environ.get(
    "OLLAMA_MODELS",
    str(Path.home()/".ollama/models")
))

manifest = (
    models
    / "manifests/registry.ollama.ai/library"
    / "qwen4/35b-a3b-q4_K_M"
)

data = json.loads(manifest.read_text())

layer = next(
    item for item in data["layers"]
    if item["mediaType"] ==
       "application/vnd.ollama.image.model"
)

model_path = (
    models/"blobs"
    / layer["digest"].replace(":","-")
)

require(model_path.is_file(),"Model missing")

print("MODEL:",model_path,flush=True)

# Direct GGUF tensor storage, no model loading or dequantization here.
require(model_path.name=="sha256-daea797ee6a0390bb39e5326cc8655400d2adaff038a9ef663991723546af1f5", "Unqualified model identity")
_wm_pre=WeightMap(model_path)
try:
    for _nm in sorted(HC_RESHAPE_NAMES):
        _item=_wm_pre.item(_nm)
        _adapted=adapt_hc_shape(_item,(2048,4,1,1))
        print("HC NORM STORAGE PREFLIGHT PASS",_nm,
              _item["shape"],_adapted["shape"],flush=True)
        del _adapted,_item
finally:
    # Drop mapped NumPy views even when a preflight assertion fails.
    _item=None
    _adapted=None
    _wm_pre.close()

# -------------------------------------------------
# Capture the actual sequential execution.
# -------------------------------------------------

mode = "off"
current = {}
weights = {}
contracts = {}
errors = []
seen = {}
mixer_candidates = {}

targets = {
    "hc_mixed-0",
    "conv_state_at-0",
    "linear_attn_qkvz-0",
    "conv_output_raw-0",
    "conv_output_silu-0",
    "q_conv_predelta-0",
    "k_conv_predelta-0",
    "v_conv_predelta-0",
    "beta_alpha-0",
    "gate-0",
    "beta_sigmoid-0",
    "state_predelta-0",
    "new_state-0",
    "attn_output-0",
    "z-0",
    "final_output-0",
    "linear_attn_out-0"
}

params_type = type(
    api.llama_context_default_params()
)

callback_type = dict(
    params_type._fields_
)["cb_eval"]

def save_weight(key,t):

    info = describe(t)

    if key not in weights:

        weights[key] = {
            "type":info["type"],
            "shape":info["shape"],
            "strides":info["strides"],
            "name":info["name"],
            "raw":raw_read(t)
        }

        print(
            "WEIGHT",key,
            info["name"],
            type_name(info["type"]).decode(),
            info["shape"],
            "BYTES",weights[key]["raw"].nbytes,
            flush=True
        )

    else:

        require(
            weights[key]["shape"] == info["shape"]
            and weights[key]["type"] == info["type"],
            f"Weight contract changed: {key}"
        )

def save_contract(key,value):

    if key in contracts:

        require(
            contracts[key] == value,
            f"Contract changed: {key}"
        )

    else:
        contracts[key] = value

def capture_norm_contract(key,t):

    require(
        operation(t) == "SCALE",
        f"Expected SCALE for {key}"
    )

    norm = header(t).src[0]

    require(
        operation(norm) == "RMS_NORM",
        f"Expected RMS_NORM for {key}"
    )

    save_contract(
        key,
        {
            "epsilon":bits_float(
                header(norm).op_params[0]
            ),
            "scale":bits_float(
                header(t).op_params[0]
            )
        }
    )

def source_with_name(t,fragment):

    for source in header(t).src:

        if source and fragment in name(source):
            return source

    raise RuntimeError(
        f"Missing source {fragment} in {name(t)}"
    )

def capture_final_region(t):

    # final_output-0 is the reshape of the CUDA
    # multiplication between normalized attention
    # and sigmoid(Z).

    final_mul = header(t).src[0]

    require(
        operation(final_mul) == "MUL",
        "Expected final CUDA multiplication"
    )

    sources = [
        s for s in header(final_mul).src if s
    ]

    require(
        len(sources) == 2,
        "Unexpected final multiplication operands"
    )

    sigmoid = None
    weighted = None

    for s in sources:

        if operation(s) == "UNARY":
            sigmoid = s

        elif operation(s) == "MUL":
            weighted = s

    require(
        bool(sigmoid) and bool(weighted),
        "CUDA gating topology mismatch"
    )

    require(
        header(sigmoid).op_params[0] == 7,
        "Unexpected Z sigmoid operation"
    )

    gamma = source_with_name(
        weighted,"ssm_norm.weight"
    )

    save_weight("gamma",gamma)

    norm_source = next(
        s for s in header(weighted).src
        if s and s != gamma
    )

    require(
        "CUDA" in placement(final_mul),
        "Final gating is not on CUDA"
    )

    require(seen.get("weighted_norm") == weighted, "Wrong weighted producer")
    require(seen.get("z_sigmoid") == sigmoid, "Wrong sigmoid producer")
    require(seen.get("norm_transfer") == norm_source, "Wrong norm transfer identity")
    require("attn_norm" in current and "weighted_norm" in current
            and "z_sigmoid" in current, "Missing CUDA producer snapshots")

    save_contract(
        "cuda_region",
        {
            "weighted_shape":shape(weighted),
            "sigmoid_shape":shape(sigmoid),
            "final_shape":shape(final_mul),
            "backend":placement(final_mul)
        }
    )

prefix_labels = {"hc_init", "node_9", "node_12", "node_13", "hc_gate-0"}


tail_targets = {
    "hc_inject-0", "hc_combine-0", "ffn_out-0", "l_last-0",
    "ffn_moe_topk-0", "ffn_moe_weights_sum_clamped-0",
    "ffn_moe_weights_scaled-0", "ffn_moe_swiglu_limited-0",
    "ffn_swiglu_limited-0", "ffn_moe_group_topk-0",
}
def capture_tail(t,label):
    if label == "hc_inject-0":
        key = "first_inject" if "first_inject" not in current else "second_inject"
        require(key not in current, "Unexpected third injection")
        current[key] = read(t)
    elif label == "hc_combine-0":
        if "first_combine" not in current:
            require(operation(t) == "DSV4_HC_POST", "Unqualified residual operator")
            current["first_combine"] = read(t)
    elif label == "ffn_out-0":
        current["ffn_result"] = read(t)
    elif label == "l_last-0":
        current["block_output"] = read(t)
    elif label == "ffn_moe_topk-0":
        save_contract("expert_count", shape(t)[0])
    elif label == "ffn_moe_weights_sum_clamped-0":
        save_contract("expert_norm", (operation(t), tuple(header(t).op_params[:2])))
    elif label == "ffn_moe_weights_scaled-0":
        save_contract("expert_scale", bits_float(header(t).op_params[0]))
    elif label.endswith("limited-0") or label == "ffn_moe_group_topk-0":
        raise RuntimeError("Unsupported FFN variant: " + label)

def evaluate(t,ask,user_data):

    if mode == "off":
        return False if ask else True

    try:

        label = name(t)

        # Capture the RMS normalization immediately
        # after recurrent attention, before CUDA copy.

        is_attention_norm = False

        if label == "norm-0":

            if operation(t) == "RMS_NORM":

                source = header(t).src[0]

                if source:
                    is_attention_norm = (
                        name(source) == "attn_output-0"
                    )

        is_weighted = (label == "node_74" and operation(t) == "MUL"
                       and any(s and "blk.0.ssm_norm.weight" in name(s)
                               for s in header(t).src))
        is_z_sigmoid = (label == "node_77" and operation(t) == "UNARY"
                        and header(t).op_params[0] == 7
                        and name(header(t).src[0]) == "CUDA0#z-0 (view)#0")
        if ask:
            return label in tail_targets or label in targets or is_attention_norm or is_weighted or is_z_sigmoid or label in prefix_labels or (label == "norm-0" and shape(t) == (2048,4,1,1))

        if label in tail_targets:
            capture_tail(t,label)
            return True

        # Capture only the first (attention) hyperconnection prefix.
        if "attention_mixer" not in seen:
            if label == "hc_init":
                require(shape(t)==(2048,4,1,1), "Unexpected hc_init shape")
                current["prefix_input"] = read(t)
            elif label == "norm-0" and shape(t)==(2048,4,1,1):
                require(operation(t)=="RMS_NORM", "Prefix norm op")
                save_contract("prefix_eps",bits_float(header(t).op_params[0]))
                save_contract("prefix_norm_backend",placement(t))
                current["prefix_norm"] = read(t)
            elif label == "node_9":
                require(operation(t)=="MUL", "Prefix gamma op")
                w = next(x for x in header(t).src if x and operation(x)=="NONE" and shape(x)==(2048,4,1,1))
                save_weight("prefix_gamma",w)
                current["prefix_weighted"] = read(t)
            elif label == "node_12":
                require(operation(t)=="MUL_MAT", "Prefix down op")
                save_weight("prefix_down",header(t).src[0])
                current["prefix_down"] = read(t)
            elif label == "node_13":
                require(operation(t)=="SCALE", "Prefix scale op")
                save_contract("prefix_scale",bits_float(header(t).op_params[0]))
                current["prefix_scaled"] = read(t)
            elif label == "hc_gate-0":
                require(operation(t)=="MUL_MAT", "Prefix up op")
                save_weight("prefix_up",header(t).src[0])
                current["prefix_gate"] = read(t)
            if label in prefix_labels or (label=="norm-0" and shape(t)==(2048,4,1,1)):
                return True

        if is_weighted:
            require("weighted_norm" not in current, "Duplicate weighted norm")
            gamma = source_with_name(t, "blk.0.ssm_norm.weight")
            source = next(s for s in header(t).src if s and s != gamma)
            require(name(source) == "CUDA0#norm-0#0" and operation(source) == "NONE"
                    and placement(source) == "CUDA0", f"Wrong norm transfer: {describe(source)}")
            require(shape(source) == (D,H,1,1), "Norm transfer shape mismatch")
            observed = read(source)
            weighted = read(t)
            original = current["cpu_attn_norm"]
            gamma_values = read(gamma)
            predicted = np.multiply(original.reshape(H,D), gamma_values.reshape(1,D), dtype=np.float32).reshape(-1)
            alias = bool(get_data(source)) and get_data(source) == get_data(t)
            print("NORM DEPENDENCY:", json.dumps({"producer": seen.get("norm_meta"), "transfer": describe(source), "consumer": describe(t), "storage_alias": alias, "source_vs_producer": compare(observed,original), "source_vs_output": compare(observed,weighted), "predicted_vs_output": compare(predicted,weighted)}), flush=True)
            direct = exact(observed, original)
            inferred = alias and exact(observed, weighted) and exact(predicted, weighted)
            require(direct or inferred, "Normalization boundary unresolved: see NORM DEPENDENCY")
            current["attn_norm"] = original.copy() if inferred and not direct else observed
            current["norm_transfer_direct"] = np.array([direct],dtype=np.bool_)
            current["weighted_norm"] = weighted
            seen["weighted_norm"] = t
            seen["norm_transfer"] = source
            print("NORM TRANSFER:", "DIRECT EXACT" if direct else "ALIASED; PRODUCT EXACT, TRANSFER NOT INDEPENDENTLY OBSERVED", flush=True)
            return True

        if is_z_sigmoid:
            require("z_sigmoid" not in current, "Duplicate Z sigmoid")
            source = header(t).src[0]
            require(shape(source) == (D,H,1,1) and placement(source) == "CUDA0",
                    "Wrong Z transfer contract")
            current["z_transfer"] = read(source)
            require(exact(current["z_transfer"], current["z-0"]),
                    "Immediate Z transfer mismatch")
            current["z_sigmoid"] = read(t)
            seen["z_sigmoid"] = t
            print("Z TRANSFER EXACT:", name(source), flush=True)
            return True

        if label == "hc_mixed-0":
            require(operation(t) == "DSV4_HC_PRE", "Unexpected mixer operation")
            if "attention_mixer" not in seen:
                save_contract("mixer_scale",bits_float(header(t).op_params[0]))
                require(header(t).op_params[1]==1,"Expected gated mixer")
            mixer_candidates[t] = read(t)
            if "attention_mixer" in seen:
                current["tail_mixed"] = mixer_candidates[t].copy()
            return True

        if is_attention_norm:
            require("cpu_attn_norm" not in current, "Duplicate attention norm")
            current["cpu_attn_norm"] = read(t)
            seen["norm_meta"] = describe(t)

            save_contract(
                "attn_epsilon",
                bits_float(
                    header(t).op_params[0]
                )
            )

            return True

        if label == "linear_attn_qkvz-0":

            require(
                operation(t) == "MUL_MAT",
                "Unexpected QKVZ projection"
            )

            save_weight(
                "qkvz",header(t).src[0]
            )

            require(name(header(t).src[0]) == "blk.0.attn_qkv_gate.weight", "Wrong projection weight")
            source = header(t).src[1]
            require(source in mixer_candidates, "Missing projection producer snapshot")
            current["qkvz_input"] = mixer_candidates[source].copy()
            seen["attention_mixer"] = source
            current["hc_mixed-0"] = mixer_candidates[source].copy()

        elif label == "conv_output_raw-0":

            require(
                operation(t) == "SSM_CONV",
                "Unexpected convolution operation"
            )

            save_weight(
                "conv",header(t).src[1]
            )

            current["conv_input"] = read(
                header(t).src[0]
            ).reshape(CHANNELS,4)

        elif label == "q_conv_predelta-0":

            capture_norm_contract("q",t)

        elif label == "k_conv_predelta-0":

            capture_norm_contract("k",t)

        elif label == "beta_alpha-0":

            require(
                operation(t) == "MUL_MAT",
                "Unexpected beta-alpha projection"
            )

            save_weight(
                "beta_alpha",header(t).src[0]
            )

            require(name(header(t).src[0]) == "blk.0.ssm_beta_alpha.weight", "Wrong projection weight")
            source = header(t).src[1]
            require(source in mixer_candidates, "Missing projection producer snapshot")
            current["beta_alpha_input"] = mixer_candidates[source].copy()
            require(source == seen.get("attention_mixer"), "Different attention mixer source")

        elif label == "gate-0":

            require(
                operation(t) == "MUL",
                "Unexpected gate multiplication"
            )

            a = source_with_name(t,"ssm_a")

            save_weight("ssm_a",a)

            softplus = next(
                s for s in header(t).src
                if s and s != a
            )

            require(
                operation(softplus) == "UNARY"
                and header(softplus).op_params[0] == 15,
                "Unexpected softplus operation"
            )

            addition = header(softplus).src[0]

            require(
                operation(addition) == "ADD",
                "Unexpected gate addition"
            )

            bias = source_with_name(
                addition,"ssm_dt.bias"
            )

            save_weight("dt_bias",bias)

        elif label == "beta_sigmoid-0":

            require(
                operation(t) == "UNARY"
                and header(t).op_params[0] == 7,
                "Unexpected beta sigmoid"
            )

        elif label == "final_output-0":

            capture_final_region(t)
            seen["final_output"] = t

        elif label == "linear_attn_out-0":

            require(
                operation(t) == "MUL_MAT",
                "Unexpected final projection"
            )

            save_weight(
                "out",header(t).src[0]
            )

            require(name(header(t).src[0]) == "blk.0.ssm_out.weight", "Wrong output weight")
            source = header(t).src[1]
            require("final_output-0" in current, "Missing final producer snapshot")
            direct = source == seen.get("final_output")
            copied = (name(source) == "CPU#final_output-0#0"
                      and operation(source) == "NONE"
                      and placement(source) == "CUDA_Host")
            require(direct or copied, f"Wrong final projection source: {describe(source)}")
            require(shape(source) == (D*H,1,1,1), "Final operand shape mismatch")
            current["out_input"] = read(source)
            require(exact(current["out_input"], current["final_output-0"]),
                    f"Final transfer operand mismatch: {compare(current['out_input'], current['final_output-0'])}")
            print("FINAL TRANSFER EXACT:", name(source), placement(source), flush=True)

        require(label not in current, f"Duplicate reference tensor: {label}")
        current[label] = read(t)

        return True

    except Exception as exc:

        errors.append(
            f"{name(t)}: {exc!r}"
        )

        return False if ask else True

callback = callback_type(evaluate)

patches = []

def wrap(original):

    def constructor(*args,**kwargs):

        for arg in list(args)+list(kwargs.values()):

            if isinstance(arg,params_type):

                arg.cb_eval = callback
                arg.cb_eval_user_data = None

        return original(*args,**kwargs)

    return constructor

for module_name,module in list(sys.modules.items()):

    if not (
        module_name == "llama_cpp"
        or module_name.startswith("llama_cpp.")
    ):
        continue

    for symbol in (
        "llama_init_from_model",
        "llama_new_context_with_model"
    ):

        original = getattr(module,symbol,None)

        if callable(original):

            patches.append(
                (module,symbol,original)
            )

            setattr(
                module,symbol,wrap(original)
            )

require(bool(patches),"Context callback unavailable")

def unpatch():

    while patches:

        module,symbol,original = patches.pop()

        setattr(module,symbol,original)

def decode(rt,tokens,position):

    batch = api.llama_batch_init(
        len(tokens),0,1
    )

    try:

        batch.n_tokens = len(tokens)

        for i,token in enumerate(tokens):

            batch.token[i] = int(token)
            batch.pos[i] = position+i
            batch.n_seq_id[i] = 1
            batch.seq_id[i][0] = 0
            batch.logits[i] = int(
                i == len(tokens)-1
            )

        rc = api.llama_decode(rt.ctx,batch)

        require(rc == 0,f"Decode failed: {rc}")

        api.llama_synchronize(rt.ctx)

        ptr = api.llama_get_logits_ith(
            rt.ctx,-1
        )

        require(bool(ptr),"Missing logits")

        return np.ctypeslib.as_array(
            ptr,shape=(rt.n_vocab,)
        ).copy()

    finally:
        api.llama_batch_free(batch)

records = []
tokens = []
reference_logits = []

try:

    with PythonModel(
        model_path,
        context=max(256,N+128),
        gpu_layers=1,
        batch=32,
        ubatch=32,
        max_tokens=N,
        seed=42
    ) as rt:

        unpatch()
        memory_guard("model loaded", 3*2**30 + N*16*2**20)

        prompt = rt.tokenize(
            rt.render(
                "Explain why the sky appears blue.",
                False
            )
        )

        rt.reset()
        if INDEPENDENT:
            # A bounded single-token prompt, followed by actual greedy generation.
            # Every input to the layer is replayed from the empty model state.
            prompt=[int(prompt[0])]
            tokens=[prompt[0]]
            started=time.perf_counter()
            for i in range(N):
                logits=decode(rt,[tokens[i]],i)
                reference_logits.append(logits.copy())
                if i+1<N: tokens.append(int(np.argmax(logits)))
            print("REFERENCE SECONDS",time.perf_counter()-started,flush=True)
            rt.reset()
            base_position=0
            checkpoint=None
        else:
            logits=decode(rt,prompt,0)
            size=int(api.llama_state_get_size(rt.ctx))
            checkpoint=(C.c_uint8*size)()
            written=int(api.llama_state_get_data(rt.ctx,checkpoint,size))
            require(0 < written <= size,"Checkpoint capture failed")
            started=time.perf_counter()
            for i in range(N):
                token=int(np.argmax(logits)); tokens.append(token)
                logits=decode(rt,[token],len(prompt)+i)
                reference_logits.append(logits.copy())
            print("REFERENCE GENERATION SECONDS",time.perf_counter()-started,flush=True)
            restored=int(api.llama_state_set_data(rt.ctx,checkpoint,written))
            require(restored==written,"Checkpoint restoration failed")
            api.llama_synchronize(rt.ctx)
            base_position=len(prompt)

        mode = "capture"

        print(
            "CAPTURING COMPLETE RECURRENT REGION",
            flush=True
        )

        for i,token in enumerate(tokens):

            if i % 16 == 0: memory_guard("capture", 3*2**30)
            current.clear()
            seen.clear()
            mixer_candidates.clear()

            logits = decode(
                rt,[token],base_position+i
            )

            require(not errors,str(errors))

            require(
                targets.issubset(current),
                f"Missing tensors: "
                f"{targets-set(current)}"
            )

            require(
                exact(logits,reference_logits[i]),
                "Instrumentation altered logits"
            )

            records.append({
                key:value.copy()
                for key,value in current.items()
            })

            print("CAPTURED TOKEN",i,flush=True)

        mode = "off"

        print("TOKENS:",tokens)

        print(
            "INSTRUMENTATION TRANSPARENCY: PASS"
        )

finally:
    unpatch()

required_weights = {
    "qkvz",
    "conv",
    "beta_alpha",
    "ssm_a",
    "dt_bias",
    "gamma",
    "out"
}

require(
    required_weights.issubset(weights),
    f"Missing weights: "
    f"{required_weights-set(weights)}"
)

require(
    "attn_epsilon" in contracts,
    "Attention normalization not captured"
)

print("CONTRACTS:",json.dumps(contracts,indent=2))

# Validate that the captured mixer output is the
# actual input to both upstream projections.

for i,r in enumerate(records):

    require(
        exact(
            r["hc_mixed-0"],
            r["qkvz_input"]
        ),
        f"QKVZ input mismatch at token {i}"
    )

    require(
        exact(
            r["hc_mixed-0"],
            r["beta_alpha_input"]
        ),
        f"Beta-alpha input mismatch at token {i}"
    )

    require(
        exact(
            r["final_output-0"],
            r["out_input"]
        ),
        f"Final projection input mismatch at {i}"
    )

    require(
        exact(
            r["cpu_attn_norm"],
            r["attn_norm"]
        ),
        f"CPU/CUDA transfer mismatch at {i}"
    )

    if i:

        require(
            exact(
                records[i-1]["new_state-0"],
                r["state_predelta-0"]
            ),
            f"Recurrent boundary mismatch at {i}"
        )

        require(
            exact(
                records[i-1]["conv_input"][:,1:].copy(),
                r["conv_state_at-0"]
                .reshape(CHANNELS,HISTORY)
                .copy()
            ),
            f"Convolution boundary mismatch at {i}"
        )

print("NATIVE BOUNDARY CONTROLS: PASS (norm transfer direct observation separately gated)")

prefix_inputs = np.stack([r["prefix_input"] for r in records])
mixer = np.stack([
    r["hc_mixed-0"] for r in records
])

initial_history = (
    records[0]["conv_state_at-0"]
    .reshape(CHANNELS,HISTORY)
    .copy()
)

initial_state = (
    records[0]["state_predelta-0"].copy()
)

reference_names = {
    "prefix_norm":"prefix_norm",
    "prefix_weighted":"prefix_weighted",
    "prefix_down":"prefix_down",
    "prefix_scaled":"prefix_scaled",
    "prefix_gate":"prefix_gate",
    "mixer":"hc_mixed-0",
    "qkvz":"linear_attn_qkvz-0",
    "conv_raw":"conv_output_raw-0",
    "conv_silu":"conv_output_silu-0",
    "q":"q_conv_predelta-0",
    "k":"k_conv_predelta-0",
    "v":"v_conv_predelta-0",
    "beta_alpha":"beta_alpha-0",
    "gate":"gate-0",
    "beta":"beta_sigmoid-0",
    "attention":"attn_output-0",
    "states":"new_state-0",
    "attn_norm":"cpu_attn_norm",
    "z":"z-0",
    "weighted_norm":"weighted_norm",
    "z_sigmoid":"z_sigmoid",
    "gated":"final_output-0",
    "out":"linear_attn_out-0",
    "first_inject":"first_inject",
    "first_combine":"first_combine",
    "second_inject":"second_inject",
    "tail_mixed":"tail_mixed",
    "ffn_result":"ffn_result",
    "block_output":"block_output"
}

memory_guard("reference stacking", 3*2**30 + N*3*2**20)
reference = {
    label:np.stack([
        r[source] for r in records
    ])
    for label,source in reference_names.items()
}

direct=all(bool(r["norm_transfer_direct"][0]) for r in records)
records.clear()
reference_logits.clear()
current.clear()
mixer_candidates.clear()
del checkpoint
cpu = dev_init(cpu_device,None)
cuda = dev_init(cuda_device,None)

require(bool(cpu),"CPU initialization failed")
require(bool(cuda),"CUDA initialization failed")
def check_stage(actual,expected,label):
    require(actual.shape==expected.shape, f"{label}: shape {actual.shape} != {expected.shape}")
    result=compare(actual,expected)
    print("BOUNDARY",label,json.dumps(result),flush=True)
    require(result["exact"],"FIRST DIVERGENCE: "+label)

# Do not silently accept a different model receipt.
require(model_path.name=="sha256-daea797ee6a0390bb39e5326cc8655400d2adaff038a9ef663991723546af1f5",
        "Unqualified model identity")
wm=WeightMap(model_path)
graphs=[]
try:
    # Rewrite existing attention weight sources to independently mapped GGUF bytes.
    for key,item in list(weights.items()):
        nm=item["name"]
        i=nm.find("blk.0.")
        require(i>=0,"Unknown captured weight name "+nm)
        mapped=wm.item(nm[i:])
        weights[key]=qualify_mapped_weight(key,mapped,item)
        print("GGUF/RUNTIME WEIGHT EXACT",key,flush=True)

    if INDEPENDENT:
        # Oracle metadata and weight bytes were checked above but are not candidate inputs.
        weights.clear(); weights.update(mapped_weights(wm,0))
    if INDEPENDENT:
        require(all(contracts.get(k)==v for k,v in LAYER_ZERO_PROFILE.items()),
                "Live configuration differs from pinned layer-zero profile")
        require("expert_scale" not in contracts,"Unexpected router scale")
        candidate_contracts=LAYER_ZERO_PROFILE
    else:
        candidate_contracts=contracts
    classes=make_graphs(binding,cpu,cuda,weights,candidate_contracts,layer=0)
    CompleteAttention=classes.CompleteAttention
    BlockTail=classes.BlockTail
    # Conservatively bound the additional working set before copying expert weights.
    tail_bytes=0
    for nm in wm.index:
        if nm.startswith("blk.0.ffn_") or nm.startswith("blk.0.hc_ffn_"):
            item=wm.item(nm)
            tail_bytes+=item["raw"].nbytes
    print("TAIL WEIGHT BYTES",tail_bytes,flush=True)
    memory_guard("connected graphs",3*2**30+2*tail_bytes)
    setup_start=time.perf_counter()
    tail=BlockTail(wm);graphs.append(tail)
    serial=CompleteAttention(1);graphs.append(serial)
    batched=CompleteAttention(N);graphs.append(batched)
    setup_seconds=time.perf_counter()-setup_start
    embedding_seconds=None
    if INDEPENDENT:
        require(not np.any(initial_history) and not np.any(initial_state),"Installed empty recurrent state is nonzero")
        emb=classes.Embedding(wm,N);graphs.append(emb)
        emb_start=time.perf_counter()
        candidate_input=emb.run(tokens)
        embedding_seconds=time.perf_counter()-emb_start
        check_stage(candidate_input,prefix_inputs,"GGUF token IDs -> HC residual")
        # Use locally initialized state, not even a copy of the reference.
        initial_history=np.zeros((CHANNELS,HISTORY),dtype=np.float32)
        initial_state=np.zeros(STATE_SIZE,dtype=np.float32)
    else:
        candidate_input=prefix_inputs
    att_keys=set(reference)-{"first_inject","first_combine","second_inject","tail_mixed","ffn_result","block_output"}
    tail_keys=("first_combine","second_inject","tail_mixed","ffn_result","block_output")
    serial_block=classes.RecurrentBlock(wm,1,tail=tail,attention=serial)
    batch_block=classes.RecurrentBlock(wm,N,tail=tail,attention=batched)
    expected_state=reference["states"][-1]
    expected_history=np.concatenate((initial_history,reference["qkvz"][:,:CHANNELS].T),axis=1)[:,-HISTORY:].copy()
    def connected(x,batched_mode,check):
        started=time.perf_counter()
        all_rows=[]
        history=initial_history.copy()
        state=initial_state.copy()
        if not check:
            if batched_mode:
                out,history,state=batch_block.run(x,history,state)
            else:
                for i in range(N):
                    out,history,state=serial_block.run(x[i:i+1],history,state)
                    all_rows.append(out)
                out=np.concatenate(all_rows)
            return out,time.perf_counter()-started,history,state
        if batched_mode:
            a,_=batched.run(x,history,state,audit=check)
        for i in range(N):
            if batched_mode:
                row={k:v[i:i+1] for k,v in a.items()}
            else:
                row,_=serial.run(x[i:i+1],history,state,audit=check)
                state=row["states"][0].copy()
                history=np.concatenate((history[:,1:],row["qkvz"][0,:CHANNELS].reshape(CHANNELS,1)),axis=1)
            if check:
                for k in sorted(att_keys): check_stage(row[k],reference[k][i:i+1],f"{i}:{k}")
            inj=row["prefix_scaled"][:,256:260].copy()
            if check: check_stage(inj,reference["first_inject"][i:i+1],f"{i}:first_inject")
            t=tail.run(x[i:i+1],row["out"],inj,audit=check)
            if check:
                for k in tail_keys: check_stage(t[k],reference[k][i:i+1],f"{i}:{k}")
            all_rows.append(t["block_output"].copy())
        return np.concatenate(all_rows),time.perf_counter()-started,None,None
    print("===== CONNECTED LAYER ZERO SERIAL =====",flush=True)
    sy,st,_,_=connected(candidate_input,False,True)
    print("===== CONNECTED LAYER ZERO AXIS2 =====",flush=True)
    by,bt,_,_=connected(candidate_input,True,True)
    check_stage(by,sy,"complete block serial vs axis2")
    if INDEPENDENT:
        mutated_tokens=tokens.copy();mutated_tokens[-1]=(mutated_tokens[-1]+1)%248320
        changed=emb.run(mutated_tokens)
    else:
        changed=candidate_input.copy();changed[-1]=0
    require(not exact(changed[-1],candidate_input[-1]),"Mutation did not change boundary")
    bad,_,_,_=connected(changed,True,False)
    require(exact(bad[:-1],by[:-1]),"Mutation altered earlier token")
    require(not exact(bad[-1],by[-1]),"Mutation not detected at block output")
    restored,_,history,state=connected(candidate_input,True,False)
    check_stage(history,expected_history,"candidate final conv history")
    check_stage(state,expected_state,"candidate final recurrent state")
    check_stage(restored,by,"restoration")
    print("BLOCK OUTPUT EXACT: PASS")
    print("BOUNDARY MUTATION AND RESTORATION: PASS")
    serial_samples=[];batch_samples=[]
    for i in range(REPEATS):
        a,st,ah,ast=connected(candidate_input,False,False)
        b,bt,bh,bst=connected(candidate_input,True,False)
        require(exact(a,sy) and exact(b,sy),"Warm output differs")
        require(exact(ah,expected_history) and exact(bh,expected_history) and
                exact(ast,expected_state) and exact(bst,expected_state),"Warm state differs")
        serial_samples.append(st);batch_samples.append(bt)
        print("WARM",i,"SERIAL",st,"BATCH",bt,flush=True)
    sm=statistics.median(serial_samples);bm=statistics.median(batch_samples)
    result=dict(count=N,serial_samples=serial_samples,batch_samples=batch_samples,
        serial_median=sm,batch_median=bm,speedup=sm/bm,independent_input=INDEPENDENT,
        arithmetic_exact=True,norm_transfer_direct=direct,graph_setup_seconds=setup_seconds,
        embedding_seconds=embedding_seconds,final_state_exact=True,mutation_detected=True,
        scope="layer zero, block only; no full-model verdict",model_file=str(model_path),
        full_model_hash_performed=False)
    print("BLOCK_RESULT",json.dumps(result),flush=True)
    if os.environ.get("NJ_BLOCK_RESULT"):
        Path(os.environ["NJ_BLOCK_RESULT"]).write_text(json.dumps(result,indent=2),encoding="utf-8")
    print("TIMINGS: instrumented diagnostic, not production economics")
    print("NORM TRANSFER INDEPENDENTLY OBSERVED:",direct)
    print("SCOPE: layer-zero only; token-shaped FFN; no full-model token detection; independent input/zero state when enabled")
    print("NJ_PYGRAPH04_BLOCK BLOCK_ARITHMETIC_PASS")
    print("FORMAL QUALIFICATION:", "PASS" if direct else "BLOCKED: norm transfer not independently observed")
finally:
    for graph in reversed(graphs): graph.close()
    backend_free(cuda);backend_free(cpu)
    weights.clear()
    # Mapping remains read-only. Process teardown releases any final view.
sys.exit(0 if direct else 2)
