"""NJLV22 break: pass the repo's own detector with zero transformer inference.

The adversary sees only what an honest worker sees (the paired input embeddings)
plus public model weights. challenge() and scores() are executed from the NJLV22
sources, extracted by AST so torch and capture dependencies are not needed.
The output head here is synthetic.
"""
import ast, hashlib, hmac, secrets, struct
from pathlib import Path
import numpy as np

HERE = Path(__file__).parent
N, D, V = 64, 1024, 4096

def load(file, name, env):
    tree = ast.parse((HERE / file).read_text())
    fn = next(x for x in tree.body if isinstance(x, ast.FunctionDef) and x.name == name)
    exec(compile(ast.Module([fn], []), file, 'exec'), env)
    return env[name]

env = dict(np=np, hashlib=hashlib, hmac=hmac, struct=struct, N=N)
challenge = load('nanojev_chain_capture.py', 'challenge', env)
scores = load('nanojev_chain_screen.py', 'scores', env)

def main(seed=0, cap=.005):
    rng = np.random.default_rng(seed)
    head = rng.standard_normal((V, D)).astype(np.float32)
    gain = rng.uniform(.5, 2, D).astype(np.float32)
    key, nonce, prompt = secrets.token_bytes(32), secrets.token_bytes(16), [1, 2, 3]
    wanted = rng.integers(0, V, N).tolist()          # any completion at all
    plus, minus, tokens = [], [], []
    for t in range(N + 1):
        # requester side: exactly the perturbation applied in chain_capture.batch
        v = challenge(key, nonce, prompt, tokens)
        x = rng.normal(0, .02, D).astype(np.float32)
        eps = cap * np.sqrt(np.mean(x * x))
        xp, xm = x + eps * v, x - eps * v
        # adversary side: no key, no inference
        seen = np.where(xp > xm, 1., -1.).astype(np.float32)
        tok = wanted[t] if t < N else 0
        base = head[tok] / 32
        h = [base + s * 1e-4 * gain * seen for s in (1, -1)]
        if t < N:
            got = [int(np.argmax(head @ z)) for z in h]
            assert got == [tok, tok], got
            tokens.append(tok)
        plus.append(h[0]); minus.append(h[1])
    s = scores(np.stack(plus), np.stack(minus), prompt, nonce, key, tokens, gain)
    return dict(tokens_forced=tokens == wanted, mean=float(s.mean()),
                minimum=float(s.min()), terminal=float(s[-1]))

if __name__ == '__main__':
    print(main())
