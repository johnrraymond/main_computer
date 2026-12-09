# GS04B3A — Logistics and sustainability audit

## Motivation and evidence

GS04B3 completed four matched six-turn campaigns, 432 actions and 4,223 backbone calls. The frozen learned forecast coordinator was applied to 24 industry/military decisions and changed AB's preferred action in 16. The parent plan is `24ae5d28149bef85b705e08d4bccbcc9e811d5bf5c202536c38fa50932770123`. The results do not support general strategic superiority. Both policy families suffered capital resource exhaustion.

The supplied six-turn summary gives these end-state values (seat zero only):

| World | Total food | Capital food | Total energy | Capital energy | Initial capital population | Final capital population |
|---|---:|---:|---:|---:|---:|---:|
| 62027011 AB | 38 | 0 | 171 | 0 | 30 | 26 |
| 62027011 learned forecast | 34 | 1 | 121 | 0 | 30 | 26 |
| 62027012 AB | 15 | 0 | 120 | 0 | 30 | 27 |
| 62027012 learned forecast | 17 | 0 | 116 | 0 | 30 | 27 |

All four retained their capital and four systems. The summed capital population decline is fourteen across four independent campaign executions, not fourteen losses within one universe. Their aggregate stocks are not fungible across systems. The retained `lab.js` applies route transfers before local production, fleet maintenance, capital food consumption and project progression. A capital lacking two food after production loses population if any remains. Civic relief spends three food at its selected site; industry expansion spends local energy and parts; recruitment spends local energy and equipment. These are verified mechanisms, not an attribution of the observed failures to particular actions. Route existence alone does not imply adequate delivery.

The original planning vector is not devoid of logistics: its economic component is `clamp(5*effectiveCapacity + .3*actorCredits - .25*sum(localNeeds))`. Needs are computed per system/good, including production demand, energy reserve and capital food reserve. Its military component accounts for energy-supported fleet strength. Its civic component includes aggregate population and unrest. The open question is whether these representations and their integration make the binding local constraints sufficiently important in actual decisions. We do not change the objective in this audit.

## Protocol

Read only the precise completed GS04B3 run and the GS04B law-source plan. Validate plan and law identities, matched starts, all sealed checkpoint chains, action records, legal sets, actual source reports and final local metrics. Do not construct a writable campaign world. The JavaScript diagnostic must reproduce each of the 432 archived action states and 24 tick states with the retained law. Every focal decision is examined: four worlds × six turns × six institutions = 144 positions. No action pruning and no neural calls. Every previously applied forecast and frozen coordinator score vector must reproduce the archived receipt (24 positions). The output is separate from all source reports.

For every legal root candidate use three distinct comparisons:

1. **Matched actual suffix.** Replace just the focal order, execute the rest of that turn's recorded orders, then tick. If a later recorded order is no longer legal, mark `SUFFIX_ILLEGAL` with the actor and key; do not substitute a new action. The originally selected order must reproduce the recorded outcome. An alternative with more original-capital population or better componentwise food/energy reserves, with original capital ownership and no lower endpoint territory, is a *conditional opportunity*. Preserve military, resource and utility tradeoffs. These are not a new strategic utility or policy.
2. **Exact authored continuation.** From the real pre-decision state, execute each root candidate and replay the original GS04B institutional/mobilization continuations. Sample after one and four ticks. This privileged retrospective branch is not the actual future, and its later orders are not the actual suffix.
3. **Observation-only forecast.** Use the original GS04B1 two hypotheses and authored continuation. Measure both the existing score vector and local endpoints, with the same one/four-tick checkpoints. Retain missing or failed hypothetical candidates explicitly. Recompute the historical applied advice and coordinator and fail closed on drift. For roles without applied GS04B1 advice, these are newly reconstructed diagnostics, not the exact forecast inputs of the AB neural prompts.

The stored AB and executed decision scores permit identification of lower-ranked or tied logistical alternatives. The exact and hypothetical endpoint comparisons distinguish: no single-order opportunity under the recorded suffix; forecast limitations (same authored continuation differs between hypothetical and real initial states); objective tradeoffs (local improvement does not imply higher economic or general utility); and decision selection despite forecast-supported alternatives. A blocked suffix is not evidence that an alternative cannot help. An endpoint benefit may involve a tradeoff; read the full candidate details. Multiple positions in one turn are correlated; never add the alternative gains as if all could be realized simultaneously. This diagnostic does not prove that changing one action would produce the same subsequent campaign.

## Outputs and operation

`summary-report.json`: completed rounds, counts by institution/world, local before/after tick trajectories, action changes to capital stocks, routes before tick, and opportunity keys. The `populationAlternativeDiagnosticsTick1` and `authoredFourTickPopulationAlternativeDiagnostics` counters distinguish comparative endpoint availability, population preference, economic preference and overall utility preference. `opportunity-details.json`: every beneficial alternative's score differences, endpoint tradeoffs, forecast and exact utility/domain deltas, blocked suffixes and unavailable forecast keys. `rounds/*.json`: sealed full legal-candidate replays, actual focal observations, all actual action-local stock changes, route records and pre/post tick state snapshots. A tick net stock change is not a gross shipment count. Local capital losses are measured separately from world counters, which include opponents.

The runner uses zero additional backbone calls. `--max-turns` limits newly audited complete turns per invocation (default 24); rerun the same command to continue. It validates immutable output bindings before reusing any completed round. Do not advance the source campaigns during the audit. Exact report identity is pinned to this six-turn parent; extending the source would require another explicitly scoped audit.

Run from `nanojev`:

```powershell
$base = "$env:USERPROFILE\main_computer\runtime\reports\space-captain-sc08b"
& $py -u -m tools.nanojev_sc08b_gs04b3a `
    --gs04b3 "$base\GS04B3-learned-forecast-gameplay-01" `
    --gs04b "$base\GS04B-focused-advisors-01" `
    --root "$base\GS04B3A-logistics-audit-01"
Get-Content -Raw "$base\GS04B3A-logistics-audit-01\summary-report.json"
```

## Verification boundary

Local tests exercise the exported lab on a controlled shortage fixture (food shipment prevents the otherwise observed population loss), all-legal replay, illegal suffix detection, archive tamper refusal, forecast/coordinator parity, and the retained advisor/campaign regression suite. The supplied summary contains no full action-state checkpoint chain; the actual GS04B3 audit must run against the original reports on the user's machine. The audit is retrospective, not independent qualification, not a strategy change, and not survival or production admission.
