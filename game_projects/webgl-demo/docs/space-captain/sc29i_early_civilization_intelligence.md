# SC29I — Early civilization mathematical intelligence

## Scope

The SC29H2 origins replay previously used mathematical exploration with scripted settlement and eighteen waiting institutional orders per round. SC29I replaces that default with a candidate mathematical early-development policy. The `--origins-policy fixture` control preserves the former behavior. Historical reports and established-civilization modes retain their original state and receipt laws. No recipe, stock allocation, fuel law, ownership law, initial world or existing qualified strategic planner is changed.

## Native forecast contract

The read-only `origins-economy` operation returns the actor civilization's own systems, actors, internal routes, lane capacity, current transport use, prior reports, and public recipes. `origins-forecast` enumerates the current legal orders, constructs an own-economy-only hypothesis with foreign assets excluded and ledger re-sealed, executes each admitted candidate using the existing native executor, and advances four native rounds with no further orders, captain movements or foreign responses. The result binds the exact state hash and actor. It is a conditional local forecast, not a prediction of foreign intentions. Actual execution remains through the same native legal-order and receipt interface. Foreign military/diplomatic actions are not projected by this local model. Intelligence can select previously unreported known legal reconnaissance targets; this is a limited information rule, not a new enemy-intent faculty.

## Policy

- Reuse B2 destination valuation, D2 fuel-constrained navigation, F2 ranked allocation within the current institution, and discounted outcome scoring. The colonization priority is E1-inspired and favors observed missing productive specializations (food and energy first). It is not a qualified full E1/E2/E3 comparison.
- Reserve return fuel to observed resupply sources; use productive reactor colonies for refuelling and real captain journeys to connect home, farm and reactor. A conditional reactor bootstrap or emergency search without a viable depot is explicitly logged and does not promise a safe return.
- Rank domestic legal orders against waiting, with population loss and regime removal as hard gates. Use distinct institutional utility terms and recorded scores; weights are initial candidate values, not experimentally optimized. Commerce values survival and stock distribution; industry values capacity; civic values welfare/security; military values fleet and security; rulers value regime security, resources and technology. Inadequately modeled actions are excluded rather than attributed imaginary payoffs. F2 is currently used for one institution at a time, not a joint inter-institution negotiation.
- The campaign report records 16/32/64/128-clock checkpoints, per-home food/energy/population, route counts, cumulative population loss, idle reasons, policy/source identity, and exact replay verification. Complete captain/institution decision journals and the committed native receipts are retained. Decision records distinguish deliberate waiting from a stalled captain. Zero neural calls.

## Results and limitations

Seed 62028417, 128 clocks: old fixture 841/841 replay, home populations [4,4,1], zero supply routes, zero captain fuel, 77 population losses. Candidate 862/862 replay, home populations [7,25,22], 8 routes, fuel [3,24,24], 30 population losses, 95 non-wait institutional orders (of 576). Two homeworlds retain food and energy; Union fails to acquire a reactor and is unable to sustain its economy. Seed 62028418: fixture 834/834 replay, populations [4,4,4], 75 losses, zero routes; candidate 847/847, populations [4,25,3], 54 losses, 5 routes, fuel [24,24,13]. One homeworld retains food and energy. Results demonstrate an improvement over the fixture, not early-intelligence qualification or a generalized sustainability claim. The homeworld has no production recipe and its finite expedition equipment and supplies are constraints of the existing game law. Future work should examine economical bootstrap, resupply and coordination alternatives, and test them across independent seeds before full L27 qualification. No artificial replenishment has been introduced.

## Run

`python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke --run --origins --clocks 32 --open --browser-timeout 600`

Headless extended campaign: `python -u -m game_projects.space_captain.tools.mcel_space_captain_origins_intelligence --clocks 128 --seed 62028417`. The emitted report can be opened with the existing `--run --source-report <report.json> --open --browser-timeout 600` command. Long replays require a larger browser timeout; they remain finite and read-only.

Focused regression: `python -m pytest -q --confcutdir=game_projects/space_captain/tests game_projects/space_captain/tests/test_mcel_space_captain_origins_intelligence.py game_projects/space_captain/tests/test_mcel_space_captain_origins.py game_projects/space_captain/tests/test_mcel_space_captain_open_frontier.py game_projects/space_captain/tests/test_mcel_space_captain_origins_math.py game_projects/space_captain/tests/test_mcel_space_captain_origins_replay.py`. Local results: 63 passed, 133 browser checks passed at 16 clocks, no browser errors. Windows acceptance and established-game full browser rerun are not claimed.
