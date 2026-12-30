"""NJ_PYGRAPH05B reusable per-layer worker-boundary capture API.

Extracts block_smoke's script-local cb_eval patching into a reusable form:
a diagnostic context is created by temporarily wrapping the llama_cpp
context constructors so the context params carry our callback, then the
wrappers are removed immediately after construction. PythonModel's own
configuration is passed through unchanged; production config is not
modified. Observation is safe: scheduler ask callbacks read only header
metadata (name/op/shape/strides/params/source names/placement) and never
tensor data; data is copied only in the producer (ask=False) callback for
explicitly requested boundary tensors. Captured intermediates are oracle
boundaries for comparison only, never candidate graph inputs.

Statuses are separated (discovery / contract / arithmetic / economics /
formal). Capture success is discovery evidence only and never returns
arithmetic PASS. Norm-transfer gate preserved: formal qualification
stays BLOCKED while norm_transfer_direct is False.
"""
import json, os, re, statistics, sys, time
from pathlib import Path
import numpy as np
from .gguf import require, canonical_weight_name

PINNED_MODEL = "sha256-daea797ee6a0390bb39e5326cc8655400d2adaff038a9ef663991723546af1f5"
_LAYER_SUFFIX = re.compile(r"^(?P<base>.+?)-(?P<layer>\d+)$")
_BLK = re.compile(r"^blk\.(\d+)\.")

def layer_of_name(name):
    """Layer index from 'l_last-2' / 'blk.3.attn_q.weight', else None."""
    m = _BLK.match(name or "")
    if m: return int(m.group(1))
    m = _LAYER_SUFFIX.match(name or "")
    return int(m.group("layer")) if m else None

def _ptr_id(t):
    return int(t) if isinstance(t, int) else id(t)

def base_name(name):
    m = _LAYER_SUFFIX.match(name or "")
    return m.group("base") if m else name

def model_path():
    models = Path(os.environ.get("OLLAMA_MODELS",
                                 str(Path.home() / ".ollama/models")))
    manifest = (models / "manifests/registry.ollama.ai/library"
                / "qwen4/35b-a3b-q4_K_M")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    layer = next(i for i in data["layers"]
                 if i["mediaType"] == "application/vnd.ollama.image.model")
    path = models / "blobs" / layer["digest"].replace(":", "-")
    require(path.is_file() and path.name == PINNED_MODEL,
            f"Unqualified model identity: {path}")
    return path

PLE_INDEX_WEIGHT = "per_layer_token_embd.weight"
PLE_INDEX_COUNT = 16
PLE_INDEX_CAP = 4096

def capture_ple_index(binding, op, sources, src_ptrs, step, consumer):
    """NJ_PYGRAPH05M: targeted index capture. Only the GET_ROWS index
    operand whose weight is per_layer_token_embd.weight is read;
    unrelated integer tensors (e.g. empty rs_s_copy views) are ignored.
    Returns record dict or None. Empty vs oversized are distinct
    failures; exactly 16 indices required. Producer-time only: caller
    invokes from ask=False path."""
    if op != "GET_ROWS" or len(sources) < 2 or len(src_ptrs) < 2:
        return None
    if canonical_weight_name(sources[0]) != PLE_INDEX_WEIGHT:
        return None
    meta = binding.describe(src_ptrs[1])
    require(int(meta["type"]) in (24, 25, 26, 27),
            f"PLE index tensor not integer: {sources[1]} type {meta['type']}")
    size = 1
    for d in meta["shape"]: size *= int(d)
    require(size != 0, f"PLE index tensor empty: {sources[1]}")
    require(size <= PLE_INDEX_CAP,
            f"PLE index tensor oversized: {sources[1]} size {size} cap {PLE_INDEX_CAP}")
    ids = binding.read_ints(src_ptrs[1], cap=PLE_INDEX_CAP)
    require(len(ids) == PLE_INDEX_COUNT,
            f"Unexpected PLE index count: {len(ids)} != {PLE_INDEX_COUNT}")
    return {"step": step, "consumer": consumer, "weight": sources[0],
            "ids_name": sources[1], "ids_shape": list(meta["shape"]),
            "ids_type": int(meta["type"]), "ids": [int(x) for x in ids]}


