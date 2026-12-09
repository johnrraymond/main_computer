# SC08 GS04 — From numerical judgment to autonomous government

Date: 2026-12-08. Evidence status: first completed turn of AB; two-turn pilot still PARTIAL. No superiority or production admission. Companion to [GS04 closed-loop playability](SC08_GS04_CLOSED_LOOP_PLAYABILITY.md), [GS03 consolidated findings](SC08_GS03_INTELLIGENCE_RESEARCH_FINDINGS.md), and [governing SC08 requirements](SC08_AFFIX_COMPETITIVE_RESEARCH.md). This is an additive research record, not a replacement for those specifications.

## 1. Why return to the game now?

The objective is a genuine autonomous grand-strategy universe, not the maximization of mathematical examination accuracy. The intelligence must be able to act, observe the consequences of its decisions, and act again under the same laws as a human. We will learn what the intelligence already possesses by permitting it to exercise those capabilities in the game, rather than continuing to improve individual examination scores indefinitely. The relevant distinction is between selecting a good action in a fixed state and producing a sequence of actions that compounds into sustainable strategic advantage.

Freeze the acquired intelligence before further consequence-head training (GS03P7). Preserve the existing models, heads, exact authority, observation boundaries, full legal action sets, and original research evidence. No affixes, generated prose parsing, scripted strategic interventions, game-law alterations, or additional training in this pilot. A later training program should be informed by actual failures and successes of this intelligence in a functioning civilization.

## 2. What the preceding investigations established

GS03 through P3 established that question formulation, numerical readout and complementary perspectives materially affect action selection; exact arithmetic over incomplete hypotheses is not authoritative future knowledge. P4 tested fixed and learned coordination. CD (base combined plus LoRA trajectory) avoided all four historical capital-loss opportunities, but achieved 1.539 regret on four fresh ordinary archive positions, compared with Wide's 0.192 and random's 1.394. The fixed and disagreement-adaptive coordinators selected identical actions in all 16 positions. Their three fitting positions contained no avoidable capital-loss examples.

P5 fitted separate utility and avoidable-loss risk readouts using eight previously examined groups, while retaining three original component-fitting groups. AB (Wide plus LoRA combined) achieved 0.667 regret on the four P4 ordinary positions and 0.483 on the three P5 ordinary positions, versus CD's 1.539 and 3.789. AB avoided all four historical capital-loss opportunities. The learned coordinators offered no clear advantage. The new P5 crisis candidate had no avoidable capital loss; it is not an informative survival test. The P3/P4 discrepancy for C's examination regret was reproduced as a near-tie (raw score gap 2.220446049250313e-16); stable tie handling supersedes the accidental floating-point preference.

P6 examined four independently seeded, deliberately constructed fixtures, using unchanged game laws and frozen fitting groups. Two crisis fixtures had 2/11 and 1/15 capital-preserving actions respectively. These were not independently played campaigns or a random population sample.

| Policy | Ordinary regret (2) | Crisis regret (2) | Avoidable capital losses (2) |
|---|---:|---:|---:|
| Wide A | 0.363 | 6.378 | 2 |
| LoRA combined B | 0.488 | 5.911 | 2 |
| CD | 0.488 | 4.999 | 2 |
| AB | 0.488 | 2.639 | 1 |
| J1 utility | 0.488 | 2.639 | 1 |
| J2 survival + utility | 0.488 | 2.639 | 1 |
| Exact scalar | 0.000 | 3.452 | 1 |
| Random expected regret | 1.398 | 5.632 | — |

AB selected the optimal military action but the worst diplomatic action; the exact control succeeded in diplomacy and failed in military defense. The learned survival readout did not improve P6 decisions over J1 or AB. Across the four correlated historical opportunities and two new seeded fixtures, AB preserved five of six threatened capitals under conditional replay. This is a descriptive count, not a survival probability or evidence of six independent wars. On P5 and P6 ordinary positions AB reduced regret versus random by approximately 70.7% and 65.1% respectively; on the four P4 ordinary positions re-evaluated in P5, the reduction was 52.2%. These are selected-state comparisons, not campaign win rates. P6 supports trying AB in actual gameplay, not promoting it as an unbeatable strategy.

## 3. Precisely what intelligence is being played

The GS04 A policy is context-matched Wide using the earlier certified Qwen3-0.6B Gamer LoRA representation and existing numerical head. It is not the old GS01 A policy. B is the reranked mean of three LoRA ridge readouts: pairwise against a deterministic legal non-wait anchor, component probability, and trajectory. AB combines A and B by equal midranks with stable top-score tie handling. No base-backbone pass is required by AB. The component readouts are reconstructed on the original three fitting positions (28 rows including pairwise reversals). No new fit on GS04 or P6. The runner emitted `GS04 FROZEN_P5_PARITY_PASS`, verifying prior selections and readout reconstruction against P5 evidence; this is not a proof of optimality.

