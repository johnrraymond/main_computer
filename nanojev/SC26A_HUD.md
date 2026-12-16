# SC26A — Game HUD and live replay

Presentation-only extension of [SC26A Play / Replay](SC26A_PLAY_UI.md), [SC26A execution smoke](SC26A_EXECUTION_SMOKE.md) and [SC25 precheck cache](SC25_PRECHECK_CACHE.md). It retains the existing local launcher, player controls, native game authority, decision frontier, neural recommendation pipeline and cache-backed 20× precheck for neural play. The startup extension below supersedes the earlier baseline-first workflow. It does not introduce an additional game or new intelligence method.

## Launch

From `nanojev` in the established NanoJev Python environment:

```powershell
& $py -u -m tools.nanojev_sc26a_play --smoke-routing
```

Install after the existing Play/Replay and precheck-cache patches. The default surface is the Game HUD. Scenario, rounds and manually controlled institutions are visible in setup; existing experimental settings are retained in the collapsed Advanced intelligence settings section. These settings are unchanged during play. Existing plus/minus/neutral controls remain experimental; editable semantic shims are deferred. Manual/assisted/autonomous inference policy is now implemented as described below.

## Game HUD

The HUD shows the current round, progress, institutional objective, observed territory, fleet, population, energy, capacity, legitimacy, system network, selected system details and human-readable authorized order options. The recommendation is marked and the player can execute their selected order or accept the recommendation. Auto-advance retains its existing semantics. The HUD first uses an initial native subject observation, then the observation supplied by the current subject institution before planning, not an inferred future world state. The resource cards use the latest pre-order observation and are labeled as such; final round outcomes are used when the campaign completes. The system map uses the final native subject observation when available and otherwise retains the last observation. Unknown or missing observations are shown as unknown. The order labels are presentation only; submissions retain the exact original decision serial and candidate index. The last issued order is not necessarily a committed transition.

## Replay

The header switches between Game HUD and Replay without changing the session, issuing an order, rerunning the precheck, recalibrating, reloading the model or changing auto-advance. A pending manual order remains pending; its selected radio option and selected system are preserved. An autonomous campaign continues while Replay is open, unless the user separately pauses it using the HUD's existing controls. Replay shows:

- Precheck/cache and calibration status, configuration, full fit receipt and errors.
- Current pending recommendation, stage anchors, mathematical scores and sampled influence, explicitly not yet executed.
- A navigable timeline of committed native orders and ticks, with previous/next and follow-live controls; raw execution receipt, matched decision receipt, pair samples, mathematical recommendation, AI recommendation and player selection.
- Completed-round strategic trajectories against the matched mathematical baseline, with selectable metrics and civilization totals. The interactive comparison is calculated after play, so live replay initially shows only the player trajectory. Baseline rounds appear when available and never beyond completed player rounds.
- The original full comparative `replay.html` and report remain available after the run produces its replay. No replacement of the original completed-run renderer or receipts.

The read-only `GET /api/review` endpoint reads only the current session's existing report and committed native JSONL receipts, with optional `?step=N` for one native transition. It joins `play/decisions.json` to the committed order by round, actor, selected key and winner index, rather than treating a pre-apply decision record as an executed action. A trailing incomplete JSONL line is ignored; incomplete JSON documents yield no detail until the next read. No file is created by review. No arbitrary file access or new mutation route is introduced. Existing loopback/Host and mutation-token restrictions remain. This is analysis of recorded transitions, not a time-travel or branchable save facility. As before, the research replay can show recorded rival activity and world metrics; this is not a hidden-information competitive multiplayer interface.

## Verification

Three focused tests exercise the receipt projection, incomplete-write handling, future-control-round exclusion, HTTP read-only review, cache-status presentation, stale/invalid-order rejection and actual Chromium view switching with a pending manual order. Browser navigation, system selection and order submission use the real local HTTP handler through the optional test bridge; the campaign/session inputs are fixtures, not a live GPU run. The earlier Play/Replay patch source was reconstructed from its delivered source in the conversation because its ZIP was not mounted. The later precheck-cache runner was available and inspected; it is untouched, and its source-bound cache does not include this UI module. No source hash assertion is made for the reconstructed pre-existing play module. Run the following in the full checkout for direct acceptance:

