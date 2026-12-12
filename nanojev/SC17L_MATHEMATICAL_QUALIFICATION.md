# SC17L — Final bounded mathematical qualification

Status: `BOUNDED_QUALIFICATION_PASS_PRODUCTION_ADMISSION_WITHHELD`. Date: 2026-12-10 (operator local date).

Subsequent admission: [SC18](SC18_PRODUCTION_MATHEMATICAL_INTELLIGENCE.md) admits the bounded security-tier application only. This file records the historical SC17L candidate and its original qualification status.

## Authority and changes

This tranche preserves the native game laws, SC14B planner, original 75/25 composition and historical runners. `tools/nanojev_sc17l_synthesis.py` is a separate experimental campaign entry point; the ordinary Space Captain launcher is not modified. SC17K is retained for historical reproduction. SC17L tests coalition direct hostile responses, including legal treaty rupture, in addition to independent rival staging. The best security tier is established before recomputing ordinary nondominance. The 0.4 relative capability term is retained. Only military selection and one additional candidate reconnaissance nomination may affect decisions. Intent and economic reports remain advisory. No neural calls.

## Autonomous outcome ledger

| Scenario | Mode | Continuous capital | Final territory | Population | Fleet | Effective capacity | Credits | Inventory |
|---|---|---|---:|---:|---:|---:|---:|---:|
| directed | baseline | Yes | 5 | 70 | 12 | 7 | 118 | 375 |
| directed | synthesis | Yes | 6 | 78 | 10 | 8 | 127 | 414 |
| peace | baseline | Yes | 6 | 80 | 23 | 10 | 120 | 454 |
| peace | synthesis | Yes | 6 | 80 | 23 | 10 | 126 | 455 |
| switch | baseline | No | 5 | 70 | 10 | 8 | 106 | 370 |
| switch | synthesis | Yes | 5 | 70 | 17 | 8 | 95 | 325 |

All runs lasted eight turns with the same start and scripted opponent policies within each matched pair. Directed seed 62027160; peace seed 62027161; forced treaty rupture seed 62027162 (available rival breach at or after turn 2). The directed synthesis preserves territory but loses two inhabitants to food shortages, has two fewer fleet units and nine fewer units of food inventory (58 versus 67); both have capital energy 0 at turn 8. The betrayal synthesis holds the original capital continuously while baseline loses it at turn 5 and recaptures it at turn 6; final territory and population tie, with more fleet but lower aggregate inventory and credits. Peaceful totals are comparable but actions and resource composition differ. Global shortages/attrition include rivals; they are not subject-only measures. No claim of unconditional strategic superiority.

## Coalition and precedence

Six fixtures (three seeds 62027163–65, with and without pacts) have two rival eight-unit fleets and a five-unit capital fleet. Individual attacks do not capture the capital, but the sequential attacks capture it. Recruiting two additional fleet units protects the capital against the tested coalition direct branches. All six full planner selections reinforce the capital; four differ from the ordinary preference. This is a controlled native execution, not a demonstration of coalition learning or exhaustive joint staging. The ordinary dominance computation is always performed over the best security-tier finalists; the six campaigns had no globally dominated finalist restored solely by this change.

## Counts

| Check | Count |
|---|---:|
| campaigns | 6 |
| orders | 864 |
| ticks | 48 |
| replayTransitions | 912 |
| fullPlannerDecisions | 288 |
| securityDecisions | 24 |
| securityForecastOrders | 199,296 |
| securityForecastTicks | 5,663 |
| coalitionFixtures | 6 |
| coalitionFullPlannerChecks | 6 |
| coalitionPlannerOverrides | 4 |
| coalitionForecastOrders | 2,385 |
| economicReplays | 48 |
| reconNominations | 2 |
| reconSelected | 0 |
| jointUnresolved | 19 |
| independentUnresolved | 6 |

Four native law fingerprints match SC17K. The runner replayed all receipts, tick hashes and final states; a separate replay additionally checked every original-capital ownership change and economic snapshot. Do not add the two replay counts as independent campaigns.

## Reproduction

Use the regular game and NanoJev exports dated 20261210-110737 and the SC17L candidate source. From `nanojev`, with existing Python dependencies and Node available, the following reproduce one matched pair (new output roots required):

```powershell
python -u -m tools.nanojev_sc17l_synthesis --root ../runtime/reports/space-captain-sc08b/SC17L-directed-baseline --seed 62027160 --scenario directed --mode baseline --turns 8
python -u -m tools.nanojev_sc17l_synthesis --root ../runtime/reports/space-captain-sc08b/SC17L-directed-synthesis --seed 62027160 --scenario directed --mode synthesis --turns 8
node tools/sc17l_coalition_check.js
```

For the other pairs use the seeds above, `--scenario peace` or `--scenario switch`, and `--force-break` on both switch arms. `node tools/sc17l_planner_check.js` emits complete planner fixture data. `node tools/sc17l_replay.js <evidence-directory>` verifies the six named campaign directories. `python tools/sc17l_summarize.py <evidence-directory>` summarizes the completed evidence; the `planner_results.json` is derived by applying the existing `decision()` to the fixture plan data. The supplied evidence archive already contains all results. No local campaign is required to apply the documentation patch.

## Disposition

Retain active experimental security precedence, independent staging, direct coalition response, treaty rupture and relative valuation. Recon nomination is still experimental: two nomination positions, neither selected. Intent and economic observation remain advisory. No dependency-sensitive score is admitted. The 12-unit unobserved prior, stale-report +2 per turn, and technology-3 assumption are sensitivity settings, not physical bounds. 19 of 24 military decisions have at least one joint loss witness for the chosen action (all best-tier alternatives lose under that modeled envelope), six have an independent loss witness. These are unresolved modeled threats, not actual defeats or safety certificates. Other institutions wait in the security forecast, and joint staging and more distant responses are not exhaustive. Long-run economic security and complete acquisition-cost evaluation remain unqualified. Do not infer that production integration or universal competence has been completed.

Source evidence: `SC17L_final_mathematical_evidence.zip`; companion [classification](INTELLIGENCE_CLASSIFICATION.md), [composition](INTELLIGENCE_COMPOSITION.md), [confidence matrix](INTELLIGENCE_CONFIDENCE_MATRIX.md), [qualification](INTELLIGENCE_QUALIFICATION.md).