class CaptureSession:
    """cb_eval session. interest(name, sources)->bool selects metadata
    records; data_names is a set of exact tensor names whose F32 data is
    copied at producer time. ask callbacks never read tensor data."""
    def __init__(self, binding, interest=None, data_names=(),
                 ordered=False, taint_prefix=None, taint_data_cap=0):
        self.b = binding
        self.interest = interest or (lambda name, sources: True)
        self.data_names = set(data_names)
        self.ordered = ordered          # append every record, with ids
        self.taint_prefix = taint_prefix  # source-name prefix seeding taint
        self.taint_data_cap = taint_data_cap  # max tainted F32 elements
        self.enabled = False
        self.step = -1
        self.records = []          # metadata dicts, JSON-safe
        self.data = {}             # (step, name) -> np.float32 copy
        self.tainted_data = {}     # (step, seq) -> np.float32 copy
        self.index_data = []       # NJ_PYGRAPH05L GET_ROWS id leaves
        self.probe_mode = False    # NJ_PYGRAPH05O targeted probes
        self.errors = []
        self._seen = set()
        self._seq = 0
        self._tainted = set()
        self._tainted_elements = 0
    def begin_step(self, step):
        self.step = step; self.enabled = True
        self._tainted = set()  # pointer ids are per-graph/step
    def end_step(self):
        self.enabled = False
        require(not self.errors, f"capture errors: {self.errors[:4]}")
    def _sources(self, t):
        return [self.b.name(s) for s in self.b.header(t).src if s]
    def evaluate(self, t, ask, user_data):
        if not self.enabled:
            return False if ask else True
        try:
            label = self.b.name(t)
            sources = self._sources(t)
            if self.probe_mode:
                # Only the per_layer_token_embd GET_ROWS consumer;
                # no records/data/taint copies during probes.
                wanted = any(canonical_weight_name(n) == PLE_INDEX_WEIGHT
                             for n in sources)
            else:
                wanted = label in self.data_names or self.interest(label, sources)
            if ask:
                return bool(wanted)   # metadata only; no data read
            if not wanted:
                return True
            info = self.b.describe(t)
            src_ids = [_ptr_id(x) for x in self.b.header(t).src if x]
            pairs = list(zip(src_ids, sources))
            ple_src = bool(self.taint_prefix) and any(
                n.startswith(self.taint_prefix) for _, n in pairs)
            # Merge-stop rule mirrors ple._tainted_ids.
            tainted = ple_src or (
                bool(self.taint_prefix)
                and any(i in self._tainted for i, _ in pairs)
                and not any(i not in self._tainted
                            and not n.startswith(self.taint_prefix)
                            for i, n in pairs))
            if tainted:
                self._tainted.add(_ptr_id(t))
            key = (self.step, label, info["op"], tuple(info["shape"]))
            if self.probe_mode:
                pass  # index capture below only; records unpolluted
            elif self.ordered or key not in self._seen:
                self._seen.add(key)
                self.records.append({
                    "step": self.step, "seq": self._seq,
                    "id": _ptr_id(t), "src_ids": src_ids,
                    "tainted": tainted, "name": label,
                    "base": base_name(label), "layer": layer_of_name(label),
                    "op": info["op"], "type": int(info["type"]),
                    "shape": list(info["shape"]),
                    "strides": list(info["strides"]),
                    "params": [int(x) for x in info["params"]],
                    "sources": sources, "placement": info["backend"],
                    "view_offs": int(info.get("view_offs", 0)),
                    # Header metadata of sources (no data read): lets
                    # trace classify no-producer leaves (e.g. unnamed
                    # integer token-ID leaf_1) by type/shape.
                    "src_meta": [{**d, "shape": list(d["shape"]),
                                  "strides": list(d["strides"]),
                                  "params": list(d["params"])}
                                 for d in (self.b.describe(x) for x in
                                           self.b.header(t).src if x)]})
            self._seq += 1
            if not self.probe_mode and tainted and self.taint_data_cap and int(info["type"]) == 0:
                size = int(np.prod(info["shape"]))
                require(self._tainted_elements + size
                        <= self.taint_data_cap,
                        "tainted data cap exceeded; raise cap explicitly")
                self._tainted_elements += size
                # Producer-time copy only; oracle evidence, never input.
                self.tainted_data[(self.step, self._seq - 1)] = \
                    self.b.read(t).copy()
            # NJ_PYGRAPH05M targeted: only per_layer_token_embd GET_ROWS
            # index operand; unrelated integer tensors ignored.
            src_ptrs = [x for x in self.b.header(t).src if x]
            rec = capture_ple_index(self.b, info["op"], sources,
                                    src_ptrs, self.step, label)
            if rec is not None:
                self.index_data.append(rec)
            if not self.probe_mode and label in self.data_names:
                require((self.step, label) not in self.data,
                        f"duplicate boundary tensor {label} step {self.step}")
                self.data[(self.step, label)] = self.b.read(t).copy()
            return True
        except Exception as exc:  # never corrupt worker; fail closed after
            self.errors.append(f"{self.step}:{exc!r}")
            return False if ask else True
    def boundary(self, step, name):
        require((step, name) in self.data,
                f"missing captured boundary {name} at step {step}; "
                f"observed data names: {sorted({n for _, n in self.data})}")
        return self.data[(step, name)]

def inject_callback(api, session, modules=None):
    """Wrap llama_cpp context constructors to inject cb_eval; returns
    (callback, unpatch). Wrappers must be removed right after the
    diagnostic context is constructed."""
    params_type = type(api.llama_context_default_params())
    callback_type = dict(params_type._fields_)["cb_eval"]
    callback = callback_type(session.evaluate)
    patches = []
    def wrap(original):
        def constructor(*args, **kwargs):
            for arg in list(args) + list(kwargs.values()):
                if isinstance(arg, params_type):
                    arg.cb_eval = callback
                    arg.cb_eval_user_data = None
            return original(*args, **kwargs)
        return constructor
    if modules is None:
        modules = [m for n, m in list(sys.modules.items())
                   if n == "llama_cpp" or n.startswith("llama_cpp.")]
    for module in modules:
        for symbol in ("llama_init_from_model", "llama_new_context_with_model"):
            original = getattr(module, symbol, None)
            if callable(original):
                patches.append((module, symbol, original))
                setattr(module, symbol, wrap(original))
    require(bool(patches), "BLOCKED: context callback injection unavailable "
                           "(no llama_cpp context constructor found)")
    def unpatch():
        while patches:
            module, symbol, original = patches.pop()
            setattr(module, symbol, original)
    return callback, unpatch

