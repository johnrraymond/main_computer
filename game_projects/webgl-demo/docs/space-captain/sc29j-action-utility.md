# SC29J — Action utility and strategic coherence

## Objective

Audit every recorded decision before tuning the intelligence. Establish whether locally ranked decisions preserve future capabilities. Keep the SC29I native engine, fog, player authority and existing MCEL replay unchanged. No neural calls or production admission.

## Baseline

Seed 62028417, 64 clocks, 192 captain decisions (104 committed commands), 288 institutional decisions, 472 transitions. The supplied archive has matching initial/final digests and a contiguous receipt chain, with every committed decision aligned. Archive validation is not equivalent to live native replay.

Recorded evidence: 181 institutional records have no ranked feasible non-wait candidate; 34 selections differ from the ranking, including 11 selected actions absent from the ranking and forecast table; 10 captain journeys waive return reserve; one selected action forecasts exhaustion of energy relative to wait and lower fleet, and one wait rejects a feasible food and survival gain. These are diagnostic flags, not proofs of irrationality. In particular the native legal action list can contain actions not admitted to the mathematical ranking. Preserve the distinction between legal, forecastable, mathematically feasible and policy-selected actions.

## Stage J1 — Native matched decision forks

Use the existing resident Native transport. Refuse source hash mismatch rather than modifying old source or falling back to a different engine. Re-execute the complete historical journal, comparing every receipt and final state. Capture exact predecision states for selected diagnostic cases. Never change the original journal.

Compare the committed action, wait/no command, the recorded ranked winner where feasible, and recorded feasible alternatives maximizing individual survival/food/energy/fleet forecasts. Deduplicate arms. The diagnostic default samples the earliest instance per flag and polity; explicit journal indices are supported. All decision records are retained, including idle captain records in their own ledger. Current control cases include clock 16 Union energy route (journal index 111, zero based), clock 24 Union food shipment rejection (169), and clock 17 Union emergency travel (130). The default also includes the earliest selection override per polity where distinct. No new strategic actions are chosen after the intervention: all subsequent institutional turns wait, clocks and native existing activities/orders/routes advance normally. Native rules, not a second simulator, generate trajectories. This is a matched conditional branch, **not** the SC29I economic forecast function or an adaptive campaign. A travel-only branch cannot value subsequent survey, colonization or resupply decisions.

At horizons 4, 8, 16 and 32 clocks, report home and colonial resource distribution, owned population including expedition passengers, fleet, capacity, captain fuel/activity, counts of populated systems with empty stocks and aggregate owned food/energy. Retain every trajectory and branch receipt. Compare raw endpoint deltas against the selected action; do not collapse incomparable outcomes into a new arbitrary objective. Native state used for retrospective measurement is not made available to the live intelligence.

## Stage J2 — Model correction (not implemented in this additive patch)

Use J1 evidence to isolate ranking, forecast, candidate-generation and override defects. Bind scarcity to location, consumption and access to logistics; evaluate future action-set viability, not inventory alone. Treat emergency movement as a contingent mission with a reachable resupply or a justified information-acquisition objective. Report the actual override authority and reason from its implementation, not inferred from action differences. Expand feasible institutional alternatives only after identifying missing operands/mechanics. Do not mandate reactor-first or penalize waiting indiscriminately.

## Stage J3 — Closed-loop campaign and experimental design (not implemented here)

Require the exact SC29I decision implementation and native economy source. Establish matched seeds and controls for current policy and each intervention; preserve shared initial state and evaluate all three civilizations. Screen forecast horizon, resource optionality valuation, reserve policy, coordinated allocation and feasibility separately before combinations. Use independent seeds for confirmation and compare survival, strategic power trajectory, logistical accessibility, captain mission continuity and resource costs; maintain no production/early-intelligence admission until qualification. Do not alter the earlier L27 faculty allocation or represent conditional J1 forks as Taguchi gameplay qualification. MCEL inspector integration follows the stable audit schema; no duplicate visual game.

## Run

From the repository root, with the existing SC29I action archive in Downloads:

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_action_audit --source "$env:USERPROFILE\Downloads\SC29I-action-audit.zip"
```

Optional `--audit-only` requires no native engine. `--case-index 111 169 130` selects the three central cases; `--horizons 4 8 16 32` is the default. Use `--source` with a fresh matching run's native directory to investigate other seeds. The default is a diagnostic sample, not an estimate of campaign performance. Outputs are under `runtime/reports/space-captain/SC29J-action-utility`; the report status distinguishes archive audit from completed forks. The native source gate intentionally blocks mismatches. Local qualification: nine Python tests including a protocol fixture, plus successful full supplied-archive audit. Exact SC29I native implementation was absent from supplied repository snapshots, so live native forks were not executed in the patch environment. No existing file is replaced.
