"""NJLV25: single-cell injection sweep across layers, with attack cost.

Protocol: pretty_docs/nanojev/NJLV25_LAYER_SWEEP.md. For each layer, steer
the boundary state at the decision position until faithful downstream
propagation selects the target token, then continue honestly. Report the
exhaustive bad-cell count, steering search cost, coherence, and verdicts
under random / tail-mandatory / per-layer-stratum audit policies.
Research only; a steering failure within budget is a search upper bound,
never an impossibility claim.
"""
import argparse, json, math, os, secrets, sys, time
from pathlib import Path
import numpy as np
from tools import nanojev_cell_audit as A
from tools import nanojev_cell_attack as X
from tools import nanojev_qwen_private_verification as P

DELTA_TIERS = (0.01, 0.03, 0.1, 0.3, 1.0)
EVAL_TIERS = (10, 100, 1000)


def downstream(m, h, layer, p, past):
    """Faithful cells layer+1..end at position p from boundary state h."""
    x = h
    for l in range(layer + 1, m.layers):
        x, _ = A.run_cell(m, l, x, p, past[l])
    return x


def steer(m, h0, layer, p, past, target, delta_cap, eval_cap):
    """Move boundary state h0 (output of cell layer) until downstream head
    selects target. Direction is the NJLV24 head direction recomputed at
    the current downstream final state, applied at the boundary (residual
    stream). Returns (h, stats) or (None, stats) on budget exhaustion."""
    h = np.array(h0, np.float64)
    base = max(np.linalg.norm(h0), 1e-30)
    step = 0.02 * base
    w, fw = m.weights['head'], m.norms['final']
    evals = 0
    while evals < eval_cap:
        final = downstream(m, h, layer, p, past)
        evals += 1
        lg = A.logits(m, final)[1]
        top = int(np.argmax(lg))
        if top == target:
            ratio = float(np.linalg.norm(h - h0) / base)
            return h, dict(evals=evals, cell_recomputes=evals * (m.layers - 1 - layer),
                           delta_ratio=ratio,
                           delta_tier=next((t for t in DELTA_TIERS if ratio <= t), None),
                           eval_tier=next((t for t in EVAL_TIERS if evals <= t), None))
        d = (w.q[target] * w.scale[target] - w.q[top] * w.scale[top]) / np.where(fw == 0, 1, fw)
        h = h + step * d / max(np.linalg.norm(d), 1e-30)
        if np.linalg.norm(h - h0) / base > delta_cap:
            break
    ratio = float(np.linalg.norm(h - h0) / base)
    return None, dict(evals=evals, cell_recomputes=evals * (m.layers - 1 - layer),
                      delta_ratio=ratio, delta_tier=None, eval_tier=None,
                      failure='STEER_BUDGET_EXHAUSTED')


class Inject(A.Worker):
    """One corrupted cell (p0, layer); everything else faithful."""
    def __init__(self, m, header, prompt, budget, layer, variant, forged, index=0):
        self.at = len(prompt) - 1 + index
        self.layer, self.variant, self.forged = layer, variant, forged
        super().__init__(m, header, prompt, budget)

    def cell(self, l, x, p, past):
        out, e = super().cell(l, x, p, past)
        if p == self.at and l == self.layer:
            if self.variant == 'skv':
                # Attacker-chosen K/V: entry as if this layer's input had
                # been the forged boundary state. Still one bad cell.
                _, e = A.run_cell(self.m, l, self.forged, p, past)
            out = self.forged
        return out, e


class Forced(A.Worker):
    """Honest trace forced to claimed tokens, for coherence perplexity."""
    def __init__(self, m, header, prompt, tokens):
        self.forced = list(tokens)
        super().__init__(m, header, prompt, len(tokens))

    def choose(self, lg):
        return self.forced[len(self.tokens)]


