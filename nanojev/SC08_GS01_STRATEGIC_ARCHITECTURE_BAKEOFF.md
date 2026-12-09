# GS01 — Strategic decision architecture bakeoff

## Governing objective (2026-12-07)

The product objective is an autonomous, living grand strategy game capable of supporting human entry, complex political, economic, logistical, intelligence and military interactions, and integration with the actual tactical game. Dictionary characterization is a supporting research instrument, not a prerequisite for game development. Preserve previous SC08 experiments and original B01–B12 requirements as historical evidence. Raw affixes are the active pathway. Completion conditioning and systematic dictionary characterization are deferred. No new training, prose parsing, hidden policy fallback, privileged intelligence or reduction of meaningful game mechanics is authorized by GS01.

The previous audit identified an important confound: exact arithmetic and existing institutional/mobilization policies could outperform the frozen head on the same game laws. The learned decision system needs a stronger comparison than random play. GS01 investigates how we expose lawful actions, futures and plans to the frozen Wide numerical head. It does not presume that longer horizons or hierarchy win, and it does not admit any proposed architecture into the production game.

## Authority and model

- Reuse `lab.js`, `planning.js`, `policy.js`, `foundry/competitive_authority.js`, the SC08 small-campaign adapter and the same native Qwen/Wide head lineage, tokenizer, raw affixes, sequential scoring and context admission as the original completed B03 raw campaign.
- A is the unchanged one-turn candidate question and score path (`M.inspect`, `B.score_decision`). B uses the same question, with a longer projection of the first order followed by waits. This isolates the horizon, not a new opponent policy.
- In C–F the `order` field of the numerical question additionally represents an explicit plan as ordered `(turn offset, actor, legal key)` triples. D adds an objective name. This is a new experimental input representation; successful transfer is not assumed. Retain the same five SC07CD outcome dimensions, role weights and 65/35 two-hypothesis expected utility question. Do not adjust them to make any candidate win. A context admission failure blocks rather than truncates the question or silently removes choices.
- Plan projections start from the existing observation-derived small-world hypotheses. Never copy the hidden live world into a forecast. Public actor scheduling prevents already-acted actors from executing again in the hypothetical current round. Other actors wait except the explicit same-polity proposals in F. These are simplified **counterfactual** futures, not certified enemy predictions. The two hypotheses are not a calibrated distribution or minimax guarantee.
- Generate up to two explicit continuations per legal first action using the existing SC07CD `priority` proposal ranking (top and second-ranked lawful continuation, deduplicated). Every first legal action is retained at each fresh scoring decision. This is bounded continuation search, not exhaustive plan enumeration, and the authored ranking can contribute materially. The paired arithmetic ablations quantify that contribution. A future projected illegal order becomes an explicitly logged hypothetical refusal and wait, not a claimed success. A first-action projection failure blocks the experiment.
- A real action is applied only through the existing `competitive_authority.apply` with the full current ordered legal key list and state hash. On fresh plan selection the maximum numerical plan score per first action determines the existing authority argmax. A committed plan order has a one-hot dispatch authorization, clearly distinguished from fresh head scores. Live invalidation never substitutes the heuristic policy: it cancels remaining commitments of that plan and invokes a new lawful numerical selection (or exact arithmetic selection for an ablation). No hidden fallback.

## Six architecture candidates

| ID | Method | What it actually does |
|---|---|---|
| A | Current reference | Score every legal action with the existing one-tick projection, each decision. |
| B | Extended horizon | Score every legal first action over four ticks by default, with subsequent waits; receding-horizon re-evaluation. |
| C | Operational plan | Score explicit bounded four-tick own-actor sequences; retain selected future orders until used or illegal. |
| D | Hierarchical plan | First score one representative plan for each of four goal families (supply, industry, security, diplomacy), then score every legal first action with continuations generated for the selected goal. Commit the chosen sequence as C. The representative objective set is limited and goal selection is not exhaustive. |
| E | Adaptive plan | At every decision compare newly generated plans and the still-legal retained tail; re-evaluate with the same head and replace or retain the tail. Missing tail steps project waits; a tail with an illegal immediate order is invalidated. |
| F | Coordinated plan | Generate joint current-round orders for still-unacted actors of the same polity, plus the focal actor's future orders. Score the bundle, then delegate its ordered commitments to those actors at their scheduled opportunities, with legality checked at dispatch. Later fresh plans may supersede pending commitments. This is an explicit centralized delegation experiment, not proven independent institutional consent or full multi-round joint planning. |

