# SC16A — Bundle intelligence closeout

2026-12-10. Research disposition: **closed as an engineering development tranche; retained as an optional experimental application, not adopted as default strategic policy.** This is not a production cutover or certification of autonomous sustained production.

## Forward entry point

From `nanojev/`, use `python -u -m tools.nanojev_space_captain --root <new-report-directory>` for the expanded Current universe. Default: seed 62027018 (development control, not an independent test seed), 12 turns, width 4, 75/25, V3 nomination, four-tick math, zero neural influence, no bundles. The caller can specify seed, turns, width and existing report base. These are defaults of the new forward research launcher only; no existing game/application default is changed.

| Mode | Extra arguments | Existing authority |
|---|---|---|
| Atomic mathematical reference | none | `tools.nanojev_sc14b_experiment` |
| Atomic hybrid challenger | `--neural-influence 5` | same SC14B runner, wait-relative Wide |
| Persistent objectives, fixed horizon | `--bundles` | `tools.nanojev_sc15h_acceptance --bundles on` (H1 with I repair, as supplied in K) |
| Persistent objectives, adaptive horizon | `--bundles --adaptive-horizon` | `tools.nanojev_sc15k_hybrid` (four ticks through turn 6; from turn 7 extend the whole competing frontier when a valid multistage nominee exists) |

The latter two modes also accept explicit `--neural-influence 5`; the adaptive mode keeps the neural input at its original four ticks. `--verify` delegates to the selected authority; pass the original mode flags, and use identical arguments when resuming. Use the original historical runner and exact recorded source revision for any older report whose schema/source differs. SC14B verification checks sealed recorded receipts; SC15H1/K additionally replay native transitions. Neither re-infers recorded model output. The launcher does not create an alternative recording schema or alter the scoring, authority, or source fingerprints. Default atomic dispatch does not import the bundle adapters through the launcher. No dependency-slot or shadow-intention switch is exposed here. Those remain research-only in their original experiment entry points.

This patch assumes the regular 2026-12-10 110737 NanoJev export plus the delivered SC15K patch (which contains the H1 and I corrections), or an equivalent installed source revision. The completed SC15K recording is the observed reference. No SC15M patch is required; do not apply it to the maintained source solely for this closeout. Preserve it and its reports separately if desired. Source-bound historical files are not renamed, relocated, deleted or rewritten by SC16A. If an experimental revision has already been applied, use the original SC15K source revision for its historical replay; SC16A does not silently roll back local changes.

## Ownership and disposition

| Authority or artifact | Disposition |
|---|---|
| `sc14b_network_trade.js`, `sc14b_network_flow.js`, `nanojev_sc14b_experiment.py` | Primary forward research reference; unchanged |
| `sc15a_bundles.py`, `sc15b_executor.py`, `sc15b_bundle_bridge.js` | Retain bounded catalog, receipt-backed execution, interruption and resumption; used by optional integrated path |
| `sc15e_supply_solver.js`, `sc15g_dependency_solver.js`, `sc15h_integration.js` | Retain nominal dependency solver, guarded candidate nomination, cache, original atomic index reuse and strategic projection; domestic route scope; known incomplete nominal/preview interaction remains |
| `nanojev_sc15h_acceptance.py` | Retain optional integration, intention memory, legal-order projection and guarded execution; uses some historical helper modules, so do not move/delete those modules |
| `sc15f_dependency_probe.js` | Retain qualified passive-action batching and replay support; do not batch unresolved strategic decisions |
| `sc15j_horizon.js`, `nanojev_sc15k_hybrid.py` | Optional adaptive matched-horizon experiment; original four-tick Wide input and scoring retained |
| SC15D prefix cache, compact neural intention, SC15H1 throughput instrumentation | Diagnostic evidence and experimental helpers, not additional default scoring policies |
| SC15L/SC15M three-slot discovery | Retain evidence and optional research patch outside maintained launcher; no demonstrated autonomous advantage justifying its cost |
| SC15A–M historical diagnostics, tests, patches and reports | Preserve immutable history; not additional operational entry points |

No new planner, solver, scoring faculty, game law, weight, scheduler, default model inference or replay implementation is introduced. A source-level deletion/consolidation of historical helpers is not justified: the optional integration imports some of those helpers and the recorded plans bind their bytes.

## Findings and limits