The live actor receives its observable state and observation-derived hypothetical forecasts (isolated one-tick and four-tick responsive projections under two assumed hypotheses). It does not receive authoritative future truth. The game supplies legal order enumeration and exact transitions. In live A/AB, forecast-derived labels created by prompt construction are discarded; no true-state counterfactual replay target is supplied to the learned scorer. The exact control selects on the matched responsive scalar. Forecast continuation still uses authored institutional/mobilization responses and focal waits: AB has not yet learned to forecast its own future policy or enemy intent independently. Hypothesis quality, legal-set visibility and anchor sensitivity remain research limitations.

## 4. Experimental design and evidence provenance

Five separate worlds begin from identical state, seed 62027001, heldout topology, three civilizations, twelve systems and eighteen institutional actors. Focal seat 0 varies across A, AB, exact, mobilization and seeded random. Seats 1 and 2 retain the institutional and mobilization opponents respectively. There are six roles per civilization and eighteen committed actor decisions per completed turn. This is not a single world with five competitors; cross-policy comparisons use separate matched worlds. Random has one replicate. The target is two completed turns in each world, resumable by action and tick, with a 400-new-call cap per invocation across learned worlds.

| Evidence | Plan SHA-256 |
|---|---|
| P4 `GS03P4-coordination-01/summary-report.json` | `50f73e179f11963568b51ce1b1f09c792bf5588fc696005efe75992cb65083bd` |
| P5 `GS03P5-survival-coordination-01/summary-report.json` | `b6d1675f2188b8ed66562cefee9c47f2abd0fbfa0928549e458e8874e5f65835` |
| P6 `GS03P6-independent-01/summary-report.json` | `d25207c7a62da9e7a6dcf8a695f413b15aca7abe84500efe842e52c7dd5dd151` |
| GS04 `GS04-playability-01/summary-report.json` | `eef008b32ce89c765e0915c81142fcda1438eab602da540d5dc33545e5a2db0e` |

All paths are relative to `runtime/reports/space-captain-sc08b/`. GS04 schema `nanojev.gs04.closed-loop.v1`; qualification `CLOSED_LOOP_PILOT_NOT_SUPERIORITY_OR_PRODUCTION_ADMISSION`. The turn-one cross-policy values are from the supplied console `GS04 TURN` records; the uploaded partial summary contains AB's turn-one snapshot and the other policies' turn-two snapshots. Do not silently compare unlike completed-turn counts. Uploaded evidence SHA-256 (original attachment bytes, not underlying on-disk JSON):

- P4 `summary-report(1).json`: `24fa4b52534558cd844a5907a8afd678a6f32704411bf7217b45bd217617d849`.
- P5 `Pasted text(20261208-202510).txt`: `6ad87f813c5020d8f60daacf25a5bda35c70e8fb369331d55e482c3ca6ab23a3`.
- P6 `Pasted text(20261208-203837).txt`: `798a4fa9c0ccdb610a6a615ca0700ca614caf70ac4b451cbb1af59512dd97654`.
- GS04 `Pasted text(20261208-205502).txt`: `708abe26f4aed927cc155e3d33633ea815d092be27522455543a6613f1ec13d7`.

## 5. First completed turn: actual game outcomes

| Focal metric | Initial | Exact | Mobilization | Random | A (Wide) | AB |
|---|---:|---:|---:|---:|---:|---:|
| Territory | 4 | 4 | 4 | 4 | 4 | 5 |
| Population | 60 | 60 | 60 | 60 | 60 | 70 |
| Capacity | 4 | 4 | 4 | 4 | 4 | 5 |
| Effective capacity | 4 | 4 | 4 | 4 | 4 | 5 |
| Fleet | 7 | 9 | 9 | 9 | 9 | 6 |
| Inventory | 183 | 189 | 188 | 191 | 187 | 252 |
| Credits | 195 | 179 | 175 | 183 | 173 | 184 |
| Legitimacy | 65 | 69 | 69 | 65 | 81 | 69 |
| Technology | 0 | 0 | 1 | 0 | 0 | 0 |
| Unrest | 15 | 7 | 7 | 14 | 0 | 7 |
| Damage | 0 (inferred from AB delta) | 0 | 0 | 0 | 0 | 1 |
| Verified foreign reports | 0 | 1 | 1 | 1 | 0 | 1 |
| Pacts | 0 | 1 | 0 | 0 | 0 | 0 |
| Active routes | 0 | 1 | 1 | 1 | 0 | 1 |

AB's actual changes relative to the common initial state: territory +25%; population +16.7%; capacity +25%; inventory +37.7%; fleet -14.3%; credits -11; legitimacy +4; unrest -8. AB's first completed turn records one battle and one capture (world event totals), versus zero battles and captures in the controls through their two completed turns. AB alone shows a net territorial gain in the first-turn comparison. The capture is accompanied by acquisition of territory, population, capacity and inventory, not evidence of organic demographic growth or net world production caused solely by conquest. The summary records world populationLost=0; ownership transfers are not deaths. Inventory and population gains are focal aggregates, not a per-order causal decomposition. The military cost and possible exposure to retaliation matter: fleet strength is lower than the initial state and three units below the other policies' first-turn fleet strength.

