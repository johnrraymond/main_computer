# SC08 — Small-world game smoke, autonomous simulation and visual replay

## Goal and scope

Put the improved commerce intelligence back into an actual small playable game. This is an engineering and visual gameplay pilot, not a matched superiority experiment or a release admission. Stop the separate GS04B4 experiment at its existing checkpoint if the same GPU would otherwise run both workloads. Do not delete its reports. This patch does not replace that research harness, change trained parameters, or modify the game rules.

Use one world, two civilizations, eight systems, twelve institutions, and six initial turns (72 decisions and six economic ticks). All six existing system types and all six roles remain. The two capital-centred economies each have a reactor and four systems, and complement one another: one has a mine and farm; the other has a fabricator and shipyard. The seed rotates the two portfolios. This is intentionally a small asymmetric starting map, not a guarantee of self-sufficiency. No extra starting wealth, production, strategy or emergency rule is introduced. The existing laws support development, conquest, trade, routes, projects and technology on a fixed topology; this does not implement procedural creation of new star systems.

The shared SC07AB laboratory is the game authority. `sc08b_smoke_game.js` builds the small initial state and adapts the GS04 observation-only forecast schedule to twelve actors. It uses the existing planning hypotheses, action enumerator, competitive authority argmax application, and tick, with resource/credit conservation checked at each transition. Forecast trajectories are still conditional on the established authored continuations, not predictions of the actual future. All legal actions participate. An incomplete forecast, source mismatch, or inference failure is a visible stop, never a silent substitution of a scripted policy.

## Launch on Windows

From the NanoJev directory, using the existing Python environment:

```powershell
& .\tools\space_captain_smoke.ps1 -Python $py
& .\tools\space_captain_smoke.ps1 -Sim -Python $py
& .\tools\space_captain_smoke.ps1 -Replay -Python $py
```

Run one writer at a time per report root. Each command opens the same existing laboratory map/inspector in the default browser using a loopback HTTP server. `-NoBrowser` prints the URL only. If local script execution policy requires it, use `powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\space_captain_smoke.ps1 -Sim -Python $py`.

* **Default/player:** a developer sandbox in which the user can command the current scheduled institution of either civilization. Select the current institution, issue a legal order or delegate it explicitly to the existing institutional control. `Delegate rest of turn` delegates remaining institutions and performs the economic tick. There is no automatic neural opponent in this mode and no private player information boundary for the developer observer. This is not the full production 3D game.
* **Sim:** both civilizations are operated by the frozen NanoJev heads. Non-commerce uses AB, commerce uses the GS04B4/D2 fixed `AB+math+Wide-geometric` blend. The same discrimination gate decides whether the geometric question is informative; when not informative, the established explicitly recorded `AB+geometry` branch applies. A singleton legal set needs no inference. Use the existing P5 readouts and D1/D2 receipts with B4's strict source/identity checks. The pairwise reference is seeded from the observation hash and actor rather than a full hidden-state hash; this is an intentional small-world prompt-reference change, not a modification of historical research. Head loading and inference happen in the simulation worker while the browser remains available. The GPU stays resident, prompt cache is cleared after each complete turn. No new training, affixes, or hand-authored actual opponent strategy. Both seats use the same candidate intelligence to permit a visual self-play examination, not a claim that the configuration is admitted for every seat.
* **Replay:** read-only playback from the same recording; no model, Node process, execution or economic tick. By default opens the simulation recording. The existing sealed GS01 replay format is also accepted by this launcher using its original reader. The B4 research format is not part of this adapter.

Default reports:

- `runtime/reports/space-captain-sc08b/SC08-smoke-player-01`
- `runtime/reports/space-captain-sc08b/SC08-smoke-sim-01`

Pass `-Root` to choose a different recording, `-Seed` to choose the starting world and `-Turns` (1–30) to select a finite ceiling at creation. The plan is sealed; repeat the same command with the same options to resume. Use a new root for a different seed, mode or ceiling. `-Base` changes the report/source parent directory if the existing GS03/GS04 report tree is not in the standard location. Replay a player recording by supplying `-Replay -Root "$base\SC08-smoke-player-01"` with `$base` set to the report parent. A separate replay process may read a committed prefix while a writer is running.

## Live observation and replay

Both live modes start on the initial state and automatically follow newly committed frames. The simulation has independent Pause, Resume and Single simulation step controls. Pause takes effect at a committed boundary, so an inference already in progress can finish one decision. Playback Pause/Play and rewind are presentation controls only. Rewind by individual order or complete turn, seek to any saved frame, or return to Follow latest. The currently displayed snapshot is read-only unless player mode is at the current committed frontier and the scheduled institution is selected. Commands carry the expected frontier and actor; stale or illegal commands are refused server-side. A separate `-Replay` session never sends commands. Simulation is self-play; viewing or rewinding never issues a new order.

The existing GS02 Python module is preserved byte-for-byte because historical source receipts bind it. The new schema adapter reuses GS02's envelope verifier, initial binding and state-chain protocol, campaign endpoint and original laboratory presentation; the shared replay JS adds optional small-world controls and uses the recorded turn stride (13, instead of GS01's 19). No new game renderer or competing game engine is introduced. The small-world journal seals the initial state and each committed action or tick, with a full state snapshot, previous-state digest, receipt and numeric decision evidence. Only complete records are published by atomic replacement. A single OS-owned root lock prevents concurrent writers. Read-only replay does not lock or modify the report tree. Ctrl+C requests a stop at the next safe boundary; an uncommitted inference may need to be repeated. The full completed prefix can be resumed or replayed. No manual budget restarts are necessary, and the simulation retains a 4 GiB disk reserve. Replay validation is structural integrity, not a signed provenance assertion or transition reexecution.

## Acceptance and limitations

```powershell
& $py -m pytest -q --confcutdir=tests --rootdir=. tests/test_sc08b_smoke.py
```

Focused tests cover ten seeds x fifteen turns with control policies (1,800 orders; all six system types, zero invalid actions and conservation), real-law manual and autonomous paths, all legal candidate sets, observation-only projection, both commerce seats, sealed replay/resume and corruption refusal, worker pause/step/stop on failure, same-origin and stale-command rejection, and Chromium rendering of live/manual and legacy playback. Browser tests use the actual HTTP-delivered or source-identical renderer with controlled response fixtures because the development environment does not reliably permit browser loopback access. Native head output is substituted in local orchestration tests; actual CUDA execution, Windows launcher invocation and user-installed game browser acceptance must be done on the user's machine.

The supplied current NanoJev export contains the historical readers, source receipts and B4 runner. The supplied Main Computer export excludes `game_projects`; the local game-law tests use the earlier December 6 game export. Its `competitive_authority.js` lacks the `fixture` entry point required by the current GS01 campaign fixture generator. The two old `test_sc08b_replay.py` tests therefore stop in fixture creation with `B.fixture is not a function`. The new test creates a valid legacy-format state and legal receipt directly using the available shared game law, and exercises the original GS01 replay reader and updated shared browser controller. The missing newer game export is not repaired or overwritten; the real sim checks the historical source identities on startup and refuses drift. No generalization or sustainability conclusion is implied by engineering tests or substituted scores.