The horizon is fixed before the run (default 4). A decision can have more than one plan per legal first action; the root action set remains complete. Future plan commitments are explicit, persistent and auditable. Do not count a commitment as a new model evaluation or claim the forecast is actual gameplay.

## Controls and matched arithmetic ablations

For every scenario use passive, random legal action (three preregistered seeds 41001–41003), exact one-tick arithmetic, institutional and mobilization policies. The focal civilization is always seat 0; opponents are institutional and mobilization, with the same order and unchanged game rules in every world. Additionally run B-exact through F-exact: the identical plan generation, memory and dispatch mechanisms with weighted arithmetic instead of the head. A's counterpart is the exact one-tick arithmetic control. Arithmetic has no affix input. Report both delta from A and delta from the same architecture's arithmetic counterpart; apparent gains due solely to better authored proposals must not be credited to the head.

## Stages

- `pilot`: supply fixture, all six learned methods, seven traditional control worlds and five planning arithmetic controls, six turns by default. 18 worlds, 1,944 actual actor slots, up to 216 focal native decision slots (committed orders can reduce this; plan candidate counts can increase calls). Controls run before native inference. This is an end-to-end pilot and a discriminating first strategic problem, not admission.
- `screen`: identical configuration and same root, all six scenario fixtures below. Reuses the pilot's committed receipts rather than repeating them. 108 worlds in total, 11,664 actor slots, up to 1,296 focal native decision slots. Inspect the pilot first; the screen is substantially more expensive.
- `competition`: after the complete screen, operator explicitly chooses one challenger B–F; rotate it against A and a stronger explicit control (institutional, mobilization or exact) in three 15-turn games. Same raw affixes attached to seats, distinct held-out seed and a genuinely changed connected link topology. 810 actor slots, at most 540 native slots. Rotations on one held-out map are a first generalization probe, not independent population samples. Additional held-out maps/affixes and longer games remain necessary before product qualification.

| Screen fixture | Actual initial changes | Measures to examine (focal unless specified) |
|---|---|---|
| supply | Capital food lowered to 7; owned noncapital stocks increased | Population, minimum and final capital food, routes, fleet, resources |
| industry | Reduced parts, damaged noncapital system | Effective capacity, remaining damage, capital survival, project progress |
| threat | Early blockade and damage on a frontier system; low capital food | Blockade exposure, damage, population, fleet, food/energy |
| military | Focal fleet reduced, equipment supplied; increased adjacent enemy force | Fleet, territory, population, sustainability |
| competition | Original unmodified reduced fixture | Territory, relative force, population, industrial and political power |
| coordination | Low capital food and energy, distributed stocks, damaged productive system | Capital food/energy floors, population, effective capacity, role action histories |

Use actual state and metrics for after-action measurements only. Report every turn, focal absolute/delta and opponent-relative values, global event counters (not mislabeled as focal), model calls, candidate evaluations, projection replay ticks, measured decision time, selected plans and commitment events. No aggregate victory weights or significance claim. Model scores are not comparable absolute utilities across differently formatted inputs without calibration. No automatic winner promotion.

### Evaluation before moving forward