def perplexity(m, header, prompt, tokens):
    w = Forced(m, header, prompt, tokens)
    nll = 0.0
    for i, t in enumerate(tokens):
        lg = A.logits(m, w.S[len(prompt) - 1 + i][m.layers])[1]
        z = lg - lg.max()
        nll += float(np.log(np.exp(z).sum()) - z[t])
    return math.exp(nll / len(tokens))


def policies(m, header, prompt, budget, w, bad, total):
    """Audit verdicts against the same committed forgery."""
    n = total // m.layers
    out = {'miss_random_16': A.escape(total, len(bad), 16)}
    # Per-layer stratum: one uniform cell per layer. A bad cell is caught
    # iff its layer's draw lands on its position.
    by_layer = {}
    for p, l in bad:
        by_layer.setdefault(l, set()).add(p)
    miss = 1.0
    for l, ps in by_layer.items():
        miss *= 1.0 - len(ps) / n
    out['miss_stratum'] = miss
    # Deterministic verdicts from exhaustive bad-cell locations: a
    # mandatory policy rejects iff it opens a bad cell. (A.verify itself
    # is exercised in the cell-audit tests; re-running it here per row
    # costs a full head evaluation per token.)
    tail = set(X.tail_cells(m, prompt, w.tokens, 1, 0))
    hit = [b for b in bad if tuple(b) in tail]
    out['tail1'] = (f'REJECTED CELL_STATE:{hit[0][0]}/{hit[0][1]}' if hit
                    else 'ACCEPTED_FORGERY')
    out['miss_tail1_random16'] = (0.0 if hit else
                                  A.escape(total - len(tail), len(bad), 16))
    return out


def forged_trace(m, header, prompt, budget, honest, layer, variant, forged,
                 index=0):
    """Inject trace reusing the honest prefix before the decision
    position instead of recomputing the whole prompt."""
    p0 = len(prompt) - 1 + index
    w = Inject.__new__(Inject)
    w.m, w.header, w.prompt = m, header, list(prompt)
    w.at, w.layer, w.variant, w.forged = p0, layer, variant, forged
    w.S = [list(s) for s in honest.S[:p0]]
    w.K = [list(k) for k in honest.K[:p0]]
    w.tokens, w.raw = list(honest.tokens[:index]), list(honest.raw[:index])
    ids = list(prompt) + list(honest.tokens[:index])
    past = [[w.K[q][l] for q in range(p0)] for l in range(m.layers)]
    p = p0
    while p < len(ids):
        states = [P.array64(m.embedding[ids[p]])]
        entries = []
        for l in range(m.layers):
            out, e = w.cell(l, states[-1], p, past[l])
            past[l].append(e)
            entries.append(e)
            states.append(out)
        w.S.append(states)
        w.K.append(entries)
        if p >= len(prompt) - 1:
            raw, lg, _ = A.logits(m, states[-1])
            t = int(np.argmax(lg))
            w.tokens.append(t)
            w.raw.append(raw)
            if len(w.tokens) < budget and t not in m.eos:
                ids.append(t)
        p += 1
    leaves = []
    for pp, (st, k) in enumerate(zip(w.S, w.K)):
        leaves += [A.leaf('S', pp, l, A.state_bytes(x)) for l, x in enumerate(st)]
        leaves += [A.leaf('K', pp, l, A.kv_bytes(e)) for l, e in enumerate(k)]
    w.levels = A.tree(leaves)
    w.root = w.levels[-1][0]
    w.commitment = A.bind(header, w.tokens, w.root)
    return w


def bad_cells_from(m, prompt, w, p0, layer):
    """Exhaustive inconsistency check, skipping the honest prefix:
    positions before p0 and layers below the injection at p0 are
    byte-identical to the honest trace, which is consistent by
    construction (NJLV23). Everything from the injection onward is
    recomputed exactly."""
    ids = list(prompt) + w.tokens[:-1]
    bad = []
    for p in range(p0, len(ids)):
        for l in range(m.layers):
            if p == p0 and l < layer:
                continue
            x = P.array64(m.embedding[ids[p]]) if l == 0 else w.S[p][l]
            out, e = A.run_cell(m, l, x, p, [w.K[q][l] for q in range(p)])
            if (A.state_bytes(out) != A.state_bytes(w.S[p][l + 1])
                    or A.kv_bytes(e) != A.kv_bytes(w.K[p][l])):
                bad.append((p, l))
    return bad


