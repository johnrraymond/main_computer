# GS03P — Probability and relational prompt screening

## Governing experiment

Exploit demonstrated strengths without reducing game richness, requiring an exact numeric calculator, or turning affixes into the source of competence. This is an offline diagnostic between Run 1 and representation training, with no production promotion, affix conditioning, completion generation, prose parsing, new backbone training, or game-law changes.

## Method

Use the completed GS03A1 screen and its original GS03A parent and GS03 case archive. Select whole previously captured action sets, label-blind, preferring diverse roles and smaller positions. Include the two rotation-1 pre-loss ruler and military regressions. Limit to 100 candidate rows across all positions: approximately 40% of the remaining budget for train and 60% for exam. The old exam is already examined and remains diagnostic only. No use of exam targets for fitting, checkpoint selection or blend weighting. All action sets remain complete. No unseen-world/live qualification is claimed.

Question formats:

- original: exact previous compact responsive scalar prompt, reused from GS03A1 capture cache;
- matched_scalar: absolute expected utility, with identical evidence to all new question modes;
- relative: signed expected utility difference against waiting;
- win_probability: probability of greater weighted utility than waiting, same hypothesis, equality counted as half a win;
- component_probability: probability a randomly chosen objective component (sampled by normalized role objective weight) beats the corresponding waiting component, same hypothesis, equality counted as half a win;
- survival_probability: joint event of retaining at least the initial capital and territory counts throughout the projected horizon;
- combined: fixed equal midrank blend of relative, win and component probability, no extra captures. Not a new universal objective. Survival remains separate.

The five new formats share precisely the same forecast evidence and role weights. They see only the two observation-derived hypothetical forecasts with the inherited .65/.35 weights, not authoritative hidden-state outcomes or their labels. The probabilities are exact *conditional branch probabilities* under that two-point distribution, not calibrated probability forecasts of real gameplay. The component probability and win probability do not generally induce the same action ranking as expected utility. Survival can be constant. Score exact controls for every formulation and flag noninformative positions. Deterministic first-legal tie resolution is retained and may be unfavorable. A relative prompt compares every candidate against wait; it is not a full pairwise tournament.

## Readouts and budget

Base Qwen (adapter disabled) and original LoRA, identical native model identity, precision and context, with no conditioning. Reuse compatible verified activation blocks from GS03A1 for original prompts. Freeze prior geometric readouts and LoRA joint head; native Wide reference. Additionally fit two lightweight, fixed-regularization readouts per mode/backbone (group-balanced scalar ridge and within-position centered ridge), train-only. This separates prompt transfer from small supervised readout adaptation. Centered ridge outputs are relative scores, not probabilities or calibrated scalar answers. No new neural gradient training. Previous neural and geometric heads were trained for different numerical targets; their unmodified probability outputs are a transfer test, not an assumption of calibration.

Hard maximum 100 whole-set candidates, 5 novel modes per candidate and two backbones: at most 1,000 new unique forwards with completed original cache; 1,200 total upper bound without cache reuse. Actual budget in prepare-report.json. Original scalar prompts must exactly match prior deck. Verify source/deck/plan/feature identities and frozen joint hash; seal geometric files by current hash for this run (previous report does not record their hashes). Resume identical command. Separate report root required.

## Execution

From nanojev:

```powershell
$base = "$env:USERPROFILE\main_computer\runtime\reports\space-captain-sc08b"
& $py -u -m tools.nanojev_sc08b_gs03p --screen "$base\GS03A-screen-01" --parent "$base\GS03A-recovery-01" --gs03 "$base\GS03-baseline-01" --root "$base\GS03P-prompt-modes-01" --stage run
```

Use `--stage prepare` for CPU-only budget and source checks. Report paths: `prepare-report.json`, `capture-report.json`, `report.json` and `summary-report.json`. The latter contains per-arm exam/regression summaries for easy inspection.

## Evidence and interpretation

Compare every mode on the identical positions, using formulation pair accuracy, numeric MAE, probability range violations and clipped squared error against exact conditional labels; common responsive-authority truth rank, regret, optimal selections and avoidable capital/territory loss. Report number of informative positions. No numeric/probability calibration metric for centered or rank-blend scores. Compare original against matched_scalar to measure evidence-context effect, matched_scalar against relative/probability for question-mode effect, and each exact formulation against original exact utility to distinguish model improvement from a changed objective. No automated winner or promotion. If a stronger mode improves strategic judgment with acceptable worst-case errors, develop that format in Run 2; otherwise distinguish readout adaptation from representational failure. New sealed worlds required before qualification. 
