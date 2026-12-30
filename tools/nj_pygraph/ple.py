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
            require(int(o.get("view_offs", 0)) >= 0,
                    f"BLOCKED: {label} negative view_offs")
            require(_nelements(target) <= _nelements(srcs[0]),
                    f"BLOCKED: {label} view {target} exceeds "
                    f"source {srcs[0]}")
            computed = target
        elif op == "GET_ROWS":
            # Row-gather packing preserves the captured output shape:
            # the packed weight carries the full row (e.g.
            # per_layer_token_embd [128,16] for one token, ids [0]),
            # so dim1 derives from weight dims x id count.  A plain
            # [128,1] packed row with 16 ids derives the same shape.
            computed = (srcs[0][0], srcs[0][1] * srcs[1][0],
                        srcs[1][1], srcs[1][2])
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

def _fmaf():
    """C fmaf, vectorized. Twiddle-proven accumulation for PLE conv."""
    import ctypes, sys
    lib = ctypes.CDLL("ucrtbase.dll" if sys.platform == "win32"
                      else "libm.so.6")
    lib.fmaf.argtypes = [ctypes.c_float] * 3
    lib.fmaf.restype = ctypes.c_float
    return np.vectorize(
        lambda a, b, c: lib.fmaf(float(a), float(b), float(c)),
        otypes=[np.float32])

def manual_ple_conv(window_flat, weight_f32):
    """NJ_PYGRAPH05U: exact PLE depthwise conv. window [8192,10],
    taps [0,3,6,9], weight [8192,4] f16->f32, FMA seq 0,1,2,3.
    Proven exact vs node_185 all 8 steps incl. filled window."""
    win = np.asarray(window_flat, np.float32).reshape(8192, 10)
    x = win[:, [0, 3, 6, 9]]
    w = np.asarray(weight_f32, np.float32).reshape(8192, 4)
    fmaf = _fmaf()
    acc = np.zeros(8192, np.float32)
    for k in range(4):
        acc = fmaf(w[:, k], x[:, k], acc)
    return acc

def manual_ple_conv_grouped(aux, weight_f32):
    """NJ_PYGRAPH05AC: grouped exact PLE depthwise conv.

    aux: (count, 8192) history rows for every token in the chunk,
    zero history before token 0. weight_f32: (8192, 4) f16->f32.
    Token i taps aux[i-9], aux[i-6], aux[i-3], aux[i] (zero outside
    the chunk), accumulated per tap in float64 and rounded to
    float32 after each tap. Twiddle-proven bit-exact vs the serial
    per-token FMA conv at count128 (0 differing words of 1,048,576
    in aux/ple_out/combined); a GGML f32 mul-add accumulation was
    inexact (max_abs 5.96e-08) and must not be substituted.
    """
    aux = np.asarray(aux, np.float32)
    require(aux.ndim == 2 and aux.shape[1] == 8192
            and aux.shape[0] >= 1,
            f"BLOCKED: grouped PLE conv aux shape {aux.shape} "
            "!= (count, 8192)")
    w = np.asarray(weight_f32, np.float32)
    require(w.shape == (8192, 4),
            f"BLOCKED: grouped PLE conv weight shape {w.shape} "
            "!= (8192, 4)")
    count = aux.shape[0]
    ext = np.concatenate((np.zeros((9, 8192), np.float32), aux),
                         axis=0)
    acc = np.zeros((count, 8192), np.float32)
    for k in range(4):
        tap = ext[3 * k:3 * k + count]
        acc = (w[:, k].astype(np.float64)
               * tap.astype(np.float64)
               + acc.astype(np.float64)).astype(np.float32)
    return acc

def grouped_ple_shape(op, count):
    """NJ_PYGRAPH05AC pure: captured per-token op shape -> grouped
    axis-2 shape, token axis moved to GGML dim2. Fail closed on a
    bad count or a captured shape that already carries a dim2/dim3
    extent (grouping it would silently change semantics)."""
    require(isinstance(count, int) and not isinstance(count, bool)
            and 2 <= count <= 256,
            f"BLOCKED: grouped PLE count {count!r} not in 2..256")
    if op["op"] == "CONV_2D_DW":
        # Placeholder fed by manual_ple_conv_grouped, as in the
        # serial manual-conv two-pass shape.
        return (8192, 1, count, 1)
    d = _shape4(op["shape"])
    require(d[2] == 1 and d[3] == 1,
            f"BLOCKED: grouped PLE op {op['index']} {op['op']} "
            f"captured shape {d} already has dim2/dim3 extent")
    return (d[0], d[1], count, 1)

def conv_window_region(contract, conv_op):
    """NJ_PYGRAPH05V: live contract conv sources are BOTH regions:
    weight RESHAPE (op26, src weight ple_conv1d) and window RESHAPE
    (op28, src CONCAT op27 ple_conv_window). Trace each region back
    through single-source view ops; window is the one reaching a
    CONCAT (or conv_history input), weight reaches a weight leaf.
    Returns window region index (the CONCAT itself when traced)."""
    ops = contract["ops"]
    def trace(idx):
        seen = set()
        while idx not in seen:
            seen.add(idx)
            o = ops[idx]
            if o["op"] == "CONCAT":
                return ("concat", idx)
            srcs = o["sources"]
            if len(srcs) == 1 and o["op"] in (
                    "RESHAPE", "VIEW", "TRANSPOSE", "CONT", "DUP",
                    "NONE"):
                s = srcs[0]
                if s["kind"] == "weight":
                    return ("weight", s["ref"])
                if s["kind"] == "input":
                    return ("input", s["ref"])
                idx = s["ref"]; continue
            return ("op", idx)
        return ("cycle", idx)
    windows = []
    for s in conv_op["sources"]:
        if s["kind"] == "weight":
            continue
        if s["kind"] == "input":
            windows.append(s); continue
        kind, ref = trace(s["ref"])
        if kind in ("concat", "input"):
            windows.append({"kind": "region", "ref": ref})
    require(len(windows) == 1,
            "BLOCKED: conv window source not single region: "
            f"{conv_op['sources']}")
    return windows[0]["ref"]

