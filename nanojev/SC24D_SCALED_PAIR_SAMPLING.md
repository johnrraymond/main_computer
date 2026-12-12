# SC24D — Decision-specific five-scale paired inference

Operator-approved continuation of SC24C, 2026-12-11. Preserve SC18 exact mathematical authority and SC24C's archived SC20C sample, eligibility, forecast verification, temperature, pinned Qwen3-0.6B readout and existing layer-13 donor contrast. This is a bounded diagnostic of contextual preference and shim persistence, not neutral mathematical substitution, a new learned head, or qualification. No training, fallback, whitelist or production changes.

## Prior observations and question

SC24C (`run-20261212T020744Z-711847800`, plan SHA-256 `0a615e2d72824decd2100d07898c786e59a8daae98220bbe548f240feef32f1d`) completed 76 forwards on twelve actual mathematical decisions. Opposing requested probability changes occurred in 12/12, applied changes in 11/12; mean absolute plus/minus effects relative to neutral were 0.924/0.847 percentage points. Both restoration controls were exact. The single-order choices were position-dependent; always pair both orders. The prior observations establish opposing perturbations, not the strategic semantics of the donor vector, not generalization across changing game states. Output gain is a mathematical operation on observed margins, not a newly measured stronger activation shim.

## Input and perturbation contract

Recover the exact original decisions and native two-hypothesis/four-checkpoint forecasts using SC24C, before model loading. Its original full score and eligibility verification remains unchanged. The extended context extractor receives **only the native observation** and the original forecast results, never additional privileged state. Use the same twelve archived pairs; preserve each pair's original mathematical probability and both alternatives' identity and meaning throughout the experiment.

Construct a compact common observation projection for each pair, based on the native action meanings and currently observed quantities. The following selection is a declared experimental rule, not an assertion of sufficient statistics for all strategic decisions.

| Action family | Quantities scaled | Other relevant context retained |
|---|---|---|
| All | Acting institution credits | Role and objective |
| Expansion | Target energy and parts | Target capacity, damage, population, project; own capacity and active projects; adjacent observed foreign fleets and observation times |
| Recruitment | Target energy and equipment | Target fleet and adjacent observed foreign fleets and observation times |
| Relief | Target food and polity unrest | Target population and polity legitimacy |
| Reconnaissance | Target information age and observed fleet if known | Target identity, ownership, kind, blockade, verification |
| Grant | Recipient loyalty deficit (100 minus observed loyalty) | Recipient role and objective |
| Route / shipment | Energy and the traded good at both ends | Capacity, population, existing routes, lane capacity and blockades |
| Research / reform | Credits; unrest for reform | Technology for research; legitimacy for reform |
| Wait | No additional target; use the counterpart's relevant observations | Existing alternative identity and consequences |

Common quantities and target IDs are shown once, in a stable order. Only the union of relevant target observations and selected institution/polity summaries are supplied, not all systems or all game state. Preserve unknown values as unknown; do not extrapolate hidden opponent fleets. Fixed action-law descriptions are drawn from the existing SC19E native law context. Include only decision-relevant columns of the original reference forecasts, plus retained security columns. Forecasts remain explicitly labeled **original-state conditional reference paths** for every W; no new forecasts are computed from perturbed observations. This isolates prompt sensitivity but does not establish physical feasibility or strategic optimality of the perturbed world. No action is taken on these samples.

The five scaling values are W = [120, 110, 100, 90, 80] percent. Apply w/100 to the declared changing quantities, retaining fractional hypothetical values (six decimal places), clamping bounded quantities such as unrest and loyalty deficit to their native upper bound of 100. At W=100 retain the exact selected observations. Other fields, action costs, eligibility, IDs, categorical observations, reference forecasts, model and mathematics remain fixed. Each sample uses precisely the same question in both orders, swapping only alternatives. Do not add W itself as a cue. Record the literal prompts and projection; report distinct sampled states rather than counting identical inputs as distinct evidence.

## Readout and measurement

For each of five W values and three shim conditions, run two order-paired queries. Orient both logits to X over Y and average to obtain L(W). The sign and magnitude of the pair average are the readout, not an arithmetic correctness judgment. Pairing cancels an additive label intercept, not arbitrary order effects. Retain raw logits, order margins, label intercepts and choice-token mass.

For gain k in [1,10,20], compute `L'(W) = L_neutral(W) + k*(L_shim(W)-L_neutral(W))`. Neutral is unchanged. Per W, use `N(W)=tanh(L'(W)/2)` and `p(W)=clip(p_math+0.5*N(W),0,1)`. Also report aggregate `N_mean=mean_W N(W)` and `p_mean=clip(p_math+0.5*N_mean,0,1)`. Average the bounded signals **before clipping**, rather than averaging already clipped probabilities. All output gains use the same measured forwards. Do not modify the activation donor vector or the 50-percentage-point authorization. Mathematical probabilities refer only to the original archived decision, not separately computed counterfactual probabilities.

Report per-W and aggregate opposed requests, opposed applied shifts, across-W consistency of the sign of plus relative to neutral, mean separation, signal ranges, and opposite majority preferences. Keep context sensitivity distinct from shim persistence and clipping. Consistent intervention responses over these input neighborhoods are evidence of local stability, not independent holdout generalization or verified fleet/population semantics. W=100 uses an enriched, compact prompt, so it is not a byte-identical rerun of SC24C. If no input varies, block rather than pretending to sample a neighborhood.

## Run and receipts

```powershell
& $py -u -m tools.nanojev_sc24d_scaled_pair_sampling --run
```

Omit `--run` for the fixed plan without replay or inference. 12 cases x 5 scales x 2 orders x 3 arms = 360 decision forwards, plus two donor captures and two restoration checks (364 maximum). The original mathematical replay is performed once, not separately for each W. Gain sweep incurs no extra model calls. Reports are under `runtime/reports/space-captain/SC24D-scaled-pair-sampling/run-*/`: `plan.json`, `forecast-contexts.json`, `prompt-samples.json`, `predictions.jsonl`, `probabilities.csv`, `report.json`. Fresh paths preserve prior receipts. The SC24C runner retains its default extraction behavior; the only change there is an optional context-extractor argument in its existing exact replay function.

Backend tests use deterministic mock logits and observation/forecast fixtures, not live game replay or GPU execution. Live acceptance requires the actual installed game law, exact archived score checks and native pinned model on the operator machine. A completed report is an observation, not production qualification.