```powershell
& $py -m pytest -q --confcutdir=tests tests/test_sc26a_hud.py tests/test_sc26a_play.py tests/test_sc25_precheck_cache.py
```

For optional direct Chromium smoke set `SC26_HUD_CHROMIUM` to the browser executable path before the test. Real native game/GPU and direct browser launch remain operator verification. No new game rules, inference changes, training, qualification or whitelist changes.

## World-first startup and manual authority

The initial native world is created through the existing `G.Game` start/view contract before model loading, cache lookup, calibration, or mathematical planning. Publish only the subject observation (actor 0), never the unfiltered native state. Compare the preview's complete initial state against the playable campaign's initial state before any action is accepted; neural sessions additionally require the precheck's matching initial state. The preview is not a second game authority and consumes no orders. Record its SHA-256 in the report. Native observations are published before each subject decision's mathematical planner, and after the final campaign state is available. Resource and map readouts are labeled as observations, not continuous omniscience.

Manual control is the default for all six institutions; advice defaults off. A checked manual institution with advice disabled receives a mathematical recommendation and no neural pair sampling. Enable AI advice for a checked institution under Advanced settings to retain the existing configured neural recommendation. Unchecked institutions are autonomous and use their configured mode; all-disabled expression is mathematical. Auto-advance accepts the applicable recommendation without altering the frozen inference policy. If no neural stage is enabled anywhere, do not load model weights, create a sampler, run the precheck or access its cache. Record `NOT_REQUIRED` rather than a fabricated PASS for precheck and calibration; use zero phase gain. If neural expression is enabled, retain the original verified 20× cache, target inversion and fail-closed admission before orders can execute. No change to cache identity or evidence format.

The full matched mathematical baseline now runs after the interactive campaign rather than before its first order. Automated SC25/SC26A research campaigns retain baseline-first execution. Live Replay remains usable during initialization, gameplay and comparison; the full comparative report is published when both trajectories have finished. Closing the process before the comparison completes may leave only partial evidence. The displayed startup status distinguishes initialization, model loading, precheck, calibration, planning, gameplay and final comparison. The HUD remains inspectable while preparation runs; no order is authorized until the relevant native planner and, if enabled, neural admission have completed.

The original world-first HUD used an optional selected-system filter. The map-first extension below supersedes that filter with a contextual command surface; candidate scores, native execution, and the mathematical/security frontier remain unchanged.

Verification: 12 cache/orchestration regressions (including new interactive manual/assisted ordering, cache hit and mismatched preview blocking), two startup policy/observation tests, and three HUD/replay tests including Chromium with the HTTP bridge. Tests exercise actual modified orchestration and UI with fixture native and neural dependencies; the full SC25B/SC26A modules and native game source are absent from the supplied archive. Native game/GPU execution remains to be verified in the operator checkout. This extension changes startup, not mathematical forecasting cost, new game laws, personality semantics, or qualification.


## Map-first command surface

Install after `nanojev_SC26A_world_first_hud.zip`. The map is now the principal local command surface. It displays the existing native observation immediately, and shows a gold count on systems associated with eligible local orders for the pending institution. A dashed ring identifies the recommended order's mapped target(s). Click a system (or focus it and press Enter/Space) to inspect its resources and see its eligible orders without a filter toggle. Zoom toward the selected system, zoom out, or fit the entire map. These controls inspect observations only. Local order selection previews the corresponding directed connection for two-system orders; it does not represent a committed move or shipment. Execute local order submits the selected local candidate explicitly. The overview also retains Execute selected order and Accept recommendation. Locate recommended system navigates to the recommendation without accepting it.

The current pending `choices` array is the only source of selectable commands. Local action classification uses explicit native `order.k`, `order.i` and `order.j` fields: expand, recruit, relief, recon, escort, repair and decoy are single-system kinds; move, route, ship, cancel-route, attack, raid, trade and accept-trade are two-system kinds. Only observed system IDs are mapped; two-system orders appear at both observed endpoints with the original direction and candidate index unchanged. Wait, research, reform, offer, accept, break, grant and mandate appear in the separate civilization-wide command panel, irrespective of numeric values in their parameters. An unrecognized action kind or a missing map target appears in Other available commands rather than being hidden or assigned a guessed map target. Every pending candidate thus remains reachable through the HUD. No additional action, location, forecast, objective or legality is inferred by the presentation layer.