class PleGraph:
    """Replay a validated PLE contract with installed GGML ops.

    One token per run (captured layout); this serial path remains the
    independent reference. Axis-2 grouped PLE lives in
    GroupedPleGraph (05AC, twiddle-proven exact at count128; other
    counts decided by live chain runs). Inputs are candidate
    activations keyed by contract input name; weights come from the
    read-only GGUF mapping. Captured intermediates are never inputs.
    """
    def __init__(self, binding, cpu, cuda, wm, contract):
        self.b, self.contract = binding, contract
        placements = {o["placement"] for o in contract["ops"]}
        # NJ_PYGRAPH05U twiddle-proven: captured placement CUDA_Host is
        # host execution; gate/gated exact on CPU, inexact on CUDA.
        self.backend = cuda if any(p.startswith("CUDA0")
                                   for p in placements) else cpu
        self.manual_conv = None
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
        # NJ_PYGRAPH05G: GET_ROWS embedding weights are row-gathered:
        # only the requested token's row is packed (vocab-sized weight
        # never copied), ids input is then [0] and run(token_id=...)
        # selects the row. See trace_derivation.
        self.row_gather = dict(contract.get("row_gather_weights") or {})
        for name in self.row_gather:
            require(name in weight_items,
                    f"BLOCKED: row-gather weight {name} not in contract")
        # Fail closed named on any shape incompatibility before a
        # single native graph call can assert-abort the process.
        # Full-row packing: a gathered row may span several weight
        # rows (per_layer_token_embd: captured GET_ROWS output
        # [128,16], weight row width 128).  Pack exactly the
        # captured output shape so replay preserves it; packing
        # [128,1] made the validator compute [128,1] (05I live).
        self.gather_shape = {}
        for o in contract["ops"]:
            if o["op"] == "GET_ROWS":
                for src_ in o["sources"]:
                    if src_["kind"] == "weight" and \
                            src_["ref"] in self.row_gather:
                        self.gather_shape[src_["ref"]] = \
                            _shape4(o["shape"])
        def packed_shape(name, item):
            sh = _shape4(item["shape"])
            if name not in self.row_gather:
                return sh
            target = self.gather_shape.get(name)
            require(target is not None and (target[0] == sh[0]
                    or sh[0] == _nelements(target)),
                    f"BLOCKED: row-gather {name} has no captured "
                    f"GET_ROWS output shape matching row width {sh[0]}")
            return target
        _, adaptations = validate_replay_shapes(
            contract,
            {n: packed_shape(n, item)
             for n, item in weight_items.items()})
        self.weight_view_adaptations = adaptations
        for name, spec in contract["inputs"].items():
            self.inputs[name] = b.new_tensor(
                c, int(spec.get("type", 0)), *_shape4(spec["shape"]))
        for name, item in weight_items.items():
            t = b.new_tensor(c, item["type"], *packed_shape(name, item))
            if name not in self.row_gather:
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
                ids = s[1]
                wsrc = [x for x in o["sources"]
                        if x["kind"] == "weight"
                        and x["ref"] in self.row_gather]
                if wsrc and _shape4(o["shape"])[1] > 1:
                    # Packed tensor holds the full multi-row row;
                    # select every packed row in order.  The
                    # contract token_ids input ([0]) remains the
                    # candidate input; token selection happens by
                    # which rows run() packs.
                    nrows = _shape4(o["shape"])[1]
                    ids = b.new_tensor(c, 26, nrows, 1, 1, 1)
                    self._gather_ids = getattr(self, "_gather_ids", [])
                    self._gather_ids.append((ids, nrows))
                t = g("ggml_get_rows", [P, P, P], P)(c, s[0], ids)
            elif op == "RESHAPE":
                # Explicit dims: template ggml_reshape asserts
                # ggml_can_repeat in the installed fork and aborts
                # on captured [8192,1] -> [2048,4] (05E live crash).
                t = reshape_4d(c, s[0], *_shape4(o["shape"]))
            elif op == "VIEW":
                # Captured view offset (layer slice into per-layer
                # embedding row); 0 only for contracts predating
                # view_offs capture.
                t = g("ggml_view_4d", [P, P, L, L, L, L, Z, Z, Z, Z],
                      P)(c, s[0], *o["shape"], *o["strides"][1:],
                         int(o.get("view_offs", 0)))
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
                # NJ_PYGRAPH05U twiddle-proven: GGML conv inexact on
                # both CPU and CUDA vs oracle despite exact window;
                # manual FMA seq taps window[0,3,6,9], weight f16
                # reshape(8192,4), exact all 8 filled steps. Node is
                # a placeholder filled by run() between two computes.
                t = b.new_tensor(c, 0, *_shape4(o["shape"]))
                wname = [x["ref"] for x in o["sources"]
                         if x["kind"] == "weight"]
                # weight may arrive via reshaped region; find ple_conv1d
                raw = None
                for n, (wt, item) in self.weight_tensors.items():
                    if n.endswith("ple_conv1d.weight"):
                        raw = item["raw"]
                require(raw is not None,
                        "BLOCKED: ple_conv1d weight not in contract")
                self.manual_conv = {
                    "placeholder": t,
                    "window_index": conv_window_region(contract, o),
                    "weight_f16": np.frombuffer(
                        raw.tobytes(), dtype=np.float16).reshape(
                            8192, 4).astype(np.float32)}
                self._conv_placeholder = t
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
        if self.manual_conv is not None:
            self.manual_conv["window"] = nodes[
                self.manual_conv["window_index"]]
            b.set_output(self.manual_conv["window"])
            b.expand(self.graph, self.manual_conv["window"])
        self.buffer = b.backend_alloc(c, self.backend)
        require(bool(self.buffer), "PLE backend allocation failed")
        for name, (t, item) in self.weight_tensors.items():
            if name not in self.row_gather:
                b.put_raw(t, item["raw"])
        for ids, nrows in getattr(self, "_gather_ids", []):
            b.put_raw(ids, np.arange(nrows, dtype=np.int32))
    def run(self, inputs, token_id=None, token_history=None):
        """inputs: {contract input name: float32 array}. Returns flat
        float32 region output for one token."""
        for name, t in self.inputs.items():
            require(name in inputs,
                    f"BLOCKED: PLE candidate input {name} not supplied; "
                    "input_semantics must map it to a candidate tensor")
            if int(self.contract["inputs"][name].get("type", 0)) == 26:
                self.b.put_raw(t, np.asarray(inputs[name],
                                             dtype=np.int32))
            else:
                self.b.put(t, np.asarray(inputs[name], dtype=np.float32))
        for name in self.row_gather:
            t, item = self.weight_tensors[name]
            shape = _shape4(item["shape"])
            target = self.gather_shape[name]
            rows = _nelements(target) // shape[0]
            require(rows >= 1 and shape[1] % rows == 0,
                    f"BLOCKED: row-gather {name} weight rows "
                    f"{shape[1]} not divisible by packed rows {rows}")
            vocab = shape[1] // rows
            require(token_id is not None and 0 <= int(token_id)
                    and (int(token_id) < vocab or
                         ((self.contract.get("row_layout") or {})
                          .get(name) or {}).get("kind")
                         == "index_formula"),
                    f"BLOCKED: row-gather {name} needs token_id in "
                    f"[0,{vocab}), got {token_id!r}")
            # NJ_PYGRAPH05K: recorded layout decides row selection;
            # consecutive_rows is only the pre-discrimination default
            # used while ple-capture evaluates candidates.
            layout = (self.contract.get("row_layout") or {}).get(name) \
                or {}
            kind = layout.get("kind", "consecutive_rows")
            if kind == "index_formula":
                formula = layout["formula"]
                if formula.get("kind") in ("ngram_hash", "ngram_hash_split",
                                           "ple_metadata"):
                    require(token_history,
                            "BLOCKED: ngram PLE formula needs "
                            "token_history incl. current token")
                    require(int(token_history[-1]) == int(token_id),
                            "BLOCKED: token_history last != token_id")
                    idx = ngram_formula_indices(
                        formula, list(token_history), rows, shape[1])
                else:
                    idx = formula_indices(formula, int(token_id),
                                          rows, shape[1])
            else:
                idx = layout_row_indices(kind, shape[1], rows,
                                         int(token_id))
            row = item["strides"][1]
            packed = np.concatenate(
                [item["raw"][i * row:(i + 1) * row] for i in idx])
            self.b.put_raw(t, packed)
        started = time.perf_counter()
        rc = self.b.backend_compute(self.backend, self.graph)
        self.b.backend_sync(self.backend)
        require(rc == 0, f"PLE graph computation failed: {rc}")
        if self.manual_conv is not None:
            conv = manual_ple_conv(
                self.b.read(self.manual_conv["window"]),
                self.manual_conv["weight_f16"])
            self.b.put(self.manual_conv["placeholder"], conv)
            rc = self.b.backend_compute(self.backend, self.graph)
            self.b.backend_sync(self.backend)
            require(rc == 0, f"PLE graph recomputation failed: {rc}")
        out = self.b.read(self.output)
        if self.aux_output is not None:
            out = {"main": out, "aux": self.b.read(self.aux_output)}
        return out, time.perf_counter() - started
    def close(self):
        if self.buffer:
            self.b.buffer_free(self.buffer); self.buffer = None
        if self.ctx:
            self.b.free(self.ctx); self.ctx = None

