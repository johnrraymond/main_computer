# GS04B3D — Joint objective and representation bakeoff

## Scope

This additive development experiment couples objective design to the numerical representations already investigated in GS03–GS04B3C. It does not select a production objective, train a backbone, modify any policy or game law, perform independent qualification, or play new campaigns. The 24 archived commerce positions (1,226 legal candidates, two universe seeds and four trajectories) are all evaluated by CPU. All four turn-three commerce positions (221 candidates) participate in the matched CPU/GPU experiment. The positions were selected before this experiment by the earlier shortage-onset screen; they are retrospective and correlated. No CPU result determines which GPU prompts are run. Every legal candidate in each matched position is retained. The upper bound is 884 new unique prompts; the finite deck runs in one invocation with one model load, and a sealed capture per complete position. An interrupted run may resume with the same arguments. No automatic budget pause. No generated text.

## Mathematical faculties

At every projected tick, the experimental seven-component vector contains:

1. Retention: minimum of original capital retention and territory retention relative to initial territory.
2. Capital population retention relative to its initial population, capped at unity.
3. Food sufficiency: minimum capital local stock / nominal operating demand, capped at unity.
4. Energy sufficiency: corresponding energy coverage.
5. Effective productive capacity: C / (C + max(1, initial C)).
6. Military: existing laboratory military component divided by 100, bounded to [0,1].
7. Whole-polity fleet retention, bounded to [0,1].

Zero nominal demand is fully covered; absent original capitals have zero coverage. Zero initial population/fleet means there is no initial quantity to lose. These are experimental representations, not certified objective functions. Some dimensions are correlated; equal weighting is a controlled hypothesis. Coverage is nominal rather than guaranteed operating endurance. Existing trace bridge instrumentation is retained. Optionality and exhaustive adversarial planning are deferred because the archived branches cannot establish future option value or exhaustive worst cases.

## Joint design

For each candidate, compute arithmetic mean, geometric mean, and minimum of its seven components in both observation-only hypotheses at four ticks. Round the panels to integer scores 0–100 before calculating either reference judgments or prompt content. The direct CPU objectives are original utility, expected terminal additive, expected terminal geometric, expected terminal bottleneck, mean additive trajectory, and an equal blend of expected terminal additive and minimum additive across all eight checkpoints. The latter is a limited minimax-style diagnostic, not a calibrated risk estimate.

The GPU and CPU share these exact panels, using the original AB prompt reference (not necessarily AB's selected order). Four frozen Wide questions per candidate:

| Objective | Matched representation | Exact arithmetic reference |
|---|---|---|
| Geometric interdependence | Scalar | Mean terminal geometric score across both hypotheses |
| Geometric interdependence | Pairwise | Compare candidate and reference terminal means (0, 0.5, 1) |
| Bottleneck resilience | Comparative probability | Fraction of two terminal bottleneck comparisons favoring the candidate, ties half |
| Additive developmental trajectory | Comparative trajectory | Fraction of eight corresponding candidate/reference comparisons favoring the candidate, ties half |

The LoRA combined readout reuses the established four-mode layout and original reference adapter. Its scores are experimental transfer of the existing readouts, not newly calibrated probabilities. It uses the same prompt strings as Wide and therefore does not require a separate prompt deck. Assert complementary AB readout parity and complete original mode coverage; unsupported layouts stop rather than silently omit a head. These questions test numerical judgment over already-computed objective panels, not the model's ability to compute products or roots. The exact arithmetic alone remains a serious competitor. Other CPU objectives are paired with the same complementary neural representation in fusion arms; they do not have independent per-objective neural prompts. This is a bounded crossed screen, not a full factorial search.

## Composition and controls

Evaluate arithmetic alone, fixed AB residual arithmetic, privileged exact replay, matching reference probe controls, Wide modes and rank synthesis, LoRA combined, complementary Wide/LoRA, and fixed joint objective/neural fusion both with and without AB. Retain archived B3C fixed-population, multidomain-utility, and multidomain-joint scores as historical comparators. The latter use the original 12-position opposite-seed fits; do not conflate their training size with the four-position matched screen (two fit positions per seed fold).

Learn ridge .1 compositions with equal decision weight and whole-universe crossfit. Targets are existing exact utility rank and an explicitly experimental equal-rank joint target (utility and retention/population/food/energy/fleet). Compare AB alone, objectives alone, with and without direct utility forecast, and with and without AB and neural information. Shuffled controls preserve AB; the neural-only shuffle retains aligned mathematical information to test the incremental neural contribution. No post-screen coefficient freezing or live admission.

## Evaluation

Common measurements: original utility and population regret, terminal local resources, fleet, territory, capital, all seven terminal and path faculties, weakest path faculty, and recorded-suffix outcomes. Report incompatible suffixes rather than substituting subsequent actions. Objective-specific regret is a diagnostic, not a cross-objective definition of success. Assess paired representation accuracy separately against identical forecast arithmetic and privileged exact replay. Hypotheses and exact branches use the existing authored continuation and are not actual neural futures. Two hypotheses cannot establish calibrated event probabilities or global worst cases. Use the results to design subsequent independent qualification; do not claim superiority merely because an arm optimizes its own objective.

## Execution and evidence

Run `python -u -m tools.nanojev_sc08b_gs04b3d` with the previous GS03 source directories, GS04, GS04B, GS04B3, GS04B3A, GS04B3B, GS04B3C and a new separate output root. Default stage run; optional `--stage prepare` verifies lineage, seals the deck and executes CPU assessment without GPU. Normal run requires existing CUDA identity, frozen head, tokenizer and prior fit. All inputs remain read-only except the pre-existing lock mechanism. `plan.json`, `cpu-assessment.json`, `capture/*.json`, `matched-assessment.json`, and `summary-report.json` are retained in the output root. Source and report hashes, old trace/feature parity, prior selected actions, and baseline regret parity are checked. The summary contains both CPU and matched decision results and paired representation diagnostics; detailed sealed assessments include fold coefficients and action scores. Real archived receipt and native CUDA testing require the user's machine.
