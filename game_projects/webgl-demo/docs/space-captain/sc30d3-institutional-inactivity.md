# SC30D3 — Institutional inactivity audit

SC30D2 passed 20 seeds through 64 clocks, but industry, military and civic each waited on all 960 opportunities. SC30D3 extends the existing headless selftest to explain that pattern. It makes no change to the native mechanics, legal orders, forecast adapter, policy weights, or allocation rule. Abstention and strategic defeat remain valid outcomes.

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_game_surface `
    --selftest `
    --seeds (62028417..62028436) `
    --clocks 64
```

The same five-seed default, other selftest entry points, and SC30D2 report location remain supported. The main report now has an additive `institutionalInactivity` section for each of the three roles, both overall and within each seed. The report is refreshed after each seed. Final stdout prints the per-role rollups. A full `institutional-inactivity.json` in each seed folder preserves every audited decision and native legal non-wait alternative, with clock, actor, polity, seed, state hash, credit budget, baseline, candidate score/cost/gates/forecast endpoint where available, and selection.

## Reading the rollup

`slotReasons` are mutually exclusive per decision; `candidateCategories` count individual native legal non-wait actions, not decision slots. `gateReasons` can overlap for a candidate. `byActionKind` breaks candidate categories down by native action kind, with a separate selected count. `examples` and `candidateExamples` retain a representative observation for each slot reason and action/category pair. Full evidence is available in the per-seed files.

Candidate categories:

- `outside_forecast_scope`: native legal, but kind outside the declared SC29I local forecast admission set. This is an explicit representation boundary, not necessarily a bug.
- `admitted_missing_from_local_forecast`: admitted kind but absent from returned local forecast rows. The adapter also requires legality under a hypothesis with rival state masked. These omissions warrant examination if unexpected; absence alone does not distinguish expected masked legality from an adapter defect.
- `policy_infeasible`: an independently reconstructed gate rejects the forecast. Gate names distinguish relative population loss, overthrow, capital expansion, recruitment fleet and resource thresholds, relief unrest and food thresholds, and other declared gates. Multiple may apply.
- `nonpositive_utility`: feasible score at or below zero, which the allocator intentionally declines.
- `positive_over_budget`: feasible positive utility but unaffordable under the actor's credit budget.
- `positive_affordable`: feasible positive score within budget. A wait with such a candidate is inconsistent with the audited allocation rule and the existing selection check fails the seed.
- `ranking_missing_or_invalid`: missing score for a reference-feasible forecast; the existing ranking/score check fails the seed.

Slot reasons distinguish no native non-wait action, all actions unforecast, forecasted actions infeasible, no positive affordable utility, positive but unaffordable, active decisions, or apparent selection/ranking inconsistency. A slot can include several types of candidate; inspect the candidate counts rather than treating the slot reason as an exclusive causal account of every option.

Every audited role must cover 3 decisions per completed four-clock round on successful seeds. The existing independent score, ranking, allocation, state, receipt and replay checks remain in force. Forecast admission is independently transcribed from the existing SC29I adapter, rather than inferred from the policy's exclusion list. The audit cannot identify actions missing from the native legal enumerator itself or prove why an admitted candidate disappeared from the masked hypothesis; this would require separate native legal-generator instrumentation. It does not establish that the declared objectives are optimal.

Tests:

```powershell
python -m pytest -q game_projects/space_captain/tests/test_mcel_space_captain_inference_selftest.py game_projects/space_captain/tests/test_mcel_space_captain_institutional_inactivity.py
```
