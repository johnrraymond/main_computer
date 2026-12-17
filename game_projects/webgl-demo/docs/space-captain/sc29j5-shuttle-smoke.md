# Space Captain arrival smoke

Run `python -u -m game_projects.space_captain.tools.mcel_space_captain_game_surface --browser-test --clocks 4`
with Playwright, Chromium and Node installed. Use --chromium PATH for a local browser.
The browser test now gates on three separate deterministic Origins runs before the
existing surface checks. The --clocks value controls the main surface campaign.
The shuttle trials use the same seed, Union and longest initially legal route.
The test needs a route over two ticks so it can observe the return restriction.

Only smoke worlds started with shuttlePolity use the provisional arrival rules.
Each completed trip opens a three-tick window. Boarding locks navigation.
Clearing preserves the ship. An overrun consumes 36 shields and 20 hull, limiting
travel to two ticks. Ignoring the encounter destroys the ship even if the exercise
is still running. Native operations require the latest state hash and the pending
encounter ID. The trusted test driver translates the repository pack's terminal
commands into bounded outcomes. The ID alone does not authenticate a client.

Look in the printed run directory under shuttle/ for report.json and one checkpoint
per branch. Each includes its journal, browser commands, training record and state.
The driver restarts Node and verifies replay from the initial state. The normal
interactive session has no new save menu. Training receives only an observation.
A hidden foreign name change must leave that observation and its exercise unchanged.

This checks the JavaScript command harness with scripted events in Chromium.
It does not apply commands to a rendered scene, accept arbitrary generated code,
measure preparation benefit, or qualify wall-clock scheduling or crew AI.
