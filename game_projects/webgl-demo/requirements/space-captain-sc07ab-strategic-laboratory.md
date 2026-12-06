# SC07A / SC07B — Strategic Laboratory and Institutional Authority

## Scope and acceptance law

The SC06 galaxy and SC02–SC05 campaign remain unchanged. This is a separate, bounded experimental world, not a replacement for the live game's authority or a new AI17 training run. SC07A and B establish a material and political problem space for the component-level intelligence bakeoff in SC07C and D.

Mechanics are not qualified for production solely because they execute. Every strategic mechanic must expose a legal action space, an actor-specific observation boundary, explicit preconditions and costs, a transition that can be used for hypothetical projection, observable outcomes, independently testable consequences, and a credible experimental examination. A constructive witness demonstrates viability under its stated circumstances; competitive discovery, robustness against adaptive opposition, and human gameplay are separate acceptance gates. No mechanic is promoted by forcing the AI to use it or by awarding arbitrary diversity points.

## Authority and material law

`galaxy/laboratory/lab.js` owns all experimental changes. `actions(state,actor)` enumerates role-specific legal attempts, including attempts whose outcomes depend on hidden opponent information. `execute` checks the same list and rejects illegal orders before mutation. Each actor gets at most one order per turn. `tick` advances shared routes, production, maintenance, projects, political consequences and time. `observation` masks foreign stocks, forces, damage, population and projects, and foreign actor treasuries; territory, system kinds/capacity, links, pacts, blockade status and lane utilization are assumed public in this prototype. Own polity information is shared to a limited extent. Reconnaissance reports record their observation time and verification status. They may be stale. Trade offers are visible only to their two counterparties. No legal action depends on the private wallet or actual fleet strength of an opponent. The current observation boundary is a first prototype, not a security boundary against an operator with access to the JS process.

`project(hypothesis,actor,order,turns)` clones its supplied hypothetical world, executes the same transition and advances the same economy. It is a full-state deterministic projection primitive, not an intelligence provider: a future planner must construct hypotheses from observations without passing live secret truth to this API. The current autonomous controls consume observations and their legal action list only; they do not call full-state projection. `objective` exposes a vector of actor-specific outcomes rather than a single civilization score.

36 systems are distributed among six polities; each has six institution roles. Three-dimensional positions and physical routes are persistent within a run. Fixed site types establish differentiated production. The lab deliberately uses a simple connected ring of industrial groups, not the 10,000-system SC06 galaxy. Location IDs here are local experimental IDs, not SC06 system IDs.

| Site | Per productive capacity per tick inputs | Outputs |
|---|---|---|
| Mine | 1 energy | 4 ore |
| Reactor | None | 20 energy |
| Farm | 1 energy | 4 food |
| Fabricator | 2 ore, 2 energy | 3 parts |
| Shipyard | 2 parts, 2 energy | 2 equipment |
| Capital | 1 food, 1 energy | Public service (no material goods) |

Production consumes inputs and halts when they are absent. Damage reduces productive capacity. Expansion costs 8 credits, 2 parts and 2 energy up front plus energy each of three supplied ticks. Repair costs 4 credits and 2 parts; reduces damage by 2. Recruiting costs 3 credits, 2 equipment and 2 energy for 2 force units; a fleet requires ceil(force/4) energy per tick or loses a force unit. A capital additionally consumes 2 food per tick if available, else unrest, legitimacy loss and population loss occur. The resource ledger records declared production and consumption; shipments transfer quantities without creating them. Credits are separately conserved against declared source/sink entries. Industrial income and taxation are stylized external credit issuance, not a closed monetary system.

Manual shipments move four goods with one energy consumed for transport. Each physical lane carries at most eight goods per tick across both directions and both manual and automatic shipments. Persistent internal routes cost two credits to establish; each tick they transfer at most four units subject to stock reserves, destination demand, ownership, energy, lane capacity and blockade. Routes run before production, with rotated arbitration; a newly produced unit is available on a subsequent tick. Routes can be cancelled; ownership change or blockade interrupts them. International shipments require a pact and a separate offer and acceptance by the recipient's commerce actor. Acceptance transfers cargo and five credits only if the original offer is still feasible; a failed delivery is an event, not an illegal hidden-information action. Treaty expiry and breakage remove the relevant legal access. There is no universal price-setting market yet.

Military authority can move, escort, raid, recruit or attack within adjacent topology. Transport and combat consume material resources; captured systems change ownership and cancel existing projects. Combat is a bounded, deterministic abstraction, not a tactical combat implementation. Reconnaissance and decoys are stylized; one repeated observation of the same target within two turns verifies it. No autonomous adversary modeling or counterintelligence learning is claimed.

## Institutional authority

| Role | Own objective vector | Authority |
|---|---|---|
| Ruler | Incumbent survival, support, legitimacy | Research, reform, pacts, grants, mandates |
| Industry | Capacity, damage, own credits | Expand, repair |
| Military | Territory, force, fuel | Recruit, move, escort, raid, attack |
| Civic | Unrest, food, legitimacy | Relief |
| Intelligence | Verified observations | Recon, decoy |
| Commerce | Credits, inventory | Ship, routes, trade offers/acceptance |

