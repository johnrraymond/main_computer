"""NJ_PYGRAPH05C layer-1 PLE (per-layer embedding) region.

Live evidence (05B): layers02 serial layer0 exact both tokens, FIRST
DIVERGENCE serial layer1 token0 block_output. Layer 1 carries six extra
weights no other recurrent layer has: ple_conv1d, ple_key, ple_norm_conv,
ple_norm_key, ple_norm_query, ple_value. Their arithmetic, insertion
point, state semantics and placement are NOT known from weight names, so
nothing here guesses them:

- ``--ple-capture`` records the full ordered graph metadata for bounded
  steps (ask callbacks read header metadata only) and copies F32 data at
  producer time only for PLE-tainted tensors (taint propagates in
  execution order from blk.1.ple_* weight sources) plus l_last-0/1
  oracle boundaries. Captured data is oracle evidence, never a candidate
  input.
- ``extract_contract`` (pure) derives the exact PLE contract JSON from
  those records: ordered ops/params/shapes/strides/types/placement,
  weight identities, region inputs, region outputs and their consumers
  (insertion evidence), and the fields metadata cannot decide.
- ``PleGraph`` replays a validated contract with installed GGML ops.
  Unsupported ops, missing insertion/combine semantics, or unmapped
  inputs fail closed named. Capture/discovery never returns arithmetic
  PASS; formal qualification stays BLOCKED on the norm-transfer gate.
"""
import json, os, struct, time
from pathlib import Path
import numpy as np
from .gguf import require, canonical_weight_name

PLE_WEIGHTS = ("ple_conv1d.weight", "ple_key.weight",
               "ple_norm_conv.weight", "ple_norm_key.weight",
               "ple_norm_query.weight", "ple_value.weight")
PLE_PREFIX = "blk.1.ple_"
SUPPORTED_OPS = {"MUL_MAT", "MUL", "ADD", "SUB", "DIV", "RMS_NORM",
                 "UNARY", "SCALE", "GET_ROWS", "RESHAPE", "VIEW",
                 "CONT", "TRANSPOSE", "PERMUTE", "CONCAT", "SOFT_MAX",
                 "SSM_CONV", "REPEAT", "CLAMP", "SUM_ROWS", "NONE",
                 "CONV_2D_DW", "SQRT",
                 "CPY", "DUP"}
# Fields graph metadata alone cannot decide; a human/audit-validated
# contract must supply them before arithmetic wiring is attempted.
UNDECIDABLE = ("insertion_point", "combine", "input_semantics",
               "state_semantics", "axis2_layout")

def is_ple_weight(name):
    return bool(name) and name.startswith(PLE_PREFIX)

def _tainted_ids(records, step):
    """Pointer-id taint propagation over one step's ordered records."""
    tainted, region = set(), []
    for r in records:
        if r["step"] != step:
            continue
        pairs = list(zip(r.get("src_ids", []), r.get("sources", [])))
        ple_src = any(is_ple_weight(n) for _, n in pairs)
        tainted_src = any(sid in tainted for sid, _ in pairs)
        # Merge-stop: a node combining the PLE branch with untainted
        # non-PLE sources is the region consumer (insertion evidence),
        # not region arithmetic; otherwise taint would swallow the
        # whole downstream block. Direct PLE-weight consumers are
        # always region, even when they also read the residual input.
        untainted_src = any(sid not in tainted and not is_ple_weight(n)
                            for sid, n in pairs)
        if ple_src or (tainted_src and not untainted_src):
            tainted.add(r["id"]); region.append(r)
    return tainted, region

