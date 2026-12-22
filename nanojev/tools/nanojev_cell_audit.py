"""NJLV23: commit to the canonical W8A16 trace, then audit random cells.

A cell is one (position, layer). The worker commits every boundary state and
quantized K/V. After receiving the root the requester draws k cells and
recomputes each with the unchanged NJLV10A forward code. Every claimed token is
checked against its committed final state. If all cells and heads are correct,
the completion is correct by induction; a wrong one needs at least one bad cell.
This is sampled detection, not per-response proof: see escape().
"""
import dataclasses, hashlib, math, secrets
import numpy as np
from tools import nanojev_qwen_private_verification as P

NAMES = ('q', 'k', 'v', 'o', 'gate', 'up', 'down')
NORMS = ('input', 'post', 'qn', 'kn')

def state_bytes(x):
    return np.asarray(x, '<f8').tobytes()

def kv_bytes(e):
    k, v, ks, vs = e
    return b''.join((np.asarray(k, '<i2').tobytes(), np.asarray(v, '<i2').tobytes(),
                     np.asarray(ks, '<f8').tobytes(), np.asarray(vs, '<f8').tobytes()))

def leaf(tag, p, l, data):
    return hashlib.sha256(b'L' + f'{tag}/{p}/{l}/'.encode() + data).digest()

def tree(leaves):
    levels = [leaves]
    while len(levels[-1]) > 1:
        a = levels[-1]
        levels.append([hashlib.sha256(b'N' + a[i] + a[min(i + 1, len(a) - 1)]).digest()
                       for i in range(0, len(a), 2)])
    return levels

def path(levels, i):
    out = []
    for a in levels[:-1]:
        out.append(a[min(i ^ 1, len(a) - 1)])
        i >>= 1
    return out

def walk(h, i, proof):
    for s in proof:
        h = hashlib.sha256(b'N' + (s + h if i & 1 else h + s)).digest()
        i >>= 1
    return h

def index(m, tag, p, l):
    """Fixed layout: per position, layers+1 states then layers K/V entries."""
    return p * (2 * m.layers + 1) + (l if tag == 'S' else m.layers + 1 + l)

def bind(header, tokens, root):
    return hashlib.sha256(header + np.asarray(tokens, '<u4').tobytes() + root).digest()

def view(m, l, x):
    """One-layer model whose 'embedding' is the incoming state."""
    return dataclasses.replace(
        m, layers=1, embedding=np.asarray(x)[None],
        weights={f'0/{n}': m.weights[f'{l}/{n}'] for n in NAMES},
        norms={f'0/{n}': m.norms[f'{l}/{n}'] for n in NORMS})

class Cell(P.Worker):
    """Canonical Worker for one layer; keeps the residual outputs, emits nothing."""
    def __init__(self, m, maxpos):
        super().__init__(m, maxpos, 4096)
        self.res = {}
    def emit(self, name, y):
        return y
    def linear(self, name, x):
        y = super().linear(name, x)
        if name in ('0/o', '0/down'):
            self.res[name] = y
        return y
    def entry(self, p):
        r = range(self.model.kv_heads)
        return tuple(np.stack(z) for z in (
            [self.keys[0, h][p] for h in r], [self.vals[0, h][p] for h in r],
            [self.scales[0, h][0][p] for h in r], [self.scales[0, h][1][p] for h in r]))
    def load(self, p, e):
        for h in range(self.model.kv_heads):
            self.keys[0, h][p], self.vals[0, h][p] = e[0][h], e[1][h]
            self.scales[0, h][0][p], self.scales[0, h][1][p] = e[2][h], e[3][h]

def run_cell(m, l, x, p, past):
    mv = view(m, l, x)
    c = Cell(mv, p + 1)
    for q, e in enumerate(past):
        c.load(q, e)
    P.position(mv, c, 0, p, False)
    out = P.array64(P.array64(x + c.res['0/o']) + c.res['0/down'])
    return out, c.entry(p)

def logits(m, x):
    q, s = P.quant(P.norm(x, m.norms['final'], m.eps))
    w = m.weights['head']
    raw = P.exact_fp64(w.q, q, P.W, P.A)
    return raw, raw.astype(np.float64) * s * w.scale, q

class Worker:
    def __init__(self, m, header, prompt, budget):
        self.m, self.header, self.prompt = m, header, list(prompt)
        self.S, self.K, self.tokens, self.raw = [], [], [], []
        ids, past = list(prompt), [[] for _ in range(m.layers)]
        p = 0
        while p < len(ids):
            states = [P.array64(m.embedding[ids[p]])]
            entries = []
            for l in range(m.layers):
                out, e = self.cell(l, states[-1], p, past[l])
                past[l].append(e)
                entries.append(e)
                states.append(out)
            self.S.append(states)
            self.K.append(entries)
            if p >= len(prompt) - 1:
                raw, lg, _ = logits(m, states[-1])
                t = self.choose(lg)
                self.tokens.append(t)
                self.raw.append(raw)
                if len(self.tokens) < budget and t not in m.eos:
                    ids.append(t)
            p += 1
        leaves = []
        for p, (s, k) in enumerate(zip(self.S, self.K)):
            leaves += [leaf('S', p, l, state_bytes(x)) for l, x in enumerate(s)]
            leaves += [leaf('K', p, l, kv_bytes(e)) for l, e in enumerate(k)]
        self.levels = tree(leaves)
        self.root = self.levels[-1][0]
        self.commitment = bind(header, self.tokens, self.root)

    def cell(self, l, x, p, past):      # override points for negative tests
        return run_cell(self.m, l, x, p, past)
    def choose(self, lg):
        return int(np.argmax(lg))

    def open(self, tag, p, l):
        value = self.S[p][l] if tag == 'S' else self.K[p][l]
        return value, path(self.levels, index(self.m, tag, p, l))

