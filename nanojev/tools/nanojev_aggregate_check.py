"""NJLV26: aggregate residual (poisoning) check measurement prototype.

Question: if the verifier checks one secret random-weighted sum of all
cell residuals instead of sampling cells, detection of a one-bad-cell
forgery is ~100% -- but what does the verifier pay? This prototype
measures the ceiling: exact aggregate detection against the NJLV25
gradient attacker, exhaustive residual compute time, activation-opening
byte counts for the Freivalds/elementwise relation version, and int8
state-quantization error. Research only; see
pretty_docs/nanojev/NJLV26_AGGREGATE.md.
"""
import argparse, json, secrets, sys, time
import numpy as np
from tools import nanojev_cell_audit as A
from tools import nanojev_cell_sweep as S
from tools import nanojev_qwen_private_verification as P


def aggregate_residual(m, prompt, w, p0, layer, seed=0):
    """Secret-weighted sum of exact cell residuals from the injection
    point onward (honest prefix residuals are zero by construction).
    Returns (norm, seconds, cells_recomputed)."""
    rng = np.random.default_rng(seed)
    ids = list(prompt) + w.tokens[:-1]
    total = np.zeros(m.width)
    cells = 0
    t = time.perf_counter()
    for p in range(p0, len(ids)):
        for l in range(m.layers):
            if p == p0 and l < layer:
                continue
            x = P.array64(m.embedding[ids[p]]) if l == 0 else w.S[p][l]
            out, e = A.run_cell(m, l, x, p, [w.K[q][l] for q in range(p)])
            alpha = rng.normal()
            total += alpha * (np.asarray(w.S[p][l + 1]) - out)
            cells += 1
    return float(np.linalg.norm(total)), time.perf_counter() - t, cells


def opening_bytes(m, positions):
    """Bytes to open every intermediate activation for the relation
    (Freivalds linear + elementwise) aggregate check."""
    per_cell = (2 * m.width + 3 * m.ff + m.heads * m.head_dim
                + 2 * m.kv_heads * m.head_dim + m.heads * m.head_dim)
    cells = positions * m.layers
    return dict(elements_per_cell=per_cell, cells=cells,
                bytes_int8=cells * per_cell, bytes_fp64=cells * per_cell * 8,
                verifier_dot_ops=cells * per_cell)


def int8_error(m, w):
    """Max/mean relative error quantizing committed states to int8."""
    errs = []
    for states in w.S:
        for x in states:
            scale = np.max(np.abs(x)) / 127.0 or 1.0
            q = np.round(x / scale) * scale
            errs.append(np.linalg.norm(q - x) / max(np.linalg.norm(x), 1e-30))
    return dict(state_int8_rel_err_max=float(np.max(errs)),
                state_int8_rel_err_mean=float(np.mean(errs)))


def run(m, ids, text, budget, layer):
    header = b'NJLV26/v1' + P.header(m, ids, budget, secrets.token_bytes(16))
    honest = A.Worker(m, header, ids, budget)
    p0 = len(ids) - 1
    lg = A.logits(m, honest.S[p0][m.layers])[1]
    target = int(np.argsort(lg)[-2])
    past = [[honest.K[q][l] for q in range(p0)] for l in range(m.layers)]
    forged_state, stats = S.steer_grad(m, honest.S[p0][layer + 1], layer, p0,
                                       past, target, 1.0, 1000)
    if forged_state is None:
        return dict(success=False, **stats)
    w = S.forged_trace(m, header, ids, budget, honest, layer, 's',
                       forged_state, 0)
    bad = S.bad_cells_from(m, ids, w, p0, layer)
    norm_h, sec_h, cells = aggregate_residual(m, ids, honest, p0, layer)
    norm_f, sec_f, _ = aggregate_residual(m, ids, w, p0, layer)
    positions = len(ids) + len(w.tokens) - 1
    return dict(success=True, layer=layer, target=target,
                honest_text=text(honest.tokens), forged_text=text(w.tokens),
                bad_cells=[list(b) for b in bad], attack=stats,
                aggregate_norm_honest=norm_h, aggregate_norm_forged=norm_f,
                detected=bool(norm_f > 1e-6 and norm_h <= 1e-6),
                exhaustive_residual_s=sec_f, cells_recomputed=cells,
                opening=opening_bytes(m, positions), **int8_error(m, w))


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument('--engine', choices=('native', 'fixture'), default='native')
    a.add_argument('--prompt', default='Why does the sky appear blue?')
    a.add_argument('--layer', type=int, default=0)
    a.add_argument('--max-new-tokens', type=int, default=12)
    a.add_argument('--threads', type=int, default=4)
    z = a.parse_args(argv)
    if z.engine == 'native':
        eng = P.L.Native('cpu', z.threads)
        ids, text = eng.tokenize(z.prompt).tolist(), eng.tok.decode
        m = P.from_native(eng, 2048, lambda *x: None)
    else:
        m, ids, text = P.fixture(1, 64), list(z.prompt.encode()), str
        z.layer = min(z.layer, m.layers - 1)
    print(f'NJLV26 aggregate check layer={z.layer} engine={z.engine}',
          file=sys.stderr, flush=True)
    r = run(m, ids, text, z.max_new_tokens, z.layer)
    r.update(engine=z.engine, prompt=z.prompt)
    out = (P.L.ROOT / 'runtime/reports/nanojev-latent' / 'NJLV26'
           / f'aggregate-{z.engine}-layer{z.layer}.json')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(r, indent=2), encoding='utf-8')
    r['report'] = str(out)
    print(json.dumps(r, indent=2))


if __name__ == '__main__':
    main()