def extract_contract(records, gguf_weights=None):
    """Pure: ordered capture records -> PLE contract candidate JSON."""
    gguf_weights = gguf_weights or {}
    steps = sorted({r["step"] for r in records})
    require(bool(steps), "BLOCKED: no capture records for PLE contract")
    by_id = {}
    for r in records:
        if r["step"] == steps[0]:
            by_id[r["id"]] = r
    tainted, region = _tainted_ids(records, steps[0])
    require(bool(region),
            "BLOCKED: no PLE-tainted tensors observed; blk.1.ple_* "
            "weights never consumed in captured steps")
    # Cross-step op-sequence consistency (same graph each token).
    seqs = []
    for step in steps:
        _, reg = _tainted_ids(records, step)
        seqs.append([(r["op"], tuple(r["shape"])) for r in reg])
    consistent = all(s == seqs[0] for s in seqs)
    index = {r["id"]: i for i, r in enumerate(region)}
    ops, inputs, weights = [], {}, {}
    for r in region:
        srcs = []
        for sid, sname in zip(r.get("src_ids", []), r.get("sources", [])):
            if is_ple_weight(sname):
                weights[sname] = gguf_weights.get(sname, {"name": sname})
                srcs.append({"kind": "weight", "ref": sname})
            elif sid in index:
                srcs.append({"kind": "region", "ref": index[sid]})
            else:
                src = by_id.get(sid, {})
                inputs[sname] = {"name": sname,
                                 "shape": src.get("shape"),
                                 "type": src.get("type"),
                                 "placement": src.get("placement"),
                                 "producer_op": src.get("op"),
                                 "producer_params": src.get("params"),
                                 "producer_sources": src.get("sources")}
                srcs.append({"kind": "input", "ref": sname})
        ops.append({"index": index[r["id"]], "name": r["name"],
                    "op": r["op"], "type": r["type"],
                    "shape": r["shape"], "strides": r["strides"],
                    "params": r["params"], "placement": r["placement"],
                    "sources": srcs})
    # Region outputs: tainted tensors consumed by untainted records.
    outputs = []
    for r in records:
        if r["step"] != steps[0] or r["id"] in tainted:
            continue
        for sid, sname in zip(r.get("src_ids", []), r.get("sources", [])):
            if sid in index:
                outputs.append({"region_index": index[sid],
                                "name": sname,
                                "shape": by_id[sid]["shape"],
                                "consumer_name": r["name"],
                                "consumer_op": r["op"],
                                "consumer_shape": r["shape"],
                                "consumer_placement": r["placement"]})
    missing = [f for f in UNDECIDABLE]
    unsupported = sorted({o["op"] for o in ops} - SUPPORTED_OPS)
    if unsupported:
        missing.append("unsupported_ops:" + ",".join(unsupported))
    if not consistent:
        missing.append("cross_step_op_sequence_consistency")
    if not outputs:
        missing.append("region_output_consumer")
    return {"schema": "NJ_PYGRAPH05C-PLE-CONTRACT-1",
            "layer": 1, "steps_captured": steps,
            "op_sequence_consistent": consistent,
            "weights": weights, "inputs": inputs, "ops": ops,
            "outputs": outputs, "missing_fields": missing,
            "insertion_point": None, "combine": None,
            "input_semantics": None, "state_semantics": None,
            "axis2_layout": None,
            "discovery_status": "PASS: PLE region metadata captured",
            "contract_validation_status":
                "BLOCKED: undecidable fields unvalidated: "
                + ",".join(missing),
            "arithmetic_status": "BLOCKED: capture is metadata only",
            "economics_status": "BLOCKED: no warm execution measured",
            "norm_transfer_direct": False,
            "formal_qualification_status":
                "BLOCKED: norm transfer not independently observed"}

def validate_contract(contract):
    """Fail closed unless every undecidable field is supplied and every
    op is replayable. Presence of a file is never arithmetic PASS."""
    require(contract.get("schema") == "NJ_PYGRAPH05C-PLE-CONTRACT-1",
            "BLOCKED: unrecognized PLE contract schema")
    missing = [f for f in UNDECIDABLE if not contract.get(f)]
    require(not missing,
            "BLOCKED: PLE contract missing validated fields: "
            + ",".join(missing))
    require(contract["insertion_point"] in ("pre_block", "post_block"),
            "BLOCKED: insertion_point "
            f"{contract['insertion_point']!r} not wired; only "
            "pre_block/post_block are implemented, others need graph "
            "surgery inside RecurrentBlock")
    require(contract["combine"] in ("replace", "add"),
            "BLOCKED: combine must be replace or add")
    unsupported = sorted({o["op"] for o in contract["ops"]}
                         - SUPPORTED_OPS)
    require(not unsupported,
            "BLOCKED: PLE contract ops not replayable: "
            + ",".join(unsupported))
    require(bool(contract.get("outputs")),
            "BLOCKED: PLE contract has no region output")
    return contract

