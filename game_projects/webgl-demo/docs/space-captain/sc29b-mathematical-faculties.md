# SC29B — Mathematics-first origins faculties

## Status and scope

SC29A is the native movement authority. This additive patch introduces 24 deterministic mathematical candidates against eight typed decision contracts, an L27 **controlled operand execution**, and a bounded observation-only native navigation pilot. It changes no existing source file, no game law, no qualified SC27/SC28 mathematics, no neural configuration, and no existing scenario. No model is loaded. The full closed-loop Taguchi experiment is deliberately not admitted: SC29A lacks several mechanics and observation-derived forecast operands. Controlled mathematical execution is not evidence of superior intelligence or generalization.

## Mathematical contracts

All quantities are supplied by the caller, with declared units; no function reads native hidden state. The finite scenario space and payoffs are assumptions, not calibrated facts. Feasibility and security are hard gates; ties are stable by candidate identity. For candidate scoring, retain all supplied rows, including ineligible ones; report abstention if no evaluable choice. Unavailable probabilities are not silently replaced by live hidden truth. The controlled deck explicitly supplies a common prior for downstream models when A1 or A2 has no posterior. It is an API exercise, not a performance comparison. No single composite score is used across faculties.

| ID | Mathematical mechanism | Inputs / qualifications |
|---|---|---|
| A1 | Confirmed point or unknown | Observed value only; unknown remains unknown |
| A2 | Feasible interval and midpoint | Declared finite support, positive-prior/likelihood possibilities |
| A3 | Bayes posterior, p(h\|e) proportional to p(h)p(e\|h) | Explicit prior, likelihood, finite support |
| B1 | Minimize travel ticks | Feasible destinations and travel costs |
| B2 | Maximize estimated utility minus cost | Comparable utility and cost units |
| B3 | Maximize EVSI minus cost | Prior, signal matrix, terminal action payoffs |
| C1 | Standard survey priority | Legal survey options and time budget |
| C2 | Maximize net EVSI | Same finite hypothesis and action payoff model |
| C3 | Two-stage contingent survey optimization | Conditional independence of signals, distinct surveys, time budget; may defer |
| D1 | Minimum travel time | Known undirected graph, nonnegative fuel, positive time |
| D2 | Minimum fuel subject to time and return reserve | Same graph and budgets |
| D3 | Minimum sum of negative log edge survival | Independent edge hazards, explicit risk inputs, same budgets |
| E1 | Maximize minimum initial viability margin | Comparable normalized resource margins, security gate |
| E2 | Maximize discounted net economic flows | Declared cash/utility flow horizon and discount |
| E3 | Maximize worst discounted relative-power trajectory | Conditional response paths, security gate |
| F1 | Ordered feasible request allocation | Institution identities, resource costs, shared budget |
| F2 | Greedy ranked institutional utility allocation | Common declared aggregation weights, same budget |
| F3 | Exact joint portfolio optimization | Explicit pairwise synergies and same budget; mathematical reference for later iterative coordination, not a live negotiation protocol |
| G1 | Minimize exposure | Common security gate and declared exposure |
| G2 | Maximize posterior-weighted payoff | Explicit intent prior, likelihood and response payoffs |
| G3 | Maximize worst conditional payoff | Same eligible response hypotheses; no probability needed |
| H1 | Immediate weighted personal objective | Persistent preference weights and current outcome vector |
| H2 | Discounted multistage preference | Same weights and hypothesized path |
| H3 | Deficit-adjusted preference along hypothesized path | Explicit per-objective deficit in [0,1], urgency >=0; no observed future truth |

For EVSI, the baseline is max_a sum_h p(h) U(a,h). The informed value is sum_e p(e) max_a sum_h p(h|e) U(a,h). Their difference is EVSI. C3 conditions its second-survey decision on the first outcome and can choose not to incur another survey cost. D uses exact simple-path enumeration for the small known graph; larger graphs require a separately qualified bounded solver. E3/G3 are conditional minimax, not declarations that every modeled adversary response will occur. H3 uses w_i(1+urgency*d_i) for each path deficit. This is a candidate mechanism, not a modification of SC20A's previously qualified personal-preference adapter. Existing SC27/SC28 forecasts and security laws remain intact for established play; do not call them against incompatible origins states or silently fabricate their operands.

## Native pilot

The actual native pilot uses B1, C1 and either D1 or D2. All three captains receive only their own `captain-view`. An idle captain surveys a visited unsurveyed system, otherwise ranks reachable unsurveyed known destinations, reserves enough known-route fuel for a return to its home, and submits only the first legal travel leg. If no return-safe destination is available, return and refuel, or defer. Native time, conservation and discovery remain authoritative. D1/D2 are equivalent on current routes because ticks equal fuel; no comparative advantage claimed. The institutional clock still uses SC29A's mechanics-only wait control. Neither settlement nor first-contact intelligence is activated. The source is additive; no human MCEL origins surface is introduced.

## Qualification boundary

`--models` evaluates all eight contracts in each of the 27 predeclared rows (216 calls), with controlled fixtures. `--pilot` exercises actual movement and verifies every committed receipt via native replay. `--screen` refuses full gameplay screening and lists absent inputs. No ranking, independent confirmation, training or production admission follows from these commands. The next step is to extend native survey, settlement, coordination and encounter law, then supply observation-derived operands and compare each candidate against matched controls. Preserve the current fixed L27 allocation and the established scenario unchanged.

Commands from repository root:

```powershell
python -m pytest -q --confcutdir=game_projects/space_captain/tests game_projects/space_captain/tests/test_mcel_space_captain_origins_math.py game_projects/space_captain/tests/test_mcel_space_captain_origins.py
python -u -m game_projects.space_captain.tools.mcel_space_captain_origins_math --models
python -u -m game_projects.space_captain.tools.mcel_space_captain_origins_math --pilot --clocks 16
python -u -m game_projects.space_captain.tools.mcel_space_captain_origins_math --pilot --clocks 16 --navigation 2
```

Reports are under `runtime/reports/space-captain/SC29B-mathematics`. `--screen` returns nonzero until the required native operands exist. Source hashes and complete pilot decision/transition evidence are persisted. Container checks: 49 tests (40 new, 9 original), including all 24 reference cases and all 27 controlled configurations, two route variants and exact native replay on the SC29A seed. Windows acceptance not executed in the container.