Independent treasury, loyalty, action budget and legal authority belong to each institution. A mandate requests an institution-specific task. It can be accepted, refused, fulfilled or expire. An accepted expansion is fulfilled only after the physical project completes; insufficient inputs can cause the deadline to lapse. The simple independent control compares a mandate's task priority with the best alternative and loyalty; the mobilization control adds command pressure. Accepting an order does not transfer direct authority to the ruler. Ruler grants transfer actual credits and influence loyalty. Reform improves legitimacy/unrest and civic loyalty while reducing military loyalty. High unrest degrades coalition support. If fewer than three of five non-ruler institutions remain supportive and legitimacy is below 45, the incumbent is removed, tenure resets, and the office passes to a successor. The original incumbent's removal is recorded in the event log. The office ID persists: personal biographies, succession factions and individualized successor objectives remain future work. Institutional control currently uses explicit bounded heuristics, not trained intelligence or autonomous internal political campaigns.

## Constructive examinations

All scenarios use the same world transition laws. `exams.js` owns only initial conditions, fixed challenge policy, reference action schedules and outcome predicates. Each witness must pass, and the no-intervention counterfactual must fail. Some solutions differ by routing or timing, not by fundamentally different doctrine. This is a calibrated feasibility test, not proof of difficulty or optimality. The fixed hostile response in defense and technology examinations is deliberately limited. Coalition partners accept the reference offers explicitly. Seeds vary positions and starting inventories; independent structural scenario generation remains future work.

| Examination | A | B | Outcome |
|---|---|---|---|
| Industrial bottleneck | Local substitute stock | Capital redistribution | Parts inventory recovers |
| Economic blockade | Escort blocked route | Alternative supply sources | Capital food and unrest |
| Asymmetric defense | Nonaggression pact | Concentrate and reinforce | Capital held and force retained |
| Industrial mobilization | Persistent fabricator route | Reserve inventory | Equipment and force at shipyard |
| Regime survival | Coalition grants/relief | Reform/relief | Original leader and support retained |
| Palace intrigue | Accept and fulfill expansion | Refuse and repair | Actual commitment/outcome |
| Coalition formation | Eastern coalition | Western coalition | Two pacts and completed consensual trade |
| Strategic deception | Rapid corroboration | Delayed observation | Verified fleet report |
| Technological surprise | Research and concentration | Diplomacy | Territory and technology or pact |
| Strategic overstretch | Manual fuel supply | Persistent logistics | Sustainable force threshold |
| Postwar recovery | Repair network | Expand/repair | Effective productive capacity |
| Civilization competition | Industrial investment/eastern pact | Reform/western pact | Joint capability/legitimacy/pact |

## Execution and artifacts

Apply with the repository's `new_patch.py`, from the main_computer root. Run `node game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/smoke.js` or the Python acceptance wrapper from nanojev: `python -m tools.nanojev_sc07ab_laboratory_acceptance`. The wrapper executes the smoke and calibration plus autonomous campaign controls, and writes a consolidated JSON report, per-stage logs and campaign traces under `runtime/reports/space-captain-sc07ab/<run-id>`. On failure, it prints the exact failed stage/exit, expected and observed values where available, stack and paths. Optional `--with-regressions` invokes retained SC02–SC06 tests; `--browser` invokes Playwright, with `--embedded-browser` available for environments that forbid direct file navigation. No AI17 checkpoint or training is needed. The interactive `index.html` is a developer-facing laboratory and allows manual orders, delegation, observed-state inspection, rotation/tilt, and reference replay. The reference replay is not a scored interactive campaign. Changing polity exposes that polity's perspective by design; observer mode reveals aggregate events.

## Local acceptance and next gate

Local final verification: 131 smoke assertions; 1,152 calibration runs (12 exams x 32 seeds x 3 arms), 768/768 witness successes, 384/384 no-intervention failures; 24 autonomous 32-turn campaigns (8 seeds x 3 policy seat rotations) and 27,648 institutional decisions. Ledger checks passed after each tick. The controls produced 12,261 automatic route shipments, 729 completed projects, 963 mandate refusals, 432 accepted mandates, 115 battles, 55 captures and 240 pacts. No invalid orders were reported. International trade, raids, deceptions and leadership removal were exercised in constructive scenarios or smoke tests, but the autonomous control campaigns produced none of these events. This is a meaningful shortcoming, not a passing competence result. The controls produced 14,678 shortage events and 1,036 population losses. Neither the balance of the economy nor the intelligence is qualified yet. SC02 and SC03 retained regression tests passed; the SC04 regression run was interrupted by the container execution timeout before completion, so SC04–SC06 retained regressions are not recertified in this patch. Browser interaction passed 15 checks with embedded sources; direct file navigation was blocked by the local container's browser policy.

Next: SC07C/D should develop observation-derived hypotheses, longer persistent plans, independent goal and candidate generation, evaluation under uncertainty, negotiated trade and coordinated institutions. Compare against these control policies on held-out structural scenarios and adaptive opposing policies, with per-objective results, causal failures, diversity and resource budgets. Preserve the existing SC06 benchmark as an independent retained control. Do not expand to 10,000-system simulation or declare a winner before these gates.