class GroupedPleGraph:
    """NJ_PYGRAPH05AC: axis-2 grouped replay of the adapted PLE
    contract, all chunk tokens in one graph compute.

    Twiddle-proven 2026-12-29 at count128 on the real layer-0
    residual: serial per-token PLE median 3.759s, grouped median
    0.131s (~28.7x), aux/ple_out/combined bit-exact (0 differing
    words of 1,048,576). Exactness at other counts is NOT claimed
    here; live chain runs decide it, and the serial PleGraph path
    remains wired as the independent reference.

    Construction mirrors the twiddle exactly: CPU backend (proven
    placement; the serial path's placement selection is not reused),
    token axis on GGML dim2, conv state plumbing (window CONCAT,
    window RESHAPE, ple_conv1d weight RESHAPE) replaced by a
    placeholder fed between two computes by
    manual_ple_conv_grouped over the grouped aux rows. Aux does not
    depend on the placeholder (proven by exact aux on pass one);
    any contract change breaking that fails the shape/op checks
    below closed instead of silently diverging.
    """
    def __init__(self, binding, cpu, wm, contract, count):
        # Validate count before any native allocation.
        grouped_ple_shape({"op": "MUL", "index": -1,
                           "shape": [1, 1, 1, 1]}, count)
        self.b, self.contract, self.count = binding, contract, count
        self.backend = cpu
        require("ple_embd" in contract["inputs"]
                and "residual" in contract["inputs"],
                "BLOCKED: grouped PLE contract inputs "
                f"{sorted(contract['inputs'])} lack ple_embd/residual")
        require(contract.get("aux_output_index") is not None,
                "BLOCKED: grouped PLE contract has no aux output; "
                "conv history cannot be derived")
        require(bool(contract.get("outputs")),
                "BLOCKED: grouped PLE contract has no region output")
        conv_names = [n for n in contract["weights"]
                      if n.endswith("ple_conv1d.weight")]
        require(len(conv_names) == 1,
                "BLOCKED: grouped PLE ple_conv1d weight not single: "
                f"{conv_names}")
        b = binding
        self.ctx = b.init(b.InitParams(64 * 1024**2, None, True))
        require(bool(self.ctx),
                "grouped PLE graph context allocation failed")
        self.buffer = None
        try:
            self._build(wm, conv_names[0])
        except BaseException:
            self.close(); raise
    def _build(self, wm, conv_name):
        b, c, contract, count = (self.b, self.ctx, self.contract,
                                 self.count)
        P, L, F = b.P, b.L, b.F
        g = b.g
        reshape_4d = g("ggml_reshape_4d", [P, P, L, L, L, L], P)
        repeat_4d = g("ggml_repeat_4d", [P, P, L, L, L, L], P)
        self.inputs = {
            "ple_embd": b.new_tensor(c, 0, 2048, 1, count, 1),
            "residual": b.new_tensor(c, 0, 2048, 4, count, 1)}
        self.conv_placeholder = b.new_tensor(c, 0, 8192, 1, count, 1)
        weight_tensors, weight_views = {}, {}
        for name in contract["weights"]:
            if name.endswith("ple_conv1d.weight"):
                continue
            item = wm.item(name)
            t = b.new_tensor(c, item["type"], *_shape4(item["shape"]))
            weight_tensors[name] = (t, item)
            if _shape4(item["shape"]) == (8192, 1, 1, 1):
                weight_views[name] = reshape_4d(c, t, 2048, 4, 1, 1)
        conv_item = wm.item(conv_name)
        self.conv_weight = np.frombuffer(
            conv_item["raw"].tobytes(), dtype=np.float16).reshape(
                8192, 4).astype(np.float32)
        nodes = {}
        for op in contract["ops"]:
            kind, srcs = op["op"], op["sources"]
            # Conv state plumbing replaced by grouped aux +
            # placeholder (see class docstring).
            if kind == "CONCAT":
                require(_shape4(op["shape"]) == (10, 8192, 1, 1),
                        "BLOCKED: grouped PLE unexpected CONCAT op "
                        f"{op['index']} shape {op['shape']}")
                nodes[op["index"]] = None; continue
            if kind == "RESHAPE" and \
                    _shape4(op["shape"]) == (10, 1, 8192, 1):
                nodes[op["index"]] = None; continue
            if kind == "RESHAPE" and any(
                    s["kind"] == "weight"
                    and s["ref"].endswith("ple_conv1d.weight")
                    for s in srcs):
                nodes[op["index"]] = None; continue
            if kind == "CONV_2D_DW":
                nodes[op["index"]] = self.conv_placeholder
                continue
            def src(s, op=op, kind=kind):
                if s["kind"] == "weight":
                    require(s["ref"] in weight_tensors,
                            "BLOCKED: grouped PLE op "
                            f"{op['index']} {kind} reads skipped "
                            f"weight {s['ref']}")
                    if s["ref"] in weight_views and kind in (
                            "MUL", "ADD", "SUB", "DIV"):
                        return weight_views[s["ref"]]
                    return weight_tensors[s["ref"]][0]
                if s["kind"] == "input":
                    require(s["ref"] in self.inputs,
                            "BLOCKED: grouped PLE op "
                            f"{op['index']} {kind} unexpected input "
                            f"{s['ref']}")
                    return self.inputs[s["ref"]]
                t = nodes.get(s["ref"])
                require(t is not None,
                        "BLOCKED: grouped PLE op "
                        f"{op['index']} {kind} reads skipped node "
                        f"{s['ref']}")
                return t
            s = [src(x) for x in srcs]
            params = op["params"]
            if kind == "MUL_MAT": t = b.mul_mat(c, s[0], s[1])
            elif kind == "MUL": t = b.mul(c, s[0], s[1])
            elif kind == "ADD": t = b.add(c, s[0], s[1])
            elif kind == "SUB":
                t = g("ggml_sub", [P, P, P], P)(c, s[0], s[1])
            elif kind == "DIV":
                t = g("ggml_div", [P, P, P], P)(c, s[0], s[1])
            elif kind == "RMS_NORM":
                t = b.rms_norm(c, s[0], _f32(params[0]))
            elif kind == "UNARY": t = b.unary(c, s[0], params[0])
            elif kind == "SCALE": t = b.scale(c, s[0], _f32(params[0]))
            elif kind == "RESHAPE":
                t = reshape_4d(c, s[0], *grouped_ple_shape(op, count))
            elif kind == "REPEAT":
                t = repeat_4d(c, s[0], *grouped_ple_shape(op, count))
            elif kind == "TRANSPOSE": t = b.transpose(c, s[0])
            elif kind == "CONT": t = b.cont(c, s[0])
            elif kind == "SUM_ROWS":
                t = g("ggml_sum_rows", [P, P], P)(c, s[0])
            elif kind == "CLAMP":
                t = g("ggml_clamp", [P, P, F, F], P)(
                    c, s[0], _f32(params[0]), _f32(params[1]))
            elif kind == "SQRT":
                t = g("ggml_sqrt", [P, P], P)(c, s[0])
            elif kind == "SOFT_MAX":
                t = g("ggml_soft_max", [P, P], P)(c, s[0])
            else:
                raise RuntimeError(
                    "BLOCKED: grouped PLE op not handled: "
                    f"{op['index']} {kind}")
            want = grouped_ple_shape(op, count)
            require(b.shape(t) == want,
                    f"BLOCKED: grouped PLE op {op['index']} {kind} "
                    f"shape {b.shape(t)} != {want}")
            nodes[op["index"]] = t
        self.output = nodes[contract["outputs"][0]["region_index"]]
        self.aux_output = nodes[contract["aux_output_index"]]
        self.graph = b.new_graph(c)
        b.set_output(self.output); b.expand(self.graph, self.output)
        b.set_output(self.aux_output)
        b.expand(self.graph, self.aux_output)
        self.buffer = b.backend_alloc(c, self.backend)
        require(bool(self.buffer),
                "grouped PLE backend allocation failed")
        for name, (t, item) in weight_tensors.items():
            b.put_raw(t, item["raw"])
    def run_grouped(self, ple_rows, residual):
        """ple_rows (count, 2048), residual (count, 8192), zero conv
        history before token 0. Returns (combined, hist) with
        combined (count, 8192) and hist the trailing (9, 8192)
        aux rows, matching the serial apply_ple interface."""
        ple_rows = np.asarray(ple_rows, np.float32)
        residual = np.asarray(residual, np.float32)
        require(ple_rows.shape == (self.count, 2048),
                f"BLOCKED: grouped PLE ple_embd shape "
                f"{ple_rows.shape} != ({self.count}, 2048)")
        require(residual.shape == (self.count, 8192),
                f"BLOCKED: grouped PLE residual shape "
                f"{residual.shape} != ({self.count}, 8192)")
        b = self.b
        b.put(self.inputs["ple_embd"], ple_rows.reshape(-1))
        b.put(self.inputs["residual"], residual.reshape(-1))
        b.put(self.conv_placeholder,
              np.zeros(self.count * 8192, np.float32))
        rc = b.backend_compute(self.backend, self.graph)
        b.backend_sync(self.backend)
        require(rc == 0, f"grouped PLE first compute failed: {rc}")
        aux = b.read(self.aux_output).reshape(self.count, 8192)
        conv = manual_ple_conv_grouped(aux, self.conv_weight)
        b.put(self.conv_placeholder,
              np.ascontiguousarray(conv).reshape(-1))
        rc = b.backend_compute(self.backend, self.graph)
        b.backend_sync(self.backend)
        require(rc == 0, f"grouped PLE second compute failed: {rc}")
        main = b.read(self.output).reshape(self.count, 8192)
        combined = apply_ple_output(residual, main,
                                    self.contract["combine"])
        if self.count >= 9:
            hist = aux[-9:].copy()
        else:
            hist = np.concatenate(
                (np.zeros((9 - self.count, 8192), np.float32), aux),
                axis=0)
        return combined, hist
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
# - insertion pre_block (05T: query RMS_NORM source l_last-0;
#   ADD combines layer0 output + PLE before layer1 block)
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
        insertion_point="pre_block", combine="add",
        input_semantics={"ple_embd":
                         "derivation_contract"
                         if contract.get("ple_embd_derivation")
                         else "token_embd_row_unqualified",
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
            "insertion_point": "pre_block", "combine": "add",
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
            "aux_output_index": remap[hist_idx],
            "ple_embd_derivation":
                contract.get("ple_embd_derivation")}

def load_adapted_contract(path=None):
    path = path or os.environ.get("NJ_PLE_CONTRACT") or (
        "runtime/reports/ring3-verification/NJ_PYGRAPH05C/"
        "ple-contract.json")
    require(Path(path).is_file(),
            f"BLOCKED: PLE contract not found at {path}; "
            "run --ple-capture first")
    return adapt_contract(json.loads(
        Path(path).read_text(encoding="utf-8")))

# --- NJ_PYGRAPH05G: ple_embd derivation trace ------------------------
# Live 05F: PLE wired, FIRST DIVERGENCE ple_embd derivation token0:
# ple_embd is NOT the token_embd row. Its producer is RESHAPE[2048,1];
# what feeds it is unknown, so capture now traces the producer chain
# backward through ordered records until every leaf is a GGUF weight
# or the token-ID input. A leaf that is neither is a captured
# intermediate and fails closed named: candidate derivation may use
# token IDs + GGUF only, never captured activations.

TOKEN_LEAF_NAMES = ("inp_tokens", "inp_token", "token_ids", "tokens",
                    "inp_pos")  # inp_pos rejected below: positions != ids
# ggml integer types: I8=24 I16=25 I32=26 I64=27.
INTEGER_TYPES = {24, 25, 26, 27}
_UNNAMED_LEAF = __import__("re").compile(r"^(leaf_\d+)?$")

def _is_token_leaf(name):
    n = (name or "").lower()
    return ("token" in n and "embd" not in n) or n in ("inp_tokens",)

def _is_token_index_leaf(name, meta, consumer_op, src_index):
    """NJ_PYGRAPH05I live: derivation BLOCKED leaf 'leaf_1' producer
    none. Graph input leaves are never computed, so cb_eval never
    records a producer for them; ggml auto-names unnamed leaves
    leaf_N. A no-producer leaf consumed as GET_ROWS source 1 is by
    ggml semantics the integer index tensor -- for an embedding
    gather that is the token-ID input. Require that consumer/position
    plus (integer type in captured src_meta, or unnamed leaf name
    when src_meta predates capture); a float leaf or any other
    consumer stays BLOCKED as a captured intermediate."""
    if _is_token_leaf(name):
        return True  # named; non-GET_ROWS use rejected downstream
    if consumer_op != "GET_ROWS" or src_index != 1:
        return False
    if meta is not None:
        return int(meta.get("type", -1)) in INTEGER_TYPES
    return bool(_UNNAMED_LEAF.match(name or ""))