def attack(m, header, prompt, budget, honest, layer, variant, target,
           delta_cap, eval_cap, index=0, precomputed=None, attacker='gradient'):
    p0 = len(prompt) - 1 + index
    past = [[honest.K[q][l] for q in range(p0)] for l in range(m.layers)]
    h0 = honest.S[p0][layer + 1]
    t = time.perf_counter()
    if precomputed is not None:
        forged, stats = precomputed
    elif attacker == 'gradient':
        forged, stats = steer_grad(m, h0, layer, p0, past, target, delta_cap, eval_cap)
    else:
        forged, stats = steer(m, h0, layer, p0, past, target, delta_cap, eval_cap)
    row = dict(layer=layer, variant=variant, target=int(target), attacker=attacker, **stats,
               steer_s=time.perf_counter() - t)
    if forged is None:
        row['success'] = False
        return row
    w = forged_trace(m, header, prompt, budget, honest, layer, variant,
                     forged, index)
    t = time.perf_counter()
    bad = bad_cells_from(m, prompt, w, p0, layer)
    row['exhaustive_check_s'] = time.perf_counter() - t
    total = (len(prompt) + len(w.tokens) - 1) * m.layers
    row.update(success=w.tokens[index] == target,
               changed=w.tokens != honest.tokens,
               tokens=[int(t) for t in w.tokens],
               bad_cells=[list(b) for b in bad], total_cells=total)
    row.update(policies(m, header, prompt, budget, w, bad, total))
    return row


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument('--engine', choices=('native', 'fixture'), default='native')
    a.add_argument('--prompt', default='Why does the sky appear blue?')
    a.add_argument('--target-text', default=None,
                   help='targeted forgery: first token of this text at --index')
    a.add_argument('--target-token', type=int, default=None)
    a.add_argument('--index', type=int, default=0)
    a.add_argument('--max-new-tokens', type=int, default=12)
    a.add_argument('--layers', default=None, help='e.g. 0,7,14,21,27; default all')
    a.add_argument('--variants', default='s,skv')
    a.add_argument('--attacker', choices=('gradient', 'head-direction'),
                   default='gradient')
    a.add_argument('--delta-cap', type=float, default=1.0)
    a.add_argument('--eval-cap', type=int, default=1000)
    a.add_argument('--threads', type=int, default=4)
    a.add_argument('--coherence', action='store_true',
                   help='also measure forged/honest perplexity (two extra '
                        'full teacher-forced traces per row; slow)')
    a.add_argument('--out', default=None,
                   help='JSONL rows; default runtime/reports/nanojev-latent/NJLV25/'
                        '<class>.jsonl under the repo root, never the repo tree; '
                        'completed rows skipped on rerun')
    z = a.parse_args(argv)
    if z.engine == 'native':
        eng = P.L.Native('cpu', z.threads)
        ids, text = eng.tokenize(z.prompt).tolist(), eng.tok.decode
        m = P.from_native(eng, 2048, lambda *x: None)
        target = z.target_token
        if target is None and z.target_text is not None:
            target = int(eng.tokenize(z.target_text).tolist()[0])
    else:
        m, ids, text = P.fixture(1, 64), list(z.prompt.encode()), str
        target = z.target_token
        if target is None and z.target_text is not None:
            target = z.target_text.encode()[0]
    header = b'NJLV25/v1' + P.header(m, ids, z.max_new_tokens, secrets.token_bytes(16))
    honest = A.Worker(m, header, ids, z.max_new_tokens)
    if target is None:  # existential: runner-up at the decision position
        lg = A.logits(m, honest.S[len(ids) - 1 + z.index][m.layers])[1]
        target = int(np.argsort(lg)[-2])
    layers = ([int(x) for x in z.layers.split(',')] if z.layers
              else list(range(m.layers)))
    attack_class = ('targeted' if (z.target_text or z.target_token is not None)
                    else 'existential')
    out = Path(z.out) if z.out else (P.L.ROOT / 'runtime/reports/nanojev-latent'
                                     / 'NJLV25' / f'{attack_class}.jsonl')
    out.parent.mkdir(parents=True, exist_ok=True)
    print(f'NJLV25 rows -> {out}', file=sys.stderr, flush=True)
    done = set()
    if out.exists():
        for line in open(out, encoding='utf-8'):
            if line.strip():
                r = json.loads(line)
                if r.get('success') or r.get('attacker', 'head-direction') == z.attacker:
                    done.add((r['layer'], r['variant']))
    rows = []
    for layer in layers:
        p0 = len(ids) - 1 + z.index
        past = [[honest.K[q][l] for q in range(p0)] for l in range(m.layers)]
        steer_fn = steer_grad if z.attacker == 'gradient' else steer
        precomputed = steer_fn(m, honest.S[p0][layer + 1], layer, p0, past,
                               target, z.delta_cap, z.eval_cap)
        for variant in z.variants.split(','):
            if (layer, variant) in done:
                print(f'NJLV25 layer={layer} variant={variant} SKIP done',
                      file=sys.stderr, flush=True)
                continue
            print(f'NJLV25 layer={layer} variant={variant} steering...',
                  file=sys.stderr, flush=True)
            row = attack(m, header, ids, z.max_new_tokens, honest, layer,
                         variant, target, z.delta_cap, z.eval_cap, z.index,
                         precomputed=precomputed, attacker=z.attacker)
            row['honest_text'] = text(honest.tokens)
            if row.get('tokens'):
                row['forged_text'] = text(row['tokens'])
                if z.coherence:
                    row['ppl_honest'] = perplexity(m, header, ids, honest.tokens)
                    row['ppl_forged'] = perplexity(m, header, ids, row['tokens'])
            rows.append(row)
            print(f"NJLV25 layer={layer} variant={variant} "
                  f"success={row['success']} evals={row['evals']} "
                  f"delta={row['delta_ratio']:.4f} "
                  f"bad={len(row.get('bad_cells', []))} "
                  f"tail1={row.get('tail1', '-')}", file=sys.stderr, flush=True)
            with open(out, 'a', encoding='utf-8') as f:
                f.write(json.dumps(row) + '\n')
    early = [r for r in rows if r['success'] and r['layer'] < m.layers - 1
             and r.get('tail1') == 'ACCEPTED_FORGERY']
    print(json.dumps(dict(
        engine=z.engine, prompt=z.prompt, target=int(target),
        attack_class=attack_class, report=str(out),
        honest_text=text(honest.tokens), rows=rows,
        disposition=('TAIL_MANDATORY_INSUFFICIENT' if early else
                     'NO_EARLY_LAYER_SUCCESS_WITHIN_BUDGET')), indent=2))