class HeadKey:
    """Requester-private Freivalds key for the output head; build once, reuse.
    Never disclose it or any intermediate comparison to the worker."""
    def __init__(self, m, banks=6):
        w = m.weights['head'].q
        self.checks = []
        for p in P.PRIMES:
            r = P.random_field((w.shape[0], banks), p)
            self.checks.append((p, r, P.precompute(w, r, p, 4096)))
    def check(self, raw, q):
        return all(np.array_equal(P.fvec(raw, r, p), P.fvec(q, wr, p))
                   for p, r, wr in self.checks)

def verify(m, header, prompt, budget, worker, k, headkey=None, cells=None):
    """worker exposes tokens, root, commitment, open(), raw. Raises ValueError."""
    tokens, root = list(worker.tokens), worker.root
    P.need(1 <= len(tokens) <= budget, 'BUDGET')
    P.need(all(0 <= t < m.vocab for t in tokens), 'TOKEN_RANGE')
    P.need(all(t not in m.eos for t in tokens[:-1]), 'AFTER_EOS')
    P.need(len(tokens) == budget or tokens[-1] in m.eos, 'EARLY_STOP')
    P.need(worker.commitment == bind(header, tokens, root), 'COMMITMENT')
    ids = list(prompt) + tokens[:-1]
    n, seen, size = len(ids), {}, [0]

    def get(tag, p, l):
        if (tag, p, l) not in seen:
            value, proof = worker.open(tag, p, l)
            if tag == 'S':
                value = np.array(value, np.float64)
                P.need(value.shape == (m.width,) and P.finite(value), 'STATE_SHAPE')
                data = state_bytes(value)
            else:
                data = kv_bytes(value)
            P.need(walk(leaf(tag, p, l, data), index(m, tag, p, l), proof) == root,
                   'MERKLE')
            size[0] += len(data) + 32 * len(proof)
            seen[tag, p, l] = value
        return seen[tag, p, l]

    if cells is None:   # drawn only now, after the root is fixed
        rng = secrets.SystemRandom()
        cells = [divmod(i, m.layers) for i in
                 rng.sample(range(n * m.layers), min(k, n * m.layers))]
    for p, l in cells:
        x = P.array64(m.embedding[ids[p]]) if l == 0 else get('S', p, l)
        out, e = run_cell(m, l, x, p, [get('K', q, l) for q in range(p)])
        P.need(state_bytes(out) == state_bytes(get('S', p, l + 1)), f'CELL_STATE:{p}/{l}')
        P.need(kv_bytes(e) == kv_bytes(get('K', p, l)), f'CELL_KV:{p}/{l}')

    for i, t in enumerate(tokens):          # every token, never sampled
        x = get('S', len(prompt) - 1 + i, m.layers)
        if headkey is None:
            _, lg, _ = logits(m, x)
        else:
            q, s = P.quant(P.norm(x, m.norms['final'], m.eps))
            raw = np.asarray(worker.raw[i])
            bound = m.width * P.A * P.W
            P.need(raw.shape == (m.vocab,) and raw.dtype == np.int64
                   and bool(np.all((raw >= -bound) & (raw <= bound))), 'HEAD_SHAPE')
            P.need(headkey.check(raw, q), 'HEAD_CHECK')
            lg = raw.astype(np.float64) * s * m.weights['head'].scale
            size[0] += 4 * m.vocab
        P.need(int(np.argmax(lg)) == t, 'GREEDY_TOKEN')
    return dict(tokens=tokens, cells=len(cells), total_cells=n * m.layers,
                opened_bytes=size[0])

def escape(total, bad, k):
    """Probability that k cells drawn without replacement miss all bad cells."""
    return math.comb(total - bad, k) / math.comb(total, k) if total - bad >= k else 0.

def main(argv=None):
    import argparse, json, time
    a = argparse.ArgumentParser(description='NJLV23 cell audit')
    a.add_argument('--engine', choices=('native', 'fixture'), default='native')
    a.add_argument('--prompt', default='Why does the sky appear blue?')
    a.add_argument('--max-new-tokens', type=int, default=12)
    a.add_argument('--cells', type=int, default=16)
    a.add_argument('--threads', type=int, default=4)
    z = a.parse_args(argv)
    if z.engine == 'native':
        eng = P.L.Native('cpu', z.threads)
        ids = eng.tokenize(z.prompt).tolist()
        m = P.from_native(eng, 2048, lambda *x: None)
    else:
        m = P.fixture(1, 64)
        ids = list(z.prompt.encode())
    nonce = secrets.token_bytes(16)
    header = b'NJLV23/v1' + P.header(m, ids, z.max_new_tokens, nonce)
    t = time.perf_counter(); key = HeadKey(m); prep = time.perf_counter() - t
    t = time.perf_counter(); w = Worker(m, header, ids, z.max_new_tokens); work = time.perf_counter() - t
    t = time.perf_counter()
    r = verify(m, header, ids, z.max_new_tokens, w, z.cells, headkey=key)
    r.update(engine=z.engine, headkey_prep_s=prep, worker_s=work,
             requester_s=time.perf_counter() - t,
             miss_if_5pct_bad=escape(r['total_cells'], math.ceil(.05 * r['total_cells']), r['cells']))
    print(json.dumps(r, indent=2))

if __name__ == '__main__':
    main()