def trace_derivation(records, gguf_weights):
    """Pure: ordered capture records + {gguf name: info} -> derivation
    contract replayable by PleGraph with inputs {token_ids} only.
    Raises named BLOCKED if the chain hits a captured intermediate,
    an unsupported op, or inconsistent cross-step structure."""
    steps = sorted({r["step"] for r in records})
    require(bool(steps), "BLOCKED: no capture records for ple_embd trace")
    def trace_step(step):
        by_id = {r["id"]: r for r in records if r["step"] == step}
        roots = [r for r in by_id.values() if r["name"] == "ple_embd"]
        require(len(roots) == 1,
                f"BLOCKED: ple_embd producer records at step {step}: "
                f"{len(roots)} (need exactly 1)")
        ops, weights, visiting = [], {}, set()
        def visit(rid):
            require(rid not in visiting,
                    "BLOCKED: ple_embd derivation cycle at "
                    + by_id[rid]["name"])
            require(len(ops) < 64,
                    "BLOCKED: ple_embd derivation exceeds 64 ops")
            r = by_id[rid]; visiting.add(rid)
            srcs = []
            metas = r.get("src_meta") or []
            for src_index, (sid, sname) in enumerate(zip(
                    r.get("src_ids", []), r.get("sources", []))):
                meta = metas[src_index] if src_index < len(metas) \
                    else None
                canon = canonical_weight_name(sname) if sname else sname
                if canon in gguf_weights:
                    weights[canon] = gguf_weights[canon]
                    srcs.append({"kind": "weight", "ref": canon})
                elif sid in by_id and by_id[sid].get("sources"):
                    srcs.append({"kind": "region", "ref": visit(sid)})
                elif sid in by_id and \
                        canonical_weight_name(by_id[sid]["name"]) \
                        in gguf_weights:
                    w = canonical_weight_name(by_id[sid]["name"])
                    weights[w] = gguf_weights[w]
                    srcs.append({"kind": "weight", "ref": w})
                elif sid not in by_id and _is_token_index_leaf(
                        sname, meta, r["op"], src_index):
                    # No-producer integer index leaf (leaf_1 live):
                    # token-ID graph input, not an intermediate.
                    srcs.append({"kind": "input", "ref": "token_ids"})
                elif sid in by_id and not by_id[sid].get("sources") \
                        and _is_token_index_leaf(
                            by_id[sid]["name"],
                            {"type": by_id[sid].get("type", -1)},
                            r["op"], src_index):
                    srcs.append({"kind": "input", "ref": "token_ids"})
                else:
                    raise RuntimeError(
                        "BLOCKED: ple_embd derivation leaf "
                        f"{sname!r} (producer "
                        f"{by_id[sid]['op'] if sid in by_id else 'none'}) "
                        "is neither a GGUF weight nor token IDs; "
                        "captured intermediates are not candidate inputs")
            visiting.discard(rid)
            ops.append({"index": len(ops), "name": r["name"],
                        "op": r["op"], "type": r["type"],
                        "shape": list(r["shape"]),
                        "strides": list(r["strides"]),
                        "params": list(r["params"]),
                        "view_offs": int(r.get("view_offs", 0)),
                        "placement": r["placement"], "sources": srcs})
            return len(ops) - 1
        out = visit(roots[0]["id"])
        return ops, weights, out
    ops, weights, out = trace_step(steps[0])
    sig = [(o["op"], tuple(o["shape"]),
            tuple((s["kind"], s["ref"]) for s in o["sources"]))
           for o in ops]
    for step in steps[1:]:
        o2, _, _ = trace_step(step)
        sig2 = [(o["op"], tuple(o["shape"]),
                 tuple((s["kind"], s["ref"]) for s in o["sources"]))
                for o in o2]
        require(sig2 == sig,
                "BLOCKED: ple_embd derivation structure differs at "
                f"step {step}")
    require(list(ops[out]["shape"]) == [2048, 1, 1, 1],
            f"BLOCKED: ple_embd derivation output shape "
            f"{ops[out]['shape']} != [2048,1,1,1]")
    unsupported = sorted({o["op"] for o in ops} - SUPPORTED_OPS)
    require(not unsupported,
            "BLOCKED: ple_embd derivation ops not replayable: "
            + ",".join(unsupported))
    # Row-gather: GET_ROWS over a GGUF embedding weight packs only the
    # token's row; token_ids input then carries [0]. Any other use of
    # token_ids, or of a gathered weight, breaks that semantics.
    gather = {}
    for o in ops:
        for s in o["sources"]:
            if s["kind"] == "input":
                require(o["op"] == "GET_ROWS",
                        "BLOCKED: token_ids consumed by "
                        f"{o['op']} op {o['index']}, not GET_ROWS; "
                        "row-gather derivation semantics invalid")
            if o["op"] == "GET_ROWS" and s["kind"] == "weight":
                gather[s["ref"]] = True
    for o in ops:
        if o["op"] != "GET_ROWS":
            for s in o["sources"]:
                require(not (s["kind"] == "weight"
                             and s["ref"] in gather),
                        f"BLOCKED: gathered weight {s['ref']} also "
                        f"consumed by {o['op']} op {o['index']}")
    require(any(s["kind"] == "input" for o in ops for s in o["sources"])
            or not gather,
            "BLOCKED: ple_embd derivation gathers rows without "
            "token_ids input")
    # Layer-slice semantics from shapes/offsets, not guessed: a VIEW
    # narrower than its source with a captured byte offset is the
    # per-layer slice (e.g. layer 1 of per_layer_token_embd row);
    # replay uses the exact captured offset/strides, so arithmetic
    # does not depend on naming the layer formula.
    layer_slice = [{"op_index": o["index"], "shape": o["shape"],
                    "strides": o["strides"],
                    "view_offs_bytes": o.get("view_offs", 0),
                    "source_shape": ops[o["sources"][0]["ref"]]["shape"]
                    if o["sources"] and
                    o["sources"][0]["kind"] == "region" else None}
                   for o in ops if o["op"] == "VIEW"]
    return {"schema": "NJ_PYGRAPH05G-PLE-EMBD-DERIVATION-1",
            "layer_slice_views": layer_slice,
            "inputs": {"token_ids": {"name": "token_ids",
                                     "shape": [1, 1, 1, 1], "type": 26}},
            "weights": weights, "ops": ops,
            "outputs": [{"region_index": out}],
            "row_gather_weights": gather,
            "derivation_status":
                "PASS: chain traced to token IDs + GGUF weights only; "
                "arithmetic decided by ple_embd boundary comparison"}

def validate_derivation(deriv, require_layout=False):
    require(isinstance(deriv, dict)
            and deriv.get("schema")
            == "NJ_PYGRAPH05G-PLE-EMBD-DERIVATION-1",
            "BLOCKED: ple_embd derivation missing/unrecognized; "
            "rerun --ple-capture (05G traces the producer chain)")
    require(set(deriv.get("inputs", {})) == {"token_ids"},
            "BLOCKED: ple_embd derivation inputs must be token_ids only")
    if require_layout:
        # NJ_PYGRAPH05K: layers02 must not guess the row layout;
        # ple-capture records the exact one or fails closed.
        layout = deriv.get("row_layout") or {}
        for name in deriv.get("row_gather_weights") or {}:
            spec = layout.get(name) or {}
            require((spec.get("kind") in LAYOUT_KINDS
                     or (spec.get("kind") == "index_formula"
                         and isinstance(spec.get("formula"), dict)))
                    and spec.get("exact") is True,
                    f"BLOCKED: ple_embd row layout for {name} not "
                    "recorded exact; rerun --ple-capture (05K "
                    "discriminates layouts against oracle ple_embd)")
    return deriv

# --- NJ_PYGRAPH05K: ple_embd row-layout discrimination ---------------
# Live 05J: derivation replay (16 consecutive rows token*16) divergent
# 2046/2048 words, rel err 1.41. GET_ROWS per_layer_token_embd output
# [128,16] does not by itself decide how the 16 rows map to a token:
# ids may be token*16+i (token-major), i*vocab+token (layer-major),
# a single 2048-wide row, or the block may be stored transposed.
# ple-capture discriminates candidate layouts against captured oracle
# ple_embd data (comparison only, never candidate input), records the
# exact layout in the contract, and fails closed if none is exact.
# layers02 uses only the recorded layout.

LAYOUT_KINDS = ("consecutive_rows", "layer_major_strided",
                "single_row_2048", "repeated_token_row",
                "token_plus_layer_stride16", "reversed_rows")

