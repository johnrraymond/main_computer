"""NJ_PYGRAPH05X: conventional-attention block (layer 3), serial only.

Twiddle-proven live 2026-12-29 (count 2, both tokens bit-exact):
graph A HC prefix + indexer-k raw + Q/K/V RoPE (Q/gate interleaved
per head, head stride 512 elements) + indexer-q RoPE + gate sigmoid;
graph P indexer pooling; graph D lightning indexer + manual CUSTOM
mask/rows + compact 256-row KV cache + ggml_flash_attn_ext_rows
(kv_rows = manual CUSTOM rows; captured op_params override) +
gated output projection; BlockTail FFN/hc_post. 05X twiddle-proven
live 2026-12-29 count8: attn_output bit-exact steps 0-7 including
pooled-block-plus-tail steps 4-6, where gathered-512 flash was
inexact (different_words 829/1749/1739).

CUSTOM semantics proven by capture at positions 0..31: completed
pooled blocks of four expand to identity KV rows in the first half,
the current incomplete block tail sits reversed at index 256+, all
else mask=-inf / row=-1. The CUSTOM userdata pointer is libllama
.rdata, not callable, so selection is implemented manually here.

No axis-2 claim for this block: serial per-token replay only.
Candidate state (KV history, indexer cache) is owned here, zero-init,
never acquired from the worker.
"""
import numpy as np

from .gguf import require, adapt_hc_shape

# Captured FLASH_ATTN_EXT op_params (scale bits 0.0625 at [0], 10 at
# [3]); ggml_flash_attn_ext argument placement shifts them, so the
# captured values are written back explicitly after construction.
FLASH_OP_PARAMS = (1031798784, 0, 0, 10)
ROPE_SECTIONS = (11, 11, 10, 0)
INDEXER_SCALE = 0.0883883461356163
MASK_ROWS = 512
POOL_BLOCK = 4


def rope_position(step):
    """Captured inp_pos: [step, step, step, 0] (sections 11/11/10/0)."""
    require(isinstance(step, int) and step >= 0, "rope step")
    return np.array([step, step, step, 0], np.int32)


def manual_custom(step):
    """Proven CUSTOM selection: (mask f16[512], rows i32[512])."""
    require(isinstance(step, int) and 0 <= step < 256,
            f"manual CUSTOM step out of proven range: {step!r}")
    mask = np.full(MASK_ROWS, -np.inf, np.float16)
    rows = np.full(MASK_ROWS, -1, np.int32)
    done = (step + 1) // POOL_BLOCK * POOL_BLOCK
    for i in range(done):
        mask[i] = 0
        rows[i] = i
    for j in range(step + 1 - done):
        mask[256 + j] = 0
        rows[256 + j] = step - j
    return mask, rows


class _Graph:
    """One backend graph: weights uploaded once, outputs read per run.
    Mirrors the twiddle harness exactly (CPU backend, no_alloc ctx)."""

    def __init__(self, binding, backend, wm, layer):
        self.b = binding
        self.backend = backend
        self.wm = wm
        self.layer = layer
        self.ctx = binding.init(binding.InitParams(64 * 1024**2,
                                                   None, True))
        self.weights = {}
        self.outputs = {}
        self.extra = []
        self.buffer = None

    def T(self, *dims, typ=0):
        return self.b.new_tensor(self.ctx, typ, *dims)

    def W(self, name):
        item = self.wm.item(f"blk.{self.layer}." + name)
        if name == "hc_attn_norm.weight":
            item = adapt_hc_shape(item, (2048, 4, 1, 1))
        t = self.b.new_tensor(self.ctx, item["type"], *item["shape"])
        require(self.b.strides(t) == item["strides"],
                f"weight strides {name}")
        self.weights[t] = item["raw"]
        return t

    def finish(self):
        b = self.b
        self.graph = b.new_graph(self.ctx)
        for t in self.extra:
            b.set_output(t)
            b.expand(self.graph, t)
        for k, t in self.outputs.items():
            require(b.supports_op(self.backend, t),
                    f"unsupported op {k} {b.operation(t)}")
            b.set_output(t)
            b.expand(self.graph, t)
        self.buffer = b.backend_alloc(self.ctx, self.backend)
        require(bool(self.buffer), "backend alloc failed")
        for t, raw in self.weights.items():
            b.put_raw(t, raw)

    def run(self):
        b = self.b
        rc = b.backend_compute(self.backend, self.graph)
        b.backend_sync(self.backend)
        require(rc == 0, f"backend compute rc {rc}")
        return {k: b.read(v) for k, v in self.outputs.items()}

    def close(self):
        if self.buffer:
            self.b.buffer_free(self.buffer)
            self.buffer = None
        if self.ctx:
            self.b.free(self.ctx)
            self.ctx = None


