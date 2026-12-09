# GS04A1 — Retained intelligence and history refinement

## Evidence and purpose

GS04A completed six archived decisions with 127 legal alternatives and 395 new model evaluations. AB2 cumulative institutional history reduced mean conditional regret from AB's 1.018556 to 0.734100, but suppressed the military attack that produced the successful GS04 conquest. AB0 (candidate identity and focal institution prefix, without history) also suppressed that attack; therefore the failure cannot be attributed solely to the additional history. AB1 achieved regret 1.232171 and AB0 1.036436. No tested position contained an avoidable capital loss. All results are from a single matched campaign seed and previously examined positions, not an independent-world or live-policy admission.

Source: `runtime/reports/space-captain-sc08b/GS04A-opportunity-01/summary-report.json`, schema `nanojev.gs04a.opportunity-recognition.v1`, plan hash `e1fdaa72cecbd430b0f8f59eb0860a2b13ae38c62c374d5a34e0854f071231a1`.

The objective is to recover the benefit of institutional experience without destroying existing numerical intelligence. No game-law changes, additional neural training, affixes, scripted strategies, role-specific overrides or candidate pruning. Do not alter the existing GS04 or GS04A source files or their report roots.

## Arms

A, AB, AB0, AB1, AB2 and exact reuse their sealed GS04A scores and conditional replay labels. B's existing three readouts and all their scores remain frozen. AB3 uses the original matched-scalar prompt preceded by the same chronological observed changes as AB2, without adding the focal-role and candidate-action prefix. The original prompt still contains whatever information it contained before the experiment. This removes the two extra prefix fields together; it does not isolate their separate effects.

AB4 uses original Wide and AB2 Wide midranks and B midranks. The score is 0.25 rank(original Wide) + 0.25 rank(AB2 Wide) + 0.5 rank(B), with the same 1e-10 rank and top tie tolerance as earlier experiments. B retains its original half of the decision authority. No raw-score averaging across incompatible scales and no additional intermediate reranking. The equal split of Wide is fixed, not searched against case outcomes.

AB5 uses the AB3 prompt structure with compact chronological observed change records. Changed dictionary leaves are represented as path/before/after triples. Unchanged fields and empty change containers are omitted; structural changes and lists retain their full observed values. The chronology and role entries are preserved, including empty events. No hidden state is added; this is a different serialization, not an attempt to infer unseen causes. Compression is a design goal, not a guaranteed token reduction; actual input lengths must fit the unchanged model limit.

## Existing cache-only evidence

Numerical reconstruction directly from the supplied GS04A summary reproduced 30/30 original learned score arrays and chosen indices (five arms across six positions). AB4 used no new backbone calls.

| Position | AB regret | AB2 regret | AB4 regret |
|---|---:|---:|---:|
| Military AB-t1-a2 | 0 | 2.357692 | 0 |
| Ruler AB-t2-a0 | 1.392 | 0.120 | 0.120 |
| Commerce AB-t2-a5 | 4.136 | 0.690 | 0.690 |
| Three-position mean | 1.842667 | 1.055897 | 0.270000 |
| All six mean | 1.018556 | 0.734100 | 0.332222 |

Across all six, AB4 selects three optimal actions, incurs no avoidable territorial disadvantage, and reduces mean regret by 67.38% versus AB. In particular, it retains the original optimal attack and the AB2 ruler and commerce selections. It does not preserve optimality everywhere: the industry case regret increases from 0.583333 to 1.183333. These results are retrospective and are not grounds for automatic promotion.

## Budget and sealed inputs

Cache-only stage evaluates all six prior cases. New inference is restricted to three predeclared positions: military (8 legal actions), ruler (14), and commerce (81). AB3 evaluates all 103 actions. AB5 evaluates all military and commerce actions (89), but not ruler, to stay below 200. The hard planned bound is 199 unique new prompts; maximum expected calls 192 before deduplication. Report AB5 only on its matched two-position subset, not as though its mean represented the three-position sample. Report all three arms on the three-position sample and cached arms across all six. No label-driven case selection in the runner; these are deliberately selected retrospective failure/benefit cases, not a representative sample.

Validate the GS03P5 model/readout lineage, exact GS04 plan, GS04A plan/case digest, source hashes, sealed result receipts, original prompt and anchor reconstruction, and score/selection parity. Prepare and seal the new plan. Run cache-only evaluation before model load. Preflight all new prompt token lengths without truncation. Use the exact frozen native model/head and only Wide inference for new variants. The model sees only prior observation-derived histories and existing legal candidate prompts; no replay truth is provided to it. The sealed truth labels are used for evaluation after each prediction, not to choose the policy or tune scores. Complete legal sets only. Report missing inputs as errors, not substitute policies. Resume in the same separate root; sealed case results are reused. Interruptions may require recapture of uncommitted inputs. Parent reports/checkpoints remain unchanged apart from existing lock coordination.

## Next gate

If AB4 or another arm preserves the useful military decision and improves the ordinary institutional decisions, keep AB frozen and conduct an untouched-state or matched closed-loop pilot before promoting the new context architecture. A later pilot should include informative crisis positions and new seeds. No promotion based solely on these known examples. GS04B prospective coordination and GS04C persistent strategic intentions remain deferred until evidence warrants them.

## Verification and remaining limitations

Seven local standalone tests cover exact rank arithmetic and ties, history-only prompts, compact delta preservation, 192-call full-set budgeting, cache/live diagnostic scoring with substitute Wide outputs, parent score corruption rejection, matched coverage, and held-out label independence. The actual uploaded report independently reproduced all 30 existing arrays/indices. The prior generated GS04/GS04A ZIPs and full local source checkout are not mounted in this session; integration is written against the exact earlier source shown in the conversation. Thus no full dependency import, real sealed checkpoint validation, GPU execution, or end-to-end regression pass is claimed. Those checks are performed by the provided runner on the user's installed repository. No claim of survival competence or sustained gameplay advantage follows from this diagnostic.