def layout_row_indices(kind, total_rows, rows_per_token, token):
    """Pure: weight-row indices for one token under a layout kind."""
    rows = int(rows_per_token); token = int(token)
    require(rows >= 1 and total_rows % rows == 0,
            f"BLOCKED: layout {kind} total_rows {total_rows} not "
            f"divisible by rows_per_token {rows}")
    vocab = total_rows // rows
    require(0 <= token < vocab,
            f"BLOCKED: layout {kind} token {token} outside "
            f"[0,{vocab})")
    if kind in ("consecutive_rows", "single_row_2048"):
        idx = [token * rows + i for i in range(rows)]
    elif kind == "layer_major_strided":
        idx = [i * vocab + token for i in range(rows)]
    elif kind == "repeated_token_row":
        idx = [token] * rows
    elif kind == "token_plus_layer_stride16":
        idx = [token + i * rows for i in range(rows)]
        require(max(idx) < total_rows,
                f"BLOCKED: layout {kind} index out of range")
    elif kind == "reversed_rows":
        idx = [token * rows + (rows - 1 - i) for i in range(rows)]
    else:
        raise RuntimeError(f"BLOCKED: unknown ple_embd layout {kind!r}")
    return idx

def candidate_layouts(weight_shape, out_shape):
    """Pure: candidate {kind, transpose} layouts for a GET_ROWS
    derivation weight. weight_shape/out_shape are ggml ne tuples."""
    w = _shape4(weight_shape); o = _shape4(out_shape)
    cands = []
    if w[0] == o[0] and o[1] > 1:
        for kind in ("consecutive_rows", "layer_major_strided",
                     "repeated_token_row", "token_plus_layer_stride16",
                     "reversed_rows"):
            cands.append({"kind": kind, "transpose": False})
            cands.append({"kind": kind, "transpose": True})
    if w[0] == o[0] * o[1]:
        # Single 2048-wide row per token; transpose variant covers
        # row-major [16,128] storage read as ggml [128,16].
        cands.append({"kind": "single_row_2048", "transpose": False})
        cands.append({"kind": "single_row_2048", "transpose": True})
    require(bool(cands),
            f"BLOCKED: no ple_embd layout candidates for weight "
            f"shape {w} output shape {o}")
    return cands

def apply_layout_transpose(flat, out_shape):
    """Pure: transposed-block interpretation of a flat ple_embd row:
    stored [rows, width] row-major, read as ggml [width, rows]."""
    o = _shape4(out_shape)
    # ggml flat index i + o[0]*j must read stored row-major
    # [o[0], o[1]] element (i, j) = flat[i*o[1] + j].
    a = np.asarray(flat, dtype=np.float32).reshape(o[0], o[1])
    return np.ascontiguousarray(a.ravel(order="F"))

def discriminate_layouts(candidates, evaluate):
    """Pure: evaluate(candidate)->list of per-token diagnostics dicts
    (boundary_diagnostics shape). Returns (exact_candidate or None,
    [{candidate, diagnostics}]). Exact means every token exact."""
    results = []
    for cand in candidates:
        diags = evaluate(cand)
        results.append({"candidate": cand, "diagnostics": diags})
        if diags and all(d.get("exact") for d in diags):
            return cand, results
    return None, results

# --- NJ_PYGRAPH05L: GET_ROWS index-leaf formula discrimination -----
# Live 05K: per_layer dims (128,160003584) type6, no row layout exact.
# The ids leaf may not carry raw token ids (hash/offset/stride into a
# 160M-row table). Capture records actual ids (oracle evidence);
# discrimination derives a formula token->ids matching every captured
# token, or fails closed with ids printed. Never guess from one token
# when an affine/hash family also fits: require >=2 tokens or a
# formula whose parameters are not fitted from the data (hash family).

_MASK64 = (1 << 64) - 1
def _splitmix64(x):
    x = (x + 0x9E3779B97F4A7C15) & _MASK64
    x = ((x ^ (x >> 30)) * 0xBF58476D1CE4E5B9) & _MASK64
    x = ((x ^ (x >> 27)) * 0x94D049BB133111EB) & _MASK64
    return x ^ (x >> 31)
def _murmur_finalizer(x):
    x &= _MASK64; x ^= x >> 33; x = x * 0xff51afd7ed558ccd & _MASK64
    x ^= x >> 33; x = x * 0xc4ceb9fe1a85ec53 & _MASK64; x ^= x >> 33
    return x
def _wang_hash(x):
    x = (~x + (x << 21)) & _MASK64; x ^= x >> 24
    x = (x + (x << 3) + (x << 8)) & _MASK64; x ^= x >> 14
    x = (x + (x << 2) + (x << 4)) & _MASK64; x ^= x >> 28
    return (x + (x << 31)) & _MASK64
def _fnv1a64(x):
    h = 0xcbf29ce484222325
    for b in int(x).to_bytes(8, "little"):
        h = ((h ^ b) * 0x100000001b3) & _MASK64
    return h
def _xxhash_avalanche(x):
    x &= _MASK64; x ^= x >> 33; x = x * 0xC2B2AE3D27D4EB4F & _MASK64
    x ^= x >> 29; x = x * 0x165667B19E3779F9 & _MASK64; x ^= x >> 32
    return x
def _xxh64_int(x, seed=0):
    # xxHash64 over the 8 little-endian bytes of x, given seed.
    P1,P2,P3,P4,P5=(0x9E3779B185EBCA87,0xC2B2AE3D27D4EB4F,
                    0x165667B19E3779F9,0x85EBCA77C2B2AE63,
                    0x27D4EB2F165667C5)
    rol=lambda v,r: ((v<<r)|(v>>(64-r))) & _MASK64
    data=int(x & _MASK64).to_bytes(8,"little")
    h=(int(seed)+P5+8) & _MASK64
    k=int.from_bytes(data,"little"); k=k*P2 & _MASK64; k=rol(k,31)
    k=k*P1 & _MASK64; h^=k; h=rol(h,27)*P1 & _MASK64; h=(h+P4)&_MASK64
    h^=h>>33; h=h*P2&_MASK64; h^=h>>29; h=h*P3&_MASK64; h^=h>>32
    return h
_HASHES = {"splitmix64": lambda x,i=0:_splitmix64(x),
           "murmur_finalizer": lambda x,i=0:_murmur_finalizer(x),
           "wang_hash": lambda x,i=0:_wang_hash(x),
           "fnv1a64": lambda x,i=0:_fnv1a64(x),
           "xxhash_avalanche": lambda x,i=0:_xxhash_avalanche(x),
           "xxh64_seed_i": lambda x,i=0:_xxh64_int(x,i),
           "xxh64_seed_const_i": lambda x,i=0:_xxh64_int(
               x,(i*0x9E3779B97F4A7C15)&_MASK64)}
# NJ_PYGRAPH05N: live ids are bucketed i*10000224+offset (bucket =
# total_rows/rows), offsets pseudo-random per (token,i). Broadened
# seed/const/reduction search; exact formula only, never fitted.
_SEED_CONSTS=[0x9E3779B1,0x9E3779B97F4A7C15,0x85EBCA6B,1000003,
              2654435761,2246822519,3266489917,668265263]
def _seed_value(mode,const,token,i,rows):
    return {"token_times_rows_plus_i":token*rows+i,
            "token_plus_i":token+i,"i_times_token":i*(token+1),
            "token_xor_i":token^(i*0x9E3779B1),"token":token,
            "token_xor_i_plain":token^i,
            "token_xor_const_i":token^((i*const)&_MASK64),
            "token_plus_const_i":(token+i*const)&_MASK64,
            "token_times_const_plus_i":(token*const+i)&_MASK64,
            "token_xor_const_plus_i":(token^const)+i}[mode]
def _reduce_hash(h,modulus,reduction):
    return {"mod":h%modulus,"hi32_scale":((h>>32)*modulus)>>32,
            "hi64_scale":(h*modulus)>>64,
            "lo32_mod":(h&0xffffffff)%modulus,
            "hi32_mod":(h>>32)%modulus}[reduction]
def bucket_offsets(observed,rows,total_rows):
    """Pure: per-token offsets within bucket i, or None if any id
    falls outside bucket i (bucket=total_rows//rows)."""
    if total_rows%rows: return None
    bucket=total_rows//rows; out=[]
    for o in observed:
        offs=[int(v)-i*bucket for i,v in enumerate(o)]
        if not all(0<=x<bucket for x in offs): return None
        out.append(offs)
    return out
def context_dependence(tokens,observed):
    """Pure: same token at multiple positions -> identical ids?
    Returns dict; untested when no token repeats."""
    seen={}; repeats=[]
    for pos,(t,o) in enumerate(zip(tokens,observed)):
        if t in seen:
            repeats.append({"token":int(t),"first_pos":seen[t][0],
                            "pos":pos,"identical":seen[t][1]==list(o)})
        else: seen[t]=(pos,list(o))
    return {"tested":bool(repeats),"repeats":repeats,
            "context_dependent":any(not r["identical"] for r in repeats)}

def formula_indices(spec, token, rows, total_rows):
    """Pure: row indices for token under a recorded index formula."""
    token, rows, total_rows = int(token), int(rows), int(total_rows)
    kind = spec.get("kind")
    if kind == "affine":
        idx = [spec["a"] * token + spec["b"] * i + spec["c"]
               for i in range(rows)]
    elif kind == "hash":
        fn = _HASHES[spec["hash"]]; mod = int(spec["modulus"])
        seed = spec.get("seed_mode", "token_times_rows_plus_i")
        const = int(spec.get("const", 0))
        reduction = spec.get("reduction", "mod")
        idx = []
        for i in range(rows):
            x = _seed_value(seed, const, token, i, rows)
            idx.append(_reduce_hash(fn(x, i), mod, reduction)
                       + int(spec.get("offset_per_i", 0)) * i)
    else:
        raise RuntimeError(f"BLOCKED: unknown index formula {kind!r}")
    require(all(0 <= v < total_rows for v in idx),
            f"BLOCKED: index formula {spec} out of range token {token}")
    return idx

