# NJHE10J2 — Measured homomorphic gameplay frontier

**Recorded:** 2026-12-15  
**Evidence status:** `BAKEOFF_COMPLETE_RESEARCH_ONLY`  
**Production admitted:** false

This record updates the experimental frontier established by
`NJHE09I_EXPERIMENTAL_FRONTIER.md`, `NJHE10I_WEIGHT_REWRITE_AND_FUSION.md`
and the procedure in `NJHE10J2_LIVE_ENGINE_BAKEOFF.md`. Those documents
remain historical records. The prior 54 ms projection was not a measured
closed-loop result. The measurements below are the current game-level
experimental evidence, not a projection or a general qualification of
homomorphic transformer execution.

## 1. Experimental finding

A specialized mathematical translation of Qwen3-0.6B, adapted to the
existing Space Captain directional inference contract, was used to drive
actual native game decisions under CKKS homomorphic encryption. Both tested
translated engines produced the same measured action sequences, trajectory
metrics and final civilization statistics as their own clear executions on
the held-out campaign. Across 4,860 encrypted logical readouts there were
zero raw margin sign changes, zero encryption-induced action differences
and zero measured clear/encrypted trajectory distance.

The affine encrypted campaign took 441.95 seconds versus 334.97 seconds
for original unencrypted Qwen: a duration ratio of 1.3194, or 31.94%
additional elapsed time. Its clear translated counterpart took 108.05
seconds. The quadratic encrypted campaign took 596.14 seconds versus
83.12 seconds for its clear counterpart. Encryption equivalence and native
model fidelity are different questions: the affine and quadratic translations
differed from native Qwen by one and sixteen actions, respectively.

This is evidence for specialized encrypted inference-engine substitution,
not evidence that the entire original language model is executing encrypted
or that all of its intelligence has been retained.

## 2. Reproducible experimental boundary

- One held-out directed game seed: `62028811`; three rounds; two challenger
  pairs per stage. A separate three-round calibration seed, `62028810`,
  provided 2,592 native readouts and 864 unique prompts. The calibration run
  took 348.05 seconds and is excluded from campaign comparisons.
- Five matched worlds: native Qwen, affine clear, affine CKKS, quadratic
  clear and quadratic CKKS. The original native runner, mathematical planner,
  strategic/execution selector and execution authority are reused.
- Existing Fast-3 profile: three signed arms (neutral, plus, minus), three
  scales (120, 100, 80), three temporal channels (phase, short, long), two
  question orientations; 54 logical readouts per sampled pair.
- Native reference uses the existing real donor intervention, layer 13,
  strength 0.1, and FP16 autocast. Translated scorers use calibrated signed
  response approximations, not exact internal donor-layer execution.
- For each candidate the adapted artifact is frozen before the held-out
  game and identical across its clear and encrypted arms. Translated arms
  execute zero contextual transformer forwards; public token embedding and
  fixed projection/pooling occur at the requester. No clear inference fallback.
- CKKS scores are decrypted and supplied to the unchanged game selector
  before it chooses the action. The post-game numerical audit independently
  compares actual encrypted readouts against the same clear coefficients;
  it does not determine gameplay. The report's audit scope
  `after-game numerical differential only` refers to this audit, not to the
  actual inference execution mode.
- All five worlds completed 57 native replay transitions, preserved capital
  continuity and recorded zero capital-loss checkpoints. No HUD or game
  modifications were required for the experiment.

## 3. Measured timing frontier

### Whole-campaign execution

| Engine | Logical readouts | Campaign seconds | Reported inference seconds | Planning seconds | Encoding seconds |
|---|---:|---:|---:|---:|---:|
| Native Qwen | 2,322 | 334.965 | 178.162 | 148.739 | 6.906 |
| Affine clear | 2,322 | 108.051 | 0.053867 | 99.175 | 8.063 |
| Affine CKKS | 2,322 | 441.952 | 341.252 | 90.645 | 9.326 |
| Quadratic clear | 2,538 | 83.116 | 0.021221 | 73.723 | 8.656 |
| Quadratic CKKS | 2,538 | 596.139 | 497.060 | 88.714 | 9.519 |

Campaign times are the runner's reported wall times. Offline calibration,
model preparation and separate HE setup are not included. Planning timings
vary across worlds even with equal trajectories, so a campaign ratio is a
measured end-to-end observation, not an isolated cryptographic overhead.

### Speed ratios (explicit denominators)

| Comparison | Affine | Quadratic |
|---|---:|---:|
| Native Qwen campaign / clear translated campaign (speedup) | 3.1001x | 4.0301x |
| Encrypted / same clear translated campaign (duration penalty) | 4.0902x | 7.1724x |
| Encrypted translated / native Qwen campaign (duration penalty) | 1.3194x | 1.7797x |
| Encrypted translated / native Qwen campaign (additional time) | 31.94% | 77.97% |
| Reduction from encrypted campaign time to native parity | 24.21% | 43.81% |
| Encrypted / same clear translated reported inference time | 6,335x | 23,423x |
| Encrypted / native Qwen reported inference time (campaign aggregate) | 1.9154x | 2.7899x |
| Encrypted / native Qwen inference time per logical readout | 1.9154x | 2.5525x |

