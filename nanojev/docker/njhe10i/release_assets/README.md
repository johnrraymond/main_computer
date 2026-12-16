---
license: apache-2.0
base_model: Qwen/Qwen3-0.6B
tags:
- nanojev
- homomorphic-encryption
- ckks
- decision-scoring
- research
---

# NanoJev-HE-Affine — NJHE10J2

By John R. Raymond

A frozen, specialized, three-direction affine decision scorer derived from Qwen3-0.6B. This is a research release alongside [NanoJev-CLEF](https://huggingface.co/johnrraymond/NanoJev-CLEF), not a replacement for its champion and not a text generation model. The source transformer was mathematically rewritten and the directional responses subsequently calibrated against native donor interventions. No contextual transformer layers run at inference. The public, fixed token embedding and projection remain necessary at the requester.

## Evidence

| Measure | Result |
|---|---:|
| Source candidate held-out swap-corrected accuracy (before directional adaptation) | 82.03125% |
| Adapted scoring coefficients (three 2,048-dimensional affine arms, including biases) | 6,147 |
| Public projection coefficients | 131,072 |
| Live encrypted readouts | 2,322 |
| Action differences: native Qwen vs adapted affine | 1 |
| Action differences: clear vs encrypted adapted affine | 0 |
| Clear vs encrypted trajectory distance | 0 |
| Maximum absolute CKKS numerical error | 7.55e-9 |
| Full three-round native Qwen campaign | 334.97 s |
| Full clear affine campaign | 108.05 s |
| Full encrypted affine campaign | 441.95 s |
| Encrypted campaign slowdown versus original Qwen | 1.32x |
| Encrypted campaign slowdown versus clear affine | 4.09x |

One evaluation seed (62028811), distinct from directional calibration seed 62028810; three rounds; Fast-3, 54 logical readouts per sampled comparison. Original Qwen used the real donor; the affine model approximates its response with three independently calibrated weight rows. The source benchmark candidate missed its full qualification gate, and the adapted artifact has not been retested on that source benchmark. Native-versus-affine matched directional contrast sign agreement was 71.94% (+) and 73.47% (-), not 100%; clear-versus-encrypted agreement was 100%. Raw native/affine matched margin signs were identical on the tested shared prompts, which alone does not establish preference fidelity. All game and encryption results are experimental, not general intelligence, security certification, or production admission. Timings exclude offline calibration and are specific to the test environment. The HE worker was a local research process with colocated keys, not a distributed privacy boundary.

## Files

- `model.npz`: exact game-tested directional affine coefficients (original SHA-256 preserved).
- `source-candidate.npz`: exact source candidate including frozen basis, bin count, and original scoring coefficients.
- `release.json`: pinned upstream source, release identity, sanitized evaluation summary.
- `SHA256_MANIFEST.json`: SHA-256 of every published payload file (excluding the manifest itself).
- `inference.py`, `rewrite.py`, `directional.py`: clear scorer and exact feature encoding implementation.
- `live_he.py`: original game-tested OpenFHE worker; requires the compatible OpenFHE Python environment.

## Use

Download this repository at its immutable release tag, not arbitrary remote Python code. Review the source before running. No model files are loaded with pickle. Install NumPy, Hugging Face Hub, PyTorch, safetensors, and Transformers in a local environment. The exact upstream Qwen revision is in `release.json`; the client downloads it only when explicitly allowed. The upstream checkpoint is needed for its embedding table, not its transformer. No multi-gigabyte model is duplicated in this release.

```python
from huggingface_hub import snapshot_download
folder = snapshot_download('johnrraymond/NanoJev-HE-Affine', revision='njhe10j2-affine-20261215')
# Review the downloaded Python source first, then add its directory to sys.path.
import sys
sys.path.insert(0, folder)
from inference import Model
model = Model(folder, local_files_only=False)
question = 'Which option better preserves reserves? A: retain reserves. B: exhaust reserves.'
x = model.features(question)
print({a: model.score_features(x, a) for a in ('neutral', 'plus', 'minus')})
```

This API returns raw A-minus-B margins, not probabilities, generated text, or certified recommendations. Use the same paired orientation, phase, scale, directional and decision-composition contract as the native game for the reported behavior. Arbitrary prompts are not qualified.

### Encrypted inference

The released `live_he.py` uses CKKS, 8,192 slots, 128-bit classic security setting, depth 5 and a 2,048-element block. It accepts a local working directory with `model.npz`, `config.json` containing `model_sha256`, and numbered request NPZs (`000000.npz`, etc.) containing `x` (N×2048 projected features) and `arms` (N integers: 0 neutral, 1 plus, 2 minus). Run `python -u live_he.py WORK_DIR` under the tested compatible OpenFHE environment. Wait for `ready.json`, then publish each request atomically via rename; wait for a readable corresponding numbered JSON result and check status, sequence, request hash, model hash, and output length. A `stop` file terminates the worker. Never use clear fallback if an encrypted request fails. The worker returns decrypted margins for research; it does not provide a remote service or key-distribution protocol.

## Provenance and license

Derived from [Qwen/Qwen3-0.6B](https://huggingface.co/Qwen/Qwen3-0.6B), pinned revision `c1899de289a04d12100db370d81485cdf75e47ca`, under Apache-2.0. Changes include fixed mathematical projection, affine fusion and game-specific directional response calibration. See LICENSE and release.json. The source model, tokenizer and public embedding are not republished here.