def _affine_candidate(tokens, observed, rows):
    """Solve id = a*token + b*i + c exactly from captured pairs."""
    if len(tokens) < 2 or rows < 2: return None
    (t0, t1), (o0, o1) = tokens[:2], observed[:2]
    if t1 == t0: return None
    da = o1[0] - o0[0]
    if da % (t1 - t0): return None
    a = da // (t1 - t0); b = o0[1] - o0[0]; c = o0[0] - a * t0
    spec = {"kind": "affine", "a": int(a), "b": int(b), "c": int(c)}
    return spec

def discriminate_index_formula(tokens, observed, rows, total_rows,
                               extra_consts=()):
    """Pure: (exact_spec|None, diagnostics). observed = per-token id
    lists captured from the GET_ROWS leaf (oracle evidence)."""
    tokens = [int(t) for t in tokens]
    observed = [[int(x) for x in o] for o in observed]
    require(len(tokens) == len(observed) and bool(tokens),
            "BLOCKED: index formula needs token/id pairs")
    require(all(len(o) == rows for o in observed),
            f"BLOCKED: captured ids length != rows {rows}: "
            f"{[len(o) for o in observed]}")
    diag = {"tokens": tokens, "observed_ids": observed,
            "ids_minus_token": [[x - t for x in o]
                                for t, o in zip(tokens, observed)],
            "bucket_size": total_rows//rows if total_rows%rows==0 else None,
            "bucket_offsets": bucket_offsets(observed,rows,total_rows),
            "context_dependence": context_dependence(tokens,observed),
            "candidates_tried": []}
    cands = []
    aff = _affine_candidate(tokens, observed, rows)
    if aff: cands.append(aff)
    bucket = total_rows // rows
    seed_specs=[(m,0) for m in ("token_times_rows_plus_i","token_plus_i",
                "i_times_token","token_xor_i","token","token_xor_i_plain")]
    for c in list(_SEED_CONSTS) + [int(c) for c in extra_consts]:
        for m in ("token_xor_const_i","token_plus_const_i",
                  "token_times_const_plus_i","token_xor_const_plus_i"):
            seed_specs.append((m,c))
    for hname in _HASHES:
        for mod in sorted({total_rows, bucket, 10_000_000} | {
                int(c) for c in extra_consts
                if 1000 < int(c) <= total_rows}):
            for seed,const in seed_specs:
                for reduction in ("mod","hi32_scale","hi64_scale",
                                  "lo32_mod","hi32_mod"):
                    base={"kind":"hash","hash":hname,"modulus":int(mod),
                          "seed_mode":seed,"reduction":reduction}
                    if const: base["const"]=int(const)
                    cands.append(base)
                    if mod in (bucket,10_000_000):
                        cands.append({**base,"offset_per_i":int(bucket)})
    for spec in cands:
        diag["candidates_tried"].append(spec)
        try:
            ok=True
            for t,o in zip(tokens,observed):
                if formula_indices(spec,t,rows,total_rows)!=o:
                    ok=False; break
            if ok: return spec, diag
        except RuntimeError:
            continue
    return None, diag

# --- NJ_PYGRAPH05O: PLE ngram (context) hash discrimination -------
# Live 05N: token 271 at pos2 vs pos5 -> different ids; ids bucketed
# i*10000224+offset. Index depends on predecessors (ngram hash), not
# token alone. Forced-sequence probes vary predecessors; window length
# is discriminated by suffix consistency, formula by exact match over
# every probe + greedy position. Record exact only.
PLE_PROBE_SEQUENCES = (
    (271,), (25,), (550,),
    (25, 271), (550, 271), (271, 271), (271, 25), (550, 25),
    (25, 550, 271), (550, 25, 271), (25, 25, 271), (271, 271, 271),
    (25, 271, 271), (248045, 25, 271),
    (7734, 25, 550, 271), (264, 25, 550, 271),
    (7734, 550, 25, 271), (25, 550, 271, 271),
    (1204, 7734, 25, 550, 271), (314, 7734, 25, 550, 271),
)
def _ngram_key(history, window, padding):
    hist = [int(t) for t in history]
    if len(hist) >= window:
        return tuple(hist[-window:])
    if padding == "none":
        return None
    pad = {"zero": 0, "minus1": _MASK64, "vocab": 248320,
           # NJ_PYGRAPH05Q vocab-shifted padding variants
           "vocab_plus1": 248321, "vocab_minus1": 248319,
           "one": 1}[padding]
    return tuple([pad] * (window - len(hist)) + hist)
def discriminate_window(observations, max_window=5):
    """Pure: observations=[{sequence, ids(per position)}]. For each
    window/padding, consistent iff identical suffix key -> identical
    ids everywhere. Returns diagnostics incl. minimal consistent."""
    flat = []
    for obs in observations:
        seq = [int(t) for t in obs["sequence"]]
        for pos, ids in enumerate(obs["ids"]):
            flat.append((seq[:pos + 1], [int(x) for x in ids]))
    out = {}
    for window in range(1, max_window + 1):
        for padding in ("none", "zero", "minus1", "vocab",
                        "vocab_plus1", "vocab_minus1", "one"):
            seen, consistent, checked = {}, True, 0
            for hist, ids in flat:
                key = _ngram_key(hist, window, padding)
                if key is None: continue
                checked += 1
                if key in seen and seen[key] != ids:
                    consistent = False; break
                seen[key] = ids
            out[f"w{window}/{padding}"] = {
                "window": window, "padding": padding,
                "consistent": consistent, "checked": checked,
                "distinct_keys": len(seen)}
    minimal = [v for v in out.values() if v["consistent"]
               and v["checked"] == len(flat)]
    minimal.sort(key=lambda v: (v["window"], v["padding"]))
    return {"positions": len(flat), "windows": out,
            "minimal_consistent": minimal[0] if minimal else None}
_COMBINE_CACHE = {}
def _ngram_combine(spec, key, i):
    i = i - int(spec.get("seed_base", 0))  # per-head seed i or i-8
    # NJ_PYGRAPH05Q: cache base combine across after/final/modulus/
    # reduction variants (metadata constants multiply candidates).
    _ck = (spec["family"], spec.get("base"), spec.get("prime"),
           spec.get("width"), spec.get("init"), spec.get("combine"),
           spec.get("seed"), spec.get("reverse"),
           spec.get("token_offset", 0), spec.get("token_add", 0),
           int(spec.get("const", 0x9E3779B97F4A7C15))
           if spec.get("init") == "const_i" else 0,
           tuple(key), i)
    _hit = _COMBINE_CACHE.get(_ck)
    if _hit is not None:
        h = _hit
        const = int(spec.get("const", 0x9E3779B97F4A7C15))
        after = spec.get("after", "none")
        if after == "xor_i": h ^= i
        elif after == "plus_const_i": h = (h + const * i) & _MASK64
        elif after == "xor_const_i": h ^= (const * i) & _MASK64
        final = spec.get("final", "none")
        if final != "none": h = _HASHES[final](h, i)
        return h & _MASK64
    family = spec["family"]; toks = list(key)
    # NJ_PYGRAPH05Q: token+1 (pad minus1 -> 0) / vocab-shifted ids
    _off = int(spec.get("token_offset", 0))
    if _off: toks = [(t + _off) & _MASK64 for t in toks]
    if spec.get("reverse"): toks = toks[::-1]
    init_mode = spec.get("init", "zero")
    const = int(spec.get("const", 0x9E3779B97F4A7C15))
    h = {"zero": 0, "one": 1, "i": i,
         "const_i": (const * i) & _MASK64,
         "fnv_basis": 0xcbf29ce484222325,
         "fnv_basis_xor_i": 0xcbf29ce484222325 ^ i,
         "fnv_basis_plus_i": (0xcbf29ce484222325 + i) & _MASK64}[init_mode]
    if family == "poly":
        base = int(spec["base"]); add = int(spec.get("token_add", 0))
        for t in toks:
            h = (h * base + t + add) & _MASK64
    elif family == "fnv_ids":
        width = int(spec.get("width", 4))
        for t in toks:
            for b in int(t & ((1 << (8 * width)) - 1)).to_bytes(width, "little"):
                h = ((h ^ b) * 0x100000001b3) & _MASK64
    elif family == "fnv32_ids":
        h &= 0xffffffff
        for t in toks:
            for b in int(t & 0xffffffff).to_bytes(4, "little"):
                h = ((h ^ b) * 0x01000193) & 0xffffffff
    elif family == "splitmix_combine":
        for t in toks:
            h = _splitmix64(h ^ t) if spec.get("combine") == "xor" \
                else _splitmix64((h + t) & _MASK64)
    elif family == "murmur_combine":
        for t in toks:
            h = _murmur_finalizer(h ^ t) if spec.get("combine") == "xor" \
                else _murmur_finalizer((h + t) & _MASK64)
    elif family == "xxh64_ids":
        # xxh64 over concatenated little-endian token bytes, seed=i.
        data = b"".join(int(t & 0xffffffff).to_bytes(4, "little")
                        for t in toks)
        h = _xxh64_bytes(data, i if spec.get("seed") == "i" else 0)
    elif family in ("mult_xor", "mult_add"):
        prime = int(spec["prime"])
        for t in toks:
            h = ((h ^ t) * prime) & _MASK64 if family == "mult_xor" \
                else ((h + t) * prime) & _MASK64
    elif family == "weighted_sum":
        # sum token_j * prime^(j+1) (+ seed const*i), final hash decides
        prime = int(spec["prime"]); acc = h
        for j, t in enumerate(toks):
            acc = (acc + t * pow(prime, j + 1, 1 << 64)) & _MASK64
        h = acc
    else:
        raise RuntimeError(f"BLOCKED: unknown ngram family {family!r}")
    if len(_COMBINE_CACHE) < 200000: _COMBINE_CACHE[_ck] = h
    after = spec.get("after", "none")
    if after == "xor_i": h ^= i
    elif after == "plus_const_i": h = (h + const * i) & _MASK64
    elif after == "xor_const_i": h ^= (const * i) & _MASK64
    final = spec.get("final", "none")
    if final != "none":
        h = _HASHES[final](h, i)
    return h & _MASK64