The dramatic compression of clear scoring work makes a substantial
cryptographic penalty compatible with a relatively small whole-game penalty
against the native transformer. Do not use the 1.32x campaign ratio as the
penalty of encryption relative to the same clear affine function. Nor should
the 6,335x scoring ratio be applied to the original transformer runtime.

### Per-logical-readout cost and actual HE work

These are aggregate time divided by logical readout count, not individual
request latency or median batch latency. The translated clear timings
exclude token encoding, and the encrypted inference timer includes the host
worker request/response overhead as well as cryptographic processing.

| Measurement | Affine | Quadratic |
|---|---:|---:|
| Clear scoring time / readout | 23.20 us | 8.36 us |
| Encrypted inference time / readout | 146.96 ms | 195.85 ms |
| HE encryption + evaluation + decryption / readout | 144.16 ms | 193.93 ms |
| Ciphertexts evaluated | 587 | 329 |
| Worker batches | 28 | 31 |
| HE encryption seconds | 24.983 | 14.074 |
| HE evaluation seconds | 287.023 | 468.504 |
| HE decryption seconds | 22.729 | 9.620 |
| HE packing seconds | 0.086 | 0.065 |
| HE setup seconds (separate) | 1.397 | 1.079 |

Native Qwen reported inference cost was 76.73 ms per logical readout
(157 actual backbone forwards for 2,322 logical readouts). The affine and
quadratic translated worlds have different sampled-pair counts (43 and 47),
so the quadratic aggregate and per-readout native ratios are not equal.
The clear quadratic timing advantage should not be interpreted as proof
that quadratic arithmetic is intrinsically cheaper than affine arithmetic:
the candidates also have different feature widths and realized workloads.

The reported HE setup uses OpenFHE 1.5.1, security setting
`HEStd_128_classic`, ring dimension 32,768, 8,192 slots and configured
multiplicative depth 5. The affine layout uses 2,048-slot blocks (four
logical readouts per ciphertext); the quadratic uses 1,024-slot blocks
(eight per ciphertext). Depth 5 is the configured context budget, not the
intrinsic secret-secret multiplicative depth of the affine function.

## 4. Encryption equivalence versus translation fidelity

| Comparison with own clear translation | Affine CKKS | Quadratic CKKS |
|---|---:|---:|
| Actual encrypted readouts | 2,322 | 2,538 |
| Matched exact readout identities | 2,322 | 2,538 |
| Raw margin sign changes | 0 | 0 |
| Readouts outside prior numerical tolerance | 0 | 0 |
| Maximum absolute numerical error | 7.5488e-9 | 7.7644e-9 |
| Mean absolute numerical error | 1.4203e-9 | 1.6419e-9 |
| Plus directional contrast sign agreement | 100% (774) | 100% (846) |
| Minus directional contrast sign agreement | 100% (774) | 100% (846) |
| Action differences | 0 | 0 |
| First state divergence | None | None |
| Mean / maximum / final trajectory distance | 0 / 0 / 0 | 0 / 0 / 0 |

These are observed equivalence results for the tested trajectory, not a
proof of bit-identical margins or general numerical equivalence. CKKS is
approximate; closer decision margins in future games can expose divergence.

| Comparison with native Qwen | Affine translation | Quadratic translation |
|---|---:|---:|
| Action differences (clear or encrypted) | 1 | 16 |
| First same-state action divergence (report index) | 40 | 1 |
| Final trajectory distance (report metric) | 0.0001493 | 0.2217305 |
| Shared exact readouts, native vs clear | 2,160 | 306 |
| Raw sign agreement on shared readouts | 100% | 100% |
| Mean absolute raw margin error on shared readouts | 0.31550 | 0.30583 |
| Plus contrast sign agreement (native vs clear) | 71.94% (720) | 76.47% (102) |
| Minus contrast sign agreement (native vs clear) | 73.47% (720) | 86.27% (102) |

The shared prompt counts decrease when trajectories diverge. These
conditional readout statistics are not a full independent accuracy test.
Raw sign agreement does not establish fidelity of signed donor contrasts.
Calibration approximates the native neutral and signed responses; the report
records a neutral prior scaling of 0.00158108 for affine and 0.000289324
for quadratic. The contribution of the earlier pretrained mathematical
rewrite versus subsequent residual fitting remains unresolved. A matched
direct-fit control is needed to attribute intelligence specifically to the
pretrained rewrite.

## 5. Final focal civilization (polity 0)

| Measurement | Native Qwen | Affine (both modes) | Quadratic (both modes) |
|---|---:|---:|---:|
| Territory | 5 | 5 | 6 |
| Fleet | 12 | 12 | 13 |
| Population | 70 | 70 | 80 |
| Capacity | 5 | 5 | 7 |
| Technology | 1 | 1 | 2 |
| Inventory | 203 | 200 | 291 |
| Credits | 155 | 155 | 150 |
| Legitimacy | 89 | 89 | 77 |
| Active routes | 3 | 3 | 2 |
| Unrest | 0 | 0 | 0 |
| Damage | 0 | 0 | 0 |
| Capital preserved | Yes | Yes | Yes |

