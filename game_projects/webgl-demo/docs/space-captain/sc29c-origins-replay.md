# SC29C — Origins replay in the MCEL smoke application

This stage is visualization integration only. It does not change native game law, the SC29B mathematical decision kernels, the established-game planner, neural execution, or the L27 qualification status.

## Run

From the repository root, generate a fresh 16-clock SC29B pilot and open its replay:

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke --run --origins --clocks 16 --open
```

Or supply a completed SC29A/SC29B report:

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke --run --source-report <report.json> --open
```

The source report must have initial.json, final.json and journal.json alongside it. Reports must identify a completed native origins run, not the controlled synthetic mathematical matrix. The adapter reconstructs the initial state from the recorded seed and independently verifies every native receipt, legal institutional order, final state, recorded counts and digests before rendering. The original source is read-only. No decisions are rerun and no training or neural calls are made for existing-report replay.

The generated MCEL surface and acceptance evidence are stored under runtime/reports/space-captain/SC29C-origins-replay. The HTML is standalone. The existing --run and --play commands retain their established-world behavior.

## Controls

* Previous clock, Play clocks/Pause clocks, Next clock: advance through end-of-clock snapshots (including committed institution orders and new captain commands at that clock). Clock zero starts at the initial state. All native transitions remain separately inspectable using Previous, Next, Native transition and Committed event.
* Discovery: choose the civilization whose actual recorded knowledge is highlighted. Green is surveyed, amber visited, blue dashed signal, grey dotted unknown. Known lanes are solid; other lanes are dashed. The map is an explicitly omniscient experimental observer view, not a fog-of-war player view; world-state labels, instruments and other captains remain visible.
* Native captain arrows show activity, fuel, system or transit position, and destination. Actual XYZ coordinates use the existing normalized Astrometric projection. Docked symbols are offset with leader lines for visibility. In-transit positions are native clock samples, not fabricated continuous motion. Select a system to inspect its condition and the three separate observations. The event panel records discovery and arrival changes.
* Existing map overlays, projection planes, zoom, system readouts, civilization instruments and native receipt/event controls remain in place.

SC29B currently implements only a partial mathematical exploration pilot (B1/C1/D1 or D2). Institutions still use the mechanics fixture, and colonization and contact payoffs are not qualified. This branch is replay-only; live graphical origins commands are not admitted. The full Taguchi game experiment remains gated on missing native operands.

## Acceptance

Tests: game_projects/space_captain/tests/test_mcel_space_captain_origins_replay.py covers exact reconstruction, physical midpoint positions, observation boundaries, tampered receipt rejection and SC29A fixture compatibility. Browser acceptance uses Chromium at 1600, 1024 and 430 widths, tests time controls, independent discovery layers, native fuel and coordinate projection, exact system glyph values, and every recorded frame. Established replay and source contracts remain separate regressions. Browser opens before acceptance; if acceptance times out the generated HTML remains available.