def _xxh64_bytes(data, seed=0):
    P1,P2,P3,P4,P5=(0x9E3779B185EBCA87,0xC2B2AE3D27D4EB4F,
                    0x165667B19E3779F9,0x85EBCA77C2B2AE63,
                    0x27D4EB2F165667C5)
    rol=lambda v,r: ((v<<r)|(v>>(64-r))) & _MASK64
    n=len(data); p=0
    if n>=32:
        v=[(seed+P1+P2)&_MASK64,(seed+P2)&_MASK64,seed&_MASK64,
           (seed-P1)&_MASK64]
        while p+32<=n:
            for j in range(4):
                v[j]=(v[j]+int.from_bytes(data[p+8*j:p+8*j+8],
                      "little")*P2)&_MASK64
                v[j]=rol(v[j],31)*P1&_MASK64
            p+=32
        h=(rol(v[0],1)+rol(v[1],7)+rol(v[2],12)+rol(v[3],18))&_MASK64
        for j in range(4):
            v[j]=v[j]*P2&_MASK64; v[j]=rol(v[j],31)*P1&_MASK64
            h^=v[j]; h=(h*P1+P4)&_MASK64
    else:
        h=(seed+P5)&_MASK64
    h=(h+n)&_MASK64
    while p+8<=n:
        k=int.from_bytes(data[p:p+8],"little")*P2&_MASK64
        k=rol(k,31)*P1&_MASK64; h^=k; h=(rol(h,27)*P1+P4)&_MASK64; p+=8
    if p+4<=n:
        h^=(int.from_bytes(data[p:p+4],"little")*P1)&_MASK64
        h=(rol(h,23)*P2+P3)&_MASK64; p+=4
    while p<n:
        h^=(data[p]*P5)&_MASK64; h=rol(h,11)*P1&_MASK64; p+=1
    h^=h>>33; h=h*P2&_MASK64; h^=h>>29; h=h*P3&_MASK64; h^=h>>32
    return h
def _ngram_id(spec, key, i, bucket):
    mod = int(spec.get("modulus", bucket))
    return (_reduce_hash(_ngram_combine(spec, key, i), mod,
                         spec.get("reduction", "mod"))
            + int(spec.get("offset_per_i", bucket)) * i)
def ngram_formula_indices(spec, history, rows, total_rows):
    """Pure: ids for current token given history incl. current."""
    rows, total_rows = int(rows), int(total_rows)
    if spec.get("kind") == "ple_metadata":
        return ple_metadata_indices(spec, history, rows, total_rows)
    if spec.get("kind") == "ngram_hash_split":
        bucket = total_rows // rows
        idx = [None] * rows
        for group in spec["groups"]:
            key = _ngram_key(history, int(group["window"]),
                             group.get("padding", "minus1"))
            require(key is not None,
                    "BLOCKED: ngram split window exceeds history")
            for i in range(int(group["start"]), int(group["end"])):
                idx[i] = _ngram_id(group, key, i, bucket)
        require(all(v is not None and 0 <= v < total_rows for v in idx),
                f"BLOCKED: ngram split formula out of range {spec}")
        return idx
    key = _ngram_key(history, int(spec["window"]),
                     spec.get("padding", "zero"))
    require(key is not None,
            "BLOCKED: ngram formula window exceeds history "
            f"{list(history)} window {spec['window']}")
    bucket = total_rows // rows
    idx = [_ngram_id(spec, key, i, bucket) for i in range(rows)]
    require(all(0 <= v < total_rows for v in idx),
            f"BLOCKED: ngram formula out of range {spec}")
    return idx
def _ngram_candidates(rows, total_rows, windows=(2,3,4,5,1), paddings=("zero","minus1","vocab"), seed_bases=(0,), extra_consts=(), token_offsets=(0,)):
    # NJ_PYGRAPH05Q: metadata constants join primes/bases/consts/
    # moduli; token_offsets try token+1 and vocab-shifted ids.
    extra = [int(c) for c in extra_consts if int(c) > 1][:8]
    extra_moduli = sorted({c for c in extra
                           if 1000 < c <= total_rows})[:2]
    bucket = total_rows // rows
    finals = ("none", "splitmix64", "murmur_finalizer",
              "xxhash_avalanche", "wang_hash")
    inits = ("zero", "one", "i", "const_i")
    afters = ("none", "xor_i", "plus_const_i", "xor_const_i")
    for window in windows:
        for padding in paddings:
            bases = []
            for base in (31, 33, 37, 131, 257, 1000003, 1099511628211,
                         6364136223846793005, 248320, 10000224) + tuple(
                             c for c in extra if c < (1 << 63)):
                for init in inits:
                    for add in (0, 1):
                        bases.append({"family": "poly", "base": base,
                                      "init": init, "token_add": add})
            for width in (4, 8):
                for init in ("fnv_basis", "fnv_basis_xor_i",
                             "fnv_basis_plus_i"):
                    bases.append({"family": "fnv_ids", "width": width,
                                  "init": init})
            bases.append({"family": "fnv32_ids", "init": "fnv_basis"})
            for fam in ("splitmix_combine", "murmur_combine"):
                for init in inits:
                    for combine in ("xor", "add"):
                        bases.append({"family": fam, "init": init,
                                      "combine": combine})
            for seed in ("i", "zero"):
                bases.append({"family": "xxh64_ids", "init": "zero",
                              "seed": seed})
            for prime in (0x100000001b3, 0x9E3779B97F4A7C15,
                          0xC2B2AE3D27D4EB4F, 0x165667B19E3779F9,
                          6364136223846793005, 2685821657736338717,
                          11400714819323198485, 1000003, 1000033,
                          16777619, 1099511628211) + tuple(extra):
                for fam in ("mult_xor", "mult_add", "weighted_sum"):
                    for init in inits:
                        bases.append({"family": fam, "prime": prime,
                                      "init": init})
            for base_spec in bases:
                for reverse in (False, True):
                    for after in afters:
                        # metadata consts only where a const is used
                        consts = [None]
                        if extra and (base_spec.get("init") == "const_i"
                                      or after in ("plus_const_i",
                                                   "xor_const_i")):
                            consts += extra[:4]
                        for const in consts:
                         for final in finals:
                            if base_spec["family"] in (
                                    "splitmix_combine",
                                    "murmur_combine", "xxh64_ids") \
                                    and final != "none":
                                continue
                            for mod in (bucket, 10_000_000) + tuple(
                                    extra_moduli):
                                for reduction in ("mod", "hi32_scale",
                                                  "hi64_scale"):
                                    for seed_base in seed_bases:
                                     for tok_off in token_offsets:
                                      # NJ_PYGRAPH05Q bound: specs
                                      # using a metadata constant
                                      # keep default offset/padding/
                                      # reduction (else multiplicative)
                                      if extra and (tok_off
                                          or padding == "vocab_plus1"
                                          or reduction != "mod") and (
                                          base_spec.get("prime") in extra
                                          or base_spec.get("base") in extra
                                          or const in extra
                                          or mod in extra_moduli):
                                          continue
                                      spec = {"kind": "ngram_hash",
                                           "seed_base": int(seed_base),
                                           "window": window,
                                           "padding": padding,
                                           **base_spec,
                                           "reverse": reverse,
                                           "after": after,
                                           "final": final,
                                           "modulus": int(mod),
                                           "reduction": reduction,
                                           "offset_per_i": int(bucket)}
                                      if const is not None:
                                          spec["const"] = int(const)
                                      if tok_off:
                                          spec["token_offset"] = int(
                                              tok_off)
                                      yield spec
def _discriminate_group(flat, rows, total_rows, start, end, window,
                        extra_consts=()):
    """Exact spec for ids[start:end] only, correct window, seed i/i-start."""
    bucket = total_rows // rows; tried = 0
    for spec in _ngram_candidates(rows, total_rows, windows=(window,),
            paddings=("minus1", "zero", "vocab", "vocab_plus1"),
            seed_bases=(0, start), extra_consts=extra_consts,
            token_offsets=(0, 1)):
        tried += 1
        key0 = _ngram_key(flat[0][0], window, spec["padding"])
        if _ngram_id(spec, key0, start, bucket) != flat[0][1][start]:
            continue
        ok = True
        for hist, ids in flat:
            key = _ngram_key(hist, window, spec["padding"])
            if [_ngram_id(spec, key, i, bucket)
                    for i in range(start, end)] != ids[start:end]:
                ok = False; break
        if ok:
            return {**spec, "start": start, "end": end}, tried
    return None, tried

