# SC08B05 — Persistent and scalable experimental research

## Authority and objective

This extends `SC08_AFFIX_COMPETITIVE_RESEARCH.md` and `SC08B03_B04_EXPERIMENT_STATUS.md`; it does not replace their scientific requirements. The test universe is a fixture populated with actual game entities, institutions, resources and relationships, operating under the existing SC07AB laws and observation-only SC07CD candidate projections. It is not a mock implementation of those laws. The research goal remains repeated, controlled morphing of complete ordered 88-word affixes drawn from the 576-word dictionary, across independent starts and randomized enemy populations, in raw and verbatim completion modes, with variable campaign horizons and multidimensional competitive outcome measurements. No linguistic parsing, hidden heuristic fallback, model fitting or arbitrary scalar utility is introduced.

## Observed evidence and present boundary (2026-12-06)

The prior live probe measured raw mutation maximum score displacement 0.0028277867862536374 without a changed action or state; completion mutation displacement 0.014985365139786128 with both a changed action and game state. Raw/completion comparisons also changed actions and state for both original and mutant. These are single matched observations, not estimates of general power. The admitted Wide checkpoint SHA256 is `78cbb791f96f8279886e71609a7b082363da31f97ab51e78fd9eb6e64c6282d3`, adapter SHA256 `751ef63e6edfdc8d02be656b31660c79ecdb4f191b997ad5965256009b1294af`, model Qwen/Qwen3-0.6B, historical context 1024. The prior campaign reached subsequent turns but failed rather than truncating an overlength input. The B03/B04 extension admits 2048-token context subject to the architecture limit; numerical competence beyond the historical training domain remains unqualified.

The first live B03/B04 padded batch check failed with maximum score difference 0.0012253804063046062, same argmax, above 1e-5 tolerance. Sequential execution subsequently admitted the same checkpoint, executed multiple real game actions, and was observed progressing through its first campaign. No completed matched campaign report has been supplied. Do not infer competitive superiority or full autonomy certification from the partial log. The original B03/B04 runner and its runtime helper remain byte-identical in this patch; existing v2 resume manifests remain valid if their other source dependencies and configuration are unchanged. B05 neither imports an incomplete historical campaign into a new study nor reruns it automatically.

## Persistent study design

`tools.nanojev_sc08b_research` seals a reproducible study plan before scoring. Independently sampled explicit starting affixes and randomized decks of incoming dictionary words and positions define interleaved, single-substitution trajectories. Positions can be adjusted when the scheduled target word already occupies the position; planned and realized positions are not guaranteed perfectly balanced. All planned transitions are executed regardless of whether previous changes improve outcomes. The child becomes the next parent; generation seeds are fixed within each trajectory so the same affix can reuse its exact completion across adjacent transitions. The shared B03/B04 cache binds actual words, generation seed, prompt, generator identity, configuration and source. A cached completion is not an independent generation replicate. Adversary affixes are independently drawn per transition; the parent and child share the same opponents, initial universe, seat and world seeds within each transition and across subject representation modes. Enemies remain raw in both treatments. Ten to one hundred enemies in multiples of five are evaluated in five-enemy cohorts, not a single enlarged simultaneous world. World-seed repetitions within a cohort share opponents.

Each study stores a plan and source manifest, frozen head identity, per-transition conditioning and campaign receipts, original multidimensional histories, and atomic transition completion receipts. The underlying B03/B04 campaign checkpoints support recovery after committed decisions and ticks. The scheduler skips completed transitions, verifies receipt and identity bindings, and rebuilds its cumulative statistics from committed transition receipts. Uncommitted work may repeat. `--max-transitions` bounds the number of additional fully completed transitions, not elapsed time. A cancellation preserves committed work. Different seeds can be used for additional studies; the `combine` command accepts compatible studies with distinct seeds and separates trajectory identifiers. It is a descriptive pooling operation, not proof of independence. Studies with different configurations, source manifests, dictionaries or head identities are refused. New source versions should use separate studies unless an explicit migration is qualified.

The scheduler reports committed actor-decision progress every 15 seconds, including observed throughput and approximate remaining time when there is enough progress. A decision can have a different number of candidate actions; description generation and model initialization are included in elapsed time but do not increment committed decisions. ETA is a rough extrapolation, not a guaranteed duration. `status` reads checkpoint counts without model execution; it does not certify checkpoint integrity. The root plan, complete receipts and original underlying artifacts are the scientific record; the derived statistics can be regenerated. Storage growth and repeated statistics export costs remain to be profiled; no linear-complexity claim is made.

## Measurement and qualification

For each completed transition, retain all matched block-level metric values, territorial score and absolute/relative outcome vectors. Record the completion-minus-raw mutation contrast when both modes are present. Group contrasts by incoming word, outgoing word removal, actual position and directed substitution. Report transition means, medians, standard deviations, extrema and trajectory-level means/counts/standard deviations; preserve the original observations. These are conditional descriptive contrasts, not isolated causal word main effects, independent actor observations, confidence intervals or generalizable estimates. Positive values are more of a metric, not necessarily better. No arbitrary weighted winner score is imposed. Coverage is based on completed transitions, not scheduled entries. A single complete 576-target deck would schedule every incoming word, but reliable characterization requires repeated independent starts, context and position coverage, randomized opponents, adequate statistical power, and held-out validation. Bootstrap/cluster uncertainty, interaction estimators, controls and predictive validation remain subsequent research.