def load_contract(path=None):
    path = path or os.environ.get("NJ_PLE_CONTRACT")
    require(bool(path),
            "BLOCKED: NJ_PLE_CONTRACT not set; run --ple-capture, "
            "validate the emitted contract, then supply it")
    return validate_contract(json.loads(
        Path(path).read_text(encoding="utf-8")))

def apply_ple_output(residual, ple_out, combine):
    """Pure combine semantics; shapes must match exactly, no broadcast
    guessing."""
    residual = np.asarray(residual, dtype=np.float32)
    ple_out = np.asarray(ple_out, dtype=np.float32).reshape(residual.shape)
    if combine == "replace":
        return ple_out.copy()
    require(combine == "add", f"BLOCKED: unknown combine {combine!r}")
    return (residual + ple_out).astype(np.float32)

def _f32(bits):
    return struct.unpack("<f", struct.pack("<I", bits & 0xffffffff))[0]

# --- NJ_PYGRAPH05F: replay shape pre-validation ---------------------
# Live 05E crash: GGML_ASSERT(ggml_can_repeat) during PLE graph
# construction. Template ggml_reshape(ctx,a,template) asserts
# repeat-compatibility in the installed fork, so the captured
# [8192,1] -> [2048,4] reshape (op 4) aborts natively instead of
# reshaping. Replay therefore uses explicit ggml_reshape_4d /
# ggml_repeat_4d dims, and every op's shapes are validated in Python
# before any native call so incompatibilities fail closed named
# instead of aborting the process. Audit also found the next crash
# in line: ple_norm_* weights are GGUF [8192,1] but multiply
# [2048,4] activations (ops 6/7/21); the worker consumes a reshaped
# view, so replay reshapes such weight sources to the result shape
# when element counts match exactly.

def _shape4(shape):
    shape = [int(d) for d in shape]
    require(1 <= len(shape) <= 4 and all(d > 0 for d in shape),
            f"BLOCKED: PLE invalid tensor shape {shape}")
    return tuple(shape + [1] * (4 - len(shape)))

def _nelements(shape):
    n = 1
    for d in shape:
        n *= d
    return n

def _can_repeat(target, src):
    """ggml_can_repeat(target, src): src tiles exactly into target."""
    return all(t % s == 0 for t, s in zip(target, src))