SC15B–G demonstrate diagnostic authorization, legal staged execution, interruption/resumption and dynamic objective discovery. Completion requires observed operating evidence; nominal route installation is insufficient. SC15F measured 9.18x faster passive action batching in a six-action benchmark, not a general strategic planning speedup. SC15H demonstrated cancellation/reinstallation consequences in a controlled state. SC15H1 corrected duplicate atomic roots and premature termination. SC15H2 shows horizon-sensitive rankings and no winner change from its experimental throughput substitution in two positions. The same score weights are retained.

| Same-seed campaign | Turns | Production | Shortages | Fleet | Attrition | Multistage authorized | Population loss / invalid |
|---|---:|---:|---:|---:|---:|---:|---|
| SC15J atomic math | 12 | 2106 | 76 | 66 | 15 | n/a | 0 / 0 |
| SC15J bundle math, adaptive horizon | 12 | 2107 | 75 | 70 | 13 | 0 | 0 / 0 |
| SC15K hybrid, bundles, adaptive horizon | 12 | 2127 | 68 | 55 | 12 | 0 | 0 / 0 |
| SC15M three-slot math, adaptive horizon | 12 | 2103 | 75 | 68 | 13 | 0 | 0 / 0 |

All start with 240 population and end with 240. SC15I six-turn control/integrated arms matched all 108 selected orders and 114 committed states. SC15J resumes those arms. The SC15J bundle differences are changes in atomic choices, not execution of commitments. SC15K used 366 model calls; 35 same-state mathematical preferences changed under neural scoring, but no multistage authorization. SC15L's broad historical search (11 states) admitted 108 extra candidates, and the three-slot shortlist (33 candidates) preserved two changed mathematical decisions including one multistage winner. That is a conditional decision, not an autonomous commitment or proof of production sustainability. SC15M did not reproduce an autonomous authorization; its 928.49 s observed decision time is 23.1% above SC15J's 754.07 s (historical timings, not controlled isolated performance measurements). No claim of overall hybrid superiority or independent generalization follows from one shared seed.

Known open limitations: nominal improvement can suppress useful physical previews; the more extensive discovery rule did not justify adoption in the measured campaign. Autonomous authorization, deterministic continuation under autonomously authorized commitments, sustained joint physical resource sufficiency, and neural comprehension of compact intentions remain unqualified. Do not force selection or increase neural influence merely to demonstrate use. The seven catalog applications are not seven certified autonomously functioning strategies.

## Closeout acceptance and handoff

Reconstructed the regular NanoJev and Game exports plus SC15K in a disposable tree. Verified all 44 SC15K runtime source fingerprints and all five law fingerprints against its supplied plan. SC16A adds only the launcher, its dispatch regression tests, this closeout, and updates to the four intelligence handbook documents. No historical runtime source is changed. Regression command from `nanojev/` (Python 3.13.5, Node 22.16.0 in backend):

```sh
SC15K_SC15J_ARCHIVE=/mnt/data/SC15J_extended_campaign_evidence.zip python -m pytest -q --confcutdir=tests tests/test_sc16a_space_captain.py tests/test_sc15a_bundles.py tests/test_sc15b_executor.py tests/test_sc15c_smoke.py tests/test_sc15d_smoke.py tests/test_sc15e_solver.py tests/test_sc15f_dependency.py tests/test_sc15g_dependency.py tests/test_sc15h_integration.py tests/test_sc15k_hybrid.py
```

Result: 56 passed, 7 skipped (optional historical fixtures not configured), exit 0. Through the new launcher, SC15I atomic control receipt verification passed (114 transitions, zero calls); SC15K full native replay passed (216 actions, 12 ticks, 229 checkpoints). Replayed saved model receipts, not live inference. Archive copies, not originals, were used for verification. No new campaign required or claimed. New launcher routing tests use doubles to isolate dispatch; the two verification invocations exercise the actual delegated authorities. Fixed-horizon H1 is covered by the existing regression suite; a new full fixed-horizon campaign through the launcher was not executed. No change to production application routing.

Apply from repository root using `python new_patch.py <SC16A zip>`. New runs may use the launcher; do not restart historical campaigns to adopt it. Next research: audit atomic screening recall at matched decision states and fixed finalist budgets, distinguish lost candidates from dominance and actual strategic judgment, profile forecast cost before optimizing, and compare only demonstrably useful changes on fresh matched seeds. No additional bundle engineering or campaign is scheduled by this closeout.