Browsing a different system preserves the selected order, which remains identified in the command overview. The local Execute button is available only when the selected candidate belongs to that system. Selecting a different local or global command changes the pending selection, not the native state. Replay switching preserves selected system, zoom, and pending order; only the existing explicit submission path authorizes execution. As before, the native scheduler determines which institution may act, and the backend checks decision serial, eligible candidate index and security frontier. Precheck caching, manual/assisted/autonomous policies, world-first initialization, and live replay are unchanged. This is not free-form movement or new game mechanics.

Verification in the preparation environment: six focused tests passed (two startup tests and four HUD/replay tests), including two Chromium interaction tests with the local HTTP bridge and fixture game/reader dependencies. Tests cover map-first contextual selection, order badges, directed route preview, zoom, explicit local/global submission, pending order preservation through Replay, and fallback access for unmapped/unknown kinds. The complete native game and live GPU were not run. The patch replaces only the exact latest HUD HTML, its regression test and this document; no Python runner or cache changes.

## Strategic command deck — map clarity, orders and feedback

Install after the map-first HUD patch. The map now uses a stable, spaced schematic with an 840×520 base viewport. Independently normalize the native observed coordinates, resolve overlapping node/label footprints, and use a deterministic grid assignment minimizing distance from the original schematic anchors when the crowded layout cannot be resolved. The map preserves all observed IDs and native links; display distances and positions are **not** gameplay distances or new game topology. Geometry is cached by observed IDs, names and coordinates, not ownership or stock values. Zoom and selected system remain under player control. Local orders are placed alongside the map rather than below it; system inventory remains below the network. No authorization comes from the presentation geometry.

Ownership is the default map layer. Fleet, Industry (capacity), Energy, Food, Ore, Parts and Equipment layers show observed values and magnitude rings, keeping owner colors. A missing field is `—` rather than zero; an explicitly unverified known value carries `*`. The layer uses the latest subject observation and not hidden native state. On consecutive verified observations, show observed control or numerical changes as annotations and in the feedback strip; a delta may include multiple executed orders or an economic tick and is not causal attribution to a particular order. Unknown or unverified values do not produce verified deltas. These annotations are not a fabricated movement animation.

Each authorized contextual, civilization-wide or fallback order has an Issue button; selecting its description still previews it without execution. Existing Accept recommendation and Execute selected order remain for preview/keyboard workflows. Attack, raid, break pact, cancel route, offer/accept pact, grant, mandate, trade/accept trade and unmapped orders require explicit confirmation in a dialog. Cancellation, browsing and Replay switching do not submit an order. The dialog is bound to the current decision serial and closes when that decision is superseded. All submissions use the existing token-protected `/api/choose` endpoint and native eligible/security frontier. One order per institution remains binding; stale/duplicate submissions are rejected. No new order kinds, institutional actions, or game rules.

The HUD now has six institution progress cards in the native rotating subject order for the displayed round. Completed status derives from subject action receipts; the active institution is determined by the observed/pending actor and session status. A choice submitted to the runner is not a completed action. `/api/state` projects `committedOrders` from the same complete newline-delimited native receipts used by live Replay. Only subject actions are exposed in this HUD projection; ticks still supply the existing round endpoints. Recent completed commands and green target markers identify the latest committed subject order (a green connection means a two-target order was executed, not a verified traversal or successful outcome). The last completed order and any observed state changes are distinct. Partial receipt lines, uncommitted recommendation files and rival orders do not enter this HUD action feed. Replay retains the detailed existing research evidence and controls.

Verification: eight focused tests passed using the available fixture dependencies and Chromium with the local HTTP bridge, including prior startup/replay/command tests, subject-only complete-receipt projection, crowded 18-system label overlap and extent checks, overlay unknown/stale values, verified delta display, progress, direct command submission, confirmation/cancel, and view switching. The exact map-first HTML and world-first Python play source were used as the patch base; native/GPU gameplay has not been rerun in this environment. The patch modifies only the HUD HTML, the read-only session snapshot projection, tests and this document. Precheck, model, calibration, mathematics, scheduler, game laws and replay execution authority are unchanged.