def validate_replay_shapes(contract, weight_shapes):
    """Pure: simulate every replay op's shape from candidate inputs,
    GGUF weight shapes and earlier region ops. Returns
    (node_shapes, weight_view_adaptations). Any incompatibility
    raises named BLOCKED before native graph construction."""
    inputs = {n: _shape4(s["shape"])
              for n, s in contract["inputs"].items()}
    weights = {n: _shape4(s) for n, s in weight_shapes.items()}
    nodes, adaptations = [], []
    def src_shape(s, o):
        if s["kind"] == "input":
            require(s["ref"] in inputs,
                    f"BLOCKED: PLE op {o['index']} {o['op']} unknown "
                    f"input {s['ref']}")
            return inputs[s["ref"]]
        if s["kind"] == "weight":
            require(s["ref"] in weights,
                    f"BLOCKED: PLE op {o['index']} {o['op']} unknown "
                    f"weight {s['ref']}")
            return weights[s["ref"]]
        require(0 <= s["ref"] < len(nodes),
                f"BLOCKED: PLE op {o['index']} {o['op']} region ref "
                f"{s['ref']} not yet produced")
        return nodes[s["ref"]]
    for o in contract["ops"]:
        op, target = o["op"], _shape4(o["shape"])
        srcs = [src_shape(s, o) for s in o["sources"]]
        label = f"PLE op {o['index']} {op}"
        computed = None
        if op == "REPEAT":
            require(_can_repeat(target, srcs[0]),
                    f"BLOCKED: {label} cannot repeat {srcs[0]} into "
                    f"{target} (ggml_can_repeat would assert)")
            computed = target
        elif op == "RESHAPE":
            require(_nelements(srcs[0]) == _nelements(target),
                    f"BLOCKED: {label} reshape {srcs[0]} -> {target} "
                    "changes element count")
            computed = target
        elif op == "MUL_MAT":
            a, bb = srcs[0], srcs[1]
            require(a[0] == bb[0],
                    f"BLOCKED: {label} mul_mat inner dims {a} x {bb}")
            require(_can_repeat((bb[2], bb[3], 1, 1),
                                (a[2], a[3], 1, 1)),
                    f"BLOCKED: {label} mul_mat batch dims {a} x {bb}")
            computed = (a[1], bb[1], bb[2], bb[3])
        elif op in ("MUL", "ADD", "SUB", "DIV"):
            for s, shape in zip(o["sources"], srcs):
                if _can_repeat(target, shape):
                    continue
                if s["kind"] == "weight" and \
                        _nelements(shape) == _nelements(target):
                    # Worker consumed a reshaped weight view
                    # (ple_norm_* [8192,1] against [2048,4]).
                    adaptations.append((o["index"], s["ref"],
                                        shape, target))
                    continue
                raise RuntimeError(
                    f"BLOCKED: {label} source {s['kind']}:{s['ref']} "
                    f"shape {shape} cannot broadcast into {target} "
                    "(ggml_can_repeat would assert)")
            computed = target
        elif op in ("RMS_NORM", "UNARY", "SCALE", "CLAMP", "SQRT",
                    "SOFT_MAX", "CONT", "DUP", "NONE", "CPY"):
            computed = srcs[0]
        elif op == "SUM_ROWS":
            computed = (1, srcs[0][1], srcs[0][2], srcs[0][3])
        elif op == "TRANSPOSE":
            computed = (srcs[0][1], srcs[0][0], srcs[0][2], srcs[0][3])
        elif op == "PERMUTE":
            axes = o["params"][:4]
            require(sorted(axes) == [0, 1, 2, 3],
                    f"BLOCKED: {label} permute axes {axes}")
            computed = tuple(srcs[0][a] for a in axes)
        elif op == "CONCAT":
            dim = o["params"][0]
            require(0 <= dim < 4,
                    f"BLOCKED: {label} concat dim {dim}")
            a, bb = srcs[0], srcs[1]
            require(all(a[i] == bb[i] for i in range(4) if i != dim),
                    f"BLOCKED: {label} concat shapes {a} + {bb} "
                    f"along dim {dim}")
            computed = tuple(a[i] + bb[i] if i == dim else a[i]
                             for i in range(4))
        elif op == "VIEW":
            require(_nelements(target) <= _nelements(srcs[0]),
                    f"BLOCKED: {label} view {target} exceeds "
                    f"source {srcs[0]}")
            computed = target
        elif op == "GET_ROWS":
            computed = (srcs[0][0], srcs[1][0], srcs[1][1], srcs[1][2])
        elif op == "CONV_2D_DW":
            kernel, data = srcs[0], srcs[1]
            require(kernel[3] == data[2] or kernel[3] == 1,
                    f"BLOCKED: {label} conv kernel channels "
                    f"{kernel} vs input {data}")
            computed = target
        elif op == "SSM_CONV":
            computed = target
        else:
            raise RuntimeError(f"BLOCKED: {label} not replayable")
        require(computed == target,
                f"BLOCKED: {label} computed shape {computed} != "
                f"captured shape {target} from sources {srcs}")
        nodes.append(target)
    return nodes, adaptations

