"""NJHE01: research-only additive homomorphic readout of frozen backbone features.

Paillier reference implementation, not a production cryptographic library.
No model/head modifications, no generation, no plaintext fallback.
"""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path
import secrets
import subprocess
import sys
import time
from datetime import datetime, timezone

SCALE = 4096
DIM = 16
PROMPTS = ('The red key opens the door.', 'The blue key closes the door.')


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def keypair():
    # Use the installed cryptography library's CSPRNG prime generation.
    from cryptography.hazmat.primitives.asymmetric import rsa
    p = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_numbers()
    n = p.p * p.q
    lam = math.lcm(p.p - 1, p.q - 1)
    return n, (lam, pow(lam, -1, n))


def encrypt(n, m):
    require(abs(m) < n // 3, 'PLAINTEXT_RANGE')
    while True:
        r = secrets.randbelow(n - 1) + 1
        if math.gcd(r, n) == 1:
            break
    nn = n * n
    return ((1 + n * (m % n)) * pow(r, n, nn)) % nn


def decrypt(n, private, c):
    lam, mu = private
    value = ((pow(c, lam, n*n) - 1) // n * mu) % n
    return value - n if value > n // 2 else value


def evaluate(request):
    # This evaluator receives only the public modulus, ciphertexts and public weights.
    require(set(request) == {'n', 'ciphertexts', 'weights'}, 'PUBLIC_REQUEST_SCHEMA')
    n = int(request['n']); nn = n*n
    require(n.bit_length() == 2048, 'PUBLIC_KEY_SIZE')
    xs = [int(x) for x in request['ciphertexts']]
    ws = request['weights']
    require(len(xs) == DIM and len(ws) == 3, 'PROJECTION_SHAPE')
    require(all(0 < c < nn and math.gcd(c, n) == 1 for c in xs), 'INVALID_CIPHERTEXT')
    outputs = []
    for row in ws:
        require(len(row) == DIM and all(type(w) is int and abs(w) < 2**31 for w in row), 'WEIGHT_RANGE')
        c = encrypt(n, 0)  # fresh randomness for every result
        for x, w in zip(xs, row):
            c = c * pow(x, w, nn) % nn  # negative exponents use modular inversion
        outputs.append(str(c))
    return {'ciphertexts': outputs}


def fixture():
    import torch
    from types import SimpleNamespace
    class Tokenizer:
        def apply_chat_template(self, messages, **kwargs):
            return '<user>' + messages[0]['content'] + '</user>'
        def __call__(self, text, **kwargs):
            ids = torch.tensor([[ord(c) % 128 for c in text]])
            return {'input_ids': ids, 'attention_mask': torch.ones_like(ids),
                    'offset_mapping': torch.tensor([[(i,i+1) for i in range(len(text))]])}
    class Backbone(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.embed = torch.nn.Embedding(128, 32)
            self.position = torch.nn.Embedding(256, 32)
            self.block = torch.nn.TransformerEncoderLayer(32, 4, 64, 0., batch_first=True)
            self.readout = torch.nn.Linear(32, 128, bias=False)
        def forward(self, *, input_ids, attention_mask, output_hidden_states, use_cache):
            require(output_hidden_states and not use_cache, 'FIXTURE_FORWARD_CONTRACT')
            length = input_ids.shape[1]
            x = self.embed(input_ids) + self.position(torch.arange(length, device=input_ids.device))
            mask = torch.ones(length, length, dtype=torch.bool, device=x.device).triu(1)
            return SimpleNamespace(hidden_states=(self.block(x, src_mask=mask),))
        def get_output_embeddings(self):
            return self.readout
    torch.manual_seed(701)
    return Backbone(), Tokenizer()


def run(args, report):
    import torch
    from tools import nanojev_gamer_v1_backbone_first as core
    t = time.perf_counter()
    if args.mode == 'fixture':
        model, tok = fixture()
        identity = 'deterministic tiny contextual PyTorch transformer (untrained fixture)'
    else:
        from transformers import AutoModelForCausalLM, AutoTokenizer
        tok = AutoTokenizer.from_pretrained(args.model_id, revision=args.revision,
                                           local_files_only=True, trust_remote_code=False, use_fast=True)
        require(tok.is_fast, 'FAST_TOKENIZER_REQUIRED')
        model = AutoModelForCausalLM.from_pretrained(args.model_id, revision=args.revision,
                    local_files_only=True, trust_remote_code=False,
                    torch_dtype=torch.float16 if args.device.startswith('cuda') else torch.float32)
        identity = {'model_id': args.model_id, 'requested_revision': args.revision,
                    'resolved_revision': getattr(model.config, '_commit_hash', None)}
    model = model.to(args.device).eval()
    model.requires_grad_(False)
    readout = model.get_output_embeddings()
    require(readout is not None and readout.weight.ndim == 2 and readout.weight.shape[0] >= 3, 'READOUT_MISSING')
    require(readout.weight.shape[1] >= DIM, 'HIDDEN_DIMENSION')
    # A deterministic slice of the existing backbone's vocabulary projection, not a new head.
    # Partial dot product only; excludes any output bias and all other hidden dimensions.
    weights = readout.weight[:3, :DIM].detach().double().cpu()
    require(bool(torch.isfinite(weights).all()), 'NONFINITE_WEIGHTS')
    require(bool((weights.abs() * SCALE < 2**31-1).all()), 'WEIGHT_QUANTIZATION_RANGE')
    qw = torch.round(weights * SCALE).to(torch.int64).tolist()
    require(any(any(w != 0 for w in row) for row in qw), 'DEGENERATE_READOUT')
    n, private = keypair()
    probe = encrypt(n, -17)
    require(decrypt(n, private, probe) == -17, 'SIGNED_ROUNDTRIP')
    require(probe != encrypt(n, -17), 'RANDOMIZATION')
    report.update({'backbone': identity, 'device': args.device, 'scheme': 'Paillier additive HE',
                   'key_bits': n.bit_length(), 'fixed_point_scale': SCALE,
                   'hidden_dimension': int(readout.weight.shape[1]), 'tested_dimensions': DIM,
                   'tested_output_rows': [0,1,2], 'private_key_sent_to_evaluator': False,
                   'plaintext_activations_sent_to_evaluator': False, 'cases': []})
    signatures = []
    for prompt in PROMPTS:
        prepared = core.prepare_prompt(tok, prompt)
        hidden = core.frozen_context(model, prepared, device=args.device)
        require(hidden.ndim == 2 and hidden.shape[1] == readout.weight.shape[1], 'BACKBONE_SHAPE')
        last = int(prepared['eligible'].nonzero()[-1].item())
        x = hidden[last, :DIM].detach().double().cpu()
        require(bool(torch.isfinite(x).all()), 'NONFINITE_ACTIVATIONS')
        require(bool((x.abs() * SCALE < 2**31-1).all()), 'ACTIVATION_QUANTIZATION_RANGE')
        qx = torch.round(x * SCALE).to(torch.int64).tolist()
        require(any(qx), 'DEGENERATE_ACTIVATIONS')
        signatures.append(qx)
        expected = [sum(a*b for a,b in zip(qx,row)) for row in qw]
        require(all(sum(abs(a*b) for a,b in zip(qx,row)) < n//3 for row in qw), 'DOT_PRODUCT_RANGE')
        request = {'n': str(n), 'ciphertexts': [str(encrypt(n,a)) for a in qx], 'weights': qw}
        start = time.perf_counter()
        proc = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--evaluate'],
                              input=json.dumps(request), text=True, capture_output=True, timeout=120, check=True)
        evaluation_seconds = time.perf_counter()-start
        reply = json.loads(proc.stdout)
        require(set(reply) == {'ciphertexts'} and len(reply['ciphertexts']) == 3, 'EVALUATOR_REPLY_SCHEMA')
        got = [decrypt(n,private,int(c)) for c in reply['ciphertexts']]
        require(got == expected, 'ENCRYPTED_INTEGER_DIFFERENTIAL')
        actual = torch.tensor(got, dtype=torch.float64) / SCALE**2
        native = weights @ x
        err = (actual-native).abs()
        # Each rounded input/weight differs by at most half a quantization step.
        bound = (weights.abs().sum(dim=1) + x.abs().sum())/(2*SCALE) + DIM/(4*SCALE**2)
        require(bool((err <= bound + 1e-10).all()), 'FLOAT_QUANTIZATION_BOUND')
        case = {'sequence_tokens': int(hidden.shape[0]), 'integer_exact': True,
                'native_partial_dot': native.tolist(), 'decrypted_partial_dot': actual.tolist(),
                'max_absolute_error': float(err.max()), 'max_analytic_error_bound': float(bound.max()),
                'public_evaluation_seconds': round(evaluation_seconds,3)}
        report['cases'].append(case)
        print('NJHE01 CASE PASS', json.dumps(case), flush=True)
    require(signatures[0] != signatures[1], 'PROMPT_ACTIVATIONS_IDENTICAL')
    report['distinct_prompt_activations'] = True
    report['elapsed_seconds'] = round(time.perf_counter()-t,3)
    report['status'] = 'PASS_FIXTURE' if args.mode == 'fixture' else 'PASS_LIVE_BACKBONE'


def main():
    if sys.argv[1:] == ['--evaluate']:
        print(json.dumps(evaluate(json.load(sys.stdin))))
        return 0
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode', choices=('fixture','live'), required=True)
    p.add_argument('--model-id', default='Qwen/Qwen3-0.6B')
    p.add_argument('--revision', default=None, help='Optional pinned local model revision')
    p.add_argument('--device', default='cpu')
    p.add_argument('--output', type=Path, default=None)
    args = p.parse_args()
    root = Path(__file__).resolve().parents[2]
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    path = args.output or root/'runtime'/'reports'/'nanojev-he'/'NJHE01'/stamp/'report.json'
    report = {'schema': 'nanojev.he01.v1', 'mode': args.mode, 'status': 'FAIL',
              'scope': 'partial linear readout of frozen contextual activations; not encrypted backbone forward or nonlinear head',
              'production_modified': False}
    try:
        run(args, report)
    except Exception as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, allow_nan=False)+'\n', encoding='utf-8')
    print('NJHE01', report['status'], path, flush=True)
    if 'error' in report:
        print(report['error'], file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