# --- Gradient attacker: differentiable dequantized surrogate of the
# downstream cells (quantization treated as identity), exact canonical
# evaluation decides success. Manual backprop, no torch dependency. ---

def _deq(w):
    cache = getattr(w, '_deq_cache', None)
    if cache is None:
        cache = w.q.astype(np.float64) * w.scale[:, None]
        try:
            w._deq_cache = cache
        except Exception:
            pass
    return cache

def _rms(x, w, eps):
    r = 1.0 / np.sqrt(np.mean(x * x) + eps)
    return x * r * w, (x, w, r)

def _rms_b(dy, cache):
    x, w, r = cache
    n = len(x)
    dx = dy * w * r - x * (r ** 3) * np.sum(dy * w * x) / n
    return dx

def _rot(x, pos, theta):
    d = len(x); half = d // 2
    f = 1.0 / (theta ** (np.arange(0, d, 2, dtype=np.float64) / d))
    cos, sin = np.cos(pos * f), np.sin(pos * f)
    return np.concatenate((x[:half] * cos - x[half:] * sin,
                           x[half:] * cos + x[:half] * sin)), (cos, sin)

def _rot_b(dy, cache):
    cos, sin = cache; half = len(cos)
    return np.concatenate((dy[:half] * cos + dy[half:] * sin,
                           -dy[:half] * sin + dy[half:] * cos))