class DiagnosticModel:
    """PythonModel with capture callback; config passed through unchanged,
    injection wrappers removed immediately after construction."""
    def __init__(self, binding, session, path, **config):
        from tools.wec06b_python_model import PythonModel
        self.session = session
        _, unpatch = inject_callback(binding.api, session)
        try:
            self.rt = PythonModel(path, **config)
        finally:
            unpatch()
        self.api = binding.api
    def __enter__(self): return self
    def __exit__(self, *exc): self.rt.close()
    def decode(self, token, position):
        api, rt = self.api, self.rt
        batch = api.llama_batch_init(1, 0, 1)
        try:
            batch.n_tokens = 1
            batch.token[0] = int(token); batch.pos[0] = position
            batch.n_seq_id[0] = 1; batch.seq_id[0][0] = 0; batch.logits[0] = 1
            rc = api.llama_decode(rt.ctx, batch)
            require(rc == 0, f"decode failed: {rc}")
            api.llama_synchronize(rt.ctx)
            ptr = api.llama_get_logits_ith(rt.ctx, -1)
            require(bool(ptr), "missing logits")
            return np.ctypeslib.as_array(ptr, shape=(rt.n_vocab,)).copy()
        finally:
            api.llama_batch_free(batch)
    def forced_capture(self, sequences, step_base=1000):
        """NJ_PYGRAPH05O: teacher-force each sequence from reset state,
        capture targeted PLE ids per position. Returns observations."""
        observations = []
        step = step_base
        self.session.probe_mode = True
        try:
            for seq in sequences:
                seq = [int(t) for t in seq]
                self.rt.reset()
                ids = []
                for pos, tok in enumerate(seq):
                    before = len(self.session.index_data)
                    self.session.begin_step(step)
                    self.decode(tok, pos)
                    self.session.end_step()
                    recs = [r for r in self.session.index_data[before:]
                            if r["step"] == step]
                    require(len(recs) == 1,
                            "BLOCKED: PLE probe ids records "
                            f"{len(recs)} != 1 seq {seq} pos {pos}")
                    ids.append(recs[0]["ids"])
                    step += 1
                observations.append({"sequence": seq, "ids": ids})
        finally:
            self.session.probe_mode = False
            self.rt.reset()
        # NJ_PYGRAPH05S: summary only; full probe ids persist in the
        # contract ple_ngram_probe observations, not terminal paste.
        print("PLE_PROBE summary sequences", len(observations),
              "positions", sum(len(o["ids"]) for o in observations),
              flush=True)
        return observations
    def greedy_capture(self, count):
        """Bounded single-token prompt + greedy tokens, capture per step;
        instrumentation transparency: captured logits must equal a plain
        replay is caller's check; here tokens are committed from logits."""
        self.oracle_logits = []
        prompt = self.rt.tokenize(self.rt.render(
            "Explain why the sky appears blue.", False))
        tokens = [int(prompt[0])]
        self.rt.reset()
        for i in range(count):
            self.session.begin_step(i)
            logits = self.decode(tokens[i], i)
            self.oracle_logits.append(np.asarray(logits, np.float32))
            self.session.end_step()
            if i + 1 < count:
                tokens.append(int(np.argmax(logits)))
        print("TOKENS:", tokens, flush=True)
        return tokens

def exact(a, b):
    a = np.asarray(a); b = np.asarray(b)
    return a.shape == b.shape and bool(np.array_equal(
        a.view(np.uint32), b.view(np.uint32)))

def _finite(v):
    v = float(v)
    return v if np.isfinite(v) else str(v)

def boundary_diagnostics(candidate, reference):
    """Divergence diagnostics: candidate=actual, reference=expected.
    Pure; shape mismatch reported, never raises on arithmetic."""
    a = np.asarray(candidate); b = np.asarray(reference)
    d = {"exact": exact(a, b), "elements": int(b.size),
         "candidate_shape": list(a.shape), "reference_shape": list(b.shape),
         "different_words": None, "first_different_index": None,
         "expected_value": None, "actual_value": None,
         "max_abs_error": None, "relative_error": None}
    if a.shape != b.shape or a.size == 0:
        return d
    if a.dtype.itemsize == 4 and b.dtype.itemsize == 4:
        diff = a.view(np.uint32).ravel() != b.view(np.uint32).ravel()
    else:
        diff = a.ravel() != b.ravel()
    d["different_words"] = int(np.count_nonzero(diff))
    if d["different_words"]:
        i = int(np.argmax(diff))
        d["first_different_index"] = i
        d["expected_value"] = _finite(b.ravel()[i])
        d["actual_value"] = _finite(a.ravel()[i])
    delta = a.astype(np.float64) - b.astype(np.float64)
    d["max_abs_error"] = _finite(np.max(np.abs(delta))) if a.size else 0.0
    denom = float(np.linalg.norm(b.astype(np.float64)))
    d["relative_error"] = _finite(
        float(np.linalg.norm(delta)) / denom if denom else
        (0.0 if not np.any(delta) else float("inf")))
    return d

def compare_boundary(label, candidate, reference):
    d = boundary_diagnostics(candidate, reference)
    print("BOUNDARY", label, json.dumps(d), flush=True)
    require(d["exact"], "FIRST DIVERGENCE: " + label + " " + json.dumps(d))
    return d["exact"]

def statuses(discovery, arithmetic, economics):
    return {"discovery_status": discovery,
            "contract_validation_status": "BLOCKED: capture-derived "
                "contract not yet validated against arithmetic",
            "arithmetic_status": arithmetic,
            "economics_status": economics,
            "norm_transfer_direct": False,
            "formal_qualification_status": "BLOCKED: norm transfer not "
                "independently observed"}

def _windows_guard(what):
    require(os.name == "nt",
            f"BLOCKED: {what} requires installed Windows GGML worker")

