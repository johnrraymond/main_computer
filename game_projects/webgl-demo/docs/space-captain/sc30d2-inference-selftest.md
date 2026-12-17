# SC30D2 — Early-game mathematical inference selftest

This is an acceptance-only diagnostic for obvious implementation breakdowns in the SC29I mathematical player. It is not a game balance, victory, survival or learned-intelligence qualification. No policy or game-law changes are made.

Run from the Main Computer repository:

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_game_surface --selftest
```

Equivalent headless entry points:

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_origins_smoke --selftest
python -u -m game_projects.space_captain.tools.mcel_space_captain_inference_selftest --seeds 62028417 62028418 62028419 62028420 62028421 --clocks 16
```

The default is five deterministic seeds, sixteen captain clocks each, all three mathematical civilizations. Requires the installed native game laboratory and its normal dependencies. No browser, model calls, scenario export or interactive questions. The normal smoke paths are unchanged.

## Acceptance checks

- Check own economy and captain observation against the native state and bind the legal/forecast state hash to the current world.
- Check legal action selection, native receipts, fuel transfer, travel costs and reported return reserve arithmetic. Explicit emergency risk is not a defect. The reserve check tests the declared depot policy, not the actual future supply at the depot.
- Independently reconstruct forecast metrics, feasibility gates, discounted role scores, ranking, allocation and intentional reconnaissance override from the raw forecast paths. Check recorded exclusions against returned forecast rows; absence of a forecast for an unadmitted action is not itself a defect. Reconstruct reported captain exploration scores from observed information.
- Compare the immediate forecast with actual native own-state execution for admitted selected local actions. One additional wait-only native economic round per seed compares the first eligible selected action with its conditional forecast; a difference there is review evidence because the hypothesis intentionally suppresses rival state and resets counters. This is not exhaustive forecast qualification.
- Replay all committed transitions. Require expected decision coverage: 3 captain decisions per clock and 18 institution decisions per complete four-clock round. Require at least one native immediate comparison and one conditional-round probe per seed.

`FAIL` means an explicit invariant broke, an exception occurred, or required coverage was absent. `PASS_WITH_REVIEW` means hard checks passed but a conditional-round projection differed; inspect that evidence before attributing it to code. `PASS` means the checks executed and passed, not that every heuristic or strategic decision is correct. Population loss, low reserves, abstention, intentional risk and strategic defeat do not fail this test.

## Reports

`runtime/reports/space-captain/SC30D2-inference-selftest/run-*/report.json` consolidates all seed statuses, counts, source hashes, findings, review observations and decision distributions. Each seed has its own report. A failing seed retains its native state and journal (if initialized), last available raw policy inputs, exception traceback, clock, actor/polity, state hash and decision evidence. The next seed still runs. Progress is printed at seed boundaries and at clock boundaries after roughly sixty seconds. Exit code 1 for any failing seed. A review-only status is not a hard failure.

Tests: `python -m pytest -q game_projects/space_captain/tests/test_mcel_space_captain_inference_selftest.py`. Synthetic tests deliberately corrupt scores, selections, forecast lengths, reserve claims and native projections, and verify zero-score abstention and continuation after a failed seed. The smoke itself must be run against the installed native laboratory.
