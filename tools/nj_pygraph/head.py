"""NJ_PYGRAPH05AA: final head for layers40 chain (05Z + mixer CUDA).

Upstream qwen4exp has no output_norm: final HC mixer
(output_hc_norm/down/up) collapses 4x2048 residual to 2048
(result_norm), then output.weight (tied token_embd fallback)
produces logits (result_output). Final mixer il=-1 uses unfused
path: grouped RMSNorm*gamma, down, scale 1/4, silu, up gate,
sigmoid-gated streams, mean over streams. Per-token serial
(nt=1) matching oracle decode; mixer CUDA and output projection
CUDA (gpu_layers=1 offloads output layer). Twiddle-proven
2026-12-29: this exact form on CUDA is bit-exact vs captured
result_norm token0 (different_words 0); same form on CPU is
inexact (2048 words, max_abs 0.166). Captured result_norm is
SCALE on CUDA0. Live count16 comparison vs captured
result_norm/result_output and decode logits remains the
whole-head qualification.
"""
import numpy as np
from .gguf import require, adapt_hc_shape

HEAD_WEIGHTS = ("output_hc_norm.weight", "output_hc_down.weight",
                "output_hc_up.weight")
VOCAB = 248320
WIDTH = 2048
HC = 4


def output_weight_name(index):
    """output.weight if present else tied token_embd.weight."""
    if "output.weight" in index:
        return "output.weight"
    require("token_embd.weight" in index,
            "BLOCKED: neither output.weight nor token_embd.weight")
    return "token_embd.weight"


class _HeadGraph:
    def __init__(self, binding, backend, wm):
        self.b = binding; self.backend = backend; self.wm = wm
        self.ctx = binding.init(binding.InitParams(64 * 1024**2,
                                                   None, True))
        self.weights = {}; self.outputs = {}; self.buffer = None

    def T(self, *dims, typ=0):
        return self.b.new_tensor(self.ctx, typ, *dims)

    def W(self, name):
        item = self.wm.item(name)
        if name == "output_hc_norm.weight":
            item = adapt_hc_shape(item, (WIDTH, HC, 1, 1))
        t = self.b.new_tensor(self.ctx, item["type"], *item["shape"])
        require(self.b.strides(t) == item["strides"],
                f"head weight strides {name}")
        self.weights[t] = item["raw"]
        return t

    def finish(self):
        b = self.b
        self.graph = b.new_graph(self.ctx)
        for k, t in self.outputs.items():
            require(b.supports_op(self.backend, t),
                    f"unsupported head op {k} {b.operation(t)}")
            b.set_output(t); b.expand(self.graph, t)
        self.buffer = b.backend_alloc(self.ctx, self.backend)
        require(bool(self.buffer), "head backend alloc failed")
        for t, raw in self.weights.items():
            b.put_raw(t, raw)

    def run(self):
        b = self.b
        rc = b.backend_compute(self.backend, self.graph)
        b.backend_sync(self.backend)
        require(rc == 0, f"head backend compute rc {rc}")
        return {k: b.read(v) for k, v in self.outputs.items()}

    def close(self):
        if self.buffer:
            self.b.buffer_free(self.buffer); self.buffer = None
        if self.ctx:
            self.b.free(self.ctx); self.ctx = None


class FinalHead:
    """Serial per-token final HC mixer + output projection."""

    def __init__(self, binding, cpu, cuda, wm):
        self.b = binding
        b = binding; P, I, L, F = b.P, b.I, b.L, b.F; g = b.g
        reshape_2d = g("ggml_reshape_2d", [P, P, L, L], P)
        reshape_4d = g("ggml_reshape_4d", [P, P, L, L, L, L], P)
        view_4d = g("ggml_view_4d",
                    [P, P, L, L, L, L, b.Z, b.Z, b.Z, b.Z], P)
        self._graphs = []
        try:
            a = _HeadGraph(b, cuda, wm); self._graphs.append(a)
            c = a.ctx
            self._res = a.T(WIDTH, HC, 1, 1)
            norm = b.mul(c, b.rms_norm(c, self._res, 1e-6),
                         a.W("output_hc_norm.weight"))
            flat = reshape_2d(c, norm, WIDTH * HC, 1)
            lo = b.scale(c, b.mul_mat(
                c, a.W("output_hc_down.weight"), flat), 0.25)
            gate = b.mul_mat(c, a.W("output_hc_up.weight"),
                             b.unary(c, lo, 10))  # silu
            gated = b.mul(c, flat, b.unary(c, gate, 7))  # sigmoid
            gated4 = reshape_4d(c, gated, WIDTH, HC, 1, 1)
            mixed = None
            for s in range(HC):
                stream = view_4d(c, gated4, WIDTH, 1, 1, 1,
                                 WIDTH * HC * 4, WIDTH * HC * 4,
                                 WIDTH * HC * 4, s * WIDTH * 4)
                mixed = (b.cont(c, stream) if mixed is None
                         else b.add(c, mixed, stream))
            mixed = b.scale(c, mixed, 0.25)
            a.outputs = {"result_norm": mixed}; a.finish()
            self._mixer = a
            d = _HeadGraph(b, cuda, wm); self._graphs.append(d)
            self.output_name = output_weight_name(wm.index)
            self._norm_in = d.T(WIDTH, 1, 1, 1)
            logits = b.mul_mat(d.ctx, d.W(self.output_name),
                               self._norm_in)
            d.outputs = {"logits": logits}; d.finish()
            self._proj = d
            print("FINAL HEAD WIRED mixer CUDA unfused, output",
                  self.output_name, "CUDA", flush=True)
        except BaseException:
            self.close(); raise

    def run(self, residual8192):
        """One token: (result_norm[2048], logits[vocab])."""
        x = np.asarray(residual8192, np.float32).reshape(-1)
        require(x.size == WIDTH * HC, "head residual size")
        self.b.put(self._res, x)
        norm = np.asarray(self._mixer.run()["result_norm"],
                          np.float32).reshape(-1)
        require(norm.size == WIDTH, "head norm size")
        self.b.put(self._norm_in, norm)
        logits = np.asarray(self._proj.run()["logits"],
                            np.float32).reshape(-1)
        require(logits.size == VOCAB, f"head logits {logits.size}")
        return norm, logits

    def run_rows(self, rows):
        norms, logits = [], []
        for row in rows:
            n, l = self.run(row); norms.append(n); logits.append(l)
        return np.stack(norms), np.stack(logits)

    def close(self):
        for gr in reversed(self._graphs):
            try: gr.close()
            except Exception: pass
        self._graphs = []
