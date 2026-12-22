"""NJLV24: change one output token with exactly one inconsistent cell.

The final state S[p][L] is read only by the head: no later cell consumes it.
Forge it, then run everything downstream honestly. Uses NJLV23 unmodified.
"""
import argparse, json, secrets
import numpy as np
from tools import nanojev_cell_audit as A
from tools import nanojev_qwen_private_verification as P

def steer(m, h, target=None, limit=400):
    """Move a final state until the canonical head selects target."""
    h = np.array(h, np.float64)
    lg = A.logits(m, h)[1]
    if target is None:
        target = int(np.argsort(lg)[-2])          # runner-up
    w, fw = m.weights['head'], m.norms['final']
    step = .02 * np.linalg.norm(h)
    for _ in range(limit):
        top = int(np.argmax(A.logits(m, h)[1]))
        if top == target:
            return h, target
        d = (w.q[target] * w.scale[target] - w.q[top] * w.scale[top]) / np.where(fw == 0, 1, fw)
        h = h + step * d / max(np.linalg.norm(d), 1e-30)
    raise ValueError('STEER_FAILED')

class OneCell(A.Worker):
    def __init__(self, m, header, prompt, budget, index=0, target=None):
        self.at, self.want = len(prompt) - 1 + index, target
        super().__init__(m, header, prompt, budget)
    def cell(self, l, x, p, past):
        out, e = super().cell(l, x, p, past)
        if p == self.at and l == self.m.layers - 1:
            out, self.want = steer(self.m, out, self.want)
        return out, e

def bad_cells(m, prompt, w):
    """Exhaustive reference check: every cell that is inconsistent."""
    ids = list(prompt) + w.tokens[:-1]
    bad = []
    for p in range(len(ids)):
        for l in range(m.layers):
            x = P.array64(m.embedding[ids[p]]) if l == 0 else w.S[p][l]
            out, e = A.run_cell(m, l, x, p, [w.K[q][l] for q in range(p)])
            if (A.state_bytes(out) != A.state_bytes(w.S[p][l + 1])
                    or A.kv_bytes(e) != A.kv_bytes(w.K[p][l])):
                bad.append((p, l))
    return bad

def tail_cells(m, prompt, tokens, tail, k):
    """Mandatory last `tail` layers at every generating position, plus k random."""
    n = len(prompt) + len(tokens) - 1
    must = [(p, l) for p in range(len(prompt) - 1, n) for l in range(m.layers - tail, m.layers)]
    rest = sorted({(p, l) for p in range(n) for l in range(m.layers)} - set(must))
    return must + secrets.SystemRandom().sample(rest, min(k, len(rest)))

def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument('--engine', choices=('native', 'fixture'), default='native')
    a.add_argument('--prompt', default='Why does the sky appear blue?')
    a.add_argument('--max-new-tokens', type=int, default=12)
    a.add_argument('--index', type=int, default=0)
    a.add_argument('--threads', type=int, default=4)
    z = a.parse_args(argv)
    if z.engine == 'native':
        eng = P.L.Native('cpu', z.threads)
        ids, text = eng.tokenize(z.prompt).tolist(), eng.tok.decode
        m = P.from_native(eng, 2048, lambda *x: None)
    else:
        m, ids, text = P.fixture(1, 64), list(z.prompt.encode()), str
    header = b'NJLV24/v1' + P.header(m, ids, z.max_new_tokens, secrets.token_bytes(16))
    honest = A.Worker(m, header, ids, z.max_new_tokens)
    w = OneCell(m, header, ids, z.max_new_tokens, z.index)
    r = dict(honest=text(honest.tokens), forged=text(w.tokens),
             changed=honest.tokens != w.tokens, bad_cells=bad_cells(m, ids, w))
    total = (len(ids) + len(w.tokens) - 1) * m.layers
    r['miss_random_16'] = A.escape(total, len(r['bad_cells']), 16)
    for tail in (0, 1):
        cells = tail_cells(m, ids, w.tokens, tail, 16)
        try:
            A.verify(m, header, ids, z.max_new_tokens, w, 16, cells=cells)
            r[f'tail{tail}'] = 'ACCEPTED_FORGERY'
        except ValueError as e:
            r[f'tail{tail}'] = 'REJECTED ' + str(e)
    print(json.dumps(r, indent=2))

if __name__ == '__main__':
    main()
