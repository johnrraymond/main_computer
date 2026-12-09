# GS03 — Unconditioned foundational intelligence diagnosis

## Governing requirement

The baseline must be competent without affixes. Affixes later differentiate actors with a common foundation of competence; they are not training inputs, a compensator for baseline mistakes, or part of GS03 optimization. Completion conditioning is deferred. Preserve the full game, the frozen Qwen/Wide identity, and historical GS01/GS02 evidence. No production policy or checkpoint is changed. Numerical outputs are used directly; no generated prose or answer parsing.

## Corpus and isolation

Read the sealed GS01 plan and complete GS02-compatible checkpoint chains. Check the original source identity before using archived positions. Fit on 12 positions from six **unconditioned arithmetic** screen worlds (`*-exact`), at turns 2 and 5 (human numbering), rotating roles so each role occurs twice. Reserve nine positions from the three held-out competitive rotations (ruler, military, commerce for the F seat) for testing only. Target the last available role decision before the first territorial loss; for a rotation without loss use a fixed later turn. A fallback first role decision when no pre-loss decision exists is explicitly marked. These test positions come from historical conditioned campaigns; they do not constitute fresh unconditioned campaign results. No affix token or completion is submitted, even in these test positions. Fit and test worlds are disjoint; the held-out map is the existing alternate topology. This is a small, targeted diagnostic, not an independently replicated generalization certification.

Every legal first order is enumerated by SC07AB. Replay it on copies of the state, never change the original archive. The known-state rollouts are diagnostic labels, not model inputs. Use the same declared continuation policy for an observation-derived forecast and its matched truth rollout. Compare:

- `one`: existing A forecast (one focal order then one tick).
- `wait`: existing B forecast (four complete rounds by default, all subsequent actors wait).
- `responsive`: same four-round horizon, other same-polity actors use institutional control, opponents use mobilization control, focal actor waits after the first order. These are explicit lawful conditional hypotheses, not assertions about what a particular enemy will actually do. Both observation-derived variants use the same original priors with .65/.35 weights, not empirically calibrated probabilities. Compare wait and responsive forecast rankings against responsive truth, and compare each against its own matched truth. Terminal utility uses the existing role-weighted five-axis vector, not a new scalar goal. Report raw outcome distinctions, vector aliasing, forecast utility and raw metric errors, avoidable territorial/capital losses, and comparison with wait. Minimum measures sample the completed-round endpoints, not every intra-round state.

The experiment preserves all legal roots; if any root cannot be represented in either estimated world, record the unavailable key and exclude the entire affected position/arm from ranking, rather than silently pruning that root. Report coverage and matched subsets. Conditional outcomes under these policies are not the actual recorded future. Comparing a recorded committed order with an isolated counterfactual first action does not by itself establish a plan-execution failure.

## Native corrective bakeoff

All five arms use actual empty conditioning tokens (`[]`), no separator injection. Verify token IDs equal the ordinary native question IDs. Use the same frozen sequential Wide path (no batching, truncation or model training). The original input is an explicit weighted utility calculation. The variants isolate possible repairs:

| Arm | Change |
|---|---|
| original-one | Original GS01 A prompt and one-turn projected vectors; no affix |
| compact-one | Same arithmetic and projected vectors, compact explicit calculation |
| compact-wait | Same compact prompt, four-turn wait-based projection |
| compact-responsive | Same compact prompt, responsive projected outcomes |
| rich-responsive | Same responsive utility, additionally expose raw **projected** facts |

Compare exact arithmetic rankings of provided vectors against native scores (pairwise agreement, regret, ties and raw numeric MAE). This is a test of the stated mathematical task, not of one universal definition of strategic success. Compare against known-state conditional outcomes separately. Fit one affine score calibration and a fixed-regularization, within-position centered multivariate linear ridge readout using only the 12 fit positions. No holdout tuning. Every position has equal training weight, so a wide commerce action set does not dominate fitting. Ridge targets are the given arithmetic utility, responsive conditional utility, and separate raw consequence metrics (capital retention, territory, population, fleet, capacity, technology, food and energy). Compare those probes with direct projected metric rankings. Probe outputs are relative within-position ranks, not absolute predicted raw quantities. The native score calibration is a separate absolute numerical test. Readouts are offline experimental artifacts, never loaded by the live game. Compare interventions on common held-out positions. A lack of improvement from a small linear probe is not proof the backbone lacks the information.

## Remediation interpretation

- Exact arithmetic good, native weak: numerical extraction/representation defect; use compact input or calibrated/alternative readout as indicated. An exact arithmetic result is a control, not a learned achievement. Do not optimize affix influence now.
- Both native and exact projection rankings weak against matched truth: forecast or observation prior defect; use the matched error breakdown to locate the missing information. No hidden truth in inputs.
- Wait forecast weak against responsive truth, responsive forecast stronger: continuation assumptions matter. Test the improved assumption under independent opponent policies before adoption.
- Five-axis vector collapses distinct raw consequences: objective representation defect; expose separate consequences rather than forcing all actors into one strategic objective.
- Raw metrics recoverable by held-out probes: candidate readout repair; confirm on fresh worlds before policy admission. If no reliable signal, investigate representation/backbone or a broader readout study, not affix tuning.
- Poor recorded commitments despite strong diagnostic judgments: review the same positions in replay; a separate plan/adaptation intervention is needed to establish causality.

## Execution

Requires GS01 and GS02 installed and the completed screen and F-vs-mobilization competition archives in `GS01-bakeoff-01`. Apply from main_computer using new_patch.py. Run the focused test suite. Prepare CPU-only first to verify archive access and obtain actual native evaluation budget. Then run with identical source/output/horizon and `--stage run`. Identical arguments resume completed case/arm artifacts; interrupted current arm can restart. Source, source-plan, state and feature hashes bind receipts; source/output roots must remain separate. Output under runtime/reports only. No external calls. A plan change requires a new output root. Do not delete the existing GS01 results.

```powershell
cd "$env:USERPROFILE\main_computer"
python new_patch.py "$env:USERPROFILE\Downloads\nanojev_GS03_unconditioned_diagnosis.zip"
cd nanojev
& $py -m pytest -q --confcutdir=tests --rootdir=. tests/test_sc08b_gs03.py
$base = "$env:USERPROFILE\main_computer\runtime\reports\space-captain-sc08b"
& $py -u -m tools.nanojev_sc08b_gs03 --campaigns "$base\GS01-bakeoff-01" --root "$base\GS03-baseline-01" --stage prepare
& $py -u -m tools.nanojev_sc08b_gs03 --campaigns "$base\GS01-bakeoff-01" --root "$base\GS03-baseline-01" --stage run
```

Reports: `projection-report.json` (CPU forecast/label analysis and exact evaluation budget), `report.json` (native and corrective bakeoff), `cases/` (verified case payloads and compressed activation arrays), `readouts/` (offline rank probes), `failure.json` on a run error. No raw affix material is stored in the new case inputs. The saved position identifiers and checkpoint steps can be inspected in GS02.

Local validation: exact A/B projection parity at six initial decision roles; later archived raw-controlled B03 comparison positions (three, 92 legal alternatives); focused CPU tests including mocked native forward pass using the actual token assembly functions isolated from the heavyweight dependency tree. The supplied GS01 aggregate reports lack full checkpoint states, and the real frozen model weights are not present locally. GS03 on the operator's GS01 archive and GPU remains unqualified until run. No production admission is implied by a descriptive improvement.