## Persistent on-map resource icons

The strategic command deck now shows a compact two-row resource belt on every observed system, without requiring a selected resource layer. Fleet (ship), Industry (factory/capacity), Energy (bolt), Food (grain), Ore (mineral), Parts (gear) and Equipment (shield) use local inline SVG glyphs shared with the map legend. All seven are visible by default, including parts and equipment. Ownership, command counts, recommendation and committed-order rings, native links and route previews remain intact. This is a presentation of the same native observation fields (`fleet`, `capacity`, `stock.energy`, `stock.food`, `stock.ore`, `stock.parts`, `stock.equipment`), not an additional information source. No hidden world values are fetched. Known zero remains a faded 0; missing/non-numeric values show a dash; known but explicitly unverified values carry an asterisk and dashed badge outline. Large quantities may use compact notation; exact observed values and verification status remain in the system detail and accessible descriptions/tooltips. Clicking a badge selects its system, never executes a command.

The geometry calculation reserves space for the complete resource belt and observed-change annotation rather than only the node name. The 840×520 schematic retains the deterministic placement and native network links, with zoom available for close inspection. On the 18-system smoke fixture the full node/badge bounding boxes fit within the view and do not overlap. Emphasis is optional in a collapsed section below the map: choosing a metric highlights that metric and its magnitude ring without hiding any other resource badges. Consecutive verified observations use the existing delta authority; changed badge values are underlined and colored green/red, including changes in non-emphasized resources. Hover text and the existing feedback strip explain the observed delta; no inference about causal attribution or stale-resource changes is made. Selected-system inventory, contextual orders, direct issue/confirmation, institutional progress and live Replay remain unchanged.

Verification: the supplied 2026-12-12 NanoJev snapshot matched all four files of the installed strategic command deck patch byte-for-byte. Eight focused tests passed, including the startup and HUD/replay regressions and Chromium's crowded-map fixture (18 systems × 7 resources), full footprint bounds/non-overlap, icon/legend rendering, missing/zero/stale distinctions, selection without submission, optional emphasis, verified positive and negative changes, stale change exclusion, order confirmation and Replay switching. Browser testing uses the existing local HTTP bridge and fixture observations, not a new native/GPU campaign. The patch contains only the HUD HTML, its test and this document. No change to Python execution, calibration, cache, game laws or inference.

## Rounds / Realtime game pace

The new campaign form has a Game pace selector, defaulting to Rounds (the previous behavior). Rounds waits indefinitely at a manually controlled institution unless the player explicitly enables Auto-advance. Autonomous institutions never require a player acknowledgement in either mode. Realtime provides a configurable command window (default 15 seconds, integer 0–300). When a manual institution's recommendations and eligible orders are ready, the server starts that decision's monotonic deadline. The player may choose any existing authorized order before expiry. On expiry the server selects the existing recommendation, including the deterministic mathematical recommendation for an unassisted manual institution. Zero seconds delegates immediately, allowing an uninterrupted AI-driven campaign. To use neural personalities rather than mathematical delegation, configure autonomous institutions or enable advice as before; realtime does not itself enable neural inference. Computation time, world preparation and calibration are not charged against the player response window.

The HUD displays the live clock mode and the remaining whole seconds, refreshed by the normal state polling. Switch to Rounds to pause the command clock; autonomous/in-flight orders still finish under the native scheduler. Switch back to Realtime to start a fresh response window for a still-pending decision. A switch does not submit an order, does not reopen an expired or already accepted decision, and does not start another campaign. The existing Auto-advance control may still delegate immediately in either mode. Viewing Replay, zooming, changing resource emphasis, browser reconnection and inactivity do not affect the server deadline. If a confirmation dialog outlives a decision, its stale submission is rejected; the player must confirm before the server deadline. The deadline, explicit submissions, auto delegation and mode changes are arbitrated under the same condition lock and by the same serial and candidate frontier. A late player order cannot overwrite a timed-out recommendation. This is realtime pacing of the existing sequential rounds, not concurrent independent institutional clocks, additional orders or continuous-time native game laws. It proceeds at actual evaluation speed, not a guaranteed number of rounds per second.

