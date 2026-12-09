# GS04A — Opportunity recognition

## Research objective

The frozen GS04 AB intelligence has completed two turns of autonomous government in one matched campaign. It acquired a system on turn one and retained it through turn two. The observed focal civilization changed from territory 4 to 5, population 60 to 70, capacity 4 to 5, inventory 183 to 275, fleet 7 to 6 to 8, legitimacy 65 to 73 and unrest 15 to 0. It finished with technology 0, no pacts and two active routes. Its 484 backbone evaluations exceeded A's 111. The completed console output establishes the second-turn measurements; its full final summary report was not supplied when this document was written. The first-turn findings remain in SC08_GS04_FIRST_TURN_FINDINGS.md. Neither sustained superiority nor causal interinstitutional coordination is established by these two turns.

The next research objective is whether an institution recognizes opportunities created by another institution. Freeze all existing intelligence and first evaluate matched decision inputs before attempting another live campaign. The later GS04B experiment is complementary prospective action sequences; GS04C concerns persistent, revisable intentions. Neither is implemented here.

## Small diagnostic

Read the first two complete turns of the existing GS04 AB, A and exact worlds. Verify the sealed plan, checkpoint chain, decision receipts and report/action agreement. The source worlds may have extended beyond two turns; the sample remains confined to the first 38 checkpoints of each world. Use the existing rotated schedule. Sample six positions, preferentially from AB, diversifying institutional roles and favoring cases with multiple earlier own institutional decisions in the same turn. Sampling is determined by observed history, legal-set size, identity and the cost ceiling, not the actual selected action's utility or counterfactual outcome. A case without any observable changes or with incomplete projections is ineligible. No legal action is removed from an admitted case. If six positions and at least two distinct cumulative histories cannot be covered within 400 new unique prompts, report INCOMPLETE_COVERAGE rather than load the model.

All arms use the same state, legal candidates, forecasts, objective weights and pairwise anchor. A and AB are unchanged. Exact is the existing forecast-derived arithmetic control, not a perfect-information oracle.

- AB0: add focal institution and candidate legal action identity to Wide, with no history. This additional control separates action naming from the contribution of history.
- AB1: identical AB0 input, plus the immediately preceding own institutional action's observable changes.
- AB2: identical AB0 input, plus the chronological changes from all earlier own institutions in the current turn.

Only the Wide constituent receives the new context. The three B constituent readouts and their original inputs remain unchanged. This is a deliberately narrow intervention, not a claim that the B readouts could not benefit from history. The three original readout fits are reconstructed and checked against P5; there is no new fitting or training. For archived AB decisions, validate exact prompt, legal set, observation, anchor, score and selected-action parity, then reuse the recorded Wide and B scores. For other archived policies, reconstruct baseline AB using the frozen model. In-memory exact prompt deduplication includes AB1/AB2 equality when only one prior action exists. Use only the native numeric head; do not generate or parse response text.

## Information boundary

The CPU authority reads preceding checkpoints, but passes each preceding action's before/after states through the existing `L.observation(state, focal_actor)` interface. It exposes only differences in observed system owner/capacity/stock/fleet/damage/population/project/blockade/verification, polity, focal actor fields, and visible agreements/orders/routes. A change in ownership may legitimately reveal formerly unobservable inventory. Hidden foreign inventory and fleet are not passed into the prompt. Institution identity and ordering come from the deterministic public schedule; do not expose another actor's private action key or intent. The new context describes observable consequences of the preceding action, not private deliberation. There are no future states, counterfactual labels, policy names, scenario IDs or strategic recommendations in the new prompt. The legal action keys and observation hypotheses are the unchanged GS04 authority. Truth replay is computed only after all predictions for that case are fixed, and is never passed to the model. This is conditional four-turn replay under fixed response policies, not an observation of all possible futures.

## Budget and operation

Hard ceiling: 400 new unique prompts across the entire sealed six-position diagnostic. Reuse GS04 recorded baseline scores where valid. The CPU prepare stage selects and seals cases and writes prepare-report.json. The run stage preflights every input against the existing native context limit without truncating. Overlong input blocks the run before inference; no silent history loss. If interrupted, repeat with the same output root: completed case results are sealed and reused; an interrupted case may need recapture. Source checkpoints are read only (except existing lock coordination); do not run this simultaneously against a GS04 root that is actively being extended.

Reports: `prepare-report.json`, `summary-report.json`, sealed per-case `results/*.json`, `failure.json` on failure. Every position records the full candidate scores, conditional utility labels, chosen action, regret, optimality, avoidable capital and territory losses, and comparisons with AB and AB0. Separately summarize cases with multiple preceding institutions so AB1/AB2's identical inputs in a one-history case do not masquerade as different treatments.

## Decision rule

Do not automatically promote any arm. Inspect whether added history improves conditional regret relative to both AB and AB0, where it worsens decisions, and whether capital preservation deteriorates. Inspect roles and concrete decision changes. The archival sample uses the same starting seed and seat, so even a clear benefit is a prompt diagnostic only. A separate closed-loop matched bakeoff is the next gate if this test justifies it. GS04B/GS04C and GS03P7 remain deferred.

## Local verification

Four dedicated GS04A tests passed. The local synthetic-score campaign exercised the actual game engine, archived two turns, and selected six cases covering all six institutional roles (104 complete legal alternatives including a 58-action commerce position; 307 new unique prompts). All six archived AB baselines were reused. The diagnostic and resume were exercised with substitute scores, not the real GPU model. Tests check foreign hidden-stock/fleet invariance, exact AB score reuse, matched context arms, no source checkpoint mutation, budget, complete legal coverage and deterministic preparation. The broader GS04/GS03P5 regression command did not finish within the local tool time limit; no full-suite pass is claimed. Native token-length preflight and real GPU evaluation on the user's actual archive remain outstanding.