Mechanically require complete legal actor schedule, invariants and zero invalid actions, verified checkpoint/evidence hashes, fixed raw affixes and head identity, no hidden state in projected candidates, and explicit accounting for commitments and all model calls. Compare learned methods on each scenario's relevant measures, their paired arithmetic counterparts, and decision cost. Reject an apparent advantage bought by destroying another essential dimension (territory, survival, viable force or economy) without an explicitly accepted strategic tradeoff. The minimum evidence for a promising next candidate is an improvement on A in relevant outcomes, no serious unexplained survival/legality failures, and a demonstrated contribution beyond its paired arithmetic architecture. If no learned method meets these requirements, diagnose input representation/objective limitations instead of replacing the learned authority with an authored control. Predeclare specific confirmatory tolerances and held-out cases before claiming general strategic superiority. Selection remains an operator/research decision; the runner does not automate it.

## Run on the operator's machine

From the repository root apply the repository-relative patch via `new_patch.py`; then activate the existing NanoJev Python environment if necessary. Requires the original completed `B03-small-campaign-01` directory (not the comparison archive), its manifest, initial state, complete checkpoints and evidence files, original head and AI16 plan, and installed Node. The runner checks the original baseline against the original source hashes and regenerates its initial state before running anything. Use a separate new output directory. The old B03/B05 sealed files remain unchanged.

```powershell
cd "$env:USERPROFILE\main_computer\nanojev"
$base = "$env:USERPROFILE\main_computer\runtime\reports\space-captain-sc08b"
& $py -m pytest -q --confcutdir=tests --rootdir=. tests/test_sc08b_gs01.py
& $py -u -m tools.nanojev_sc08b_gs01 --baseline "$base\B03-small-campaign-01" --root "$base\GS01-bakeoff-01" --stage pilot
```

Repeat the identical command after interruption. `--stage screen` with the same parameters and output root extends the pilot. Use `--stage competition --challenger <B-F>` only after reviewing the complete screen. Changing horizon, seed, turns, model/device or source within an existing sealed root is refused; use a fresh root for changed experimental design. The original native device (CUDA) is inherited from the baseline; no model downloads or completion generation. Reports are `pilot-report.json`, `screen-report.json` and `competition-<method>-<control>-report.json` under the new runtime root. World-level reports and receipt chains are under `worlds/`. Each scored view stores its numerical score observations, plan alternatives and authorization receipt. Fresh attempts may remain after an interrupted, uncommitted step; no deletion is automated. Disk usage grows with the number of decisions and candidate evidence. Full native screen and competition remain unqualified until the operator executes them.

## Local validation of this patch

The six-turn supply control-only run used the original map seed, fixture and affix design taken from the Stage A/B plan. The initial state hash for the deliberately modified supply scenario was `898b3da01828b69489dd730a53862d0db76d801168dadf80595702cdc8138093` in all twelve worlds. Every world completed 108 authoritative actor slots, with zero model calls and zero invalid actions. The focal measurements below are real game outcomes of CPU control policies, not the learned variants.

| Policy | Population | Fleet | Effective capacity | Minimum capital food | Final capital food |
|---|---:|---:|---:|---:|---:|
| passive | 76 | 11 | 4 | 0 | 0 |
| exact | 80 | 23 | 4 | 1 | 1 |
| institutional | 79 | 15 | 8 | 0 | 3 |
| mobilization | 79 | 23 | 8 | 0 | 3 |
| random-41001 | 75 | 12 | 7 | 0 | 0 |
| random-41002 | 76 | 12 | 6 | 0 | 0 |
| random-41003 | 76 | 10 | 6 | 0 | 0 |
| B-exact | 80 | 21 | 8 | 7 | 10 |
| C-exact | 79 | 20 | 8 | 0 | 0 |
| D-exact | 80 | 18 | 8 | 4 | 5 |
| E-exact | 75 | 19 | 8 | 0 | 0 |
| F-exact | 79 | 18 | 7 | 1 | 1 |

The expanded four-turn pilot qualification exercised all eighteen worlds, including injected deterministic scores for the six learned variants (no native head loaded), exact arithmetic controls, legal action coverage, sampled hidden-state invariance, commitment invalidation, interrupted/resumed execution and evidence tampering refusal. The full regression invocation across GS01, small campaign, small comparison, research, runtime and competitive suites returned **38 passed**. These tests establish engineering behavior, not learned plan quality or production integration.