Configuration accepts old clients without clock fields, preserving Rounds and the 15-second default. A token-protected `/api/clock` endpoint switches pace; `/api/state` exposes `clockMode`, `realtimeSeconds` and `remainingSeconds`. Initial mode/window are in the run plan; completed report includes clock switches, per-decision opening and selection modes, `orderSource=timeout` for expired manual decisions and a separate timeout count. Existing receipt and replay machinery distinguish timeout from player and ordinary auto selections. No change to the cache key, neural admission, mathematical planner, calibration, eligibility, native transitions or schedule. Manual math-only realtime still bypasses model loading/precheck. Inference-enabled play retains the existing precheck cache and calibration gate.

Verification: 27 focused tests passed, including cache/startup/HUD regressions, server expiry without a browser, deadline race, manual choice before expiry, same-mode non-reset, pause/resume, zero-second delegation, token-protected clock switching, Chromium Replay switching without clock reset, and three complete rounds with 18 timed-out subject orders and 57 transition receipts in the mocked native campaign. Chromium uses the existing HTTP bridge. No real native/GPU campaign was executed during this patch. Install after persistent map icons; the previous resource belts, optional emphasis, contextual commands and live Replay remain intact.

## Fog of War — default off (2026-12-12)

The new-campaign checkbox defaults to unchecked (`fogOfWar: false`). Older
configuration requests that omit this field also default to false. The live map
has a `Fog of War: Off / On` button. The session controls presentation only:

- Off: show the actual native fleet, productive capacity, population and all
  five resource stocks for all three polities. Values are projected from the
  same native state used for the HUD observation, including the initial world,
  subsequent subject-institution planning observations and the final state.
  The map and system details identify this as full-map actual state. This is a
  last-observation snapshot, not a continuously sampled independent world.
- On: restore the existing actor-limited observation exactly, including unknown
  stocks and stale or unverified reconnaissance. Public topology remains public.
- A missing full-state snapshot must not be replaced with guessed values. The
  HUD retains native observations and the button explains that full state is not
  yet available.

The full-map projection is copied separately from the original observation;
only the player-facing state response uses it. The planner, paired inference,
forecasts, opponent behavior, legal orders, eligibility, security frontier and
native state transitions continue to use their original inputs. The toggle does
not write intelligence reports, alter the pending decision, reset the realtime
clock, restart a campaign or change the precheck cache identity. Existing Replay
remains the research view; this is not an information-security or multiplayer
secrecy boundary. Changes to presentation do not count as resource changes;
resource delta comparisons restart when changing visibility. The initial option
is recorded in the play plan; live visibility changes do not affect execution
receipts or deterministic replay.

Verification: 31 focused tests passed, including native initialization of all
18 systems and an actual native research order transition using the supplied
game snapshot, projection isolation, backward-compatible defaults, clock and
order preservation, token-protected toggle endpoint, cache regression, and
Chromium HUD toggling (fixture observations through the existing HTTP test
bridge). No full live GPU campaign was run. Test command from `nanojev/`:

```powershell
& $py -m pytest -q --confcutdir=tests tests/test_sc26a_fog.py tests/test_sc26a_clock.py tests/test_sc26a_startup.py tests/test_sc26a_hud.py tests/test_sc25_precheck_cache.py
```

For Chromium coverage set `SC26_HUD_CHROMIUM` to the installed Chromium
executable (and `SC26_HUD_BROWSER_BRIDGE=1` only in a test environment that
blocks direct loopback browser navigation).

## Live committed activity and settling resource deltas

The map previously received updates at subject-institution planning boundaries,
which could conceal intervening rival orders. The existing SC19E campaign now
accepts an optional `on_commit` observer, invoked only after native validation
and the flushed action/tick receipt. The SC25 play adapter supplies a fresh
subject observation from the committed state; the SC26A session updates its
separate display projection. This includes all 18 institutional actions and
one economic tick per round, not just the six subject decisions. Automated
campaigns without the observer continue through the unchanged native loop.
No planner input, decision, order, schedule, clock, native transition or replay
law is changed. The observer incurs one native view call per committed transition,
not a model inference. The session retains a bounded 128-transition display
buffer. The original complete replay receipts remain authoritative.

