# SC14A — Industrial sustainability diagnosis

## Scope and evidence

Matched SC13A and SC13B Current campaigns, seed 62027017, 12 turns, three civilizations, 18 systems. The archived checkpoint chains and all 29 local runtime source hashes match. No gameplay policy, mathematics, model, game law or historical runner is changed by this diagnostic. `runtime/reports/space-captain-sc08b/SC14A-recorded-audit-62027017/` contains the source archive SHA-256 identifiers, summary and all 578 industrial energy alternatives.

| Recorded energy delivery | Mathematical | Hybrid |
|---|---:|---:|
| Legal recurring routes | 180 | 180 |
| Recurring routes improving recipient robust mean runway over wait | 115 | 106 |
| Recurring routes improving mean local nominal coverage | 0 | 1 |
| Recurring routes exceeding preliminary wait score | 9 | 10 |
| Recurring routes nominated | 16 | 14 |
| Recurring routes eligible | 13 | 14 |
| Eligible recurring routes comparable to eligible wait | 11 | 12 |
| Comparable recurring routes mathematically preferred to wait | 0 | 0 |
| Recurring routes selected | 0 | 0 |
| Legal one-time deliveries | 107 | 111 |
| One-time deliveries selected | 1 | 1 |

Runway means the worst hypothesis's average recipient energy runway across four forecast ticks, not realized operational uptime. The coverage count refers to the aggregate local coverage component, not necessarily the recipient. The missing comparisons are positions at which wait was dominance-ineligible. Legal alternatives are historical occurrences, not independent experiments.

## Confirmed representation limitation

In `tools/sc13a_expanded_trade.js:14–34`, `flow()` initializes donor surplus from own nominal production minus own demand. The allocation routine uses donor surplus and donor energy surplus, caps incoming supply at the recipient's immediate nominal deficit, and never credits the recipient's incoming supply to its forwarding surplus. Consequently a nonproducing relay cannot receive positive recurring onward-flow credit even if it has incoming routes and stock. This applies to all goods, not just energy. The six flow components contribute 15% of V3 potential; the omission does not prove that all other capabilities or forecasts ignore stock-based delivery. The test evaluates the actual source function in an isolated synthetic topology and distinguishes a direct delivery from two-hop delivery.

Each SC13 reactor has lanes to its mine, farm and capital but no direct industrial lane. Both campaigns install all nine reactor-to-neighbor energy routes, but no downstream industrial energy routes. The existing planner's explicit game-law ticks may still represent finite-stock transfers and actual recurring route execution. The proxy is not itself the physical law. Positive stock/runway effects and the nearly absent aggregate recurring-coverage effects are consistent with the representation limitation. No conclusion about the feasibility of continuous multi-hop supply or the contribution to overall shortages follows from this alone.

## Targeted live diagnostics

`tools/nanojev_sc14a_industrial_diagnostic.py` reopens both source archives, checks payload/state/memory chains and matching source hashes, and produces the recorded audit without requiring a model or lab. With `--live` it checks the actual laboratory source hashes and runs four selected positions: mathematical steps 78/90 and hybrid steps 60/90. These are deliberately selected historical diagnostic examples, not a representative random sample. Each compares a previously omitted downstream route and its corresponding shipment. The probe exposes the exact hash-pinned SC13A private trace function in a separate Node diagnostic module, preserving all historical source files. It recomputes the recorded selected and wait forecasts and refuses drift, then augments the historical finalist sets individually and reapplies existing dominance and mathematical composition. Omitted candidates have no recorded neural readout; augmented comparisons are explicitly mathematical only.

For each of the four positions, a separate actual-state game-law probe compares wait, one shipment, one downstream route, and a network of reactor→farm→fabricator and reactor→capital→shipyard, installing missing legal routes at subsequent commerce decisions. All other future orders wait. Illegal requested orders are recorded explicitly, not forced; physical branches check invariants each tick. Per-tick inventories, nominal energy demand, credits, actual world metrics/ledger, active routes and the unchanged flow proxy are recorded. These are fixed-policy interventions, not autonomous campaigns or promises of sustainable supply; they do not exhaust the set of feasible networks. The laboratory is absent from the supplied snapshot, so the live probes have not been executed here. The offline archive tests, synthetic flow test and JS syntax test passed (5 tests).

Only after the live evidence establishes what the law actually permits should we modify the flow representation or continuation selection. Preserve existing route budgets, shared lane capacities, consumption, costs, donor reserves, blockade and legal-order authority. Avoid special-case industrial rewards or arbitrary resource creation.
