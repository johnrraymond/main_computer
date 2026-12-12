import hashlib, json
from pathlib import Path
EXPECTED = {'njhe05/encrypted.py': '5f15055b805b600301e285031ed73c43a8d28f9aafe3a0afde639ce7d3b9360f', 'njhe05a/probe.py': 'fe5c3405e81f46f39426eed0fdf423e5921683d9fb12f68d639ef3c63f08e278', 'njhe05c/probe_arithmetic.py': '0b16b4173853939d67526e0a036e59e00f1f0d4462a529b726060b31a1aae45c', 'njhe05d/probe_scale.py': 'c65b969a0b73c1bd60442dd514460e1f4cd0fe43c80a6a627bf927130cce4bae', 'njhe05e4/speed_probe.py': '4fb0f81add1118e667e5b4d3e24b5ae59cad4939b3c79c80c0771cd2bd75ad3b', 'njhe05e4/speed_math.py': '9353efda6626a5a7fb93d69ef7bfebf3cbc00b67b3dc9f7c2beab42d364e028e', 'njhe05e4/speed_algebra.py': '14d5f87fa49424ebd1304b81bcd91a0e07bb3b3d2237978ed6073ce9c071796f', 'njhe05e3/ingress_algebra.py': '360515fdf28cb5d6804c484f0f2dd73699b85fd1e48656ddd940dea3b81b00f9', 'njhe05e2/attention_math.py': '8040a2c6632a46e7e5e3bd77869203779adf16e407870547c10b0130c3195ae9', 'njhe05e2/attention_algebra.py': '1ba5a6368b89804932913b3bb54fb5b010ce277d06910f18f7adee8e5dc28dfa', 'njhe05e/block_algebra.py': '05f7f8c90901af4096c2655796a63ed19d69c5b5631589de73f293f2a92f2c9d', 'njhe05e/block_math.py': '64ace9235d819031400b75fb29c56be34da092cfffd729f011c424f27551cdea'}

def verify(root):
    actual={}
    for rel,want in EXPECTED.items():
        actual[rel]=hashlib.sha256((Path(root)/rel).read_text(encoding='utf-8').encode()).hexdigest()
        if actual[rel]!=want: raise RuntimeError('SOURCE_DRIFT:'+rel)
    return hashlib.sha256(json.dumps(actual,sort_keys=True).encode()).hexdigest()