The HUD uses commit sequence numbers to consume each update once. Known,
verified numeric changes appear beside the relevant resource glyph in red as
signed differences, e.g. `15+1`; the actual total remains 16 in the tooltip and
selected-system detail. A subsequent change before settling can accumulate
against the same base (e.g. `15+3`), provided the receipt endpoints form a
continuous chain. The temporary number fades during its final 650 ms and
settles into the actual total after 2.8 seconds of display time. The expiry
clock is independent of polling and native game progression. The activity line
reports the most recent visible committed authority or economic tick and the
world-transition count, including orders which have no resource delta. Rapid
changes can aggregate between polls; the animation is not an event-by-event
slowdown or a substitute for the full replay. A new browser or visibility-mode
change starts from the current baseline without replaying old animations.

Fog off uses actual committed map values for all three civilizations. Fog on
compares verified limited observations only; it does not expose the full-state
deltas, stale numbers, unknown-to-known changes as production, or rival
identity for observed-only change events. The display does not mutate any
reconnaissance report or planner observation. The full research replay remains
separate. Neither the animation nor its expiry can submit a command or reset
Realtime/Rounds pacing. The existing source-bound precheck cache is preserved;
because SC19E's source hash changes for the commit hook, neural configurations
will miss the old identity once and then reuse the newly passed cache. Pure
manual/mathematical play still needs no neural precheck.

Verification: 39 focused tests passed, including a real one-round native
campaign (19 flushed commits, 12 rival orders, one tick; subject wait policy for
this integration test), exact final map projection, verified/hidden delta
separation, zero-input clock campaign, cache tests, and Chromium fixture tests
for `5+1`, accumulation to `5+3`, fade/settle to `8`, negative changes, polling
and visibility reset. Browser testing used the existing loopback test bridge.
Two historical tests in `test_sc26a_play.py` were separately confirmed to fail
against the unchanged Fog of War baseline; they still require the obsolete
pre-world-first startup fixture and button label. They are not changed here.
No full live GPU campaign was executed.

```powershell
& $py -m pytest -q --confcutdir=tests tests/test_sc26a_live_deltas.py tests/test_sc26a_fog.py tests/test_sc26a_clock.py tests/test_sc26a_startup.py tests/test_sc25_game_smoke.py tests/test_sc26a_hud.py tests/test_sc25_precheck_cache.py
```

## SC26A — Visible action log

The player HUD includes a compact scrollable Activity feed on the left of the
star-system map at desktop widths (above the map at smaller widths). Newest
commits appear first, with round, civilization/institution, human-readable
order, player or delegated source where recorded, and a compact summary of
verified resource changes. Economic ticks are shown separately. This is a
player-facing readout; the research Replay remains unchanged.

The feed consumes the existing native commit observer after validation and
receipt flush. It retains every commit in the bounded campaign (maximum 570
for 30 rounds), even beyond the map animation's 128-event window. Pending
recommendations, planning, precheck, and matched-control simulation are not
log entries. Multiple actions between polls are retained individually.

Visibility is projected on the server at read time. With Fog of War off,
show every committed order, including rival orders without resource changes.
With Fog of War on, show own orders, economic ticks, and verified observable
resource changes; do not disclose the identity, institution, action key or
hidden resources of a rival. Observable changes are not assigned a guessed
cause. This conservative rule uses the existing native observation boundary;
there is no separate native rival-order visibility entitlement. Toggling fog
reprojects the complete historical feed to the selected visibility mode, not
just future entries. The existing unrestricted research Replay is separate.
The feed is in-memory for the current session; the durable native action
receipts and replay remain the authority for completed campaigns. UI polling
and view changes neither submit actions nor reset the clock. The precheck
source binding does not include this presentation module, so this patch does
not invalidate otherwise matching cached prechecks.

Verification: 25 focused tests passed including Chromium with the established
local HTTP bridge (fixture play, fog toggle, history, live deltas, clock and
startup), plus one real native one-round action-log test matching all 19
committed receipts, including 12 rival orders. No GPU campaign was rerun.
