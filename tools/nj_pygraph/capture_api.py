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
from .gguf import require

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
            if self.ordered or key not in self._seen:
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
                    "sources": sources, "placement": info["backend"]})
            self._seq += 1
            if tainted and self.taint_data_cap and int(info["type"]) == 0:
                size = int(np.prod(info["shape"]))
                require(self._tainted_elements + size
                        <= self.taint_data_cap,
                        "tainted data cap exceeded; raise cap explicitly")
                self._tainted_elements += size
                # Producer-time copy only; oracle evidence, never input.
                self.tainted_data[(self.step, self._seq - 1)] = \
                    self.b.read(t).copy()
            if label in self.data_names:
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
    def greedy_capture(self, count):
        """Bounded single-token prompt + greedy tokens, capture per step;
        instrumentation transparency: captured logits must equal a plain
        replay is caller's check; here tokens are committed from logits."""
        prompt = self.rt.tokenize(self.rt.render(
            "Explain why the sky appears blue.", False))
        tokens = [int(prompt[0])]
        self.rt.reset()
        for i in range(count):
            self.session.begin_step(i)
            logits = self.decode(tokens[i], i)
            self.session.end_step()
            if i + 1 < count:
                tokens.append(int(np.argmax(logits)))
        print("TOKENS:", tokens, flush=True)
        return tokens

def exact(a, b):
    a = np.asarray(a); b = np.asarray(b)
    return a.shape == b.shape and bool(np.array_equal(
        a.view(np.uint32), b.view(np.uint32)))

def compare_boundary(label, candidate, reference):
    ok = exact(candidate, reference)
    print("BOUNDARY", label, json.dumps(
        {"exact": ok, "elements": int(np.asarray(reference).size)}),
        flush=True)
    require(ok, "FIRST DIVERGENCE: " + label)
    return ok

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

