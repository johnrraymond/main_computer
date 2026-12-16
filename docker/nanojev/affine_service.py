"""Resident, opt-in NJHE10J2 affine engine; no remote code or clear fallback."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import threading
import time

MODEL_ID = 'nanojev-he-affine'
OPERATION = 'nanojev.he-affine.encrypted.v1'
REPO = 'johnrraymond/NanoJev-HE-Affine'
TAG = 'njhe10j2-affine-20261215'
MODEL_SHA = '3ca420c6656989b56bb848e7306434c727a8722b31dd5f73016cc3eb64ab041e'
SOURCE_SHA = '0934d4fc6bedd0f58fee45555c385ecaaa10b9105154cd731894795ee7d3dd7d'
RESIDUAL_MODEL_ID = 'nanojev-he-affine-residual'
RESIDUAL_REPO = 'johnrraymond/NanoJev-HE-Affine-Residual'
RESIDUAL_TAG = 'njhe12a-gameplay-residual-20261216'
RESIDUAL_MODEL_SHA = 'fe575fbb9b864c5239d831155ac01950af3a4726dfca340249873356974062e1'
RESIDUAL_SHA = '70d7e34bbe37abbaf4370ab0f82ec74694a0cddde0c691d6850f9f2074b9e277'
RESIDUAL_PACK_SHA = '0e289f98032038ffc09fcf7f789736f135bd632250125b1fc82c2ffe986ebff6'
PARENT_MANIFEST_SHA = '05986f6335119b12580389bfa4edd87d0c1722b018c2bd2eb9881c47847a2f9b'
SOURCE_ID = 'spectral-16-128-prefix-group-rollout-4-26'
CODE_HASHES = {
    'rewrite.py': '1d5588cfaea9b89b9813b679d0488686213bccc3535e9ec7563b3fd925429da9',
    'directional.py': '70055565f35623d413af3b6c63dff9a50a31ad031b0efb9f5d7852797ea3eaf8',
    'live_he.py': '8eefaae885ebae74ef3bb1a4c7d09a33e666f5b91348439e74f534b058e139e6',
}
BASE = {'model': 'Qwen/Qwen3-0.6B', 'revision': 'c1899de289a04d12100db370d81485cdf75e47ca',
        'checkpoint_files': {'model.safetensors': 'f47f71177f32bcd101b7573ec9171e6a57f4f4d31148d38e382306f42996874b'},
        'tokenizer_files': {
            'config.json': '660db3b73d788119c04535e48cf9be5f55bc3100841a718637ae695b442f27dd',
            'generation_config.json': '2325da0f15bb848e018c5ae071b7943332e9f871d6b60e2ed22ca97d4cb993d2',
            'tokenizer.json': 'aeb13307a71acd8fe81861d94ad54ab689df773318809eed3cbe794b4492dae4',
            'tokenizer_config.json': 'd5d09f07b48c3086c508b30d1c9114bd1189145b74e982a265350c923acd8101',
            'vocab.json': 'ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910'}}
ARMS = ('neutral', 'plus', 'minus')
FEATURE_CONTRACT = {'bins': 16, 'rank': 128, 'embedding_cast': 'float16_then_float32',
                    'choice_suffix': 'Choice:', 'arms': list(ARMS), 'output': 'raw A-minus-B margin'}
FILES = ('model.npz', 'source-candidate.npz', 'release.json', 'README.md', 'LICENSE',
         'inference.py', 'rewrite.py', 'directional.py', 'live_he.py')
RESIDUAL_FILES = (*FILES, 'residual.npz', 'residual-manifest.json', 'base-model.npz')
SLOTS, WIDTH, BLOCK, MAX_ROWS = 8192, 4, 2048, 128


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def verify_release(root):
    root = Path(root)
    manifest = read(root / 'SHA256_MANIFEST.json')
    require(manifest.get('schema') == 'nanojev.he-affine.sha256.v1' and
            set(manifest.get('files', {})) == set(FILES), 'AFFINE_MANIFEST_SCHEMA')
    hashes = manifest['files']
    require(hashes['model.npz'] == MODEL_SHA and hashes['source-candidate.npz'] == SOURCE_SHA and
            all(hashes[name] == digest for name, digest in CODE_HASHES.items()), 'AFFINE_PINNED_ARTIFACT_IDENTITY')
    for name in FILES:
        require(sha(root / name) == hashes[name], 'AFFINE_RELEASE_HASH:' + name)
    meta = read(root / 'release.json')
    require(meta.get('schema') == 'nanojev.he-affine.release.v1' and meta.get('repo_id') == REPO and
            meta.get('tag') == TAG and meta.get('research_only') is True and
            meta.get('production_admitted') is False and meta.get('source_candidate') == SOURCE_ID and
            meta.get('model_sha256') == MODEL_SHA and meta.get('source_candidate_sha256') == SOURCE_SHA and
            meta.get('base_model') == BASE and meta.get('feature_contract') == FEATURE_CONTRACT and
            meta.get('code_sha256') == CODE_HASHES and
            meta.get('donor_sha256') == '70a4fdbab35bffa36d3cac60c09e56023921511544120f42ce2b9fe2feaec6df',
            'AFFINE_RELEASE_IDENTITY')
    return meta, sha(root / 'SHA256_MANIFEST.json')


def verify_residual_release(root):
    root = Path(root)
    manifest = read(root / 'SHA256_MANIFEST.json')
    require(manifest.get('schema') == 'nanojev.he-affine-residual.sha256.v1' and
            set(manifest.get('files', {})) == set(RESIDUAL_FILES), 'RESIDUAL_MANIFEST_SCHEMA')
    hashes = manifest['files']
    pins = {'model.npz': RESIDUAL_MODEL_SHA, 'source-candidate.npz': SOURCE_SHA,
            'base-model.npz': MODEL_SHA, 'residual.npz': RESIDUAL_SHA,
            'residual-manifest.json': RESIDUAL_PACK_SHA, **CODE_HASHES}
    require(all(hashes[k] == v for k, v in pins.items()), 'RESIDUAL_PINNED_ARTIFACT_IDENTITY')
    for name in RESIDUAL_FILES:
        require(sha(root / name) == hashes[name], 'RESIDUAL_RELEASE_HASH:' + name)
    meta = read(root / 'release.json')
    require(meta.get('schema') == 'nanojev.he-affine-residual.release.v1' and
            meta.get('repo_id') == RESIDUAL_REPO and meta.get('tag') == RESIDUAL_TAG and
            meta.get('research_only') is True and meta.get('production_admitted') is False and
            meta.get('model_sha256') == RESIDUAL_MODEL_SHA and meta.get('residual_sha256') == RESIDUAL_SHA and
            meta.get('residual_manifest_sha256') == RESIDUAL_PACK_SHA and
            meta.get('source_candidate') == SOURCE_ID and meta.get('source_candidate_sha256') == SOURCE_SHA and
            meta.get('base_model') == BASE and meta.get('feature_contract') == FEATURE_CONTRACT and
            meta.get('donor_sha256') == '70a4fdbab35bffa36d3cac60c09e56023921511544120f42ce2b9fe2feaec6df' and
            meta.get('parent') == {'repo_id': REPO, 'tag': TAG, 'model_sha256': MODEL_SHA,
                                   'manifest_sha256': PARENT_MANIFEST_SHA}, 'RESIDUAL_RELEASE_IDENTITY')
    # Verify exact shared residual fusion rather than executing repository code.
    import numpy as np
    with np.load(root / 'base-model.npz', allow_pickle=False) as base, \
         np.load(root / 'model.npz', allow_pickle=False) as trained, \
         np.load(root / 'residual.npz', allow_pickle=False) as residual:
        require(set(base.files) == set(trained.files) == {'weights','bias','u','q','powers'} and
                set(residual.files) == {'delta'} and residual['delta'].shape == (BLOCK,) and
                base['weights'].shape == trained['weights'].shape == (3, BLOCK) and
                np.isfinite(residual['delta']).all() and
                np.array_equal(base['weights'] + residual['delta'][None, :], trained['weights']) and
                all(np.array_equal(base[k], trained[k]) for k in base.files if k != 'weights'),
                'RESIDUAL_FUSION')
    return meta, sha(root / 'SHA256_MANIFEST.json')


def resolve_release(offline=False, *, residual=False):
    from huggingface_hub import snapshot_download
    repo, tag, files = (RESIDUAL_REPO, RESIDUAL_TAG, RESIDUAL_FILES) if residual else (REPO, TAG, FILES)
    root = Path(snapshot_download(repo, revision=tag, repo_type='model',
                                 allow_patterns=[*files, 'SHA256_MANIFEST.json'], local_files_only=offline))
    require(re.fullmatch(r'[a-f0-9]{40}', root.name) is not None, 'AFFINE_SNAPSHOT_COMMIT')
    meta, manifest = (verify_residual_release if residual else verify_release)(root)
    return root, root.name, meta, manifest


def load_arrays(root):
    import numpy as np
    with np.load(root / 'model.npz', allow_pickle=False) as z:
        require(set(z.files) == {'weights', 'bias', 'u', 'q', 'powers'} and
                z['weights'].shape == (3, BLOCK) and z['bias'].shape == (3,) and
                z['u'].shape == (0, BLOCK) and z['q'].shape == z['powers'].shape == (0,) and
                all(np.isfinite(z[k]).all() for k in z.files), 'AFFINE_MODEL_SHAPE')
        w = np.array(z['weights'], dtype=np.float64); b = np.array(z['bias'], dtype=np.float64)
    with np.load(root / 'source-candidate.npz', allow_pickle=False) as z:
        require(z['basis'].shape == (1024, 128) and int(z['bins']) == 16 and
                np.isfinite(z['basis']).all(), 'AFFINE_PROJECTION_SHAPE')
        basis = z['basis'].copy()
    for a in (w, b, basis): a.setflags(write=False)
    return w, b, basis


def encode_choice(tok, question):
    # Exact choice-token boundary from the verified J3 publisher.
    prefix = tok.apply_chat_template([{'role': 'user', 'content': question}], tokenize=False,
                                     add_generation_prompt=True, enable_thinking=False) + 'Choice:'
    def ids(s): return list(tok(s, add_special_tokens=False)['input_ids'])
    base = ids(prefix); labels = []
    for label in (' A', ' B'):
        full = ids(prefix + label)
        require(full[:-1] == base and len(full) == len(base) + 1, 'AFFINE_CHOICE_BOUNDARY')
        token = full[-1]
        require(token not in tok.all_special_ids and
                tok.decode([token], clean_up_tokenization_spaces=False).strip() == label.strip(), 'AFFINE_CHOICE_TOKEN')
        labels.append(token)
    require(labels[0] != labels[1] and 0 < len(base) <= 32768, 'AFFINE_TOKEN_LENGTH_OR_COLLISION')
    return base


class Encoder:
    def __init__(self, basis, offline):
        import torch
        from huggingface_hub import hf_hub_download
        from transformers import AutoTokenizer
        from safetensors import safe_open
        # Import only the exact locally installed, hash-pinned research encoder.
        # Never import a downloaded Hugging Face Python module.
        path = Path(__file__).with_name('affine_rewrite.py')
        require(sha(path) == CODE_HASHES['rewrite.py'], 'AFFINE_LOCAL_ENCODER_HASH')
        spec = importlib.util.spec_from_file_location('nanojev_frozen_affine_rewrite', path)
        require(spec is not None and spec.loader is not None, 'AFFINE_ENCODER_IMPORT')
        mod = importlib.util.module_from_spec(spec); sys.modules[spec.name] = mod; spec.loader.exec_module(mod)
        self.encode = mod.encode_tokens; self.torch = torch; self.basis = basis
        paths = {}
        for name, digest in {**BASE['checkpoint_files'], **BASE['tokenizer_files']}.items():
            p = Path(hf_hub_download(BASE['model'], name, revision=BASE['revision'], local_files_only=offline))
            require(sha(p) == digest, 'AFFINE_BASE_HASH:' + name); paths[name] = p
        self.tok = AutoTokenizer.from_pretrained(str(paths['tokenizer.json'].parent), local_files_only=True,
                                                 trust_remote_code=False)
        with safe_open(str(paths['model.safetensors']), framework='pt', device='cpu') as f:
            self.weight = f.get_tensor('model.embed_tokens.weight')
        require(self.weight.ndim == 2 and self.weight.shape[1] == 1024, 'AFFINE_EMBEDDING_SHAPE')

    def features(self, prompt):
        import numpy as np
        ids = encode_choice(self.tok, prompt)
        x = self.weight[self.torch.tensor(ids, dtype=self.torch.long)].half().float().numpy()
        out = np.asarray(self.encode(x, self.basis, 16), dtype=np.float64).reshape(-1)
        require(out.shape == (BLOCK,) and np.isfinite(out).all(), 'AFFINE_FEATURES')
        return out


def pack(x, arms, w, b):
    import numpy as np
    require(0 < len(x) <= WIDTH and x.shape == (len(arms), BLOCK) and
            np.issubdtype(arms.dtype, np.integer) and np.all((arms >= 0) & (arms < 3)), 'AFFINE_PACK_SHAPE')
    a = np.zeros(SLOTS); weights = np.zeros(SLOTS); bias = np.zeros(SLOTS)
    a.reshape(WIDTH, BLOCK)[:len(x)] = x
    weights.reshape(WIDTH, BLOCK)[:len(x)] = w[arms]
    bias[::BLOCK][:len(x)] = b[arms]
    return a, weights, bias


class CKKS:
    def __init__(self, w, b):
        import openfhe as f
        import numpy as np
        self.np = np; self.w = w; self.b = b
        params = f.CCParamsCKKSRNS(); params.SetSecurityLevel(f.SecurityLevel.HEStd_128_classic)
        params.SetMultiplicativeDepth(5); params.SetScalingModSize(50); params.SetFirstModSize(60); params.SetBatchSize(SLOTS)
        cc = f.GenCryptoContext(params)
        for name in ('PKE', 'KEYSWITCH', 'LEVELEDSHE', 'ADVANCEDSHE'):
            cc.Enable(getattr(f.PKESchemeFeature, name))
        kp = cc.KeyGen(); require(kp.good(), 'AFFINE_KEYGEN')
        cc.EvalMultKeyGen(kp.secretKey); cc.EvalRotateKeyGen(kp.secretKey, [1 << i for i in range(11)])
        require(cc.GetRingDimension() == 32768, 'AFFINE_RING_DIMENSION')
        self.cc, self.kp = cc, kp

    def score(self, x, arms):
        np = self.np; cc = self.cc; kp = self.kp
        result = []; times = dict(encrypt_seconds=0., evaluate_seconds=0., decrypt_seconds=0., packing_seconds=0., ciphertexts=0)
        def plain(v): return cc.MakeCKKSPackedPlaintext(v.tolist(), 1, 0, None, SLOTS)
        for i in range(0, len(x), WIDTH):
            xx, aa = x[i:i+WIDTH], arms[i:i+WIDTH]
            start = time.perf_counter(); v, weights, b = pack(xx, aa, self.w, self.b); times['packing_seconds'] += time.perf_counter()-start
            start = time.perf_counter(); ct = cc.Encrypt(kp.publicKey, plain(v)); times['encrypt_seconds'] += time.perf_counter()-start
            start = time.perf_counter(); out = cc.EvalMult(ct, plain(weights))
            for k in range(11): out = cc.EvalAdd(out, cc.EvalRotate(out, 1 << k))
            out = cc.EvalAdd(out, plain(b)); times['evaluate_seconds'] += time.perf_counter()-start
            start = time.perf_counter(); pt = cc.Decrypt(kp.secretKey, out); pt.SetLength(SLOTS); values = pt.GetCKKSPackedValue()
            result.extend(float(complex(values[j*BLOCK]).real) for j in range(len(xx))); times['decrypt_seconds'] += time.perf_counter()-start
            times['ciphertexts'] += 1
        y = np.asarray(result, dtype=np.float64)
        require(y.shape == (len(x),) and np.isfinite(y).all(), 'AFFINE_HE_NONFINITE')
        return y, times


def validate_input(payload):
    if not isinstance(payload, dict) or set(payload) != {'readouts'}:
        raise ValueError('Affine input requires readouts only')
    rows = payload['readouts']
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS:
        raise ValueError('Affine readouts must contain 1..128 entries')
    seen = set()
    for r in rows:
        if (not isinstance(r, dict) or set(r) != {'id', 'prompt', 'arm'} or
                not isinstance(r['id'], str) or not 1 <= len(r['id']) <= 128 or r['id'] in seen or
                not isinstance(r['prompt'], str) or not 1 <= len(r['prompt']) <= 32768 or
                not r['prompt'].strip() or r['arm'] not in ARMS):
            raise ValueError('Invalid affine readout; require unique id, prompt and neutral/plus/minus arm')
        seen.add(r['id'])
    return rows


class AffineRuntime:
    def __init__(self, offline=False, *, residual=False, shared=None):
        import numpy as np
        start = time.perf_counter()
        self.model_id, self.repo, self.tag, self.model_sha = (
            (RESIDUAL_MODEL_ID, RESIDUAL_REPO, RESIDUAL_TAG, RESIDUAL_MODEL_SHA) if residual
            else (MODEL_ID, REPO, TAG, MODEL_SHA))
        self.root, self.revision, self.meta, self.manifest = (resolve_release(offline, residual=True)
            if residual else resolve_release(offline))
        w, b, basis = load_arrays(self.root)
        if shared is not None:
            require(np.array_equal(shared.encoder.basis, basis), 'AFFINE_SHARED_ENCODER_BASIS')
            self.encoder, self.lock = shared.encoder, shared.lock
        else:
            self.encoder, self.lock = Encoder(basis, offline), threading.Lock()
        self.engine = CKKS(w, b)
        self.ready = False
        # Clear oracle is restricted to startup acceptance, never a served operation.
        prompts = ('Choose A or B. A preserves supplies. B spends supplies.', 'Choose A or B. A waits. B travels.')
        features = [self.encoder.features(p) for p in prompts]
        x = np.stack([v for v in features for _ in ARMS]); arms = np.tile(np.arange(3), len(features))
        expected = np.sum(x*w[arms], axis=1)+b[arms]; got, _ = self.engine.score(x, arms)
        error = abs(got-expected)
        require(np.isfinite(expected).all() and np.all(error <= 1e-4+1e-5*abs(expected)), 'AFFINE_STARTUP_HE_DIFFERENTIAL')
        self.self_check = {'readouts': len(x), 'max_abs_error': float(error.max()), 'startup_seconds': time.perf_counter()-start}
        self.ready = True

    def checkpoint(self):
        return {'family': self.model_id, 'repo_id': self.repo, 'revision': self.revision, 'release_name': self.tag,
                'release_manifest_sha256': self.manifest, 'model_sha256': self.model_sha, 'production_admitted': False}

    def model_catalog(self):
        return {'schema': 'nanojev.model-catalog.v1', 'ready': self.ready, 'models': [
            {'id': self.model_id, 'operations': [OPERATION], 'ready': self.ready, 'checkpoint': self.checkpoint(),
             'max_concurrent_inference': 1, 'max_pending_inference': 8, 'research_only': True,
             'privacy_boundary': 'local service holds plaintext input and secret key'}]}

    def infer(self, request):
        import numpy as np
        if (not isinstance(request, dict) or set(request) != {'schema','model','operation','checkpoint_sha256','input'} or
                request['schema'] != 'nanojev.inference-request.v1' or request['model'] != self.model_id or
                request['operation'] != OPERATION or request['checkpoint_sha256'] != self.manifest):
            raise ValueError('Unsupported affine operation or checkpoint identity')
        rows = validate_input(request['input'])
        with self.lock:
            require(self.ready, 'AFFINE_ENGINE_NOT_READY')
            start = time.perf_counter(); cached = {}
            for row in rows:
                if row['prompt'] not in cached:
                    cached[row['prompt']] = self.encoder.features(row['prompt'])
            x = np.stack([cached[row['prompt']] for row in rows]); arms = np.array([ARMS.index(row['arm']) for row in rows])
            encoding = time.perf_counter()-start
            try:
                y, metrics = self.engine.score(x, arms)
                require(y.shape == (len(rows),) and np.isfinite(y).all(), 'AFFINE_HE_RESPONSE')
            except Exception:
                self.ready = False  # explicit unhealthy state; no clear fallback
                raise
        return {'schema': 'nanojev.inference-result.v1', 'model': self.model_id, 'operation': OPERATION,
                'checkpoint': self.checkpoint(), 'result': {'readouts': [
                    {'id': row['id'], 'arm': row['arm'], 'raw_margin': float(value)} for row,value in zip(rows,y)],
                    'execution': 'ckks', 'clear_fallbacks': 0, 'physical_backbone_forwards': 0,
                    'metrics': {**metrics, 'encoding_seconds': encoding, 'total_seconds': time.perf_counter()-start}}}
