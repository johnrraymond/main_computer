# Arrival generation smoke

Apply after MCEL_SC29J5_shuttle_smoke.zip. Run from the repository root.

    python -u -m tools.mcel_space_captain_preparation_smoke --seeds 100
    python -u -m tools.mcel_space_captain_game_surface --browser-test --clocks 4

The first command branches from every legal opening journey of the focal captain for each seed. It needs Node and Python. The second drives the normal game in Chromium and plays the first generated queue when a flight occurs. In manual play, issue travel before opening Holodeck. Generation runs on the host even when nobody opens the interface.

## Inputs and assumptions

Only the focal captain's observation reaches the generator. Fuel is already debited at departure. Only observed owned sites with positive energy count as potential resupply. No stock is guaranteed to persist. Navigation currently charges one fuel per tick. Reverse shortest paths price minimum fuel to any supply site. Rescue adds a pickup at the lowest-cost intermediate system outside the supply set. The combined case uses the same beacon and limits each leg to two ticks under the smoke damage rule. Each scenario gets one tick of slack beyond minimum travel plus one for extraction if needed. These deadlines are simulated. ETA belongs to the live route.

Rank disconnected cases first, then by increasing fuel margin and viable opening choices. This ranks constraint severity. No event probabilities or learning gains are estimated. Insufficient fuel or connectivity leads to an assistance decision. Completing that exercise records that the captain requested help, without promising rescue.

## Output and checks

Under runtime/reports/space-captain/preparation, comparisons.json contains all routes and terminal paths. The first seed includes full node graphs. Each graph retains the two cheapest moves and a detour where available, plus hold and applicable extraction actions. The checker requires reachability of every retained state, both success and failure paths and agreement of optimal return fuel with shortest-path cost. The fog check changes a hidden foreign name. It is a single perturbation test.

The game surface writes preparation/ and rehearsals.json in its own run. The browser builds pack handlers from generated nodes, then the host grades the chosen path against the current flight. No campaign order is issued. Receipts contain client-reported elapsed time. The branch uses strategic movement choices, without rendered FPS combat or model-written code. Live time still requires advance commands.