### Institutional decisions actually executed by AB

| Role | First-turn order |
|---|---|
| Ruler | mandate |
| Industry | expand |
| Military | attack |
| Civic | relief |
| Intelligence | recon |
| Commerce | route |

These are actual committed orders, not hypothetical selected labels in an offline examination. The focal seat retains one capital, capital population 30, capital food minimum 7, capital energy minimum 10, one active project and one active route. Capital food final 7; no blockade turn, no incumbent change, tenure 1. World totals include 81 production, 3 shipments (3 route shipments), 4 recruits, 1 battle, 1 capture, 3 reconnaissance events, 3 relief events, zero shortages, zero attrition, zero invalid actions, zero recorded population loss, zero agreements, zero overthrows. World metrics include both opponents and cannot all be attributed to AB. The six institutional orders demonstrate functioning closed-loop participation; they do not by themselves demonstrate an explicit shared multi-actor plan or causal synergy between roles. `selectedPlans=0` and `committedActions=0` are legacy planning counters, not absence of legal action commits; `actionsComplete` is the actual checkpointed world progress.

### Interpretation

The significant new witness is a learned numerical policy exercising military power to acquire productive assets in a running universe. Earlier isolated decision examinations did not establish that such behavior would occur endogenously. The exact forecast utility, mobilization and Wide policies took different approaches, notably recruitment rather than conquest; Wide achieved greater immediate legitimacy and eliminated unrest. AB's new assets may supply additional resources, capacity and subsequent options, but the same action leaves it militarily weaker. We must test whether it exploits the assets, defends them, restores fleet capacity, feeds the acquired population and avoids diplomatic or military reversals. A single successful conquest is neither a proof of strategic understanding nor evidence of durable victory. Do not infer a conscious intention to conquer, knowledge of enemy intentions, or a precomputed institutional plan from the action alone.

## 6. Exact progress at the checkpoint

| Policy | Status | Completed turns | Committed world actions | Model calls (committed) |
|---|---|---:|---:|---:|
| exact | COMPLETE | 2 | 36 | 0 |
| mobilization | COMPLETE | 2 | 36 | 0 |
| random | COMPLETE | 2 | 36 | 0 |
| A | COMPLETE | 2 | 36 | 111 |
| AB | BUDGET_PAUSE | 1 | 20 | 279 |

AB used 247 forwards through its first complete turn; two additional world actions were committed in the second turn before the next full legal set required 12 calls. Across the invocation 390 of 400 new calls were spent; 10 remained. This is an expected budget boundary, not a model or game failure. There are 164 committed world actions so far, with 16 remaining in AB's second turn. The completed-turn snapshot excludes the two new actions' partial-turn effects. The `modelCalls` fields for AB at the world and completed-turn levels refer to different scopes (279 vs 247). Do not infer game cost per decision from those scopes without accounting for all opponents, exact prompt deduplication and complete candidate sets. A took 16.749 reported decision seconds across two turns; AB took 21.157 seconds through one turn. These are not matched wall-clock or pure inference measurements.

Resume with the identical GS04 invocation in the existing `GS04-playability-01` root, including `--turns 2 --max-new-calls 400 --stage run` and the same lineage arguments from the GS04 specification/run. Do not delete or restart the root. After all five worlds complete two turns, read `summary-report.json`. Preserve plan, initial state, detailed action and tick checkpoints, reports and component score evidence. The patch adds only this document and does not change the running code, active checkpoint, or runtime reports.

## 7. What must be learned before further training

First complete the matched two-turn pilot. Then extend the same sealed campaigns to six turns, and to fifteen if justified. Keep the per-invocation budget bounded and preserve complete legal sets. Do not tune policy mid-campaign or choose a new architecture on the basis of one favorable move. Compare matched completed turns across all five worlds. Track territory retention as well as acquisition; fleet recovery and attrition; capital survival and food/energy minima; population transfers versus losses; capacity and completed projects; technology; legitimacy, unrest, agreements and trade; action validity, complete candidate coverage and inference cost. Inspect the actual action receipts to link expansion, supply, intelligence and defense decisions to subsequent outcomes rather than assuming institutional cooperation from aggregate metrics.

If AB survives and develops, run new seeds and rotate seats against matched opponents before claiming generalizable strategic advantage. If AB loses its new assets or encounters avoidable failure, reconstruct the actual decision, available observations, hypothetical consequences, candidate rankings and subsequent lawful transitions. Separate a defective forecast from a defective numerical readout, a poorly specified objective, a tie, or failure of multi-institution coordination. Use that diagnosis to design the next small training experiment (GS03P7 or a narrower alternative). Do not change game laws to compensate for AI weakness.

The larger SC08 goals remain: autonomous unfamiliar-universe participation, independent strategic development, competition, eventual controlled affix transformations and experiential coupling, and human command/return. This first-turn result is a concrete gameplay witness in that program, not completion of those goals.
