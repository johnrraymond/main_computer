# SC08B06A–B06B — Numerical profiling and exact-input reuse

## Evidence and scope (2026-12-06)

B05 passed 29 regression tests and the 36-actor fixture smoke test on the user's Windows machine. Live isolated acceleration reported sequential repeat score displacement 0, padded batching and equal-length batching both 0.0006797035596388043, and shared-prefix reuse 0.00047089989174520924. Those three methods failed the existing 1e-5 score tolerance. Identical padded/equal-length results suggest padding alone is not the explanation. The B05 persistent scheduler admitted the original Wide head and executed actual game actions; one logistics actor evaluated 183 candidates in 57.06 seconds (57.88 seconds including logged readout). The study was requested to stop while still incomplete. Do not infer a completed matched transition or word-effect estimate. Preserve its directory and committed campaign steps.

The earlier raw and completion mutation probes, head/adapter identities, no-parsing rule, explicit ordered 88-word affixes, 576-word dictionary, frozen mathematical head, game authority, variable fixture rounds, matched adversaries and multidimensional outcome protocol remain governing. B06A/B are engineering work packages, not certification of the original B06 statistical-inference gate. The full autonomous competitive campaign, predictive dictionary knowledge, endogenous coupling, human command continuity and complexity hypothesis remain unqualified. See `SC08_AFFIX_COMPETITIVE_RESEARCH.md` for scientific requirements and `SC08B05_PERSISTENT_RESEARCH.md` for the orchestration design.

## B06A — isolated diagnosis

`tools.nanojev_sc08b_b06 profile` constructs the actual game observation and seals a small candidate sample before inference. It uses the admitted original sequential Wide readout, complete token inputs, no truncation, no game dispatch, no changed checkpoints. It records:

- exact sequential repeat comparison (scores and full last-token activations), candidate counts, token lengths, input digests, shared-prefix length, timings and decision margins;
- instrumented backbone and numerical-network forward durations and remaining overhead for one reference input, using synchronization for timing (not a throughput benchmark);
- default, highest FP32 matmul precision with CUDA TF32 disabled, and math-only SDPA diagnostic configurations, tested separately rather than cumulatively;
- padded batching, equal-length batching and prefix caching in each configuration, comparing both to that configuration's sequential execution and to the unchanged original reference. Record unsupported combinations as BLOCKED, not as successful or zero-error measurements. The configured attention implementation is recorded; math SDPA is not necessarily used if the model bypasses SDPA. These are diagnostics, not proof of kernel-level causation. No tolerances are relaxed.
- actual hardware/software, execution settings, exact-vs-tolerance results, score and activation deltas and measured speedup. A final exact repeat and restoration of settings are required before publishing cache admission. None of these diagnostic settings or approximate methods enters gameplay.

A sample match is evidence on that sample, not a uniform error bound. B06C must investigate any remaining discrepancy on broader candidate/length/conditioning samples and establish a justified policy before admitting accelerated arithmetic. B06D sampled reconstruction remains research, not a production substitute for exhaustive scoring.

## B06B — exact sequential cache

A cache miss calls the original `Wide.predict` with the original case and complete affix token IDs. The cache key is the full actual native token sequence (including special tokens, separator and placement), not the affix text, candidate label, prompt similarity, or an approximate activation. A hit returns the original score and full activation, with the same `last_activation` behavior. Identical token inputs may be deduplicated within a decision or across separate decisions, campaigns, or studies. The game still enumerates and evaluates every legal candidate and selects the original numerical argmax. No candidate pruning, altered head, batch fallback or generated-language parsing. The existing context refusal runs even on potential cache hits.

The namespace binds the frozen head and adapter receipts, actual loaded model and numerical-network tensor bytes (including buffers), tokenizer identity, context cap, sequential readout source and batch iterator, model configuration, host, software versions and runtime precision/thread/kernel settings, and GPU identity/driver where relevant. Hashing the loaded tensors costs startup time; measured separately. The SQLite database stores compressed full input/result records and hashes under the namespace; transactional inserts and conflict detection prevent silent overwrites. Corrupt entries or differing fresh results block, rather than being accepted or silently replaced. A new namespace cannot borrow old entries. Cache entries accumulate on disk; there is no automatic deletion. Cache only replaces repeated identical forward calls, not unseen inputs. Overall acceleration depends on measured hit fraction, hashing and storage overhead. Cache hit counts are not independent scientific observations or new inference evidence.

