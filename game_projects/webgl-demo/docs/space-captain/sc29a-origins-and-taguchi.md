# SC29A — Origins and Taguchi screening foundation

Status: experimental native mechanics qualified locally; intelligence screening not executed.

The opt-in `origins` scenario uses the existing resident native game authority, resource ledger, topology and institutional order engine. The established `directed` scenario remains the default of the existing MCEL runner. No mathematical planner, Fast-3 sampler or neural weights are changed.

Each polity begins with its home system, one captain, 12 fuel units transferred from home energy, and locally detectable adjacent systems. Fifteen systems are unclaimed. Captain actions are travel, survey and home refuelling. Travel consumes conserved energy and takes integer clock steps proportional to XYZ distance; a ship occupies an interpolated position in transit. Surveys take two ticks. Contact is recorded when captains encounter each other in a system or arrive at a foreign-owned system. Knowledge is polity-specific; signals reveal coordinates but not resources or ownership. Four captain clock steps precede an institutional round. Native legal institutional orders remain available at that boundary; the mechanics fixture delegates wait orders. Uncontacted diplomacy and undiscovered foreign operations are excluded. Origins forecasts and other unqualified operations fail closed instead of invoking the established planner on incompatible state.

## Commands (repository root)

- `python -u -m game_projects.space_captain.tools.mcel_space_captain_origins_smoke --run` — eight clock steps, two institutional rounds, deterministic scripted survey control and exact native replay.
- `python -u -m game_projects.space_captain.tools.mcel_space_captain_origins_smoke --play --polity 0 --clocks 40` — manual console control of a captain (0 Union, 1 League, 2 Directorate). Choose a legal action by number or advance time with Enter; q finishes. Other captains use the simple fixture. Not yet the MCEL browser interface.
- `python -u -m game_projects.space_captain.tools.mcel_space_captain_origins_smoke --design` — write the predeclared L27 design under `runtime/reports/space-captain/SC29A-origins`.
- `python -m pytest -q --confcutdir=game_projects/space_captain/tests game_projects/space_captain/tests/test_mcel_space_captain_origins.py` — mechanics and design contract tests.

## Experimental design

Eight three-level factors, 27 configurations rather than 6561. The generator uses all thirteen distinct projective columns over GF(3). Main effects consume sixteen degrees of freedom; A×B and A×C reserve two columns each (eight degrees of freedom); two degrees remain. The remaining column is not a pure-error estimate. Other interactions may alias with main effects or reserved contrasts. Repeat across matched worlds, rotate the focal polity against fixed opposition, and confirm on held-out seeds. Keep civilization power, regime security and individual captain outcomes distinct. Initial screening is mathematical; neural augmentation is a later comparison.

## Evidence and boundaries

Local smoke: seed 62028417, eight clock steps, two institutional rounds, one surveyed unclaimed system per captain, 52/52 transitions replayed. Nine focused origins tests passed. Existing SC13A/SC27J regressions: eleven passed, two skipped. Two established-scenario seeds, two rounds each: all 76 transition hashes and both initial state hashes match the pre-change source. L27: all thirteen columns balanced and all 78 column pairs balanced.

This is SC29A, not a completed intelligence bakeoff. The 24 candidate techniques are enumerated, not implemented or scored. Settlement, expedition cargo, richer observations and uncertainty, independent exploratory AI, and the MCEL browser controls require subsequent work. The original qualified strategic planner remains available unchanged in the established scenario; no GPU rerun or Windows qualification was performed for this patch. The starting topology is fixed for each seed and institutional intervals and movement constants are provisional common experimental laws.
