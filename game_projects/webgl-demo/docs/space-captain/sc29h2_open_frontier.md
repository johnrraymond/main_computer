# SC29H2 — Open frontier

New `origins` worlds use `sc29h2.origins.v2`. Established `directed` worlds and the v1 origins journal law remain supported. Replaying a v1 report reconstructs its original seed, topology and receipts, rather than silently interpreting them under the new rules.

## Starting law

Exactly one homeworld per civilization is owned. Fifteen other stars have owner -1, no population, infrastructure, fleet or stocks. Their public astronomical catalog contains only system IDs and XYZ coordinates. Non-home coordinates are generated deterministically from the seed with a minimum separation, independently of inherited polity grouping; the three home positions remain the historical anchors. No lanes exist initially. All star positions are visible, even with fog on. System contents, owners, foreign captains and activities require observations; the replay filter is not a secure data-access boundary.

Captain travel is legal to any different star whose direct 3D Euclidean distance fits the fuel budget: ceil(distance / 25), minimum one tick, charged in fuel units at departure. No ownership or lane requirement. On arrival the visited system is observed and the flown path becomes a native link (capacity 8 for compatibility with the existing institutional logistics laws). The captain's own knowledge records that lane. Lines in the replay are actual completed flight paths, not allocated territories. Fuel and time use the existing abstract simulation units, not physical astronomical distances. B1/C1/D1/D2 mathematical kernels are unchanged; the native pilot uses the complete astronomical graph. Direct paths minimize both costs because the rounded metric obeys the triangle inequality. There is no native risk operand yet.

## Territorial acquisition

* Arrival does not change ownership. A captain docked at a visited unclaimed system can explicitly `claim` it. No remote claims, claims during transit or replacement of an existing owner. Two captains may visit the same system. First committed valid claim wins; captains present observe the new owner. A claim alone has no population or productive capacity.
* `load-expedition` at one's homeworld transfers one population unit and a fixed initial supply pack (2 ore, 4 energy, 4 food, 2 parts, 2 equipment) to ship cargo. This is a provisional mechanics fixture, not an optimized settlement design.
* `colonize` requires presence at an owned non-homeworld claim, completed survey, zero population and capacity, and loaded expedition. It transfers cargo, consumes one part and one equipment for construction, and establishes one population and one capacity. Goods in transit are included in the existing ledger invariant. Native production proceeds under the existing rules. No invented production or population appears on claim. Empty claims cannot receive institutional infrastructure/recruitment orders before a colony exists.
* These mechanics do not implement later competing sovereignty, population growth, supply-dependent colonial survival, or the full E/F/H mathematical faculty bindings. The fresh graphical replay uses B1/C1/D1 for exploration and an explicitly labeled deterministic settlement mechanics fixture; institutional turns remain wait controls. The math-only `--pilot` does not invoke settlement unless requested by the replay runner. The Taguchi campaign remains unqualified.

## Run

`python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke --run --origins --clocks 16 --open`

A fresh replay is needed to see the new law. Old source reports retain their historical state and lanes. Fog on/off preserves resource toggles, animations and floating text. Claimed-only systems show a flag, colonies have measured population/capacity, and the load/claim/colonize events are individually animated. Manual console origins play supports the new native commands via `python -u -m game_projects.space_captain.tools.mcel_space_captain_origins_smoke --play --polity 0 --clocks 40`; graphical origins play is still read-only.

Tests: `python -m pytest -q --confcutdir=game_projects/space_captain/tests game_projects/space_captain/tests/test_mcel_space_captain_open_frontier.py game_projects/space_captain/tests/test_mcel_space_captain_origins.py game_projects/space_captain/tests/test_mcel_space_captain_origins_math.py game_projects/space_captain/tests/test_mcel_space_captain_origins_replay.py`. Historical tests explicitly select v1. New tests cover charted unknown stars, direct navigation, no inherited links, visitation/claim/settlement separation, contested claims, observation isolation and native replay.
