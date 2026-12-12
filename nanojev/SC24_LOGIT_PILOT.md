# SC24 — Native two-faculty logit comparator pilot

Authorized bounded examination of a distinct direct logit readout, not reopening blacklisted unconditioned free-generation inference. No changes to existing whitelist, mathematical scoring, production, training, or checkpoints.

## Reference and inputs

Reuse `tools.nanojev_sc19e_bias_math.difference` (SC19E2). Hold five of seven normalized faculties equal across both candidates, and repeat each row across both hypotheses and four checkpoints. Exact neutral preference is the sign of population-score difference plus fleet-score difference. This is an ordinal slice of the established synthetic preference reference, not a substitute for the entire production utility or trajectory score. Scores are already on the same 0..1000 desirable scale. No raw game units, forecasts, or correct answers enter the neural prompt.

Example: A population 800, fleet 500; B population 600, fleet 600. A is mathematically preferred at equal weights. A sufficiently fleet-oriented weighting can reverse that preference. The pilot does not assign an output preference weight or add a signed bias to the mathematical oracle.

Use the pinned frozen AI15 Qwen backbone and tokenizer, local cache only, native no-thinking chat template, then fixed assistant prefix `Choice:`. Validate that ` A` and ` B` each extend the exact prefix by one distinct non-special token. If the contextual token boundary fails, stop; no silent fallback. Read the two next-token logits from one forward pass. No generated answer, head fitting, softmax sampling, or reading generated explanations. The A/B probability mass in the entire vocabulary is recorded; two-option logit difference is not a calibrated utility.

## Predeclared deck and stop condition

Seed 62028401, 12 conflicting population/fleet comparisons with balanced exact preference signs, and 12 strict dominance controls with balanced winners. Test every pair in both presentation orders, converting the raw A-minus-B logit margin into the common original X-minus-Y orientation. Record both logits, contextual token IDs, input hash, pair ID, order and condition. Neutral passes only if at least 10/12 tradeoff and all 12/12 dominance pairs are correctly ordered in both presentations. No steering if this gate fails. This deliberately limited pilot does not test ties, general strategic calculations, or neutral continuous utility calibration.

## One conditional steering arm

If neutral passes, capture the final-token residual after zero-based decoder layer 13 for two matched generic donor prompts favoring fleet and population respectively. Neither contains deck values or candidate labels. Use their difference, normalized to 10% of their mean residual norm, as one fixed vector. Test both signs of the same vector on unchanged target inputs, only at the final token after that layer. No layer, strength, donor, or direction search; no intervention in the math or post-hoc correction of logits. This is a small contrastive activation steering pilot, not a claim that such a vector has already been qualified.

For each tradeoff where neutral is correct in both orders, a directional success requires the fleet-oriented vector to increase the X preference margin by at least 0.05 logits in both orders and its inverse to decrease it by at least 0.05 in both orders (X has greater fleet in all tradeoff pairs). At least 80% of the neutral-correct tradeoffs must pass; all 12 dominance cases must stay correct in both orders under both signs. Report actual preference reversals separately; a directional signal without flips is not evidence of decision-changing usefulness. Record the excluded neutral errors, all raw predictions and deltas. Remove each hook in `finally`; rerun two preselected neutral prompts and record exact/tolerance restoration (1e-5 logit tolerance). This controls for positional bias and obvious impairment, not every kind of reasoning error.

48 neutral forward calls; only if neutral passes, two donor calls, 96 steered calls, two restore calls (148 total maximum). No training or generation. Missing GPU, checkpoint, incompatible tokenization, or other execution errors are blocked/partial blocked rather than negative evidence. Results are pilot signals only. No authority admission or changes to existing classifications.

## Run

From NanoJev, using the established NanoJev interpreter:

```powershell
& $py -u -m tools.nanojev_sc24_logit_pilot --run
```

The default without `--run` prints the sealed mathematical deck and call budget without loading a model. Each live run creates a fresh directory beneath `runtime/reports/space-captain/SC24-logit-pilot`, containing `plan.json`, `predictions.jsonl`, and `report.json`. `NEUTRAL_GATE_NOT_MET` is a completed negative neutral result; `PILOT_DIRECTIONAL_SIGNAL` is preliminary evidence; `PILOT_SHIM_GATE_NOT_MET` is negative for this fixed intervention only. No retries or automatic search.

Backend validation: `python -m pytest -q --confcutdir=tests tests/test_sc24_logit_pilot.py tests/test_sc19e_bias_math.py`. Deterministic substitute and toy PyTorch forward-hook tests, not live Qwen qualification. Actual native Qwen execution remains local.


## SC24A — Authorized completion of the fixed steering observation

The first native run (`run-20261212T012401Z-856904300`) completed 48 neutral forwards and stopped with `NEUTRAL_GATE_NOT_MET`: tradeoffs 1/12 correct in both orders (9/24 presentations); dominance 10/12 correct in both orders (22/24 presentations). From the reported rounded oriented logits, the order-averaged tradeoff accuracy was 4/12, X was favored on 10/12 tradeoffs (X has higher fleet), and dominance accuracy was 12/12. These are descriptive pilot observations, not a demonstrated disposition or decision authority. The failed strict gate remains recorded and is not relaxed.

Operator authorized completion of the original steering experiment regardless of neutral accuracy. The preceding conditional-execution instructions are superseded **only for observation**, not qualification. Run the same fixed seed/deck, backbone, prompt, labels, two donors, layer 13 and 10% intervention, with the same 0.05 shift threshold. Use a fresh source-bound run: 48 neutral forwards, 2 donor forwards, 96 steered forwards and 2 restoration forwards (148 total). This repeats the inexpensive neutral control for an internally matched baseline. Do not search directions, layers, gains, prompts or cases. No changes to the mathematics, existing whitelist, production integration or training.

Report the original strict gates separately from observation. Across all 12 tradeoffs (including neutral errors), count opposite-sign shifts of at least 0.05 in both orders and after averaging the two X-oriented margins; also count actual average-margin sign flips toward fleet under + and population under − relative to neutral. Count all 12 dominance cases correct after order averaging under both directions, and preservation among previously correct averaged dominance cases. Keep strict both-order dominance counts and original neutral-correct tradeoff metrics. Averaging cancels an additive label intercept but cannot eliminate arbitrary order effects or prove a preference instead of an error. Logit diagnostics for each arm report exact-margin correlation, accuracy by absolute oracle margin, raw A−B intercept, and choice mass minimum/median/count below 1% (descriptive formatting warning, not a new gate). Restore checks remain mandatory. `PILOT_OBSERVATION_COMPLETE_NEUTRAL_FAILED` means the shim was examined despite failed neutral arithmetic; consult the measured shifts and dominance retention, not the status label, for the directional evidence. `qualificationGatePassed` remains false if the original neutral gate failed. `PILOT_RESTORE_NOT_MET` records restoration failure. Neither a directional observation nor a strict pilot pass admits production authority.

Run the same module with `--run` as above. New plan schema v2 distinguishes the observation policy; original run receipts are not overwritten.