# --- NJ_PYGRAPH05S: exact PLE metadata hash -----------------------
# GGUF qwen4exp.ple.*: head_offsets/head_vocab_sizes (primes ~1e7,
# cumulative), layer_multipliers (3), ngram_size=3, heads_per_ngram=8.
# Offline vs live probe data: pad=eos 248044, hash = XOR over window
# of token * layer_multipliers[distance from current] (current x
# mult[0], prev x mult[1], prev2 x mult[2]); bigram heads 0-7 use
# window2, trigram heads 8-15 window3; id = offset_i + hash % vocab_i.
def extract_ple_metadata(metadata):
    """Pure: ple.* fields from GGUF metadata dict, or None."""
    if not isinstance(metadata, dict): return None
    def find(suffix):
        for k, v in metadata.items():
            if k == suffix or k.endswith("." + suffix): return v
        return None
    off, voc = find("ple.head_offsets"), find("ple.head_vocab_sizes")
    mult = find("ple.layer_multipliers")
    if not (isinstance(off, list) and isinstance(voc, list)
            and isinstance(mult, list) and off and len(off) == len(voc)):
        return None
    return {"head_offsets": [int(x) for x in off],
            "head_vocab_sizes": [int(x) for x in voc],
            "layer_multipliers": [int(x) for x in mult],
            "ngram_size": int(find("ple.ngram_size") or len(mult)),
            "heads_per_ngram": int(find("ple.heads_per_ngram") or 8),
            "eos_token_id": find("ple.eos_token_id")}
def ple_metadata_indices(spec, history, rows, total_rows):
    """Pure: ids from exact ple metadata spec + history incl current."""
    rows, total_rows = int(rows), int(total_rows)
    off, voc = spec["head_offsets"], spec["head_vocab_sizes"]
    mult = spec["layer_multipliers"]
    ngram, heads = int(spec["ngram_size"]), int(spec["heads_per_ngram"])
    require(len(off) == rows and len(voc) == rows,
            f"BLOCKED: ple metadata heads {len(off)} != rows {rows}")
    require(rows == (ngram - 1) * heads,
            f"BLOCKED: ple metadata rows {rows} != (ngram-1)*heads "
            f"{(ngram - 1) * heads}")
    require(len(mult) >= ngram,
            "BLOCKED: ple layer_multipliers shorter than ngram_size")
    hist = [int(t) for t in history]
    require(hist, "BLOCKED: ple metadata needs token history")
    pad = int(spec.get("pad_token", 248044)) & _MASK64
    toff = int(spec.get("token_offset", 0))
    idx = [None] * rows
    for gi, window in enumerate(range(2, ngram + 1)):
        key = hist[-window:]
        key = [pad] * (window - len(key)) + key
        h = 0
        for pos, tok in enumerate(key):
            dist = window - 1 - pos
            mi = dist if spec.get("multiplier_order", "distance") \
                == "distance" else pos
            val = ((tok + toff) & _MASK64) * mult[mi] & _MASK64
            h = (h ^ val) if spec.get("combine", "xor") == "xor" \
                else (h + val) & _MASK64
        final = spec.get("final", "none")
        if final == "splitmix64": h = _splitmix64(h)
        elif final == "murmur_finalizer": h = _murmur_finalizer(h)
        elif final == "shift32": h >>= 32
        elif final != "none":
            raise RuntimeError(f"BLOCKED: ple metadata final {final!r}")
        for j in range(heads):
            i = gi * heads + j
            idx[i] = int(off[i]) + h % int(voc[i])
    require(all(v is not None and 0 <= v < total_rows for v in idx),
            f"BLOCKED: ple metadata ids out of range {idx}")
    return idx
def ple_metadata_layout(metadata):
    """Pure: exact row_layout spec from GGUF ple metadata, or None.
    Formula qualified offline vs live probe vectors (05S tests):
    pad=eos_token_id, XOR token*layer_multipliers[distance]."""
    meta = extract_ple_metadata(metadata)
    if meta is None or meta.get("eos_token_id") is None:
        return None
    spec = {"kind": "ple_metadata", **meta,
            "pad_token": int(meta["eos_token_id"]),
            "combine": "xor", "multiplier_order": "distance",
            "token_offset": 0, "final": "none"}
    return {"kind": "index_formula", "transpose": False,
            "exact": True, "source": "gguf_ple_metadata",
            "formula": spec}
def discriminate_ple_metadata(observations, rows, total_rows, metadata):
    """Pure: (exact_spec|None, tried). Small exact search over
    pad/combine/order/token_offset/final using metadata constants."""
    meta = extract_ple_metadata(metadata)
    if meta is None: return None, 0
    flat = []
    for obs in observations:
        seq = [int(t) for t in obs["sequence"]]
        for pos, ids in enumerate(obs["ids"]):
            flat.append((seq[:pos + 1], [int(x) for x in ids]))
    pads = []
    for p in (meta.get("eos_token_id"), 248044, 0, 248320, _MASK64, 1):
        if p is not None and int(p) not in pads: pads.append(int(p))
    tried = 0
    for pad in pads:
        for combine in ("xor", "sum"):
            for order in ("distance", "forward"):
                for toff in (0, 1):
                    for final in ("none", "splitmix64",
                                  "murmur_finalizer", "shift32"):
                        tried += 1
                        spec = {"kind": "ple_metadata", **meta,
                                "pad_token": pad, "combine": combine,
                                "multiplier_order": order,
                                "token_offset": toff, "final": final}
                        try:
                            if all(ple_metadata_indices(
                                    spec, hist, rows, total_rows) == ids
                                   for hist, ids in flat):
                                return spec, tried
                        except RuntimeError:
                            continue
    return None, tried
def discriminate_ngram_formula(observations, rows, total_rows,
                               extra_consts=(), ple_metadata=None):
    """Pure: (exact_spec|None, diagnostics). 05P: probe data shows
    ids0-7 bigram (prev,curr), ids8-15 trigram (prev2,prev,curr);
    discriminate each group with its correct window first, then fall
    back to single-window search. Exact = every observed position."""
    flat = []
    for obs in observations:
        seq = [int(t) for t in obs["sequence"]]
        require(len(obs["ids"]) == len(seq),
                "BLOCKED: ngram observation ids/sequence length "
                f"{len(obs['ids'])} != {len(seq)}")
        for pos, ids in enumerate(obs["ids"]):
            require(len(ids) == rows,
                    f"BLOCKED: ngram ids length {len(ids)} != {rows}")
            flat.append((seq[:pos + 1], [int(x) for x in ids]))
    _COMBINE_CACHE.clear()
    diag = {"window": discriminate_window(observations),
            "positions": len(flat), "candidates_tried": 0, "groups": {}}
    if ple_metadata is not None:
        mspec, mtried = discriminate_ple_metadata(
            observations, rows, total_rows, ple_metadata)
        diag["candidates_tried"] += mtried
        diag["ple_metadata"] = {"exact": mspec is not None,
                                "candidates_tried": mtried,
                                "spec": mspec}
        if mspec is not None:
            diag["groups"] = {
                "0-7/w2": {"exact": True, "candidates_tried": mtried,
                           "spec": mspec},
                "8-15/w3": {"exact": True, "candidates_tried": mtried,
                            "spec": mspec}}
            return mspec, diag
    if rows == 16:
        groups = []
        for start, end, window in ((0, 8, 2), (8, 16, 3)):
            spec, tried = _discriminate_group(
                flat, rows, total_rows, start, end, window,
                extra_consts=extra_consts)
            diag["candidates_tried"] += tried
            diag["groups"][f"{start}-{end-1}/w{window}"] = {
                "exact": spec is not None, "candidates_tried": tried,
                "spec": spec}
            groups.append(spec)
        if all(groups):
            return {"kind": "ngram_hash_split", "groups": groups}, diag
        # NJ_PYGRAPH05Q: skip single-window fallback only when the
        # observations themselves prove split windows (ids0-7 bigram
        # consistent, ids8-15 not bigram but trigram consistent, as
        # live 05P); otherwise fallback still runs.
        def _consistent(start, end, window):
            for padding in ("minus1", "zero", "vocab", "vocab_plus1"):
                seen, ok = {}, True
                for hist, ids in flat:
                    key = _ngram_key(hist, window, padding)
                    if key in seen and seen[key] != ids[start:end]:
                        ok = False; break
                    seen[key] = ids[start:end]
                if ok: return True
            return False
        if (_consistent(0, 8, 2) and not _consistent(8, 16, 2)
                and _consistent(8, 16, 3)):
            diag["fallback_skipped"] = "split windows proven rows16"
            return None, diag
    for spec in _ngram_candidates(
            rows, total_rows,
            paddings=("zero", "minus1", "vocab", "vocab_plus1"),
            extra_consts=extra_consts,
            token_offsets=(0, 1)):
        diag["candidates_tried"] += 1
        bucket = total_rows // rows
        key0 = _ngram_key(flat[0][0], spec["window"], spec["padding"])
        if _ngram_id(spec, key0, 0, bucket) != flat[0][1][0]:
            continue
        ok = True
        for hist, ids in flat:
            if ngram_formula_indices(spec, hist, rows, total_rows) != ids:
                ok = False; break
        if ok:
            return spec, diag
    return None, diag
