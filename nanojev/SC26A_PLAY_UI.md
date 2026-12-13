# SC26A — Play / replay interface

This is a research application of the closed SC26A smoke, not a new intelligence method or qualification. The [SC26A closeout](SC26A_EXECUTION_SMOKE.md) remains the governing evidence. The existing native game, SC20 relative planner, SC25 paired inference, SC25B calibration and SC26A stage selector are reused unchanged. The original native WebGL play surface is not present in the supplied source export; this is a local browser frontend to the actual research campaign, not a replacement game engine.

## Launch

From `nanojev`, using the established NanoJev environment:

```powershell
& $py -u -m tools.nanojev_sc26a_play --smoke-routing
```

The process prints a loopback URL and opens a browser. `--no-browser`, `--port`, `--device` and `--threads` are available. Keep the terminal running. One game per process; relaunch to start another. Closing the tab does not submit an order. Ctrl+C stops the local process; an interrupted run may retain partial receipts, but is not a completed replay or a resumable save.

## Player controls

The launch form defaults to seed 62028411, directed scenario, six rounds, combined expression, one comparison per stage, all five dial strengths 1.0, beginning/middle/endgame targets 33/33/51 pp and plus/plus for each institution. Choose math, strategic, execution or combined AI recommendation mode; configure independent strategic/execution arms and manual control for any of the six subject institutions. Unchecked institutions use the recommendation automatically. These settings are frozen for the run. All modes retain the mandatory 20x precheck and calibration; mathematical mode has zero neural calls during the playable campaign itself. The full-duration matched mathematical control also runs before the first player decision.

The game pauses at each manually controlled institution after mathematical and configured neural evaluation. The player can accept the recommendation or choose another order on the same original mathematical/security frontier. The screen displays the native observation, schematic system network, available orders and scores, strategic and execution stages, requested separation and actual sampled separation. The latest observation is explicitly a pre-order snapshot, not an inferred updated state. Native round endpoints and the most recent selection are separate readouts. Auto-advance accepts the recommendation; pause restores stops at the next configured manual institution. Player selection never changes the action budget or bypasses the original frontier. Stale, duplicate or ineligible submissions are rejected. A manual override can change the activity even when the AI recommendation is in execution-only mode; it is a human decision, not a violation of the neural expression boundary.

The smoke scenario continues to control the two rival civilizations. This interface does not expose every legal but mathematically screened-out order, permit additional actions, change native transition law, or allow live changes to calibration/settings. Native phases and horizons are still the explicit research routing. The local UI uses standard-library HTTP on 127.0.0.1 with a per-launch mutation token, no remote bind and no arbitrary file serving.

## Evidence and replay

Reports are under `runtime/reports/space-captain/SC26A-play/run-*` (the terminal and browser display the exact path). The playable campaign uses `play/game/records.jsonl`; the matched control uses `math/records.jsonl`. Native deterministic replay validation still happens in the existing campaign. The generated `replay.html` compares both trajectories and retains all existing SC25/SC26A stage/pair readouts, plus AI recommendation, final executed order, order source and player-override status. Strategic/execution counters describe AI recommendation changes; total overrides describe executed deviations from mathematics. A player override is counted separately in `summary.player`. Previous smoke reports remain supported by the replay renderer. Play/pause and previous/next round controls are available; replay is read-only, not a branchable save game.

## Verification scope

Focused regression and local HTTP tests cover configuration, stale/duplicate/unsafe selections, player-vs-neural attribution, mandatory gates, native campaign hooks, action budget and replay generation. The browser smoke uses a mocked native campaign and frozen-reader fixture. Chromium loopback navigation is blocked by the development container's administrator policy; the optional test bridge uses actual local HTTP via Python and renders the returned HTML in Chromium, including interactive order selection and replay playback. Real native game, GPU and direct browser launch are pending on the operator's machine. No production admission, whitelist, training, new game law or calibration method is introduced.

```powershell
& $py -m pytest -q --confcutdir=tests tests/test_sc26a_play.py tests/test_sc26a_execution_smoke.py tests/test_sc25_game_smoke.py
```
