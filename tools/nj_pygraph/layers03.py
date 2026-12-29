"""NJ_PYGRAPH05: connected layers 0-3, Python-first.

Recurrent layers 0-2 reuse the qualified layer-zero graph classes
parameterized by layer index with GGUF weight resolution and independent
conv/recurrent state per layer. Layer 3 conventional attention requires a
capture-derived profile contract (RoPE parameters, head geometry, indexer
selection, KV layout, backend placement); discovery enumerates blk.3 GGUF
weights and fails closed naming every missing contract field rather than
guessing. No captured worker intermediates are candidate inputs. No serial
fallback: axis-2 failure is a failure. Norm-transfer gate preserved.
"""
import json, os, time
import numpy as np
from .gguf import require
from .recurrent import mapped_weights, LAYER_ZERO_PROFILE

RECURRENT_LAYERS = (0, 1, 2)
ATTENTION_LAYER = 3

# Contract fields that must be established by capture before layer-3
# arithmetic may be claimed. Absence is BLOCKED, never defaulted.
ATTENTION_CONTRACT_FIELDS = (
    "q_heads", "kv_heads", "head_dim", "rope_theta", "rope_dims",
    "rope_mode", "q_norm_eps", "k_norm_eps", "attn_scale",
    "indexer_top_k", "indexer_pool", "kv_type", "placement",
    "prefix_eps", "prefix_scale", "mixer_scale", "expert_count",
)

def discover_layer_weights(index, layer):
    """Enumerate GGUF weights for a layer from the index mapping."""
    prefix = f"blk.{layer}."
    return {k[len(prefix):]: v for k, v in sorted(index.items())
            if k.startswith(prefix)}

def classify_layer(weights):
    if any(k.startswith("ssm_") or "attn_qkv_gate" in k for k in weights):
        return "recurrent"
    if any("attn_q" in k or "attn_k" in k for k in weights):
        return "conventional_attention"
    return "unknown"

def missing_contract(contract):
    contract = contract or {}
    return [f for f in ATTENTION_CONTRACT_FIELDS if f not in contract]

class KVCache:
    """Independent KV state; append-only, causal by construction."""
    def __init__(self, kv_heads, head_dim, capacity):
        require(kv_heads > 0 and head_dim > 0 and capacity > 0, "KV geometry")
        self.k = np.zeros((capacity, kv_heads, head_dim), dtype=np.float32)
        self.v = np.zeros_like(self.k)
        self.n = 0
        self.capacity = capacity
    def append(self, k, v):
        k = np.asarray(k, dtype=np.float32); v = np.asarray(v, dtype=np.float32)
        require(k.shape == v.shape and k.ndim == 3, "KV append shape")
        require(self.n + k.shape[0] <= self.capacity, "KV capacity exceeded")
        self.k[self.n:self.n + k.shape[0]] = k
        self.v[self.n:self.n + k.shape[0]] = v
        self.n += k.shape[0]
        return self.k[:self.n], self.v[:self.n]
    def reset(self):
        self.k[:] = 0; self.v[:] = 0; self.n = 0

def causal_mask(n_query, n_key, offset=0):
    """True where attention is allowed; query i sees keys <= offset+i."""
    q = np.arange(n_query)[:, None] + offset
    k = np.arange(n_key)[None, :]
    return k <= q

def rope_rotate(x, positions, theta, dims):
    """Reference RoPE rotation (pairwise), float32, for contract tests.
    Production arithmetic must go through installed GGML ggml_rope ops;
    this reference exists so profile discovery can be discriminated."""
    x = np.asarray(x, dtype=np.float32).copy()
    require(dims % 2 == 0 and dims <= x.shape[-1], "RoPE dims")
    half = dims // 2
    freqs = theta ** (-np.arange(half, dtype=np.float64) / half)
    ang = np.outer(np.asarray(positions, dtype=np.float64), freqs)
    cos = np.cos(ang).astype(np.float32); sin = np.sin(ang).astype(np.float32)
    a = x[..., :half].copy(); b = x[..., half:dims].copy()
    # positions index the token axis (axis 0)
    c = cos.reshape((len(positions),) + (1,) * (x.ndim - 2) + (half,))
    s = sin.reshape((len(positions),) + (1,) * (x.ndim - 2) + (half,))
    x[..., :half] = a * c - b * s
    x[..., half:dims] = a * s + b * c
    return x

class LayerState:
    """Independent conv history + recurrent state for one layer."""
    def __init__(self, channels, history, state_size):
        self.history = np.zeros((channels, history), dtype=np.float32)
        self.state = np.zeros(state_size, dtype=np.float32)
    def reset(self):
        self.history[:] = 0; self.state[:] = 0

