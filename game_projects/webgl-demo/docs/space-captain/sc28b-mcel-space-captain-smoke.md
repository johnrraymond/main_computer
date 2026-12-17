# SC28B — MCEL Space Captain visualization smoke

## Decision

The SC28A HUD is a diagnostic journal, not the game presentation. Space Captain now has a canonical paired MCEL application package with a generated workspace, typed observation capability, generated civilization and inspection collections, and an Astrometric-specific spatial renderer. The renderer attaches to the generated map region; it is not a new game authority or a second authored application layout. Native game state remains unchanged. Fast-3 stays frozen.

## Research and implications

- Matrix Games, Distant Worlds 2 developer diary 1: https://www.matrixgames.com/news/distant-worlds-2-dev-diary-1 — lists and map objects should be cross-linked; different levels of automation support a living galaxy. Apply the observation-to-entity connection, not the game's aesthetic.
- Stellaris main interface reference: https://agentmystia.github.io/StellarisWiki/Main_interface.html — galaxy/system navigation, an outliner and map modes provide different levels of context. Apply domain overlays and selective detail rather than drawing all information simultaneously.
- Distant Worlds 2 Control Update: https://steamcommunity.com/app/1531540/discussions/0/510701523638968201/ — flow overlays and contextual selection aid examination of ongoing activity. Separate permanent state from a selected committed event.
- Playwright visual comparisons: https://playwright.dev/docs/test-snapshots — real browser rendering is evidence; images alone are not functional certification. Capture actual runtime output at multiple sizes and verify identity, selections and presentation separately.
- Existing SC26A command deck is the project-specific reference: restore resource overlays, institutional roles, semantic action descriptions and selection. SC28A native Astrometric coordinates replace the previous spaced schematic. Do not alter coordinates just to improve layout; displace labels instead.

## Implemented surface

- Canonical `mcel_apps/space-captain/application.html` + `application.js` compile using the generic MCEL compiler. The generated workspace plan is recomputed and verified. No launcher or production route is changed.
- Local read-only port: only the four declared immutable observation operations. The app has no action mutation, file access or remote capability. The specialized renderer maps the native SC28A system IDs and anchors. The map's toolbar, glyphs and overlays are specialized visualization; MCEL generates the region layout, tool tabs and typed lists.
- Map overlays: ownership, fleet strength, capacity, five resources, active routes, construction, diplomacy, reconnaissance, captains. The selected order is expressed in language and spatial targets where supported. Institutional orders use a capital as an explicitly labeled institutional anchor, not a captain's physical location. Active routes are commitments, not animated ships. Native fleet strength is aggregate, not a collection of invented ships.
- Event selection, world selection, star selection, three coordinate planes, zoom and inspection. Captain vetoes are visible in the event banner and MCEL activity tab. The journal projects every delta into a typed row; full source receipts remain on disk, and array/object summaries are not a claim of exhaustive semantic decoding of every nested record.
- Full native replay state and event receipt correspondence checked before generation. Every action kind in the native executor must have a renderer mapping; the smoke paints every action kind actually encountered. Unseen native actions still require scenario fixtures with actual legal execution. No player-fog or real-time local encounter claim.

## Run

From the repository root, with the SC28A patch already applied and the normal MCEL browser test dependencies installed:

```powershell
python -m game_projects.space_captain.tools.mcel_space_captain_smoke --run --open
```

By default this launches the inexpensive structural SC28A script smoke (three rounds). To regenerate from an already completed SC28A run, without any new game or model calls:

```powershell
$r = Get-ChildItem runtime/reports/space-captain/SC28A-captain-surface -Recurse -Filter report.json | Where-Object { $_.Directory.Name -like 'run-*' } | Sort-Object LastWriteTime -Descending | Select-Object -First 1
python -m game_projects.space_captain.tools.mcel_space_captain_smoke --run --source-report $r.FullName --open
```

For Fast-3, if the root interpreter is not the NanoJev interpreter, supply `--nanojev-python $py --engine fast-3`; use `--turns 1` for a bounded smoke. Browser execution requires Playwright Chromium (or `--chromium <executable>`). A missing browser is BLOCKED, not PASS. Outputs live below `runtime/reports/space-captain/SC28B-mcel-smoke/`, including `space-captain.html`, compiler receipt, workspace plan, report and screenshots. The generated page is a replay candidate, not a live served route.

## Measured container evidence

Fresh script run: three rounds, control and captain fixture, 57 native transitions each (116 frames including starts); 12 distinct committed order types plus initial and tick; source vocabulary fully mapped. Browser acceptance: 42 checks, zero page errors at 1600×1000, 1024×768 and 430×932; screenshots include captain event and reconnaissance overlay. No GPU calls. Independent source-contract tests verify the paired compiler and action vocabulary. Runtime/hosted acceptance and real captain AI remain open.

## Next work

1. Use focused legal scenarios for unobserved actions and verify their visual expression, including consequences and cross-system targeting.
2. Promote the reusable semantic glyphs (system/route/fleet/stock/activity/captain) to a governed MCEL visualization vocabulary instead of hard-coding another complete screen. Evaluate visual clarity and density with the actual browser screenshots.
3. Add canonical hosted route and live read adapter, then player knowledge, legal player intents and local system view. No duplicate game law. Individual vessel identities, transit durations and encounters require actual game authority before rendering them as live entities.