def run_layer3_capture(count=2):
    """Live layer-3 metadata capture. Discovery evidence only."""
    _windows_guard("layer3 capture")
    from .backend import bind
    from .layer3_capture import is_layer3, summarize
    binding = bind(count)
    session = CaptureSession(binding, interest=is_layer3)
    path = model_path()
    with DiagnosticModel(binding, session, path, context=256, gpu_layers=1,
                         batch=32, ubatch=32, max_tokens=count,
                         seed=42) as dm:
        tokens = dm.greedy_capture(count)
    summary = summarize(session.records)
    summary.update(statuses("PASS: layer-3 metadata captured",
                            "BLOCKED: capture is metadata only",
                            "BLOCKED: no warm execution measured"))
    summary["tokens"] = tokens
    summary["records_detail"] = session.records
    out = Path(os.environ.get(
        "NJ_LAYER3_CAPTURE_OUT",
        "runtime/reports/ring3-verification/NJ_PYGRAPH05B/layer3-capture.json"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("LAYER3 CAPTURE records", summary["records"], "ops",
          summary["ops"], flush=True)
    print("LAYER3 WEIGHTS", summary["weights"], flush=True)
    print("NJ_PYGRAPH05B CAPTURE discovery", summary["discovery_status"],
          "arithmetic", summary["arithmetic_status"], "REPORT", out,
          flush=True)
    # Capture is not arithmetic qualification; never 0 here.
    return 2

# NJ_PYGRAPH05Y: generalized chain. Trunk is 40 blocks (0..39);
# block 40 is nextn/MTP and is never part of this chain. Every
# fourth block (3, 7, ..., 39) is conventional attention, the rest
# recurrent; PLE applies pre-block at layer 1 only (ple.layers=[1]
# in GGUF metadata, proven live 05U). No axis-2 claim for
# conventional blocks: they replay serially per token in both modes.
MAX_CHAIN_LAYERS = 40
# NJ_PYGRAPH05AB: chain count bound is the conventional block's
# proven manual-CUSTOM/KV-cache range (steps 0..255, 256-row cache,
# mask first half holds up to 256 completed positions). Longer
# counts need new selection evidence, not a bigger guard value.
MAX_CHAIN_COUNT = 256

def chain_context(count):
    """Oracle context for a chain run: never below the qualified
    256, always count + 128 headroom (greedy decode positions
    0..count-1 plus margin), so count128/256 cannot hit the old
    fixed context=256 ceiling."""
    require(type(count) is int and 2 <= count <= MAX_CHAIN_COUNT,
            "BLOCKED: chain count must be 2..%d, got %r"
            % (MAX_CHAIN_COUNT, count))
    return max(256, count + 128)

def layer_kind(layer):
    require(isinstance(layer, int) and 0 <= layer < MAX_CHAIN_LAYERS,
            f"BLOCKED: layer out of trunk range: {layer!r}")
    return "conventional" if (layer + 1) % 4 == 0 else "recurrent"

def chain_plan(n_layers):
    """[(layer, kind), ...] for layers 0..n_layers-1, fail closed."""
    require(isinstance(n_layers, int)
            and 2 <= n_layers <= MAX_CHAIN_LAYERS,
            "BLOCKED: --layers must be 2..%d (PLE layer1 included; "
            "nextn block excluded), got %r"
            % (MAX_CHAIN_LAYERS, n_layers))
    return [(layer, layer_kind(layer)) for layer in range(n_layers)]

def run_layers02(count=2, repeats=3):
    return _run_layers(count, repeats, n_layers=3)

def run_layers03(count=2, repeats=3):
    """NJ_PYGRAPH05W: layers 0-2 candidate chain + PLE + serial
    conventional layer 3 vs worker boundaries l_last-0..3.
    No axis-2 claim for layer 3."""
    return _run_layers(count, repeats, n_layers=4)

def run_layers(n_layers, count=16, repeats=3, final_head=False):
    """NJ_PYGRAPH05Y: generalized layers 0..n_layers-1 chain vs
    worker boundaries l_last-0..n_layers-1 at every layer.
    NJ_PYGRAPH05Z: final_head (layers40 only) adds final HC mixer
    + output logits vs result_norm/result_output/decode logits."""
    return _run_layers(count, repeats, n_layers=n_layers,
                       final_head=final_head)

def _run_layers(count=2, repeats=3, n_layers=4, final_head=False):
    """Live connected chain layers 0..n_layers-1 (recurrent serial +
    axis-2, conventional serial only, PLE pre-block layer1) vs
    captured worker block-output boundaries at every layer.
    Candidate inputs are GGUF embedding of committed token IDs and
    zero state only."""
    plan = chain_plan(n_layers)
    require(not final_head or n_layers == 40,
            "BLOCKED: final head qualified only on layers40 chain")
    label = ("layers02" if n_layers == 3 else
             "layers03" if n_layers == 4 else
             "layers40head" if final_head else f"layers{n_layers}")
    _windows_guard(label)
    context = chain_context(count)
    from .backend import bind, CHANNELS, HISTORY, STATE_SIZE
    from .gguf import WeightMap
    from .recurrent import make_graphs, mapped_weights, LAYER_ZERO_PROFILE
    binding = bind(count)
    chain_layers = tuple(layer for layer, _ in plan)
    names = {f"l_last-{layer}" for layer in chain_layers} | {"ple_embd"}
    if final_head:
        names |= {"result_norm", "result_output"}
    session = CaptureSession(binding, interest=lambda n, s: n in names,
                             data_names=names)
    path = model_path()
    with DiagnosticModel(binding, session, path, context=context,
                         gpu_layers=1, batch=32, ubatch=32,
                         max_tokens=count, seed=42) as dm:
        tokens = dm.greedy_capture(count)
        oracle_logits = list(getattr(dm, "oracle_logits", []))
    for layer in chain_layers:
        for i in range(count):
            session.boundary(i, f"l_last-{layer}")  # fail closed, named
    if final_head:
        require(len(oracle_logits) == count,
                "BLOCKED: oracle decode logits missing")
        for i in range(count):
            session.boundary(i, "result_norm")
            session.boundary(i, "result_output")
        for r in session.records:
            if r["name"] in ("result_norm", "result_output"):
                print("HEAD CAPTURE", r["step"], r["name"], r["op"],
                      r["shape"], r["placement"], r["sources"],
                      flush=True)
                break
    wm = WeightMap(path)
    cpu = binding.dev_init(binding.cpu_device, None)
    cuda = binding.dev_init(binding.cuda_device, None)
    require(bool(cpu) and bool(cuda), "backend init failed")
    graphs, setup = [], time.perf_counter()
    try:
        # blocks: (layer, kind, serial, batched) recurrent, or
        # (layer, kind, ConventionalBlock, None) conventional.
        blocks = []
        for layer, kind in plan:
            if kind == "conventional":
                from .conventional import ConventionalBlock
                conv = ConventionalBlock(binding, cpu, cuda, wm,
                                         layer=layer)
                graphs.append(conv)
                blocks.append((layer, kind, conv, None))
                print(f"LAYER{layer} WIRED serial conventional "
                      "attention; axis2 not claimed", flush=True)
                continue
            weights = mapped_weights(wm, layer)
            classes = make_graphs(binding, cpu, cuda, weights,
                                  LAYER_ZERO_PROFILE, layer=layer)
            tail = classes.BlockTail(wm); graphs.append(tail)
            # NJ_PYGRAPH05AE: grouped tail chunk4, batched only;
            # serial per-token BlockTail retained as reference.
            grouped_tail = classes.GroupedBlockTail(wm)
            graphs.append(grouped_tail)
            serial = classes.RecurrentBlock(
                wm, 1, tail=tail, attention=classes.CompleteAttention(1))
            batched = classes.RecurrentBlock(
                wm, count, tail=tail,
                attention=classes.CompleteAttention(count),
                lean=True, grouped_tail=grouped_tail)
            graphs += [serial.att, batched.att]
            blocks.append((layer, kind, serial, batched))
        emb_classes = make_graphs(binding, cpu, cuda, mapped_weights(wm, 0),
                                  LAYER_ZERO_PROFILE, layer=0)
        emb = emb_classes.Embedding(wm, count); graphs.append(emb)
        head = None
        if final_head:
            from .head import FinalHead
            head = FinalHead(binding, cpu, cuda, wm)
            graphs.append(head)
        # NJ_PYGRAPH05D: PLE contract auto-validated from capture
        # evidence (default ple-contract.json or NJ_PLE_CONTRACT).
        from .ple import (PleGraph, GroupedPleGraph,
                          load_adapted_contract,
                          validate_derivation)
        ple_contract = load_adapted_contract()
        # NJ_PYGRAPH05G: ple_embd derived from token IDs + GGUF only
        # via traced producer chain; token_embd-row assumption was
        # falsified live (05F). Missing derivation fails closed.
        derivation = validate_derivation(
            ple_contract.get("ple_embd_derivation"),
            require_layout=False)
        # NJ_PYGRAPH05S: layers02 self-sufficient -- exact PLE hash
        # parameters come from GGUF metadata, no ple-capture rerun.
        # ple_embd boundary comparison below decides arithmetic.
        from .ple import ple_metadata_layout
        layout = ple_metadata_layout(getattr(wm, "metadata", None))
        require(layout is not None,
                "BLOCKED: GGUF ple metadata missing/incomplete; "
                "cannot derive ple_embd indices")
        derivation["row_layout"] = {
            name: layout
            for name in derivation.get("row_gather_weights") or {}}
        derivation = validate_derivation(derivation,
                                         require_layout=True)
        print("PLE_EMBD LAYOUT from GGUF metadata exact formula",
              flush=True)
        deriv_graph = PleGraph(binding, cpu, cuda, wm, derivation)
        graphs.append(deriv_graph)
        print("PLE_EMBD DERIVATION ops", len(derivation["ops"]),
              "weights", sorted(derivation["weights"]),
              "row_gather", sorted(derivation["row_gather_weights"]),
              "row_layout", derivation.get("row_layout"), flush=True)
        def derive_ple_embd(token_list):
            from .ple import apply_layout_transpose
            rows = []
            for pos, tok in enumerate(token_list):
                out, _ = deriv_graph.run(
                    {"token_ids": np.zeros(1, np.int32)},
                    token_id=int(tok),
                    token_history=[int(t) for t in token_list[:pos + 1]])
                flat = np.asarray(out, np.float32).reshape(2048)
                for spec in (derivation.get("row_layout") or {}).values():
                    if spec.get("transpose"):
                        flat = apply_layout_transpose(flat, (128, 16, 1, 1))
                rows.append(flat)
            return np.stack(rows)
        t = time.perf_counter()
        ple = PleGraph(binding, cpu, cuda, wm, ple_contract)
        graphs.append(ple)
        # NJ_PYGRAPH05AC: grouped axis-2 PLE for batched mode only,
        # twiddle-proven exact at count128 (3.759s -> 0.131s);
        # serial mode keeps per-token PleGraph as reference.
        ple_grouped = GroupedPleGraph(binding, cpu, wm,
                                      ple_contract, count)
        graphs.append(ple_grouped)
        ple_setup_seconds = time.perf_counter() - t
        print("PLE WIRED insertion", ple_contract["insertion_point"],
              "combine", ple_contract["combine"],
              "state", ple_contract["state_semantics"],
              "axis2", ple_contract["axis2_layout"],
              "grouped_batched_only", True,
              "setup_seconds", ple_setup_seconds, flush=True)
        setup_seconds = time.perf_counter() - setup
        x0 = emb.run(tokens)
        ple_rows = derive_ple_embd(tokens)
        for i in range(count):
            # Derivation decided against oracle boundary before chain;
            # captured data is comparison only, never candidate input.
            compare_boundary(f"ple_embd derivation token{i}",
                             ple_rows[i],
                             session.boundary(i, "ple_embd"))
        def apply_ple(cur, hist, emb_rows):  # emb_rows: derived ple_embd
            # Serial per-token replay, captured layout; retained as
            # the independent reference. Batched mode uses grouped
            # axis-2 PLE (05AC, exact proven at count128 only).
            # hist: (9,8192) previous history rows, zero-init per chain.
            from .ple import apply_ple_output
            rows = []
            for i in range(count):
                out, _ = ple.run({
                    "ple_embd": emb_rows[i],
                    "residual": cur[i],
                    # ggml ne=[9,8192]: flat index t+9*j
                    "conv_history": hist.T.reshape(-1)})
                rows.append(apply_ple_output(
                    cur[i], out["main"], ple_contract["combine"]))
                hist = np.concatenate(
                    (hist[1:], out["aux"].reshape(1, 8192)), axis=0)
            return np.stack(rows), hist
        def run_chain(batched_mode, x, ple_embd_rows=None):
            if ple_embd_rows is None:
                ple_embd_rows = ple_rows
            states = {layer: (np.zeros((CHANNELS, HISTORY), np.float32),
                              np.zeros(STATE_SIZE, np.float32))
                      for layer, kind, _, _ in blocks
                      if kind == "recurrent"}
            ple_hist = np.zeros((9, 8192), np.float32)
            outs = []
            cur = x
            for layer, kind, serial, batched in blocks:
                if layer == 1:
                    # NJ_PYGRAPH05T: PLE is pre-block for layer1.
                    # Captured query RMS_NORM source is l_last-0
                    # reshaped and PLE ops precede layer1 block ops;
                    # ADD node_192 combines layer0 output + PLE,
                    # then layer1 consumes it. Post-block was wrong.
                    if batched_mode:
                        # 05AC grouped PLE assumes zero history at
                        # chunk start; anything else fails closed.
                        require(np.array_equal(
                            ple_hist,
                            np.zeros((9, 8192), np.float32)),
                            "BLOCKED: grouped PLE nonzero incoming "
                            "conv history not wired")
                        cur, ple_hist = ple_grouped.run_grouped(
                            ple_embd_rows, cur)
                    else:
                        cur, ple_hist = apply_ple(cur, ple_hist,
                                                  ple_embd_rows)
                if kind == "conventional":
                    serial.reset()
                    cur = np.stack([serial.run(cur[i], i)["block_output"]
                                    for i in range(count)])
                else:
                    hist, state = states[layer]
                    if batched_mode:
                        cur, hist, state = batched.run(cur, hist, state)
                    else:
                        rows = []
                        for i in range(count):
                            row, hist, state = serial.run(
                                cur[i:i+1], hist, state)
                            rows.append(row)
                        cur = np.concatenate(rows)
                    states[layer] = (hist, state)
                outs.append(cur.copy())
            return outs, states
        modes = (("serial", False),
                 ("axis2+serial3" if n_layers == 4 else
                  "axis2" if n_layers == 3 else "axis2+serial-conv",
                  True))
        for mode, batched_mode in modes:
            outs, _ = run_chain(batched_mode, x0)
            for layer in chain_layers:
                for i in range(count):
                    compare_boundary(
                        f"{mode} layer{layer} token{i} block_output",
                        outs[layer][i],
                        session.boundary(i, f"l_last-{layer}"))
            if final_head:
                norms, logits = head.run_rows(outs[-1])
                for i in range(count):
                    compare_boundary(
                        f"{mode} final_head token{i} result_norm",
                        norms[i], session.boundary(i, "result_norm"))
                    compare_boundary(
                        f"{mode} final_head token{i} logits",
                        logits[i], session.boundary(i, "result_output"))
                    compare_boundary(
                        f"{mode} final_head token{i} decode_logits",
                        logits[i], oracle_logits[i])
        # Mutation locality + restoration on connected chain (axis-2).
        base, _ = run_chain(True, x0)
        mut_tokens = list(tokens)
        mut_tokens[-1] = (mut_tokens[-1] + 1) % 248320
        mut, _ = run_chain(True, emb.run(mut_tokens),
                           derive_ple_embd(mut_tokens))
        require(exact(mut[-1][:-1], base[-1][:-1]),
                "mutation leaked before corrupted token")
        require(not exact(mut[-1][-1], base[-1][-1]),
                "mutation undetected at final layer output")
        restored, _ = run_chain(True, x0)
        require(exact(restored[-1], base[-1]), "restoration not exact")
        if final_head:
            _, base_logits = head.run_rows(base[-1])
            _, mut_logits = head.run_rows(mut[-1])
            _, rest_logits = head.run_rows(restored[-1])
            require(exact(mut_logits[:-1], base_logits[:-1]),
                    "head mutation leaked before corrupted token")
            require(not exact(mut_logits[-1], base_logits[-1]),
                    "head mutation undetected in logits")
            require(exact(rest_logits, base_logits),
                    "head restoration logits not exact")
            print("FINAL HEAD MUTATION AND RESTORATION: PASS",
                  flush=True)
        print("MUTATION AND RESTORATION: PASS", flush=True)
        serial_t, batch_t = [], []
        for _ in range(repeats):
            t = time.perf_counter(); run_chain(False, x0)
            serial_t.append(time.perf_counter() - t)
            t = time.perf_counter(); run_chain(True, x0)
            batch_t.append(time.perf_counter() - t)
        sm, bm = statistics.median(serial_t), statistics.median(batch_t)
        head_median = None
        if final_head:
            head_t = []
            for _ in range(repeats):
                t = time.perf_counter(); head.run_rows(base[-1])
                head_t.append(time.perf_counter() - t)
            head_median = statistics.median(head_t)
        result = {"count": count, "context": context,
                  "tokens": tokens,
                  "graph_setup_seconds": setup_seconds,
                  "ple_wired": True,
                  "ple_grouped": True,
                  "ple_grouped_mode": "axis2 batched only; serial "
                                      "per-token retained; exact "
                                      "proven count128, other "
                                      "counts live-decided",
                  "ple_setup_seconds": ple_setup_seconds,
                  "grouped_tail": True,
                  "grouped_tail_mode": "chunk4 batched recurrent "
                                       "only; serial per-token "
                                       "retained; exact proven "
                                       "layer0 count128, other "
                                       "layers/counts live-decided; "
                                       "chunk8 inexact, do not raise",
                  "lean_readback": True,
                  "lean_readback_mode": "batched recurrent only; "
                                        "serial/audit full readback "
                                        "retained; exact proven "
                                        "layer0 count128, other "
                                        "layers/counts live-decided",
                  "serial_median": sm, "batch_median": bm,
                  "speedup": sm / bm, "arithmetic_exact": True,
                  "profile_note": "recurrent layers use layer-zero "
                                  "profile; boundary comparison at "
                                  "every layer is the qualification",
                  "n_layers": n_layers,
                  "conventional_layers": [l for l, k in plan
                                          if k == "conventional"],
                  "recurrent_layers": [l for l, k in plan
                                       if k == "recurrent"],
                  "ple_layer": 1,
                  "layer3_serial": n_layers >= 4,
                  "axis2_conventional_claimed": False,
                  "axis2_layer3_claimed": False,
                  "final_head": bool(final_head),
                  "head_output_weight": (head.output_name
                                         if final_head else None),
                  "head_median": head_median,
                  **statuses("PASS",
                             f"PASS: layers0-{n_layers - 1} serial "
                             "(+axis2 recurrent) bit-exact vs worker "
                             "boundaries at every layer"
                             + (" + final head result_norm/logits "
                                "bit-exact vs oracle" if final_head
                                else ""),
                             "PASS: warm serial vs axis2 measured")}
        out = Path("runtime/reports/ring3-verification/NJ_PYGRAPH05B/"
                   + ("layers02.json" if n_layers == 3 else
                      "layers03.json" if n_layers == 4 else
                      "layers40-head.json" if final_head else
                      f"layers{n_layers}.json"))
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(label.upper() + "_RESULT", json.dumps(result), flush=True)
        print("NJ_PYGRAPH05Z" if final_head else
              "NJ_PYGRAPH05Y" if n_layers not in (3, 4) else
              "NJ_PYGRAPH05W" if n_layers == 4 else "NJ_PYGRAPH05B",
              label.upper(), "arithmetic PASS formal BLOCKED "
              "(norm transfer) REPORT", out, flush=True)
        return 2  # formal gate: norm transfer not independently observed
    finally:
        for g in reversed(graphs):
            try: g.close()
            except Exception: pass
        binding.backend_free(cuda); binding.backend_free(cpu)

def _discriminate_ple_layout(binding, wm, derivation, tokens, session, probes=(), extra_consts=()):
    """NJ_PYGRAPH05K: try candidate row layouts through actual GGML
    derivation replay vs captured oracle ple_embd (comparison only).
    Records exact layout in derivation; fail closed if none exact."""
    import copy
    from .ple import (PleGraph, candidate_layouts, discriminate_layouts,
                      apply_layout_transpose, discriminate_index_formula,
                      discriminate_ngram_formula)
    gather = sorted(derivation.get("row_gather_weights") or {})
    require(len(gather) == 1,
            f"BLOCKED: ple_embd layout discrimination needs exactly "
            f"one row-gather weight, got {gather}")
    name = gather[0]
    item = wm.item(name)
    get_rows = [o for o in derivation["ops"] if o["op"] == "GET_ROWS"]
    require(len(get_rows) == 1,
            "BLOCKED: ple_embd layout discrimination needs one GET_ROWS")
    out_shape = get_rows[0]["shape"]
    # NJ_PYGRAPH05L: actual GET_ROWS ids leaf values (oracle evidence).
    rows_n = int(out_shape[1])
    observed = []
    for i, tok in enumerate(tokens):
        recs = [r for r in getattr(session, "index_data", [])
                if r["step"] == i and r["weight"] == name]
        print("PLE_EMBD IDS step", i, "token", int(tok),
              "records", [(r["ids_name"], r["ids_shape"], r["ids"])
                          for r in recs], flush=True)
        if len(recs) == 1 and len(recs[0]["ids"]) == rows_n:
            observed.append(recs[0]["ids"])
    formula_spec, formula_diag = None, None
    if len(observed) == len(tokens):
        formula_spec, formula_diag = discriminate_index_formula(
            tokens, observed, rows_n, int(item["shape"][1]),
            extra_consts=extra_consts)
        print("PLE_EMBD BUCKET size", formula_diag["bucket_size"],
              flush=True)
        print("PLE_EMBD CONTEXT DEPENDENCE",
              formula_diag["context_dependence"], flush=True)
        print("PLE_EMBD INDEX FORMULA", formula_spec,
              "candidates_tried", len(formula_diag["candidates_tried"]),
              flush=True)
    else:
        print("PLE_EMBD IDS BLOCKED: no unique bounded ids record per "
              "step for", name, flush=True)
    # NJ_PYGRAPH05O: ngram formula over probe + greedy observations.
    ngram_spec, ngram_diag = None, None
    if probes and len(observed) == len(tokens):
        all_obs = list(probes) + [{"sequence": list(tokens),
                                   "ids": observed}]
        ngram_spec, ngram_diag = discriminate_ngram_formula(
            all_obs, rows_n, int(item["shape"][1]),
            extra_consts=extra_consts,
            ple_metadata=getattr(wm, "metadata", None))
        print("PLE_EMBD WINDOW", json.dumps(
            ngram_diag["window"]["minimal_consistent"]),
            "positions", ngram_diag["positions"], flush=True)
        for gname, g in ngram_diag.get("groups", {}).items():
            print("PLE_EMBD NGRAM GROUP", gname, "exact", g["exact"],
                  "candidates_tried", g["candidates_tried"], flush=True)
        print("PLE_EMBD NGRAM FORMULA", ngram_spec,
              "candidates_tried", ngram_diag["candidates_tried"],
              flush=True)
        derivation["ple_ngram_probe"] = {
            "observations": all_obs,
            "window": ngram_diag["window"],
            "candidates_tried": ngram_diag["candidates_tried"],
            "formula": ngram_spec,
            "groups": ngram_diag.get("groups", {})}
    cands = candidate_layouts(item["shape"], out_shape)
    if ngram_spec is not None:
        cands = [{"kind": "index_formula", "transpose": False,
                  "formula": ngram_spec,
            "groups": ngram_diag.get("groups", {})}]
    elif formula_spec is not None:
        cands = [{"kind": "index_formula", "transpose": False,
                  "formula": formula_spec}] + cands
    cpu = binding.dev_init(binding.cpu_device, None)
    cuda = binding.dev_init(binding.cuda_device, None)
    require(bool(cpu) and bool(cuda), "backend init failed")
    try:
        def evaluate(cand):
            trial = copy.deepcopy(derivation)
            trial["row_layout"] = {name: {**cand, "exact": False}}
            graph = PleGraph(binding, cpu, cuda, wm, trial)
            try:
                diags = []
                for i, tok in enumerate(tokens):
                    out, _ = graph.run(
                        {"token_ids": np.zeros(1, np.int32)},
                        token_id=int(tok),
                        token_history=[int(t) for t in tokens[:i + 1]])
                    flat = np.asarray(out, np.float32).reshape(-1)
                    if cand["transpose"]:
                        flat = apply_layout_transpose(flat, out_shape)
                    diags.append(boundary_diagnostics(
                        flat, session.boundary(i, "ple_embd")))
                return diags
            finally:
                graph.close()
        exact_cand, results = discriminate_layouts(cands, evaluate)
    finally:
        binding.backend_free(cuda); binding.backend_free(cpu)
    for r in results:
        d0 = r["diagnostics"][0] if r["diagnostics"] else {}
        print("PLE_EMBD LAYOUT CANDIDATE", r["candidate"],
              "token0 different_words", d0.get("different_words"),
              "relative_error", d0.get("relative_error"), flush=True)
    require(exact_cand is not None,
            "BLOCKED: no ple_embd row layout exact against oracle "
            f"for {name} dims {item['shape']} type {item['type']}; "
            f"observed_ids={observed} tokens={list(tokens)}; "
            "candidates tried: "
            + ",".join(f"{r['candidate']['kind']}"
                       f"{'/T' if r['candidate']['transpose'] else ''}"
                       for r in results))
    rows = int(out_shape[1])
    derivation["row_layout"] = {name: {
        **exact_cand, "exact": True, "rows_per_token": rows,
        "vocab": int(item["shape"][1]) // rows,
        "weight_dims": list(item["shape"]),
        "weight_type": int(item["type"])}}
    print("PLE_EMBD LAYOUT EXACT", name, derivation["row_layout"][name],
          flush=True)
    return derivation

def _dump_gguf_metadata(wm):
    """NJ_PYGRAPH05Q/R: dump GGUF metadata KV, highlight ple/ngram/
    hash keys, harvest numeric constants for discrimination.
    Returns (highlights, extra_consts)."""
    from .gguf import metadata_highlights, metadata_constants
    highlights = metadata_highlights(wm.metadata)
    extra_consts = metadata_constants(
        wm.metadata, cap=8, highlighted_only=True)
    print("GGUF METADATA keys", len(wm.metadata),
          sorted(wm.metadata), flush=True)
    # NJ_PYGRAPH05S: full metadata persists in contract JSON;
    # terminal gets highlights only (paste burden).
    print("GGUF METADATA HIGHLIGHTS ple/ngram/hash",
          json.dumps(highlights, default=str)[:2000], flush=True)
    print("PLE_EMBD METADATA CONSTANTS for discrimination",
          extra_consts, flush=True)
    return highlights, extra_consts

def run_ple_capture(count=2):
    """NJ_PYGRAPH05C: ordered full-graph metadata capture; PLE contract
    extraction. Discovery only, exit 2; arithmetic BLOCKED until the
    emitted contract's undecidable fields are validated."""
    _windows_guard("ple capture")
    require(count in (8, 16),
            "BLOCKED: ple-capture count>=8 required for PLE hash "
            "index discrimination (05N), got %r" % (count,))
    from .backend import bind
    from .gguf import WeightMap
    from .ple import (extract_contract, trace_derivation,
                      PLE_PREFIX, PLE_WEIGHTS)
    binding = bind(count)
    names = {"l_last-0", "l_last-1", "ple_embd"}
    session = CaptureSession(binding, interest=lambda n, s: True,
                             data_names=names, ordered=True,
                             taint_prefix=PLE_PREFIX,
                             taint_data_cap=8_000_000)
    path = model_path()
    with DiagnosticModel(binding, session, path, context=256, gpu_layers=1,
                         batch=32, ubatch=32, max_tokens=count,
                         seed=42) as dm:
        tokens = dm.greedy_capture(count)
        from .ple import PLE_PROBE_SEQUENCES
        probes = dm.forced_capture(PLE_PROBE_SEQUENCES)
    wm = WeightMap(path)
    highlights, extra_consts = _dump_gguf_metadata(wm)
    gguf_weights = {}
    for w in PLE_WEIGHTS:
        item = wm.item("blk.1." + w)
        gguf_weights["blk.1." + w] = {
            "name": "blk.1." + w, "shape": list(item["shape"]),
            "type": int(item["type"]), "strides": list(item["strides"]),
            "bytes": int(item["raw"].nbytes)}
        print("PLE WEIGHT", "blk.1." + w, item["shape"], item["type"],
              item["raw"].nbytes, flush=True)
    # NJ_PYGRAPH05G: trace ple_embd producer chain to token IDs/GGUF.
    embd_names = sorted(n for n in wm.index
                        if "embd" in n or "ple" in n)
    print("GGUF EMBD/PLE WEIGHTS", embd_names, flush=True)
    gguf_all = {}
    for n in wm.index:  # any GGUF weight may be a chain leaf
        item = wm.item(n)
        gguf_all[n] = {"name": n, "shape": list(item["shape"]),
                       "type": int(item["type"]),
                       "strides": list(item["strides"]),
                       "bytes": int(item["raw"].nbytes)}
    derivation, derivation_error = None, None
    try:
        derivation = trace_derivation(session.records, gguf_all)
    except RuntimeError as exc:
        derivation_error = str(exc)
    # NJ_PYGRAPH05K: print GGUF dims/type of derivation weights and
    # discriminate row layouts against oracle ple_embd data.
    if derivation:
        for name in sorted(derivation["weights"]):
            item = wm.item(name)
            print("PLE_EMBD WEIGHT", name, "dims", item["shape"],
                  "type", item["type"], "strides", item["strides"],
                  "bytes", int(item["raw"].nbytes), flush=True)
        try:
            derivation = _discriminate_ple_layout(
                binding, wm, derivation, tokens, session, probes,
                extra_consts=extra_consts)
        except RuntimeError as exc:
            derivation_error = str(exc)
            print("PLE_EMBD LAYOUT BLOCKED:", derivation_error,
                  flush=True)
    contract = extract_contract(session.records, gguf_weights)
    contract["ple_embd_derivation"] = derivation
    contract["ple_embd_derivation_error"] = derivation_error
    if derivation:
        for o in derivation["ops"]:
            print("PLE_EMBD OP", o["index"], o["op"], o["name"],
                  o["shape"], o["placement"], "src",
                  [(x["kind"], x["ref"]) for x in o["sources"]],
                  "params", o["params"][:4], flush=True)
        print("PLE_EMBD DERIVATION", derivation["derivation_status"],
              "weights", sorted(derivation["weights"]), flush=True)
    else:
        print("PLE_EMBD DERIVATION BLOCKED:", derivation_error,
              flush=True)
    contract["gguf_metadata"] = wm.metadata
    contract["gguf_metadata_highlights"] = highlights
    contract["gguf_metadata_constants"] = extra_consts
    contract["tokens"] = tokens
    contract["tainted_tensors_copied"] = len(session.tainted_data)
    out = Path(os.environ.get(
        "NJ_PLE_CONTRACT_OUT",
        "runtime/reports/ring3-verification/NJ_PYGRAPH05C/ple-contract.json"))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(contract, indent=2), encoding="utf-8")
    for o in contract["ops"]:
        print("PLE OP", o["index"], o["op"], o["name"], o["shape"],
              o["placement"], "src",
              [(s["kind"], s["ref"]) for s in o["sources"]], flush=True)
    print("PLE INPUTS", json.dumps(contract["inputs"]), flush=True)
    print("PLE OUTPUTS", json.dumps(contract["outputs"]), flush=True)
    print("NJ_PYGRAPH05C PLE-CAPTURE discovery PASS arithmetic BLOCKED "
          "missing", ",".join(contract["missing_fields"]),
          "CONTRACT", out, flush=True)
    return 2  # discovery only; never arithmetic PASS from capture