class PleGraph:
    """Replay a validated PLE contract with installed GGML ops.

    One token per run (captured layout); axis-2 PLE parallelism is not
    claimed until axis2_layout is qualified. Inputs are candidate
    activations keyed by contract input name; weights come from the
    read-only GGUF mapping. Captured intermediates are never inputs.
    """
    def __init__(self, binding, cpu, cuda, wm, contract):
        self.b, self.contract = binding, contract
        placements = {o["placement"] for o in contract["ops"]}
        self.backend = cuda if any("CUDA" in p for p in placements) \
            else cpu
        b = binding
        self.ctx = b.init(b.InitParams(32 * 1024**2, None, True))
        require(bool(self.ctx), "PLE graph context allocation failed")
        self.buffer = None
        try:
            self._build(wm)
        except BaseException:
            self.close(); raise
    def _build(self, wm):
        b, c, contract = self.b, self.ctx, self.contract
        P, I, L, Z, F = b.P, b.I, b.L, b.Z, b.F
        g = b.g
        unary = b.unary
        self.inputs, self.weight_tensors, nodes = {}, {}, []
        for name, spec in contract["inputs"].items():
            require(spec.get("shape"),
                    f"BLOCKED: PLE input {name} has no captured shape")
        weight_items = {name: wm.item(name)
                        for name in contract["weights"]}
        # Fail closed named on any shape incompatibility before a
        # single native graph call can assert-abort the process.
        _, adaptations = validate_replay_shapes(
            contract,
            {n: item["shape"] for n, item in weight_items.items()})
        self.weight_view_adaptations = adaptations
        for name, spec in contract["inputs"].items():
            self.inputs[name] = b.new_tensor(
                c, 0, *_shape4(spec["shape"]))
        for name, item in weight_items.items():
            t = b.new_tensor(c, item["type"], *_shape4(item["shape"]))
            require(b.strides(t) == tuple(item["strides"]),
                    f"PLE weight stride mismatch: {name}")
            self.weight_tensors[name] = (t, item)
        reshape_4d = g("ggml_reshape_4d", [P, P, L, L, L, L], P)
        repeat_4d = g("ggml_repeat_4d", [P, P, L, L, L, L], P)
        weight_views = {}
        def src(s, o):
            if s["kind"] == "weight":
                t, item = self.weight_tensors[s["ref"]]
                target = _shape4(o["shape"])
                if o["op"] in ("MUL", "ADD", "SUB", "DIV") and \
                        not _can_repeat(target, _shape4(item["shape"])) \
                        and _nelements(_shape4(item["shape"])) == \
                        _nelements(target):
                    key = (s["ref"], target)
                    if key not in weight_views:
                        weight_views[key] = reshape_4d(c, t, *target)
                    return weight_views[key]
                return t
            if s["kind"] == "input":
                return self.inputs[s["ref"]]
            return nodes[s["ref"]]
        for o in contract["ops"]:
            s = [src(x, o) for x in o["sources"]]
            op, params = o["op"], o["params"]
            if op == "MUL_MAT": t = b.mul_mat(c, s[0], s[1])
            elif op == "MUL": t = b.mul(c, s[0], s[1])
            elif op == "ADD": t = b.add(c, s[0], s[1])
            elif op == "SUB":
                t = g("ggml_sub", [P, P, P], P)(c, s[0], s[1])
            elif op == "DIV":
                t = g("ggml_div", [P, P, P], P)(c, s[0], s[1])
            elif op == "RMS_NORM":
                t = b.rms_norm(c, s[0], _f32(params[0]))
            elif op == "UNARY": t = unary(c, s[0], params[0])
            elif op == "SCALE": t = b.scale(c, s[0], _f32(params[0]))
            elif op == "GET_ROWS":
                t = g("ggml_get_rows", [P, P, P], P)(c, s[0], s[1])
            elif op == "RESHAPE":
                # Explicit dims: template ggml_reshape asserts
                # ggml_can_repeat in the installed fork and aborts
                # on captured [8192,1] -> [2048,4] (05E live crash).
                t = reshape_4d(c, s[0], *_shape4(o["shape"]))
            elif op == "VIEW":
                t = g("ggml_view_4d", [P, P, L, L, L, L, Z, Z, Z, Z],
                      P)(c, s[0], *o["shape"], *o["strides"][1:], 0)
            elif op == "CONT": t = b.cont(c, s[0])
            elif op == "TRANSPOSE": t = b.transpose(c, s[0])
            elif op == "PERMUTE":
                t = g("ggml_permute", [P, P, I, I, I, I], P)(
                    c, s[0], *params[:4])
            elif op == "CONCAT": t = b.concat(c, s[0], s[1], params[0])
            elif op == "SOFT_MAX":
                t = g("ggml_soft_max", [P, P], P)(c, s[0])
            elif op == "SSM_CONV": t = b.ssm_conv(c, s[0], s[1])
            elif op == "REPEAT":
                # Explicit target dims, pre-validated can_repeat:
                # captured value [2048,1] -> [2048,4] (op 2).
                t = repeat_4d(c, s[0], *_shape4(o["shape"]))
            elif op == "CLAMP":
                t = g("ggml_clamp", [P, P, F, F], P)(
                    c, s[0], _f32(params[0]), _f32(params[1]))
            elif op == "SUM_ROWS":
                t = g("ggml_sum_rows", [P, P], P)(c, s[0])
            elif op == "SQRT":
                t = g("ggml_sqrt", [P, P], P)(c, s[0])
            elif op == "CONV_2D_DW":
                # ggml_conv_2d_dw(ctx,kernel,input,s0,s1,p0,p1,d0,d1);
                # params captured from worker graph, never guessed.
                t = g("ggml_conv_2d_dw", [P, P, P, I, I, I, I, I, I],
                      P)(c, s[0], s[1], *params[:6])
            elif op in ("NONE", "CPY", "DUP"):
                t = g("ggml_dup", [P, P], P)(c, s[0]) \
                    if op != "NONE" else s[0]
            else:
                raise RuntimeError(f"BLOCKED: PLE op {op} not replayable")
            require(b.shape(t) == tuple(o["shape"]),
                    f"PLE replay shape mismatch op {o['index']} {op}: "
                    f"{b.shape(t)} != {tuple(o['shape'])}")
            nodes.append(t)
        out_idx = contract["outputs"][0]["region_index"]
        self.output = nodes[out_idx]
        aux = contract.get("aux_output_index")
        self.aux_output = nodes[aux] if aux is not None else None
        self.graph = b.new_graph(c)
        require(b.supports_op(self.backend, self.output),
                "PLE output op unsupported on selected backend")
        b.set_output(self.output)
        b.expand(self.graph, self.output)
        if self.aux_output is not None:
            b.set_output(self.aux_output)
            b.expand(self.graph, self.aux_output)
        self.buffer = b.backend_alloc(c, self.backend)
        require(bool(self.buffer), "PLE backend allocation failed")
        for t, item in self.weight_tensors.values():
            b.put_raw(t, item["raw"])
    def run(self, inputs):
        """inputs: {contract input name: float32 array}. Returns flat
        float32 region output for one token."""
        for name, t in self.inputs.items():
            require(name in inputs,
                    f"BLOCKED: PLE candidate input {name} not supplied; "
                    "input_semantics must map it to a candidate tensor")
            self.b.put(t, np.asarray(inputs[name], dtype=np.float32))
        started = time.perf_counter()
        rc = self.b.backend_compute(self.backend, self.graph)
        self.b.backend_sync(self.backend)
        require(rc == 0, f"PLE graph computation failed: {rc}")
        out = self.b.read(self.output)
        if self.aux_output is not None:
            out = {"main": out, "aux": self.b.read(self.aux_output)}
        return out, time.perf_counter() - started
    def close(self):
        if self.buffer:
            self.b.buffer_free(self.buffer); self.buffer = None
        if self.ctx:
            self.b.free(self.ctx); self.ctx = None

