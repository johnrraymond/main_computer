# SC28C — MCEL semantic instruments smoke

## Purpose

The game smoke is the development and acceptance laboratory for reusable semantic presentation instruments. Raw numeric observations must retain their meaning before they reach the renderer. The native game and Fast-3 configuration are unchanged.

## Experimental contract

`mcel_apps/space-captain/application.js` declares the civilization collection as typed numeric fields. `instruments.json` is the experimental `mcel.semantic-instruments.v1` extension declaration. It names the compiled collection, its identity fields, the previous-event flag, and each metric's field, unit, visual encoding, domain, icon, description and delta field. The shim validates those references against the actual compiled IR and consumes the runtime's read-only derived state. It does not parse display text, alter game law, invent observations or change the global MCEL compiler/runtime. The normal collection is retained as an explicit fallback on presentation failure.

The shared renderer lives in `main_computer/web/applications/scripts/mcel-semantic-instruments-shim.js` with a separate stylesheet. Its count, level, shared magnitude and bounded magnitude encodings are not tied to Space Captain. The semantic declaration is application-specific. Actual allocated width selects compact (<390px), standard (390–659px) or expanded (>=660px). An accessible expanded dialog presents the same declaration and state. Exact values and common comparison scales are retained at every width. Deltas are differences from the immediately preceding committed receipt, not inferred rates. Zero and ties are represented explicitly. Fleet is aggregate native strength, not a ship count. Installed production capacity is not utilization. Energy is a stock, not endurance or flow. Legitimacy and unrest use separate native 0–100 scales. Technology has no assumed maximum. Shared scales are computed from the currently observed entities and labeled; they may change with the replay. The first observation has no previous-event delta.

## Execution

From repository root, after SC28B:

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke --run --open
```

To reuse an existing completed SC28A report:

```powershell
$r = Get-ChildItem runtime/reports/space-captain/SC28A-captain-surface -Recurse -Filter report.json | Sort-Object LastWriteTime -Descending | Select-Object -First 1
python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke --run --source-report $r.FullName --open
```

The generated application and interim report are written before browser acceptance; `--open` opens it immediately. Browser acceptance runs in a separate process with a default 180-second deadline (`--browser-timeout`). A timeout retains the generated application and a non-passing report. Each viewport emits progress.

## Acceptance and limits

Browser acceptance tests the actual compiled app at 1600, 1024 and 430 px, checks observed values against typed MCEL state, advances the native replay and checks the signed deltas, opens the expanded view and constrains the same renderer to standard and compact widths. Prior map, replay and action coverage checks remain. Screenshots and source hashes are retained in the smoke report directory.

This is a smoke-scoped language extension, not a new certified compiler intrinsic. Future work should add domain-specific instruments for individual systems, flows, fleets, relations and historical trajectories, then promote generally useful semantics into the canonical MCEL language after qualification. No production launcher adoption, native game change, captain AI change or new model calls. The previous SC28B diagnostics remain useful; the expanded instrument panel is not a finished game UI.
