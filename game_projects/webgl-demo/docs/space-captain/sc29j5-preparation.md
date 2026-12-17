# Arrival generation smoke

Apply after MCEL_SC29J5_shuttle_smoke.zip. Run from the repository root.

    python -u -m game_projects.space_captain.tools.mcel_space_captain_preparation_smoke --seeds 100
    python -u -m game_projects.space_captain.tools.mcel_space_captain_game_surface --browser-test --clocks 4

The first command branches from every legal opening journey of the focal captain for each seed. It needs Node and Python. The second drives the normal game in Chromium and plays the first generated queue when a flight occurs. In manual play, click Holodeck at any time with observed navigation. The click requests fresh generation and immediately launches a scenario through the existing gameplay pack harness. Generation also runs automatically on departure even when nobody opens the interface.

## Inputs and assumptions

Only the focal captain's observation reaches the generator. Fuel is already debited at departure. Only observed owned sites with positive energy count as potential resupply. No stock is guaranteed to persist. Navigation currently charges one fuel per tick. Reverse shortest paths price minimum fuel to any supply site. Rescue adds a pickup at the lowest-cost intermediate system outside the supply set. The combined case uses the same beacon and limits each leg to two ticks under the smoke damage rule. Each scenario gets one tick of slack beyond minimum travel plus one for extraction if needed. These deadlines are simulated. ETA belongs to the live route.

Rank disconnected cases first, then by increasing fuel margin and viable opening choices. This ranks constraint severity. No event probabilities or learning gains are estimated. Insufficient fuel or connectivity leads to an assistance decision. Completing that exercise records that the captain requested help, without promising rescue.

## Output and checks

Under runtime/reports/space-captain/preparation, comparisons.json contains all routes and terminal paths. The first seed includes full node graphs. Each graph retains the two cheapest moves and a detour where available, plus hold and applicable extraction actions. The checker requires reachability of every retained state, both success and failure paths and agreement of optimal return fuel with shortest-path cost. The fog check changes a hidden foreign name. It is a single perturbation test.

The game surface writes preparation/ and rehearsals.json in its own run. The browser builds pack handlers from generated nodes, then the host grades the chosen path against the retained generated plan. No campaign order is issued. Receipts contain client-reported elapsed time. The branch uses strategic movement choices, without rendered FPS combat or model-written code. Live time still requires advance commands.

## Direct generation (SC29J5 Holodeck click)

The button sends `op: generate` to the host, not `op: prepare`. While in flight, the generator uses the observed committed arrival and fuel already debited. While stationary, it projects a native legal travel alternative from the current observation, subtracting its stated fuel cost exactly once; when no travel order is available it generates a local emergency. Nothing is committed to Origins. The projected departure is labeled hypothetical. Missing navigation blocks generation explicitly.

The host writes each fresh plan under `holodeck/generation-*.json` in the current game run. The returned plan selects one exercise which starts immediately, without requiring the user to select from a menu. Generate another scenario rotates through legal routes and existing ranked scenario families; it does not promise unbounded novelty. Each generated exercise is compiled into the existing pack command harness. Results are server-graded against the exact generated graph and appended to `rehearsals.json`, including the source observation digest and generation number. Superseded manual plans are rejected. The native campaign clock, hash and revision are unchanged by rehearsal.

    python -m pytest -q --confcutdir=game_projects/space_captain/tests game_projects/space_captain/tests/test_mcel_space_captain_holodeck_generation.py game_projects/space_captain/tests/test_mcel_space_captain_game_surface.py game_projects/space_captain/tests/test_mcel_space_captain_holodeck.py game_projects/space_captain/tests/test_mcel_space_captain_preparation.py
    python -u -m game_projects.space_captain.tools.mcel_space_captain_game_surface --browser-test --clocks 4

The browser smoke verifies one click while stationary starts the generated exercise, executes all three generated scenario graphs and verifies campaign isolation. It also exercises the same path during a committed flight when the campaign chooses travel. This remains an executable strategic rehearsal, not a generated FPS level or a measured learning-benefit experiment.

## Broader arrival encounter design

See [Arrival encounters and the Holodeck problem space](arrival-encounter-problem-space.md) for the target design: prospective encounters with autonomous captains, independent civilizations, changing alignment, composable causal conditions, and shared strategic/first-person execution. This navigation smoke remains a limited implementation and does not qualify those capabilities.