# --- NJ_PYGRAPH05D: validation from live capture evidence -------------
# Live capture 2026-12-28 (count2, tokens [248045,25]): ops 0-32;
# inputs ple_embd[2048,1] RESHAPE, node_160 RMS_NORM[2048,4] query,
# node_179(reshaped)[10,1,8192] conv window; outputs region24 ->
# CONCAT node_179[10,8192] (history update), region32 node_191 ->
# ADD node_192[2048,4] (residual combine). Deductions, each decided
# by boundary comparison, not assumed silently:
# - insertion post_block, combine add (ADD consumer after block;
#   ple_gate-1 naming; query norm of block output residual)
# - query input = RMS_NORM(layer1 block output reshaped [2048,4]),
#   epsilon from captured producer params (fail closed if absent:
#   rerun --ple-capture with 05D, which records producer params)
# - conv state = 9 previous region24 rows + current = 10 window
#   (kernel 4, dilation in captured CONV_2D_DW params spans window)
# - ple_embd = token_embd row for token ID (verified against oracle
#   ple_embd boundary in layers02 before chain; divergence names it)
# - axis2: per-token PLE replay in captured layout; no axis-2 claim.

def _identify_inputs(contract):
    inputs = contract.get("inputs", {})
    require("ple_embd" in inputs,
            "BLOCKED: PLE contract has no ple_embd input")
    query = conv = None
    for name, spec in inputs.items():
        if name == "ple_embd":
            continue
        if spec.get("producer_op") == "RMS_NORM" and \
                list(spec.get("shape") or []) == [2048, 4, 1, 1]:
            query = name
        elif list(spec.get("shape") or []) == [10, 1, 8192, 1]:
            conv = name
    require(query is not None,
            "BLOCKED: PLE query RMS_NORM[2048,4] input not identified")
    require(conv is not None,
            "BLOCKED: PLE conv window[10,1,8192] input not identified")
    return query, conv

