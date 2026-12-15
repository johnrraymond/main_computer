# NJHE09C1–C4 — Homomorphic-native preference synthesis

## Objective and research boundary

This is a single, explicitly authorized, bounded synthesis experiment. Fast-3's selected-plus SC27M game smoke receipts are the teacher, not the Qwen architecture. The new heads are unqualified research candidates, not replacements for the existing faculty whitelist or SC18 authority. Earlier failed quantization and direct CKKS/transciphering results remain intact. No new model training of Qwen, tokenization, neural inference, game campaign, full vocabulary, bootstrapping or GPU work is performed. The CPU fits small new mathematical heads using already recorded outcomes. This is not a repeat of legacy GS03/SC22 neural-shim integration. Ridge here is a coefficient solver for a new explicitly bounded structured-input composition, not admission or reuse of a deprecated head.

The receiver's current 32K-slot Cerium/12-limb profile is screened using an optimistic one-polynomial ingress estimate for the actual comparison workload. Qualified older Cerium head/refresh measurements are reused when available. No new CKKS benchmark is run; no assertion is made that smaller, secure CKKS parameters are impossible. The live primitive catalog targets the already available NJHE01 additive Paillier reference. Its 2048-bit modulus is not certified to have the same security as other candidates. This is a research implementation, not an audited secure network protocol.

## Run all four stages

From `main_computer/nanojev` with the existing NanoJev Python environment:

```powershell
docker\njhe09c\run.ps1 -Python $py
```

Requires installed NJHE09A/NJHE09B1 (historical receipt loader), NJHE08A wire module, retained game tools and SC27M/SC27H receipts. Uses the latest completed NJHE09B negative result's exact source report and checks its hashes, or the latest completed FP16 SC27M report if no such result is present. `-SmokeReport <path>` binds a specific report. Every recorded seed in that report is used. The runner preserves strict reference/donor evidence validation and the historical outer-harness source audit. Exact prompts are reconstructed and matched to archived hashes; archived decisions are replayed. The tokenizer is not reexecuted, and changed current gameplay is not certified. Missing or incompatible receipts block explicitly.

### C1: Measure primitives on actual game-derived coordinates

Generate one fresh reference Paillier key. Time encryption, decryption, encrypted addition, signed public scalar multiplication (8-, 16- and 31-bit controls), and fresh encrypted bias. Validate every primitive by exact integer differential. Record historical Cerium profile timings separately and compare the optimistic static ingress size to the 10× budget. Additive HE does not support ciphertext×ciphertext multiplication, arbitrary encrypted nonlinear functions, or rounding. Those operations are not priced as zero.

### C2: Compose a mathematical language