def run_layers02(count=2, repeats=3):
    """Live layers 0-2: candidate GGML graphs (serial + axis-2) vs
    captured worker block-output boundaries. Candidate inputs are GGUF
    embedding of committed token IDs and zero state only."""
    _windows_guard("layers02")
    require(count in (1, 2, 4, 8, 16), "count 1/2/4/8/16")
    from .backend import bind, CHANNELS, HISTORY, STATE_SIZE
    from .gguf import WeightMap
    from .recurrent import make_graphs, mapped_weights, LAYER_ZERO_PROFILE
    binding = bind(count)
    names = {f"l_last-{layer}" for layer in (0, 1, 2)} | {"ple_embd"}
    session = CaptureSession(binding, interest=lambda n, s: n in names,
                             data_names=names)
    path = model_path()
    with DiagnosticModel(binding, session, path, context=256, gpu_layers=1,
                         batch=32, ubatch=32, max_tokens=count,
                         seed=42) as dm:
        tokens = dm.greedy_capture(count)
    for layer in (0, 1, 2):
        for i in range(count):
            session.boundary(i, f"l_last-{layer}")  # fail closed, named
    wm = WeightMap(path)
    cpu = binding.dev_init(binding.cpu_device, None)
    cuda = binding.dev_init(binding.cuda_device, None)
    require(bool(cpu) and bool(cuda), "backend init failed")
    graphs, setup = [], time.perf_counter()
    try:
        layers = []
        for layer in (0, 1, 2):
            weights = mapped_weights(wm, layer)
            classes = make_graphs(binding, cpu, cuda, weights,
                                  LAYER_ZERO_PROFILE, layer=layer)
            tail = classes.BlockTail(wm); graphs.append(tail)
            serial = classes.RecurrentBlock(
                wm, 1, tail=tail, attention=classes.CompleteAttention(1))
            batched = classes.RecurrentBlock(
                wm, count, tail=tail,
                attention=classes.CompleteAttention(count))
            graphs += [serial.att, batched.att]
            layers.append((serial, batched))
        emb_classes = make_graphs(binding, cpu, cuda, mapped_weights(wm, 0),
                                  LAYER_ZERO_PROFILE, layer=0)
        emb = emb_classes.Embedding(wm, count); graphs.append(emb)
        # NJ_PYGRAPH05D: PLE contract auto-validated from capture
        # evidence (default ple-contract.json or NJ_PLE_CONTRACT).
        from .ple import PleGraph, load_adapted_contract
        ple_contract = load_adapted_contract()
        t = time.perf_counter()
        ple = PleGraph(binding, cpu, cuda, wm, ple_contract)
        graphs.append(ple)
        ple_setup_seconds = time.perf_counter() - t
        print("PLE WIRED insertion", ple_contract["insertion_point"],
              "combine", ple_contract["combine"],
              "state", ple_contract["state_semantics"],
              "axis2", ple_contract["axis2_layout"],
              "setup_seconds", ple_setup_seconds, flush=True)
        setup_seconds = time.perf_counter() - setup
        x0 = emb.run(tokens)
        for i in range(count):
            # ple_embd derivation decided against oracle boundary;
            # captured data is comparison only, never candidate input.
            compare_boundary(f"ple_embd derivation token{i}",
                             x0[i, :2048],
                             session.boundary(i, "ple_embd"))
        def apply_ple(cur, hist, emb_rows):
            # Per-token replay, captured layout; axis-2 PLE not claimed.
            # hist: (9,8192) previous history rows, zero-init per chain.
            from .ple import apply_ple_output
            rows = []
            for i in range(count):
                out, _ = ple.run({
                    "ple_embd": emb_rows[i, :2048],
                    "residual": cur[i],
                    # ggml ne=[9,8192]: flat index t+9*j
                    "conv_history": hist.T.reshape(-1)})
                rows.append(apply_ple_output(
                    cur[i], out["main"], ple_contract["combine"]))
                hist = np.concatenate(
                    (hist[1:], out["aux"].reshape(1, 8192)), axis=0)
            return np.stack(rows), hist
        def run_chain(batched_mode, x):
            states = [(np.zeros((CHANNELS, HISTORY), np.float32),
                       np.zeros(STATE_SIZE, np.float32)) for _ in layers]
            ple_hist = np.zeros((9, 8192), np.float32)
            outs = []
            cur = x
            for li, (serial, batched) in enumerate(layers):
                hist, state = states[li]
                if batched_mode:
                    cur, hist, state = batched.run(cur, hist, state)
                else:
                    rows = []
                    for i in range(count):
                        row, hist, state = serial.run(
                            cur[i:i+1], hist, state)
                        rows.append(row)
                    cur = np.concatenate(rows)
                if li == 1:
                    cur, ple_hist = apply_ple(cur, ple_hist, x)
                states[li] = (hist, state)
                outs.append(cur.copy())
            return outs, states
        for mode, batched_mode in (("serial", False), ("axis2", True)):
            outs, _ = run_chain(batched_mode, x0)
            for layer in (0, 1, 2):
                for i in range(count):
                    compare_boundary(
                        f"{mode} layer{layer} token{i} block_output",
                        outs[layer][i],
                        session.boundary(i, f"l_last-{layer}"))
        # Mutation locality + restoration on connected chain (axis-2).
        base, _ = run_chain(True, x0)
        mut_tokens = list(tokens)
        mut_tokens[-1] = (mut_tokens[-1] + 1) % 248320
        mut, _ = run_chain(True, emb.run(mut_tokens))
        require(exact(mut[-1][:-1], base[-1][:-1]),
                "mutation leaked before corrupted token")
        require(not exact(mut[-1][-1], base[-1][-1]),
                "mutation undetected at layer-2 output")
        restored, _ = run_chain(True, x0)
        require(exact(restored[-1], base[-1]), "restoration not exact")
        print("MUTATION AND RESTORATION: PASS", flush=True)
        serial_t, batch_t = [], []
        for _ in range(repeats):
            t = time.perf_counter(); run_chain(False, x0)
            serial_t.append(time.perf_counter() - t)
            t = time.perf_counter(); run_chain(True, x0)
            batch_t.append(time.perf_counter() - t)
        sm, bm = statistics.median(serial_t), statistics.median(batch_t)
        result = {"count": count, "tokens": tokens,
                  "graph_setup_seconds": setup_seconds,
                  "ple_wired": True,
                  "ple_setup_seconds": ple_setup_seconds,
                  "serial_median": sm, "batch_median": bm,
                  "speedup": sm / bm, "arithmetic_exact": True,
                  "profile_note": "layers1-2 use layer-zero profile; "
                                  "boundary comparison is the qualification",
                  **statuses("PASS", "PASS: layers0-2 serial+axis2 "
                             "bit-exact vs worker boundaries",
                             "PASS: warm serial vs axis2 measured")}
        out = Path("runtime/reports/ring3-verification/NJ_PYGRAPH05B/"
                   "layers02.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print("LAYERS02_RESULT", json.dumps(result), flush=True)
        print("NJ_PYGRAPH05B LAYERS02 arithmetic PASS formal BLOCKED "
              "(norm transfer) REPORT", out, flush=True)
        return 2  # formal gate: norm transfer not independently observed
    finally:
        for g in reversed(graphs):
            try: g.close()
            except Exception: pass
        binding.backend_free(cuda); binding.backend_free(cpu)

def run_ple_capture(count=2):
    """NJ_PYGRAPH05C: ordered full-graph metadata capture; PLE contract
    extraction. Discovery only, exit 2; arithmetic BLOCKED until the
    emitted contract's undecidable fields are validated."""
    _windows_guard("ple capture")
    require(count in (1, 2, 4, 8, 16), "count 1/2/4/8/16")
    from .backend import bind
    from .gguf import WeightMap
    from .ple import extract_contract, PLE_PREFIX, PLE_WEIGHTS
    binding = bind(count)
    names = {"l_last-0", "l_last-1"}
    session = CaptureSession(binding, interest=lambda n, s: True,
                             data_names=names, ordered=True,
                             taint_prefix=PLE_PREFIX,
                             taint_data_cap=8_000_000)
    path = model_path()
    with DiagnosticModel(binding, session, path, context=256, gpu_layers=1,
                         batch=32, ubatch=32, max_tokens=count,
                         seed=42) as dm:
        tokens = dm.greedy_capture(count)
    wm = WeightMap(path)
    gguf_weights = {}
    for w in PLE_WEIGHTS:
        item = wm.item("blk.1." + w)
        gguf_weights["blk.1." + w] = {
            "name": "blk.1." + w, "shape": list(item["shape"]),
            "type": int(item["type"]), "strides": list(item["strides"]),
            "bytes": int(item["raw"].nbytes)}
        print("PLE WEIGHT", "blk.1." + w, item["shape"], item["type"],
              item["raw"].nbytes, flush=True)
    contract = extract_contract(session.records, gguf_weights)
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