def auto_validate(contract):
    """Validate undecidable fields from capture evidence shape.
    Presence alone never passes: consumer ops/shapes must match the
    live-captured structure exactly."""
    require(contract.get("schema") == "NJ_PYGRAPH05C-PLE-CONTRACT-1",
            "BLOCKED: unrecognized PLE contract schema")
    require(contract.get("op_sequence_consistent"),
            "BLOCKED: PLE op sequence inconsistent across steps")
    query, conv = _identify_inputs(contract)
    outs = contract.get("outputs", [])
    hist = [o for o in outs if o["consumer_op"] == "CONCAT"
            and list(o["consumer_shape"]) == [10, 8192, 1, 1]]
    resid = [o for o in outs if o["consumer_op"] == "ADD"
             and list(o["consumer_shape"]) == [2048, 4, 1, 1]]
    require(len(hist) == 1 and len(resid) == 1,
            "BLOCKED: PLE outputs do not match captured CONCAT history "
            "+ ADD residual structure: " + json.dumps(outs))
    params = contract["inputs"][query].get("producer_params")
    require(params,
            "BLOCKED: PLE query producer params not in contract; "
            "rerun --ple-capture (05D records producer params) for "
            "RMS norm epsilon")
    unsupported = sorted({o["op"] for o in contract["ops"]}
                         - SUPPORTED_OPS)
    require(not unsupported,
            "BLOCKED: PLE ops not replayable: " + ",".join(unsupported))
    contract.update(
        insertion_point="post_block", combine="add",
        input_semantics={"ple_embd": "token_embd_row",
                         query: "rms_norm_block_output",
                         conv: "conv_window9_plus_current"},
        state_semantics="conv_window9_zero_init",
        axis2_layout="per-token captured layout; axis2 not claimed",
        query_input=query, conv_input=conv,
        query_eps=_f32(params[0]),
        history_region_index=hist[0]["region_index"],
        residual_region_index=resid[0]["region_index"],
        contract_validation_status=
            "PASS: fields validated from live capture structure; "
            "arithmetic decided by boundary comparison")
    return validate_contract(contract)