## Isolated acceleration qualification

`tools.nanojev_sc08b_acceleration` compares sequential repeat, padded batching, equal-token-length batching and shared exact-token-prefix KV-cache reuse over identical candidate inputs and the same frozen head. It records score and activation discrepancies, argmax, decision margins, sampled runtime and speedup. The existing absolute score tolerance 1e-5 is retained. An argmax match alone is insufficient. No method in this qualification tool can publish a game action; the research scheduler always uses sequential execution. Cache incompatibility or numerical failure is recorded rather than concealed. Sampled success does not automatically authorize an accelerated execution path. Test representative actors, context lengths and near ties on the actual GPU before deciding whether to adopt any method. The prefix-cache prototype clones the pristine prefix cache per candidate to prevent cross-candidate contamination; actual runtime and model compatibility remain untested locally.

## Commands (from nanojev)

Use the existing `$py` interpreter. Isolate pytest from the parent Main Computer repository:

```powershell
& $py -m pytest -q --confcutdir=tests --rootdir=. tests/test_sc08b_research.py tests/test_sc08b_runtime.py tests/test_sc08b_competitive.py tests/test_sc08_set1_inference_conformity.py
```

Model-free fixture round (all 36 actors; injected numeric scores, not strategic intelligence):

```powershell
$base = "$env:USERPROFILE\main_computer\runtime\reports\space-captain-sc08b"
& $py -u -m tools.nanojev_sc08b_research smoke --root "$base\B05-smoke" --fixture fixtures/sc08_set1/grand_strategy_fixture.json
```

Live numerical causal probe, without campaigns or description generation:

```powershell
& $py -u -m tools.nanojev_sc08b_competitive --mode raw --seed 77 --context 2048 --batch-size 1
```

Isolated accelerator test, no campaign:

```powershell
& $py -u -m tools.nanojev_sc08b_acceleration --root "$base\B05-acceleration-01" --actor 2 --candidates 16 --context 2048 --batch-size 2
```

Seal a small multi-start study without loading a model or generating descriptions:

```powershell
$study = "$base\research-v1\B05-pilot-77"
& $py -u -m tools.nanojev_sc08b_research plan --root $study --seed 77 --starts 2 --steps 2 --opponents 10 --replicates 1 --turns 1 --mode raw --fixture fixtures/sc08_set1/grand_strategy_fixture.json
& $py -u -m tools.nanojev_sc08b_research status --root $study
```

This plan contains four transitions, sixteen campaigns and 576 actor decisions. It is a small study, not a quick live smoke. Execute only when ready for the scientific workload:

```powershell
& $py -u -m tools.nanojev_sc08b_research run --root $study --max-transitions 1
```

Repeat the same command to execute one more transition or omit the limit to complete the sealed plan. Use a new study root/seed to change parameters, e.g. `--mode both --turns 16` for the paired representation experiment. A 576-transition design can be sealed with `--starts 24 --steps 24`; do not mistake its size for sufficient statistical replication or run it before evaluating cost. To combine two compatible studies, invoke `combine --root <output-dir> --study <first-study> --study <second-study>`. Reports remain beneath the specified runtime/reports roots. Inspect `dictionary-statistics.json`, `status.json`, `plan.json`, transition `research-report.json` and underlying campaign receipts; the acceleration report is `qualification.json`.

## Gate progression

B01/B02 retain positive live witnesses. B03/B04 await a complete matched live campaign and verification of all metrics, extended-context behavior and recovery. B05 now has durable scheduler implementation and local deterministic/recovery tests; live multi-start trajectory execution and full dictionary coverage are outstanding. B06 has descriptive paired aggregation and cross-study pooling; inferential identification, uncertainty, preregistered superiority tests and predictive word knowledge remain outstanding. B07–B12 remain unqualified except for earlier partial evidence documented in the governing requirements. The next development step after the isolated technical acceptance is to qualify acceleration, strategic controls, live completion-mode execution, and a small number of complete matched campaigns before expanding the research workload. Persistent experience/coupling, held-out predictions, the full exposed game interface and human command transfer remain distinct requirements.

## Local validation boundary

29 local tests passed, including deterministic trajectory planning, aggregation, compatible-study pooling, interruption/restart deduplication, real fixture initialization and complete authoritative round with injected scores, prior regression tests and the acceleration comparison gate. A CLI plan/status smoke also passed. Neither the original trained GPU checkpoint nor the live campaign artifacts are present locally. No live acceleration speedup, numerical equivalence, strategic superiority or full autonomous campaign result is claimed. The old runner, game bridge, runtime helper, generator and trained weights are unchanged.

## B06A/B engineering extension

See `SC08B06A_B06B_ACCELERATION.md` for the live B05 numerical discrepancies, isolated precision/kernel profiling, exact-token sequential memoization, and the remaining qualification boundaries. The B05 execution and study source files are unchanged. Neither batching nor shared-prefix arithmetic is admitted by this extension. The cache is opt-in, separately qualified, and records execution provenance without altering existing study checkpoint bindings.