From only the information available in `SC27K.requests` (role/objective, relevant fixed observations, W-scaled quantities, two candidate actions, selected channel's forecast), build deterministic numeric and categorical coordinates. Numeric entity IDs are pooled rather than memorized; the short forecast uses only its first checkpoint. The requester computes the coordinates, public training-only scales and, for nonlinear candidates, explicit monomial feature lifts. The learner cannot see action selection, candidate score, math probability, teacher logits or outcomes as inputs. Context pooling is intentionally lossy and must be tested.

Four basis families: linear, diagonal quadratic, pair interactions and diagonal cubic. Each has 8, 16, 32 or 64 maximum terms; four ridge strengths (.01, .1, 1, 10) are tested. Fit and feature selection use training data only. Worker expressions are sums of public signed integer coefficients multiplying encrypted coordinates. One scale (4096) and signed integer coefficients are used. Nonlinear feature lifts are performed by the requester **before encryption**, not on the worker. No learned coefficients are needed by feature extraction. This is not full nonlinear FHE or encrypted evaluation of Qwen.

Two output boundaries are examined (128 proposed compositions total):

- `margin`: exact paired-orientation neutral margin and directed contrast consumed by the existing SC27 reducer; one prediction per channel/W pair. The original reducer reconstructs the selected plus preference and the original chooser remains authoritative. This does not claim separate raw A/B logit or opposite-arm parity.
- `signal`: direct approximation of the selected arm's final bounded signal, with features from all required channels and W samples. The original `bounded_signal` and chooser remain in use. This is a more aggressive output substitution, not separate channel, arm or logit reproduction.

### C3: Fit and validate

Prefer whole independent campaign seed holdouts. With one seed, reserve complete later turns for validation and test. With two seeds use a whole earlier-campaign turn for validation and the second campaign for test. Both strategic and execution stages must be present in each split; otherwise block. Do not random-split repeated orientations, scales or related comparisons. Source-bound receipt reconstruction includes the teacher's own exact decision parity. Use zero-neural and training-constant controls; never assume agreement demonstrates genuine transfer if the controls also agree.

The provisional admission gate requires all order and pair preferences, <=3 percentage points maximum probability error, and <=3 percentage points maximum **unclipped requested shift** error, so saturation cannot conceal inaccurate neural influence. `-MaxErrorPP` changes both explicitly. Candidate plans also must satisfy the 10× reference application-byte constraint for every complete comparison. Record errors, feature-range escapes/clipping, actual signed packing dimensions and modeled costs. Candidate ordering uses measured primitive medians times static operation counts; it is not an end-to-end latency measurement.

### C4: Live encrypted finalists and untouched held-out decisions

Up to three distinct validation survivors (`-LiveFinalists`, 1–8) are evaluated with actual encrypted frames on the same two complete validation comparisons (one strategic, one execution). Select the fastest measured requester+worker application path. Freeze the public plan before evaluating the untouched held-out split. If it passes, evaluate **all** held-out pairs encrypted, subject to `-MaxLivePairs` (default 64). No selecting a replacement after inspecting test labels. If no mathematical candidate passes, report the best exploratory result and execute at most one training-only comparison to test encrypted mechanics; no qualification is implied. If all live finalists fail, block encrypted held-out execution. `-NoEncrypted` skips finalist/heldout circuits, but the primitive catalog remains live.

Each feature column is packed across the actual comparison's samples as a signed radix integer. The radix is derived from the exact maximum output digit bound, including bias and every coefficient, and the number of digits is capped to keep the packed integer below the Paillier modulus. Fresh randomized encryptions are required for every request. A persistent subprocess receives only pre-provisioned public coefficients, the public modulus and fixed-length binary ciphertext frames. It returns freshly rerandomized encrypted output; the requester decrypts the terminal result and verifies exact integer equality. There is no intermediate decryption and no bootstrap. Process separation is **not** security isolation. The receiver is not given the requester's private key or plaintext feature values in the protocol. No claim of authenticated remote deployment, resistance to malicious requests, or cryptographic certification. The 2048-bit reference encryption uses the existing NJHE01 CSPRNG key generation.

Report actual feature capture time (from receipt replay), basis-lift time, requester encryption, worker arithmetic, IPC exchange and decryption; key generation, public plan size and one-time modulus transfer separately. The wire baseline is the sum of unique original UTF-8 prompt bytes for a *complete comparison*, including both orientations and distinct W/channel prompts, but not duplicate arms. Request and response binary application frames are both counted; networking/TLS/authentication/rekey overhead is not measured. This is not a claim of per-individual-prompt or arbitrary text ingress qualification. Bounded local worker exchange timeout: 60 seconds per frame (configurable `-FrameTimeout`). No GPU or Docker is required.

## Outputs

`runtime/reports/nanojev-he/NJHE09C/run-*/report.json`, `selected-public-composition.json`, `validation-public-plan-*.json`, incremental `.live.jsonl` receipts and held-out decision reports. Public plan contains no private key, raw feature values, or ciphertexts. Reports contain research evidence; do not send the report itself to a worker. Local test evidence verifies signed lane packing, randomized encryption, exact differential and the separate-process binary interface. The actual Fast-3 fit, held-out performance and real game application latency require execution on the operator's retained receipts. A same-campaign held-out pass is not independent-campaign generalization or closed-loop game qualification. No production changes or fallback.

Local verification: `python -m pytest -q --confcutdir=tests tests/test_nanojev_he09c_synthesis.py`. Unit fixture labels are explicitly synthetic and not game evidence. The actual experiment runner accepts only source-bound SC27M receipts.