The quadratic candidate finished with 43.35% more inventory than native
Qwen, greater territory, population and technology, but lower legitimacy,
credits and fewer active routes. This is a strategic tradeoff on one seed,
not evidence of general superiority. The affine candidate is the current
speed and native-trajectory fidelity leader for this experiment.

## 6. Current mathematical artifacts

Source model: Qwen/Qwen3-0.6B (596,049,920 parameters). The source artifact
benchmark scores below precede signed game calibration; they must not be
reported as benchmark qualification of the adapted game artifacts.

| Property | Affine | Quadratic |
|---|---|---|
| Source candidate | `spectral-16-128-prefix-group-rollout-4-26` | `spectral-16-64-prefix-rollout-1-26-q2` |
| Source paired benchmark accuracy | 82.03125% | 80.46875% |
| Source benchmark gate | Not qualified | Qualified |
| Adapted scoring coefficients (report count) | 6,147 | 5,125 |
| Nonzero quadratic terms | 0 | 2 |
| Online contextual backbone forwards | 0 | 0 |
| Secret-secret multiplicative depth (mathematical function) | 0 | 1 |

Coefficient counts exclude public embedding and projection and should not
be presented as total model storage or memory reduction. The adapted game
model includes three directional scoring functions and common optional
quadratic terms; these are not the earlier neutral-only scorer counts.

## 7. Qualification and next frontier

Demonstrated: live encrypted inference driving native game decisions;
complete signed-response sampling; zero observed encryption-related action
or trajectory divergence across the two tested worlds; measured practical
performance relative to native Qwen and to the same clear translations.

Not demonstrated: multi-seed or long-horizon strategic qualification;
exact reproduction of native internal donor interventions; general language
model equivalence; cryptographic isolation across distributed parties;
performance over a real network; or production admission. The local HE
worker colocates encryption, evaluation and decryption; this is a lab
execution result, not a distributed privacy audit.

Next research objectives:

1. Extend the matched bakeoff to independent seeds and longer horizons,
   including matched direct-fit controls for attribution and a mathematical
   baseline for utility.
2. Prioritize affine computational reduction. Matching the current native
   campaign requires reducing the measured 441.95 seconds by 106.99 seconds
   (24.21%). Optimize CKKS depth budget, ciphertext packing, rotations and
   exact reuse of directional/mirrored computations; verify numerical and
   gameplay equivalence after each change rather than assuming it.
3. Investigate the quadratic candidate's development/legitimacy tradeoff
   and its two encrypted quadratic terms before reducing their cost.
4. Preserve the same signed Fast-3 game contract, use actual encrypted
   inference in the decision loop, and retain explicit failure reporting
   without a clear fallback. Keep game changes out of the research harness.

## 8. Evidence receipts and reproduction

- Completed report: `runtime/reports/nanojev-he/NJHE10J2/run-20261215T215306Z-d91d26d7/report.json`.
- SHA-256 of supplied report text bytes: `12cbc954e56ab1732a51135e56e08dfcdd3a3f03211f5d5049717c549317146a`. The uploaded text may have different line endings or encoding from the on-disk original.
- Source NJHE10I report: `runtime/reports/nanojev-he/NJHE10I/run-20261215T194537Z-2a115883/report.json`; recorded SHA-256 `fee0d15560a578445798408b1b2a70e96e94535d5ebf2cb5ed7a9aef948a6d46`.
- Schedule reference: `runtime/reports/space-captain/SC27-scheduling/run-20261212T224841Z-724222100/schedule-report.json`; recorded SHA-256 `ad528d30a8212c75c61ffdbed8f5d74f610a2efb90a6cb95abae1fb4fb68af3b`.
- Signed calibration SHA-256: `36af3a7608e32ba692d2c0a1e91005e1956751ddcb96c2aaaf392ce7d8ffe3d5`.
- Donor SHA-256: `70a4fdbab35bffa36d3cac60c09e56023921511544120f42ce2b9fe2feaec6df`.
- Adapted affine `candidate-0.npz` SHA-256: `3ca420c6656989b56bb848e7306434c727a8722b31dd5f73016cc3eb64ab041e`.
- Adapted quadratic `candidate-1.npz` SHA-256: `a0b3344b4330d0acd7b0a1e29f6807886f3c00687b3206cfcc39cff61e9b1b6b`.
- HE image: `nanojev-njhe03-openfhe:1.5.1-ubuntu24.04`.
- Entry point from NanoJev, with existing CUDA environment and local image:

  ```powershell
  & $py -u docker/njhe10i/engine_bakeoff.py
  ```

All measurements are derived from the completed report, not the earlier
interrupted run or the neutral-only NJHE10J replay. The NJHE10J2A Windows
response-access retry recovered the two transient access failures visible
in the completed console log; no further game or inference modifications
were required. No rerun is needed to install this documentation record.