class ConventionalBlock:
    """Serial conventional-attention block. reset() per chain, then
    run(residual8192, step) per token in order."""

    def __init__(self, binding, cpu, cuda, wm, layer=3, tail=None,
                 max_steps=256):
        from .recurrent import make_graphs, LAYER_ZERO_PROFILE
        self.b = binding
        self.layer = layer
        require(max_steps == 256,
                "conventional KV cache is exactly 256 rows")
        self.max_steps = max_steps
        b = binding
        P, I, L, F = b.P, b.I, b.L, b.F
        g = b.g
        view_4d = g("ggml_view_4d", [P, P, L, L, L, L, b.Z, b.Z, b.Z, b.Z], P)
        reshape_4d = g("ggml_reshape_4d", [P, P, L, L, L, L], P)
        reshape_2d = g("ggml_reshape_2d", [P, P, L, L], P)
        view_2d = g("ggml_view_2d", [P, P, L, L, b.Z, b.Z], P)
        get_rows = g("ggml_get_rows", [P, P, P], P)
        permute = g("ggml_permute", [P, P, I, I, I, I], P)
        hc_pre = g("ggml_dsv4_hc_pre_gated", [P, P, P, F], P)
        rope_ext = g("ggml_rope_ext",
                     [P, P, P, P, I, I, I, F, F, F, F, F, F], P)
        lightning = g("ggml_lightning_indexer", [P, P, P, P, P], P)
        flash = g("ggml_flash_attn_ext_rows",
                  [P, P, P, P, P, P, F, F, F], P)

        def rope(ctx, x, pos):
            y = rope_ext(ctx, x, pos, None, 64, 40, 1048576,
                         10000000.0, 1.0, 0.0, 1.0, 32.0, 1.0)
            h = b.header(y)
            for i, v in enumerate(ROPE_SECTIONS):
                h.op_params[11 + i] = v
            return y

        self._graphs = []
        try:
            # Graph A: HC prefix, indexer k raw, Q/K/V + RoPE, gate.
            a = _Graph(b, cpu, wm, layer)
            self._graphs.append(a)
            c = a.ctx
            self._res = a.T(2048, 4, 1, 1)
            self._pos = a.T(4, 1, 1, 1, typ=26)
            norm = b.mul(c, b.rms_norm(c, self._res, 1e-6),
                         a.W("hc_attn_norm.weight"))
            flat = reshape_2d(c, norm, 8192, 1)
            down = b.scale(
                c, b.mul_mat(c, a.W("hc_attn_down_inject.weight"), flat),
                0.25)
            lo = view_2d(c, down, 256, 1, b.strides(down)[1], 0)
            gate = b.mul_mat(c, a.W("hc_attn_up.weight"),
                             b.unary(c, b.cont(c, lo), 10))
            mixed = hc_pre(c, reshape_4d(c, flat, 2048, 4, 1, 1),
                           reshape_4d(c, gate, 2048, 4, 1, 1), 0.25)
            raw_k = b.mul_mat(c, a.W("indexer.k_proj.weight"), mixed)
            qfull = b.mul_mat(c, a.W("attn_q.weight"), mixed)
            # Q/gate interleaved per head: head stride 512 elements,
            # Q at offset 0, gate at offset 256 (twiddle-proven).
            qview = view_4d(c, qfull, 256, 16, 1, 1,
                            2048, 32768, 32768, 0)
            qnorm = b.mul(c, b.rms_norm(c, qview, 1e-6),
                          a.W("attn_q_norm.weight"))
            qrope = rope(c, qnorm, self._pos)
            gateview = view_4d(c, qfull, 256, 16, 1, 1,
                               2048, 32768, 32768, 1024)
            gsig = b.unary(c, reshape_2d(c, b.cont(c, gateview),
                                         4096, 1), 7)
            vcur = reshape_4d(
                c, b.mul_mat(c, a.W("attn_v.weight"), mixed), 256, 2, 1, 1)
            kcur = reshape_4d(
                c, b.mul_mat(c, a.W("attn_k.weight"), mixed), 256, 2, 1, 1)
            knorm = b.mul(c, b.rms_norm(c, kcur, 1e-6),
                          a.W("attn_k_norm.weight"))
            krope = rope(c, knorm, self._pos)
            iq = reshape_4d(
                c, b.mul_mat(c, a.W("indexer.q_proj.weight"), mixed),
                128, 4, 1, 1)
            iqnorm = b.mul(c, b.rms_norm(c, iq, 1e-6),
                           a.W("indexer.q_norm.weight"))
            iqrope = rope(c, iqnorm, self._pos)
            a.outputs = {"down": down, "raw_k": raw_k, "q": qrope,
                         "k": krope, "v": vcur, "indexer_q": iqrope,
                         "gate_sigmoid": gsig}
            a.finish()
            self._a = a

            # Graph P: indexer pooling from candidate-owned cache.
            p = _Graph(b, cpu, wm, layer)
            self._graphs.append(p)
            c = p.ctx
            self._pool_cache = p.T(128, 256, 1, 1, typ=1)
            self._pool_idx = p.T(4, 1, 1, 1, typ=26)
            self._pool_pos = p.T(4, 1, 1, 1, typ=26)
            rows_t = get_rows(c, self._pool_cache, self._pool_idx)
            parts = [b.cont(c, view_4d(c, rows_t, 128, 1, 1, 1,
                                       512, 512, 512, i * 512))
                     for i in range(4)]
            summed = parts[0]
            for part in parts[1:]:
                summed = b.add(c, summed, part)
            pooled = b.scale(c, summed, 0.25)
            pnorm = b.mul(c, b.rms_norm(c, pooled, 1e-6),
                          p.W("indexer.k_norm.weight"))
            pool_new = rope(c, reshape_4d(c, pnorm, 128, 1, 1, 1),
                            self._pool_pos)
            p.outputs = {"pool_new": pool_new}
            p.finish()
            self._p = p

            # Graph D: lightning + flash rows over compact KV + gated out.
            d = _Graph(b, cpu, wm, layer)
            self._graphs.append(d)
            c = d.ctx
            self._q_in = d.T(256, 16, 1, 1)
            self._k_cache = d.T(256, 2, 256, 1, typ=1)
            self._v_cache = d.T(256, 2, 256, 1, typ=1)
            self._mask = d.T(512, 1, 1, 1, typ=1)
            self._sel_rows = d.T(512, 1, 1, 1, typ=26)
            self._gsig_in = d.T(4096, 1, 1, 1)
            self._iq_in = d.T(128, 4, 1, 1)
            self._ik_in = d.T(128, 1, 64, 1, typ=1)
            self._iw = d.T(4, 1, 1, 1)
            self._imask = d.T(64, 1, 1, 1, typ=1)
            score = lightning(c, self._iq_in, self._ik_in,
                              self._iw, self._imask)
            require(b.shape(score) == (64, 1, 1, 1),
                    f"lightning shape {b.shape(score)}")
            attn = flash(c, permute(c, self._q_in, 0, 2, 1, 3),
                         permute(c, self._k_cache, 0, 2, 1, 3),
                         permute(c, self._v_cache, 0, 2, 1, 3),
                         self._mask, self._sel_rows, 0.0625, 0.0, 0.0)
            require(b.shape(attn) == (256, 16, 1, 1),
                    f"flash shape {b.shape(attn)}")
            h = b.header(attn)
            for i, v in enumerate(FLASH_OP_PARAMS):
                h.op_params[i] = v
            gated = b.mul(c, reshape_2d(c, b.cont(c, attn), 4096, 1),
                          self._gsig_in)
            attn_out = b.mul_mat(c, d.W("attn_output.weight"), gated)
            d.extra = [score, attn]
            d.outputs = {"attn_output": attn_out}
            d.finish()
            self._d = d
            self._score = score

            self._owns_tail = tail is None
            if tail is None:
                classes = make_graphs(b, cpu, cuda, {},
                                      LAYER_ZERO_PROFILE, layer=layer)
                tail = classes.BlockTail(wm)
            self._tail = tail
        except BaseException:
            self.close()
            raise
        self.reset()

    def reset(self):
        self._cache_idx = np.zeros((256, 256), np.float16)
        self._k_hist = np.zeros((self.max_steps, 2, 256), np.float16)
        self._v_hist = np.zeros((self.max_steps, 2, 256), np.float16)
        self._next_step = 0

    def run(self, residual, step):
        """One token. residual: (8192,) f32 candidate chain output.
        Returns dict with block_output (8192,), attn_output,
        hc_combine, score_finite. Steps must be sequential."""
        b = self.b
        residual = np.asarray(residual, np.float32).reshape(-1)
        require(residual.shape == (8192,),
                f"residual shape {residual.shape}")
        require(step == self._next_step,
                f"conventional step {step} != expected "
                f"{self._next_step}; reset() between chains")
        require(step < self.max_steps, "conventional max_steps")
        b.put(self._res, residual)
        b.put_raw(self._pos, rope_position(step))
        out = self._a.run()
        self._cache_idx[step, :128] = out["raw_k"].astype(np.float16)
        self._cache_idx[step, 128:] = 0
        b.put_raw(self._pool_cache, self._cache_idx[:, :128].copy())
        b.put_raw(self._pool_idx, np.zeros(4, np.int32))
        b.put_raw(self._pool_pos, np.zeros(4, np.int32))
        pout = self._p.run()
        self._cache_idx[0, 128:] = pout["pool_new"].astype(np.float16)
        self._k_hist[step] = out["k"].reshape(2, 256).astype(np.float16)
        self._v_hist[step] = out["v"].reshape(2, 256).astype(np.float16)
        mask, rows = manual_custom(step)
        b.put(self._q_in, out["q"])
        b.put_raw(self._k_cache, self._k_hist)
        b.put_raw(self._v_cache, self._v_hist)
        b.put_raw(self._mask, mask)
        b.put_raw(self._sel_rows, rows)
        b.put(self._gsig_in, out["gate_sigmoid"])
        b.put(self._iq_in, out["indexer_q"])
        b.put_raw(self._ik_in, np.zeros((64, 1, 128), np.float16))
        b.put_raw(self._iw, np.full(4, INDEXER_SCALE, np.float32))
        b.put_raw(self._imask, np.full(64, -np.inf, np.float16))
        dout = self._d.run()
        score = np.frombuffer(b.raw_read(self._score), np.float32)
        tail = self._tail.run(residual.reshape(1, -1),
                              dout["attn_output"].reshape(1, -1),
                              out["down"][256:260].reshape(1, -1))
        self._next_step += 1
        return {"block_output": tail["block_output"].reshape(-1),
                "attn_output": dout["attn_output"],
                "hc_combine": tail["first_combine"].reshape(-1),
                "score_finite": int(np.isfinite(score).sum())}

    def close(self):
        for graph in reversed(getattr(self, "_graphs", [])):
            try:
                graph.close()
            except Exception:
                pass
        self._graphs = []
        if getattr(self, "_owns_tail", False) and \
                getattr(self, "_tail", None) is not None:
            try:
                self._tail.close()
            except Exception:
                pass
            self._tail = None
