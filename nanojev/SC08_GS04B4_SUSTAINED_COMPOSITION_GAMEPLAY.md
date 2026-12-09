# GS04B4 — Sustained composition gameplay

## Objective

Move the research back into actual closed-loop Space Captain gameplay. Determine whether the improved sustainability-aware mathematical and complementary neural decisions compound over successive turns, without hiding local population loss or shortages behind an improved strategic utility score. This is an experimental gameplay harness, not a production admission or a demonstration of general intelligence outside the game.

## Frozen provenance

GS04B3D2 completed with historical parity and all mathematical invariance checks passing, 24 retrospective commerce positions (1,226 legal candidates), four matched neural positions (221 candidates) and 428 reused model calls. Its plan hash is `f002742ef3bbc17add463440292c38d3e7fade948dd627d9476eb8ea1de7c678`. GS04B3D1 supplied the repaired geometric representation (`31594a90807bdca271b8d10a41663677becfd04f9af71fae73f065214add1441`). B4 validates both plan identities, reports, sealed D2 assessments, source implementation hashes, model capture identity, GS04 source identity and game law hashes before preparing the new games. Source runs are not rewritten. No coefficients are fitted on the new games.

## Predeclared competing policies

All six policies start from the same initial state for each of two new seeds, 62027013 and 62027014, using the established heldout universe, six focal institutions, and fixed institutional/mobilization opponents. All non-commerce focal decisions use the existing AB neural policy. Only focal commerce is varied, because D2 was examined on commerce positions. The historical screen is not evidence for applying the advisor indiscriminately to every institution.

| Policy | D2 matched utility regret | D2 matched population regret | Purpose |
|---|---:|---:|---|
| AB | 2.1445 | 1.75 | Neural baseline |
| math-utility | 0.1340 | 1.50 | Direct forecast utility control |
| math-geometry | 2.5395 | 0.25 | Pure sustainability control |
| utility+bottleneck-50 | 0.6510 | 1.00 | Fixed balanced objective |
| AB+geometry | 1.6145 | 0.75 | Baseline plus mathematical composition |
| AB+math+Wide-geometric | 1.5295 | 0.25 | Complementary neural contribution |

The table gives retrospective results, not predictions for the new campaigns. The six-arm design includes the pure geometric comparator so the neural arm must compete against both simple and combined mathematical intelligence. The choice of these fixed arms and two seeds is an experimental design choice, not a qualification result.

Let R be the established centered-independent midrank mapping (the noncentered ranks used by D2 fixed policies). Let U, G and B be the D2 observation-forecast utility, repaired geometric and weakest-first bottleneck scores. The fixed base is `0.5*R(U) + 0.25*R(G) + 0.25*R(B)`. AB+geometry is `0.5*R(AB) + 0.5*base`. AB+math+Wide-geometric is `0.5*R(AB) + 0.375*base + 0.125*R(Wide)`. No new learned coefficients are selected from the four retrospective neural positions. The exact D1 geometric scalar question is reused on new projections. If its reference scores do not meet the D1 discrimination gate, the neural arm explicitly applies the AB+geometry comparator, with the failed gate recorded, rather than asking uninformative questions. This is a mathematical information gate, not a shortage-triggered strategy. An incomplete or failed projection is an error, not permission to omit candidates or use a different strategy.

## Observation boundary

The new JS bridge uses the existing law, observation hypotheses and authored continuation tracer. It returns only the two observation-based trajectories for every legal candidate. It does not calculate or return privileged true-state continuations. Python applies the same seven normalized faculties and D2 composition library. Initial capital identifiers are fixed, so capture of an original capital is not silently reclassified as success. The underlying planning model is conditional and limited; it does not predict exact future player actions. No additional strategic rules, affixes, action restrictions, game-law changes or model training are introduced. Candidate order, state hash, observation hash, action receipts and law invariants are checked by the existing gameplay authority.

## Run and recovery

Default target is 15 turns, with matched six-turn and fifteen-turn measurements, twelve separate worlds, 3,240 actual scheduled actions (1,080 focal actions), and 180 ticks if completed. There is no default inference-call ceiling or manual batch restart. An optional explicit `--max-new-calls` limits new model calls for the invocation and refuses to start an incomplete inference deck. `--turns` can set a smaller initial target, or extend a previously completed target up to 30 turns on the same root. It cannot shrink below committed progress. Target turns are not included in the immutable plan, so extension continues the same campaigns. World turns are interleaved to maintain matched measurements; each actual action and tick is sealed. Reuse of the AB archive requires identical state, actor, prompt deck, observation and baseline score receipts. The frozen capture is scoped to a world-turn to bound transient prompt-cache residency; model context is opened once per invocation. GPU calls on novel states remain necessary, and total cost depends on the legal candidate count and reuse. Interruption can repeat an uncommitted in-flight inference; committed actions do not repeat. A 4 GiB disk-reserve check blocks further work rather than consuming remaining space. Output goes under a separate runtime report root.

## Evaluation

Compare at common completed turns only, never a partially executed round. Record each world's actual territory, population, fleet, capacity, effective capacity, legitimacy, technology, inventory, credits, unrest, damage, pacts, active routes, order distributions and local capital measures. Record capital food and energy minima and zero-stock turns, capital population minima and decline turns, polity population minima and decline turns, and capital loss turns. World event counters include opponents, and tick-boundary population decline is not identical to gross attrition. Aggregate capital stock can conceal distribution across multiple capitals; the underlying checkpoints preserve the full state. Record all applied-policy decisions, failed discrimination gates, Wide score arrays and prompts, and changes from AB for arms with AB input. No automatic winner is declared. A better utility score without sustainable capital population is insufficient. A favorable average is insufficient if a seed exhibits serious collapse. Report individual matched worlds, not just averages.

A result with improved sustainability on both seeds and competitive strategic development warrants broader tests across opponent behaviors and fresh starts. A regression should lead to examination of the actual failing decisions, rather than another indiscriminate representation bakeoff. This experiment does not qualify adaptive strategy against switching opponents, strategic diversity, or 30-turn sustained gameplay by itself. The fixed opponents and fixed institution scope intentionally isolate the current question.

## Verification status at patch delivery

Focused local tests: exact D2 fixed score equivalence, D1 prompt equivalence, policy scope for all six arms, gate and budget behavior, checkpoint resume, matched completed-turn measurement, and actual exported game-law observation-only projection and hidden foreign-stock/fleet isolation. The existing A2 orchestration tests were also run. Local orchestration uses the existing substitute neural capture and state authority; the real Node game-law projection is exercised separately. No claim of local CUDA execution or a completed live campaign is made. The full model lineage and user installation are checked when the runner executes.