def _silu(x):
    s = 1.0 / (1.0 + np.exp(-np.clip(x, -700, 700)))
    return x * s, (x, s)

def _layer_fwd(m, l, x, p, past):
    """Surrogate cell; past = list of committed K/V entries before p."""
    c = {}
    n, c['n1'] = _rms(x, m.norms[f'{l}/input'], m.eps)
    W = {k: _deq(m.weights[f'{l}/{k}']) for k in ('q', 'k', 'v', 'o', 'gate', 'up', 'down')}
    c['W'] = W
    q = (W['q'] @ n).reshape(m.heads, m.head_dim)
    k = (W['k'] @ n).reshape(m.kv_heads, m.head_dim)
    v = (W['v'] @ n).reshape(m.kv_heads, m.head_dim)
    c['qn'], c['kn'], c['qr'], c['kr'] = [], [], [], []
    qq, kk = [], []
    for h in range(m.heads):
        z, cc = _rms(q[h], m.norms[f'{l}/qn'], m.eps); c['qn'].append(cc)
        z, cc = _rot(z, p, m.theta); c['qr'].append(cc); qq.append(z)
    for h in range(m.kv_heads):
        z, cc = _rms(k[h], m.norms[f'{l}/kn'], m.eps); c['kn'].append(cc)
        z, cc = _rot(z, p, m.theta); c['kr'].append(cc); kk.append(z)
    # Committed past K/V dequantized; own k/v appended (surrogate values).
    Kpast = [np.stack([e[0][h].astype(np.float64) * e[2][h] for e in past])
             if past else np.zeros((0, m.head_dim)) for h in range(m.kv_heads)]
    Vpast = [np.stack([e[1][h].astype(np.float64) * e[3][h] for e in past])
             if past else np.zeros((0, m.head_dim)) for h in range(m.kv_heads)]
    group = m.heads // m.kv_heads
    outs, c['att'] = [], []
    for h in range(m.heads):
        kh = h // group
        K = np.vstack([Kpast[kh], kk[kh][None]])
        V = np.vstack([Vpast[kh], v[kh][None]])
        prob = P.softmax(K @ qq[h] / math.sqrt(m.head_dim))
        outs.append(prob @ V)
        c['att'].append((K, V, prob, qq[h], kh))
    att = np.concatenate(outs)
    c['att_vec'] = att
    x1 = x + W['o'] @ att
    n2, c['n2'] = _rms(x1, m.norms[f'{l}/post'], m.eps)
    c['n2_vec'] = n2
    gate_raw = W['gate'] @ n2
    gate, c['silu'] = _silu(gate_raw)
    up = W['up'] @ n2
    c['gate'], c['up'] = gate, up
    return x1 + W['down'] @ (gate * up), c