def connected_recurrent(blocks, x, states):
    """Run recurrent blocks in sequence; each owns its state.
    blocks: list of callables (x, history, state) -> (out, history, state).
    Returns (out, per-layer outputs). Mutation locality is the caller's
    discriminative control: corrupting token i must not change outputs
    before i in serial mode."""
    require(len(blocks) == len(states), "block/state count")
    outs = []
    for block, st in zip(blocks, states):
        x, st.history, st.state = block(x, st.history, st.state)
        outs.append(x)
    return x, outs

def exact(a, b):
    a = np.asarray(a); b = np.asarray(b)
    return a.shape == b.shape and bool(np.array_equal(
        a.view(np.uint32) if a.dtype == np.float32 else a,
        b.view(np.uint32) if b.dtype == np.float32 else b))

def mutation_locality(run_serial, x, index):
    """Corrupt token `index`; outputs before it must be bit-identical,
    output at/after it must differ somewhere (discriminative oracle)."""
    base = run_serial(x.copy())
    y = x.copy(); y[index] = y[index] + np.float32(1.0)
    mut = run_serial(y)
    require(exact(base[:index], mut[:index]),
            "mutation leaked before corrupted token")
    require(not exact(base[index:], mut[index:]),
            "mutation had no effect: oracle does not discriminate")
    require(exact(base, run_serial(x.copy())), "restoration not exact")
    return True

def profile_discovery(weight_map, contract=None):
    """Enumerate layers 0-3, classify, and report missing contracts."""
    report = {"layers": {}, "discovery_status": "PASS",
              "contract_validation_status": "BLOCKED",
              "arithmetic_status": "BLOCKED: no attention arithmetic executed",
              "economics_status": "BLOCKED: no warm execution measured",
              "formal_qualification_status": "BLOCKED"}
    # Discovery never yields arithmetic PASS; contract presence alone
    # validates fields only and never returns success from main().
    for layer in RECURRENT_LAYERS + (ATTENTION_LAYER,):
        w = discover_layer_weights(weight_map.index, layer)
        kind = classify_layer(w)
        entry = {"kind": kind, "weights": sorted(w)}
        if layer in RECURRENT_LAYERS:
            require(kind == "recurrent",
                    f"layer {layer} expected recurrent, found {kind}")
            # GGUF resolution must succeed for every recurrent weight name.
            mapped_weights(weight_map, layer)
            entry["weights_resolved"] = True
            entry["profile"] = ("qualified layer-zero profile"
                                if layer == 0 else
                                "layer-zero profile assumed, unqualified")
        else:
            entry["missing_contract"] = missing_contract(contract)
            if not entry["missing_contract"]:
                report["contract_validation_status"] = (
                    "FIELDS_PRESENT_UNVALIDATED: values not checked "
                    "against capture; arithmetic not executed")
        report["layers"][str(layer)] = entry
    return report

def main():
    """Live entry: discovery against pinned model; fail closed."""
    from pathlib import Path
    from .gguf import WeightMap
    model = Path(os.environ.get(
        "NJ_MODEL",
        str(Path.home() / ".ollama/models/blobs/"
            "sha256-daea797ee6a0390bb39e5326cc8655400d2adaff038a9ef663991723546af1f5")))
    require(model.is_file(), f"model not found: {model}")
    setup = time.perf_counter()
    wm = WeightMap(model)
    contract = None
    cpath = os.environ.get("NJ_LAYER3_CONTRACT")
    if cpath:
        contract = json.loads(Path(cpath).read_text(encoding="utf-8"))
    report = profile_discovery(wm, contract)
    report["setup_seconds"] = time.perf_counter() - setup
    report["norm_transfer_direct"] = False
    missing = report["layers"]["3"]["missing_contract"]
    report["formal_qualification_status"] = (
        "BLOCKED: layer-3 attention contract incomplete: " + ",".join(missing)
        if missing else
        "BLOCKED: contract fields present but unvalidated; layer-3 "
        "arithmetic not implemented/executed; norm transfer not "
        "independently observed")
    report["live_wiring_status"] = (
        "BLOCKED: layers 0-2 live GGML instances not wired in entry point; "
        "missing: per-layer worker boundary capture (block_smoke is a "
        "layer-zero script, not a reusable capture API), layer1/2 profile "
        "qualification, connected serial/axis2 comparison harness")
    report["layer3_capture_status"] = (
        "BLOCKED: run --layer3-capture to extract graph metadata; "
        "no captured intermediates are candidate inputs")
    for layer, e in report["layers"].items():
        print(f"LAYER {layer} {e['kind']} weights={len(e['weights'])}",
              flush=True)
    print("NJ_PYGRAPH05 discovery", report["discovery_status"],
          "contract", report["contract_validation_status"],
          "arithmetic", report["arithmetic_status"], flush=True)
    print(json.dumps(report, indent=2), flush=True)
    # Never 0 without executed arithmetic qualification.
    return 2

if __name__ == "__main__":
    raise SystemExit(main())
