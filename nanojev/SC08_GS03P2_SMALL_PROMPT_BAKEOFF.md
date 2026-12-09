# GS03P2 — Small prompt-structure bakeoff

## Objective

Determine whether the existing unconditioned intelligence makes better decisions when asked relational and probabilistic questions, without changing any game law or training any neural weights. This is a fast diagnostic, not admission. GS03P found substantial benefit from its matched scalar context and mixed results from probability formulations. Retain that strong control instead of using only the weak original prompt.

## Fixed budget and inputs

Reuse the exact nine GS03P positions (three fitting, four examination, two historical crisis regression) and complete legal action sets. GS03P reported 92 candidates. Preserve the original GS03P capture and GS03A1 checkpoints. Verify source lineage, sealed cases, prior deck and report, complete parent cache receipts and hashes, and live model/tokenizer identity. The existing cache routine verifies exact unconditioned input-token hashes before importing activations. Missing or corrupt prior blocks are a hard failure, not an invitation to recapture the old deck. New output must be separate.

For N legal alternatives across positions, the new questions consist of N minus the number of positions forward comparisons, one reverse comparison per position, and N two-checkpoint questions. Thus the maximum is 2N unique new prompts before deduplication, across two backbone states, or at most 4N = 368 for 92 candidates. Preparation rejects a plan above 400 new evaluations. The ceiling counts distinct new prompt/model pairs, not retries of an uncommitted capture block after interruption. Zero optimizer steps, zero LoRA updates, and no new neural checkpoints. Small closed-form, group-balanced ridge fits use only fitting rows. Exact duplicate wording across evaluation and fitting is excluded from fitting; fewer than two remaining fit groups skips the affected adapted arm explicitly.

## Arms

* Original and context-matched scalar: unchanged GS03P prompt/label controls.
* Direct pairwise action comparison: expected utility of two candidate alternatives, encoded as 0 (B better), 0.5 (equal), 1 (A better). Each non-anchor action is compared with a deterministic non-wait anchor, chosen without labels. The anchor receives a tie score of 0.5. This is a linear-size star, not an exhaustive tournament. One reversed edge per position measures order sensitivity separately; it is not used to silently change the forward action scores. Exact ordinal scores can lose magnitude and tie alternatives; report exact-control regret.
* Comparative probability: reuse GS03P win-probability and weighted-component-probability prompts. Both compare with wait and reuse the same two assumed forecast hypotheses. Neither is an independently calibrated real-world event probability. Report range violations and clipped MSE; frozen scalar head values are not calibrated probabilities.
* Relative future checkpoints: compare candidate and wait at the one-isolated-tick and responsive-horizon forecast endpoints. Uniformly weight the two checkpoints and use the existing 0.65/0.35 hypothesis weights. Target is probability of higher weighted utility, ties half. This deliberately tests an additional short/long representation, not a continuous trajectory under one policy; the early and long projections use different continuation laws. Exact controls reveal consequences of the changed objective.
* Combined: fixed equal midrank blend of direct pair comparison, component probability and checkpoint probability. No examination-selected weights. Use all legal actions.

Use the existing native LoRA Wide, LoRA joint, base and LoRA geometric readouts plus fixed matched ridge and centered ridge for each representation. Direct pair uses the absolute matched ridge, not the centered ridge, because the anchor tie has an absolute meaning. Centered ridge output is only a relative score. The paired prompt exposes utility vectors of both actions but does not expose ground-truth outcomes. The cached matched scalar contains additional forecast minima and a wait reference; the pair and checkpoint arms are therefore representation-plus-context interventions, not a strict wording-only causal ablation.

## Results

`summary-report.json` contains each exact and learned arm, exam ranking, regret, optimal decisions, regression regret, avoidable capital/territory losses, probability error/range diagnostics and pair reversal statistics. `report.json` retains per-position selected actions. `prepare-report.json` records actual planned call ceiling. `capture-report.json` records new, imported and local calls separately. Regression and examination positions are previously inspected; none qualify a production change. Capital-loss recognition is evaluated against the existing responsive counterfactuals, not uninformative survival-probability labels. Preserve all artifacts in the distinct run root.

## Run (PowerShell, from nanojev)

```powershell
$base = "$env:USERPROFILE\main_computer\runtime\reports\space-captain-sc08b"
& $py -m pytest -q --confcutdir=tests --rootdir=. tests/test_sc08b_gs03p2.py
& $py -u -m tools.nanojev_sc08b_gs03p2 `
    --prior "$base\GS03P-prompt-modes-01" `
    --screen "$base\GS03A-screen-01" `
    --parent "$base\GS03A-recovery-01" `
    --gs03 "$base\GS03-baseline-01" `
    --root "$base\GS03P2-prompt-bakeoff-01" `
    --stage run
Get-Content -Raw "$base\GS03P2-prompt-bakeoff-01\summary-report.json"
```

Repeat the same run command to resume. The `prepare` stage is available to audit the exact budget without loading the model. No automatic promotion or changes to existing experiment sources.