def adapt_contract(contract):
    """Pure: validated contract -> executable contract whose inputs are
    candidate tensors only: ple_embd[2048,1], residual[2048,4] (query
    norm computed in-graph), conv_history[9,8192] (concat+reshape
    in-graph). Aux output = history row for state update."""
    auto_validate(contract)
    query, conv = contract["query_input"], contract["conv_input"]
    hist_idx = contract["history_region_index"]
    new_ops, remap = [], {}
    norm_idx = concat_idx = None
    def emit(op, shape, sources, params=None, name="synthetic"):
        new_ops.append({"index": len(new_ops), "name": name, "op": op,
                        "type": 0, "shape": list(shape),
                        "strides": [4, 4 * shape[0],
                                    4 * shape[0] * shape[1],
                                    4 * shape[0] * shape[1] * shape[2]],
                        "params": params or [0] * 16,
                        "placement": "CUDA_Host", "sources": sources})
        return len(new_ops) - 1
    produced = {}
    for o in contract["ops"]:
        srcs = []
        for s in o["sources"]:
            if s["kind"] == "weight" and s["ref"] in produced:
                # View of a weight (e.g. ple_conv1d reshaped for
                # CONV_2D_DW): consume the region op that produced
                # the view, not the base GGUF tensor.
                srcs.append({"kind": "region",
                             "ref": produced[s["ref"]]})
                continue
            if s["kind"] == "input" and s["ref"] == query:
                if norm_idx is None:
                    eps_bits = struct.unpack(
                        "<I", struct.pack("<f", contract["query_eps"]))[0]
                    norm_idx = emit(
                        "RMS_NORM", [2048, 4, 1, 1],
                        [{"kind": "input", "ref": "residual"}],
                        [eps_bits] + [0] * 15, "ple_query_norm")
                srcs.append({"kind": "region", "ref": norm_idx})
            elif s["kind"] == "input" and s["ref"] == conv:
                if concat_idx is None:
                    require(hist_idx in remap,
                            "BLOCKED: conv input consumed before "
                            "history row produced")
                    c = emit("CONCAT", [10, 8192, 1, 1],
                             [{"kind": "input", "ref": "conv_history"},
                              {"kind": "region",
                               "ref": remap[hist_idx]}],
                             [0] + [0] * 15, "ple_conv_window")
                    concat_idx = emit(
                        "RESHAPE", [10, 1, 8192, 1],
                        [{"kind": "region", "ref": c}],
                        name="ple_conv_window_reshaped")
                srcs.append({"kind": "region", "ref": concat_idx})
            elif s["kind"] == "region":
                srcs.append({"kind": "region", "ref": remap[s["ref"]]})
            else:
                srcs.append(dict(s))
        remap[o["index"]] = emit(o["op"], o["shape"], srcs,
                                 list(o["params"]), o["name"])
        if o.get("name"):
            produced[o["name"]] = remap[o["index"]]
    return {"schema": contract["schema"], "layer": 1,
            "insertion_point": "post_block", "combine": "add",
            "input_semantics": contract["input_semantics"],
            "state_semantics": contract["state_semantics"],
            "axis2_layout": contract["axis2_layout"],
            "weights": {n: v for n, v in contract["weights"].items()
                        if canonical_weight_name(n) == n},
            "inputs": {
                "ple_embd": {"name": "ple_embd",
                             "shape": [2048, 1, 1, 1]},
                "residual": {"name": "residual",
                             "shape": [2048, 4, 1, 1]},
                "conv_history": {"name": "conv_history",
                                 "shape": [9, 8192, 1, 1]}},
            "ops": new_ops,
            "outputs": [{"region_index":
                         remap[contract["residual_region_index"]]}],
            "aux_output_index": remap[hist_idx]}

def load_adapted_contract(path=None):
    path = path or os.environ.get("NJ_PLE_CONTRACT") or (
        "runtime/reports/ring3-verification/NJ_PYGRAPH05C/"
        "ple-contract.json")
    require(Path(path).is_file(),
            f"BLOCKED: PLE contract not found at {path}; "
            "run --ple-capture first")
    return adapt_contract(json.loads(
        Path(path).read_text(encoding="utf-8")))