The profile qualifies a small exact sequential repeat, cold/warm cache roundtrip and a persistent database reopen, then checks restored original execution. The explicit `run` adapter requires a matching qualification receipt and recomputes the first encountered cache hit per admitted head/campaign session as a live canary; mismatch blocks. A passing sample/canary is not a mathematical proof of universal reproducibility across every input or hardware configuration. This local cache is not a cross-machine interchange format. Never use it while changing precision, model weights, or execution configuration. Keep the unmodified B05 command as reference and for any fresh uncached comparison.

The B06 adapter is deliberately separate from sealed B05 source modules. It wraps the campaign call only within the explicit CLI invocation, after B05 configures the original head for sequential execution. It preserves existing checkpoint bindings, full game audit and the original study plan/source manifest. Each invocation adds a cache session sidecar containing namespace, configuration, counters and completion/interruption state. A resumed study can use the new adapter only after cache qualification; existing committed decisions are not retroactively cached or re-executed. The original B05 runner remains available without the cache. This is an engineering extension, not a migration of old studies.

## Acceptance commands (from nanojev, with the existing `$py`)

```powershell
& $py -m pytest -q --confcutdir=tests --rootdir=. `
    tests/test_sc08b_b06.py `
    tests/test_sc08b_research.py `
    tests/test_sc08b_runtime.py `
    tests/test_sc08b_competitive.py `
    tests/test_sc08_set1_inference_conformity.py

$base = "$env:USERPROFILE\main_computer\runtime\reports\space-captain-sc08b"
& $py -u -m tools.nanojev_sc08b_b06 profile `
    --root "$base\B06AB-profile-01" `
    --actor 2 --candidates 8 --context 2048 --batch-size 2 `
    --fixture fixtures/sc08_set1/grand_strategy_fixture.json

$r = Get-Content "$base\B06AB-profile-01\profile.json" -Raw | ConvertFrom-Json
$r | ConvertTo-Json -Depth 15
```

The profile uses a small candidate sample, not a campaign. Default cache root is `runtime/reports/space-captain-sc08b/exact-sequential-cache-v1`. Run the profile first and review the report. Only after qualification, the following optional command continues the existing study using exact memoization:

```powershell
$study = "$base\research-v1\B05-pilot-77"
& $py -u -m tools.nanojev_sc08b_b06 run --root $study --max-transitions 1
```

Do not launch the long study merely to qualify B06A/B. Additional profile samples should use new report directories, and can vary actor, seed, candidate count, context and fixture. For example, actor 5 is the expensive logistics case. The profile contains no completed game fitness outcome; the future B06C–E effort remains separate.

## Local verification boundary

The 39-test combined suite passed against the supplied NanoJev and game exports with B01–B05 overlaid. This covers cache hit/miss identity, reopen, collision/conflict/corruption refusal, finite values, context refusal, canary mismatch, weights and buffer fingerprints, restored precision, wrapper cleanup and a real game-authority comparison with injected deterministic head values. The actual GPU checkpoint was not available in this environment. The source export also lacks a transitive native-AI15 dependency (`nanojev_game_transformation_library`); real native imports are intentionally deferred until live profiling. No GPU performance gain, full production admission, or numerical equivalence of approximate methods is claimed. The user's prior successful Wide admission demonstrates that their live environment has the relevant inference dependencies.

## Subsequent live results and B06C

The user's B06AB acceptance passed 39 tests and the live exact-cache sample/reopen qualification. Warm-cache 31.68x versus initial reference is not a whole-campaign result. All eight original inputs were unique. Padded/equal-length and shared-prefix paths failed equivalence across all three configurations. Math-only SDPA changed sequential scores too. See `SC08B06C_REUSE_AND_RECONSTRUCTION.md` for the exact numbers, subsequent diagnostics and current qualification boundary. The B06AB source and cache namespace are intentionally unchanged.
