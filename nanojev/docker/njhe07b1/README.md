# NJHE07B1 — Actual decision workload boundary

## Governing scope

The HE objective is the SC26A **recommended order**, not reproduction of all research instrumentation. The playable game (`tools/nanojev_sc26a_play.py`) uses `role_mode`, `needs_neural`, and `E.select`. `E.select` applies independent institution arms, mode, phase target, channel dials and the original eligible/security frontier. Strategic selection chooses the activity representative; execution is conditional on the selected activity. `A.choose` uses strict `probabilityY > .5`, then score and native index. Do not replace these rules.

`decision_contract.required` emits only the selected-arm dependency closure. It retains the five W samples, both option orderings, the neutral phase anchor and neutral references for active signed contrasts. `selected` computes the exact selected-arm result using the retained readout and bounded-signal functions, refusing missing **or extra** readouts. Gain, weights, active-channel denominator and tie-breaking are unchanged. No fabricated opposite-arm values. `plan_pair` emits the final-token two-logit contract with exact input/prompt identity and groups for potential same-input reuse. A group is a dependency-sharing opportunity, not a measured cache hit.

| Scope | Logical readouts per comparison |
|---|---:|
| Full historical sampler | 90 |
| Signed arm, three active channels | 60 |
| Signed arm, phase dial off, both forecast channels active | 50 |
| Signed arm, phase only | 20 |
| Neutral with any active channel | 10 |
| Disabled / manual without assistance / no supported comparison | 0 |

These are logical readouts, not GPU invocations, bootstrap counts or measured latency. The actual game still performs the full sampler for diagnostics and calibration; this patch deliberately does not change gameplay or claim a speedup there. Its UI currently displays plus/minus separation. That statistic is excluded **only** from the decision-only HE test. Startup precheck, inverse calibration, restoration, matched control campaigns and full vocabulary mass are not part of the fixed-gain resident decision computation. Their prior evidence and research implementations remain intact. Do not bypass mandatory game calibration or transfer historical admission to changed code.

## Run

From `main_computer/nanojev`:

```powershell
docker\njhe07b1\run.ps1 -Python $py
```

Default: newest completed playable SC26A report, using its exact configured row, stage arms, decision receipts, context files and predictions. Checks current byte-exact game runner sources, role/mode/phase, original frontier, both stage winners, manual recommendation vs applied player choice, context/prompt identities and call accounting. If there is no completed play report, the runner uses the latest passing NJHE06A reference report; this is **explicitly labeled historical two-context math-scout reference**, not a live play trajectory. A present but mismatched play report blocks rather than being silently replaced. Select an exact report with `-PlayReport <path>` or use `-HeadReference` (or `-HeadReport <path>`) to deliberately replay the existing encrypted head evidence. Reference gain defaults to 33, explicit fixed plus arm and all three channels; these are fixture assumptions, not inferred player settings. `-Gain` overrides the reference gain only. The original `selected-contexts.json` is read from the head report's fixture directory if available, or from `-ContextFile`; its exact digest is checked. A report-only reference carries prompt hashes and sequence lengths, not reconstructed prompt text.

All processing is CPU-only, with zero new model, GPU or bootstrap calls. It does not rerun NJHE06A or NJHE07B. Outputs under `runtime/reports/nanojev-he/NJHE07B1/run-*/`: `report.json` and `decision-contract.json`. The latter is the source-bound workload specification for subsequent HE lowering. If no neural work was required, the contract has no readouts and no encrypted lowering is warranted for that run. Otherwise its full-prompt modulus chain remains null until the corrected selected-output arithmetic is lowered. When exact prompt text is unavailable, recover the original context file or use actual play receipts; do not substitute a prompt.

## Evidence and next boundary

Local replay on the supplied NJHE06A passing report at fixed gain 33: 120 of 180 logical readouts retained; 60 removed (33.33%); four archived encrypted confirmations agree with the selected native decision, worst probability error 0.02933 percentage points. The archived worker executed the full six-readout packing, so these are evidence replay results, not measured reduced-workload timing. The campaign wrapper `tools/nanojev_sc25_game_smoke.py` has changed since that archival capture; the selected-arithmetic source bindings still agree. No new live qualification is inferred from that archive. The actual play receipt path is unit-tested using the real selector, archived game state and a mock neural reader; no completed live play report was supplied for local execution.

**Next:** use only `decision-contract.json` readouts for long-prompt compiler lowering; share the input-dependent backbone work before the intervention, and earlier causal token states where mathematically identical. Final-token selected logits are the only required encrypted terminal values. The 16,018-level legacy reference and historical four-token attention tests are not the operational workload. Derive the actual fixed lowered graph's chain before any new bootstrap bakeoff. This patch specifies and verifies the workload; it does not implement corrected long-context encrypted arithmetic, actual KV reuse, a new encryption parameter set or production cutover.

## NJHE07B1A — historical evidence provenance correction

`-HeadReference` and `-HeadReport` replay the historical selected-logit receipts, not the installed game's live qualification. The historical native source manifest must still match the evidence. The runner records expected and actual normalized hashes for every changed decision file, but no longer requires current source identity for a **bounded historical replay** at an originally recorded gain (1, 20, 33 or 89). Both the reduced native result and the reduced encrypted result must reproduce the independent archived aggregate fields to 1e-12 and the exact archived winner for each of the four trial receipts. Original fixture, prompt, model and ciphertext checks remain. Changed mathematical behavior on those receipts blocks; agreement does not prove equivalence on other inputs. Non-recorded gains still require matching decision sources. `reference_current_source_identity=MISMATCH_HISTORICAL_REPLAY_ONLY` and `current_game_qualified=false` explicitly prevent the historical result from being represented as current gameplay certification. The decision contract is a historical test workload in this mode, not a requester specification or current game admission. The actual-play path retains its strict byte-exact identity check and now names the mismatching files. No model calls or GPU computation are introduced.