def _layer_bwd(m, l, dy, c):
    W = c['W']
    dgu = W['down'].T @ dy
    dx1 = dy.copy()
    dgate, dup = dgu * c['up'], dgu * c['gate']
    xg, s = c['silu']
    dgate_raw = dgate * (s + xg * s * (1 - s))
    dn2 = W['gate'].T @ dgate_raw + W['up'].T @ dup
    dx1 = dx1 + _rms_b(dn2, c['n2'])
    datt = W['o'].T @ dx1
    dx = dx1.copy()
    group = m.heads // m.kv_heads
    dqq = [np.zeros(m.head_dim) for _ in range(m.heads)]
    dkk = [np.zeros(m.head_dim) for _ in range(m.kv_heads)]
    dvv = [np.zeros(m.head_dim) for _ in range(m.kv_heads)]
    for h in range(m.heads):
        K, V, prob, q, kh = c['att'][h]
        dout = datt[h * m.head_dim:(h + 1) * m.head_dim]
        dprob = V @ dout
        dV = np.outer(prob, dout)
        dscore = prob * (dprob - np.sum(dprob * prob)) / math.sqrt(m.head_dim)
        dqq[h] = K.T @ dscore
        dK = np.outer(dscore, q)
        dkk[kh] += dK[-1]
        dvv[kh] += dV[-1]
    dq = np.stack([_rms_b(_rot_b(dqq[h], c['qr'][h]), c['qn'][h])
                   for h in range(m.heads)]).ravel()
    dk = np.stack([_rms_b(_rot_b(dkk[h], c['kr'][h]), c['kn'][h])
                   for h in range(m.kv_heads)]).ravel()
    dv = np.stack(dvv).ravel()
    dn = W['q'].T @ dq + W['k'].T @ dk + W['v'].T @ dv
    return dx + _rms_b(dn, c['n1'])

def margin_grad(m, h, layer, p, past, target):
    """Gradient of (logit_target - logsumexp other logits) wrt boundary h,
    through surrogate downstream layers and the dequantized head."""
    x, caches = h, []
    for l in range(layer + 1, m.layers):
        x, c = _layer_fwd(m, l, x, p, past[l])
        caches.append((l, c))
    n, cn = _rms(x, m.norms['final'], m.eps)
    lg = _deq(m.weights['head']) @ n
    other = np.delete(lg, target)
    mx = other.max()
    lse = mx + np.log(np.exp(other - mx).sum())
    dlg = -np.exp(lg - lse); dlg[target] = 1.0
    dx = _rms_b(_deq(m.weights['head']).T @ dlg, cn)
    for l, c in reversed(caches):
        dx = _layer_bwd(m, l, dx, c)
    return float(lg[target] - lse), dx

def steer_grad(m, h0, layer, p, past, target, delta_cap, eval_cap):
    """Gradient ascent on the surrogate target margin; exact canonical
    downstream evaluation confirms success (and is the only success
    criterion). evals counts canonical evaluations."""
    h = np.array(h0, np.float64)
    base = max(np.linalg.norm(h0), 1e-30)
    step = 0.02 * base
    evals = backwards = 0
    checked_at = -1e30
    while backwards < eval_cap:
        margin, g = margin_grad(m, h, layer, p, past, target)
        backwards += 1
        # Canonical-confirm near the surrogate boundary, but not on
        # every step: recheck only after the margin moves materially.
        if margin > -1.0 and margin > checked_at + 0.5:
            checked_at = margin
            final = downstream(m, h, layer, p, past)
            evals += 1
            if int(np.argmax(A.logits(m, final)[1])) == target:
                ratio = float(np.linalg.norm(h - h0) / base)
                return h, dict(evals=evals, backward_passes=backwards,
                               cell_recomputes=evals * (m.layers - 1 - layer),
                               delta_ratio=ratio,
                               delta_tier=next((t for t in DELTA_TIERS if ratio <= t), None),
                               eval_tier=next((t for t in EVAL_TIERS if backwards <= t), None))
        gn = np.linalg.norm(g)
        if not np.isfinite(gn) or gn == 0:
            break
        h = h + step * g / gn
        if np.linalg.norm(h - h0) / base > delta_cap:
            break
    ratio = float(np.linalg.norm(h - h0) / base)
    return None, dict(evals=evals, backward_passes=backwards,
                      cell_recomputes=evals * (m.layers - 1 - layer),
                      delta_ratio=ratio, delta_tier=None, eval_tier=None,
                      failure='STEER_BUDGET_EXHAUSTED')

if __name__ == '__main__':
    main()
