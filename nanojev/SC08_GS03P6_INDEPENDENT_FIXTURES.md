# GS03P6 — Independent seeded strategic fixtures

Status: CPU fixture qualification and local regression acceptance passed; native model evaluation pending.

## Purpose

GS03P5 did not establish fresh survival transfer because its new crisis state had no avoidable capital loss. Do not continue adding coordinators or mining the same archived conflict. Hold the existing heads and P5 coordinator fixed and evaluate new seeded initial conditions using the existing game authority. The research objective remains autonomous strategic competence, not arithmetic scores or a scripted survival policy.

## Design and qualification

Four predeclared slots, with bounded deterministic fallback seeds, use distinct worlds and independently initialized game states. These are authored scenario fixtures, not four independently played campaigns. The seed changes resources and topology; the crisis setup includes initial verified reports and a legally executed prefix offer where applicable. Prefix actions establish the state only; the examined action is not scripted. The scenario generator does not modify the shared action enumeration, combat, tick, economy, diplomacy, observation or policy laws. It uses standard starting resources (empty fixture override) with explicit scenario initial conditions. All existing legal actions are retained.

CPU qualification enumerates all legal actions with GS03's unchanged four-tick responsive counterfactual and two observation hypotheses. A crisis fixture must have one initial capital and at least one preserving action and at least one losing action. An ordinary fixture must have no capital-losing action and a nonconstant utility target. All forecast inputs must be complete. A whole fixture is rejected if it overlaps prior prompts or cannot fit the hard call budget. Rejections and complete legal sets are reported. If both ordinary and both crisis slots cannot be filled, stop before GPU inference. These outcome-conditioned inclusion criteria make this a diagnostic stress set rather than an estimate of naturally occurring crisis frequency.

Local CPU preparation with the supplied game source and no parent cache:

| Slot | Seed | Legal orders | Preserving | Losing |
|---|---:|---:|---:|---:|
| Military | 62026007 | 11 | 2 | 9 |
| Industry | 62026101 | 6 | 6 | 0 |
| Diplomacy | 62026027 | 15 | 1 | 14 |
| Civic | 62026102 | 5 | 5 | 0 |

37 legal alternatives; 111 unique new prompts, 222 evaluations across base and LoRA. Exact realized budget is computed from the local prior cache and whole prepared cases, with hard ceiling 400. No new model gradient training, no affixes, no additional fitting examples. The original component and supervised coordinator fits are reconstructed and verified against the saved P5 coefficients; discrepancies fail closed. New prompts are kept disjoint from all prior prompts. Score ties retain the P5 tolerance policy. All selections are numerical, without parsing generated text.

## Controls and interpretation

Evaluate A (context-matched Wide), B (LoRA combined), CD (base combined plus trajectory), AB (Wide plus LoRA combined), J1 (utility-only coordinator), J2 (survival/utility coordinator), and exact scalar arithmetic. Report fresh ordinary and fresh crisis splits separately, along with per-position decisions and capital/territory loss opportunities. Compare regret, ranking and optimal decisions. Two crisis positions are not sufficient for production admission. The replay is conditional on the existing response policy; it is not an observed future. Initial fixture construction includes purposeful resource and threat contrasts and is not proof of transfer to arbitrary maps or adversaries. The primary question is whether the prior survival-oriented intelligence preserves capitals under military and diplomatic mechanisms without compromising ordinary growth. Retain unfavorable findings; do not tune against the new examination cases.

## Execution

Use the existing P5/P4/P3/P2/P1, screen, parent and GS03 roots. `python -m tools.nanojev_sc08b_gs03p6 --stage prepare ...` prepares and qualifies CPU cases, writing `prepare-report.json` before model loading. `--stage run` resumes the same sealed preparation, verifies provenance, imports compatible caches and executes the bounded new evaluations. The final `summary-report.json` and `full-report.json` reside in the new run root. Do not overwrite earlier runs. Native GPU execution is not verified by the local tests.
