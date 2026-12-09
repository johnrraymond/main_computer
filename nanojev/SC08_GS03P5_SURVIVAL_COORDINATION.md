# SC08 GS03P5 — Supervised survival and utility coordination

## Objective and evidence

Retain Wide's ordinary strategic competence while preserving the complementary survival-oriented judgments from GS03P4. In P4, Wide achieved fresh ordinary regret 0.191667 versus 1.539063 for CD; CD avoided all four informative capital-loss cases, Wide lost two, and exact scalar arithmetic lost three. The four cases were distinct positions in the same archived losing rotation, not independent conflicts. The adaptive disagreement model chose the same actions as the fixed learned model in all 16 positions. The three original component-fitting positions contained no avoidable capital loss. No production admission follows.

The P3/P4 C examination regret discrepancy (0.3775 versus 1.190658) is suspected to arise from second-level ranking and top-score ties. P5 reconstructs first-level blended scores and P4-style reranking, compares their regrets with the two saved reports, and records changed selections and raw score gaps. The cause is not considered verified until the real cached audit reproduces it. A fixed 1e-10 maximum-score tie tolerance, with first legal order as tie breaker, is applied consistently to all P5 arms, including controls. P4 artifacts remain unchanged.

## Small bakeoff

- A: context-matched native Wide.
- B: LoRA combined (pairwise, component probability, trajectory).
- CD: base combined and LoRA trajectory, equal ranks.
- ACD: Wide, base combined, LoRA trajectory, equal ranks.
- AD: Wide and LoRA trajectory, equal ranks.
- AB: Wide and LoRA combined, equal ranks.
- J/utility-only: regularized learned rank correction to mean rank of A/B/C/D.
- J/survival-utility: same learned utility plus separate logistic avoidable-capital-loss risk prediction; score = predicted utility rank minus predicted risk. Unit penalty and regularization 0.1 are fixed before examination. This is a research objective, not a hard-coded survival veto or calibrated future probability.
- Exact scalar control.

The original three groups remain component-fit only. The eight prior non-training groups from P3 (four ordinary exam, two regression, one previously fresh ordinary, one previously fresh crisis) provide supervision for the new coordinator. All are now development evidence, not held-out qualification. Component readouts are frozen with respect to these eight groups and fit solely on the original three. The five P4 fresh groups are retrospective checks, not coordinator fit. Completely identical decision input decks shared with checks are excluded from coordinator fit; shared individual prompts are counted. The complete action set is retained. The risk target is whether an action's conditional replay minimum capital count is below the maximum available in that position. Every position has equal total training weight. Neither split names, loss labels nor realized utility enter prediction features. Risk fit fails closed if there are no positive and negative labels. Risk probability error is compared with the training prevalence predictor. Prediction uses only head ranks, their mean and spread.

The P5 fresh exam is selected by archived state hashes, actor metadata, archive loss timing, complete forecast availability and budget, not by which action or head wins. Prioritize the second losing rotation, allowing larger whole legal sets, then active-policy ordinary states and a different state in the first losing rotation. Up to four positions; target 240, hard planned ceiling 400 new backbone evaluations across both models. The full original cache is verified before inference, and no new prompt modes are introduced. Duplicate complete decision inputs and original component-training prompt overlaps are rejected in new cases. A skipped rotation or no informative fresh crisis is explicitly reported. Same topology, policy-conditioned replay and rotation dependence limit inference. The cached stage requires no new backbone evaluations and supplies a separate retrospective report.

## Evaluation

Report equal-position regret, optimal selections, pair ranking, avoidable capital and territory losses, informative opportunities, random regret and risk Brier error versus constant prevalence by split. Compare J/survival-utility with J/utility-only to isolate the risk term. Compare against A and CD on identical fresh whole positions. A useful candidate should preserve threatened capitals without sacrificing ordinary competence. No selection of penalty, regularization or arms on fresh outcomes. Any future qualification requires new worlds, varied threats, held-out policy combinations and actual campaigns.

No neural gradient or LoRA training, no affixes, no parsing of model output, no game-law or production changes. A numerical coordinator is fitted on existing scores. All reports under a separate runtime/reports/space-captain-sc08b/GS03P5-survival-coordination-01 root. Existing checkpoints and caches remain read-only. Repeat the same command to resume; immutable lineage, deck and capture receipts enforce compatibility. Local CPU tests exercise synthetic supervision, real game counterfactual structures, tie behavior and held-out label independence. Live archive/cache/GPU acceptance remains to be run on the user's machine.
