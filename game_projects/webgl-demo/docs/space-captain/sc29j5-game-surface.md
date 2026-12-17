# SC29J5A — Question-driven live game surface

## Requirement

Space Captain must be the experimental laboratory for self-organizing MCEL applications. The existing smoke surface must evolve into the game, not be replaced by a second game implementation. The player should encounter interesting, actionable questions as they emerge. The native execution clock, simulation clock and human presentation clock are distinct.

## Evidence and design

SC29J4 evaluated 21 presentation arms on seed 62028417; 42/43 requirements have candidate source evidence, not qualified implementations. Nearly all workspace switches occurred within a single simulation clock. Thus this first live experiment does not hardcode a winning policy or force an automatic full-screen change. A generic question arbiter accepts semantic question identities and alternatives, tracks observed openings by participant and role, and recommends workspace priority with the seven SC29J4 candidate policies and three retention intervals. The application-specific provider maps observed native kinds to provisional human-readable questions and related workspaces; unrecognized operations are retained in an explicitly named workspace. Same-clock past workspaces and pending institutional roles remain visible as context, not falsely current legal actions. No hidden observer state is used in the recommendation. Live forecast-survival inputs are unavailable: the arm records unknown and uses stable fallback. The rank-fusion default is an experimental setting, not a qualified winner.

The existing MCEL compiler/host, generated observation regions, native map, instruments, fog and replay are reused. A local experimental question-workarea adapter mounts alongside the existing map. This is a shim, not yet a canonical MCEL command capability or navigation runtime law. SC29J5A1 replaces the question tabs with a single ranked vertical semantic-card stack. Every currently actionable question is visible simultaneously. The shared arbiter returns cardOrder and recommendedQuestion; the browser does not compute a competing ranking. The highest-priority card is marked Recommended in its upper-right header. Retention preserves the existing winning workspace for the first card only; remaining cards are ordered by individual policy score, unknown scores last, then stable question identity. A single available action is displayed with a direct button, while multiple alternatives retain their selector within the card. No separate follow-recommendation or all-questions control is required. The semantic-cards stack marker reuses the existing MCEL visual vocabulary; dynamic card ordering remains an experimental shim, not a change to the canonical compiler. Native action alternatives are selected and committed by the host; stale revisions are rejected. Selecting a star can select a matching alternative if the user has not already chosen one. No legal native action is hidden solely because it lacked an SC29I rank. The historical map is read-only; earlier presentation records are shown when available at the exact receipt. The separate presentation revision ledger retains no-action decisions, including multiple checkpoints at one receipt. Per-revision history scrubbing and interactive fork creation are not yet implemented. SC29J1 remains the existing counterfactual branch tool.

The map and questions are composed side by side at wide viewports and stacked at narrow viewports. Experimental controls are collapsed by default. Priorities and pacing are candidate settings, not evidence of enjoyment. Manual pacing pauses at actionable human slots and at explicit clock/round boundaries. Advance-boundaries mode automatically advances only at boundaries, never selects a human action. Empty/passive slots are recorded; an observed idle captain with no legal action is shown as an unresolved question, not inferred to be stranded. Institutional legality is established at the actual turn; no future role is granted an actionable preview that could become stale.

## Start

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_game_surface --open --clocks 64
```

The default hotseat mode gives the human the native captain and institutional decisions for all three civilizations. This is manual calibration, not single-player AI competition. A focal-control mode allows play as one polity while the other polities explicitly pass/wait; it is a passive control, not a competent opponent:

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_game_surface --open --clocks 64 --mode focal-control --polity 0
```

The separate launcher invokes the same generated MCEL surface, rather than altering the installed SC29I replay launcher or authoring a second engine. Use Ctrl+C in PowerShell to stop and independently verify all committed native receipts. The session is local; existing fog is a presentation filter, not an information-security boundary. Hotseat is intended for deliberate inspection of all participants. Do not expose the host on a network.

## Acceptance

```powershell
python -m pytest -q --confcutdir=game_projects/space_captain/tests game_projects/space_captain/tests/test_mcel_space_captain_game_surface.py
python -u -m game_projects.space_captain.tools.mcel_space_captain_game_surface --browser-test --clocks 4
```

Local evidence: six protocol/arbiter tests pass. Generated MCEL host compiled using the supplied repository snapshot. Actual Chromium document rendering and interactive question navigation, command, historical lock, live return, pass and three viewport overflow checks passed using an explicitly mocked fetch/native protocol fixture. Direct localhost browser navigation was blocked by the sandbox. The native SC29I engine and full current source were not available for live execution; native browser acceptance is outstanding. The `--browser-test` runner uses the real engine and direct HTTP; it does not fall back to the fixture. A failure is retained and reported. Current acceptance is an initial native command/browser smoke, not qualification of every operation or of fun.

## Reports

`runtime/reports/space-captain/SC29J5-game-surface/run-...` retains the source fingerprints, compiler report, workspace plan, native initial/final state, committed journal, all decisions with offered alternatives, presentation checkpoints and interactions (elapsed wall time, workspace, policy, retention, pacing, question selection, map selection, seek and return). Native command outcomes are never replaced by telemetry. Replay is verified on session exit. The UI does not train on historical selected AI actions. A fresh start uses native origins v2.

## SC29J5A1 acceptance

Nine protocol/arbiter tests pass (including all-card ranking, one recommended card, retention, and unknown-forecast handling). A Chromium DOM fixture with the Python session protocol and a mock map verifies simultaneous visibility of three cards, policy changes, singleton direct controls, lower-ranked native-protocol action selection, historical command lock, return to live, and three viewport widths. This fixture is not actual native engine or generated map acceptance. The native browser acceptance checks have been updated to inspect the actual ordered cards against the backend recommendation, rather than clicking tabs. Run the same `--browser-test` command on the installed repository. The recommendation remains an experimental presentation priority, not a qualified forecast of strategic success. Unresolved observations are retained below the ranked actionable cards and are not falsely scored.

## Remaining work

Bind the exact installed SC29I policy for autonomous rivals and human delegation after inspecting its callable contract. Do not silently substitute the earlier navigation-only pilot or a scripted AI. Bind actual conditional forecasts and information/urgency operands to the shared arbiter; mine human interaction evidence and compare multiple seeds. Extend cross-institution question aggregation and explain mathematical feasibility, including the unmatched `unresolved-question:institution-feasibility` requirement. The current shim does not implement a complete dependency explanation, canonical MCEL navigation or full question resolution. Qualify these mechanisms before transferring them into the shared MCEL runtime. No production, L27, human usability or early-intelligence admission is made.

## SC29J5A2 — Selection and composition

Supersedes the A1 arrangement: ranked cards belong to the generated right-hand tools zone, not beside the map within the primary workarea. The three existing intelligence categories (system and captain intelligence, civilizations, committed activity and consequences) share that same selection rail. A card summarizes its question and available alternatives; selecting it composes its actual action controls in the left workspace. The native map remains a shared contextual instrument in the left workspace. Selecting an intelligence category opens the original live MCEL region in the left workspace, not a duplicated readout. Only the selected detail panel is visible; the former tools tab controls are removed. Recommendation order and user selection are independent. The initial/fallback selection is the highest-ranked available question; explicit information selections persist across decision checkpoints, and question selection persists while its identity and participant/role context remain available. Historical observations are selectable but native commands remain disabled. No change to native rules, mathematics, action permissions or canonical compiler; this is a scoped experimental composition shim.

Acceptance: all nine protocol/arbiter tests passed unchanged. The generated MCEL host compiled and Chromium exercised the actual generated regions and map using archived initial conditions and a simulated native protocol. Verified both zone placements, all ranked cards and information selectors, selection independent of rank, policy change preserving selection, all three original intelligence panels appearing in the left workspace, no command controls in the right card rail, singleton native-protocol action selection, historical read-only protection, return to live, and three viewport widths. Native engine and direct HTTP/browser acceptance on the installed repository remain outstanding; use the existing `--browser-test --clocks 4` command. Human playability and generalization remain unqualified.

## SC29J5A3 — Owned navigation and protected primary work

Supersedes A2's placement. The reported regression showed that putting the navigation in the tools zone and prepending selected readouts to the workspace displaced the map and removed the independent activity rail. Code Editor's `code-editor-layout-contract.js` distinguishes `navigation`, `primary-work`, `owned-primary-surface`, and `evidence-history`, with `owned-remaining-track` containment and a non-collapsing primary. Apply that pattern to the existing generated Space Captain workspace, without importing Code Editor's application-specific contract or changing the shared layout planner.

The generated workspace owns a bounded navigation/primary split. Ranked question cards and all three information navigation points are to the left of the map when the owned workspace has sufficient width; they stack in a bounded scrollable track at narrow widths. The primary track owns the original galaxy region and a separate selected-detail subsurface beneath it. Both tracks have independent scroll ownership; no selected intelligence readout can grow the map's track or displace it above the fold. Map graphics appear ahead of the map controls within the map region to preserve visibility on short viewports. The original activity panel stays in its generated tools zone, visible for every selection. Selecting Activity highlights that panel and shows a short contextual note in the detail slot, not a second activity list. Inspection and civilizations use their original bound region instances in the selected-detail slot. All native command and ranking logic is unchanged. The outer generated layout still controls the workspace/tools placement, including its narrow-screen fallback. The inner owned layout is an explicit local experimental adapter using the Code Editor contract vocabulary and scoped CSS, not a new canonical compiler capability.

Acceptance: nine existing protocol/arbiter tests passed; JavaScript syntax and Python compilation passed. Generated MCEL host compiled from the available snapshot, and Chromium exercised the actual generated map/regions with archived initial state and the existing simulated native protocol. Selecting each information item preserved navigation/map/activity geometry; selected intelligence opened in the owned detail track; refuel committed through the fixture; historical commands were disabled and return-to-live worked. Four viewport sizes (1600x1000, 1250x476, 1024x768, 430x932) had no horizontal document overflow. Native live HTTP/browser acceptance remains outstanding: the supplied snapshots lack the NanoJev resident engine, and sandbox Chromium blocks localhost navigation. Run the updated `--browser-test --clocks 4` on the installed repository, including regression checks for protected track ownership and the short viewport. No production or human usability qualification is implied.

## SC29J5A4 — Hierarchical application and game navigation

The paired Space Captain source now authors an application navigation region, with a renderer-local `application-view` state and a `switch-application-view` selectView intent. The verified MCEL workspace plan supplies the leading navigator zone and generated Current Game / Current Configuration buttons, rather than introducing a competing shell or prescribing global grid coordinates. Current Game owns the existing primary map and bounded selected-detail track, and the question/information navigation subsurface is trailing when sufficient width is available. At compact widths the owned tracks stack and the generated planner supplies the application navigation disclosure and trailing/bottom activity. The original evidence rail remains independent in both application views.

The existing game adapter projects the canonical mode state into two mutually exclusive workspace surfaces. It keeps both mounted, so view selection does not recreate the map, discard the selected question or restart the native game. Current Configuration owns the existing presentation policy, retention clocks and pacing controls, plus the launch-bound seed, clock limit and control mode (read-only). Changing presentation settings reuses the existing mathematical arbiter. Automatic boundary advancement is suspended while configuration is selected and resumes under the selected pacing policy on returning to Current Game. No new native command is issued by view selection; command handlers refuse execution outside the game view. Application-view transitions are recorded as interaction telemetry, not native receipts. No invented scheduler or autonomous intelligence settings: those are still unbound. The mode/navigation intent is canonical paired-source MCEL; the internal game-owned composition remains a local experimental adapter, not a general compiler extension.

Acceptance: generated compilation and verified workspace plan contain the navigator, workspace and tools zones. Eleven automated checks (nine protocol/arbiter and two paired-source/instrument contracts) passed. Chromium exercised the generated application mode buttons, exclusive views, retained selection/settings, unchanged native session hash/revision while navigating, policy-dependent card ordering, three existing information views, refuel via the simulated protocol, historical read-only behavior, return to live and four viewport sizes without horizontal document overflow. Real native engine and direct HTTP/browser acceptance remain outstanding; run `--browser-test --clocks 4` on the installed repository. The patch is based on the exact A3 adapter and the supplied paired-source snapshot; do not force application if the paired source has drifted.


## SC29J5B — Focal play with deterministic opponents

The default launch is `--mode focal-ai --polity 0` (Union). The player receives only their own captain and institutional decisions; all rival slots use the existing SC29I captain decision and native own-economy forecast institutional policy. The native receipt order and explicit clock boundaries remain authoritative. `--polity 1` or `--polity 2` selects a different player; `--mode hotseat` retains manual control of all civilizations; `--mode focal-control` retains the passive-rival calibration control. No neural model calls are introduced. Rival actions and policy evidence are recorded in the existing decisions report. The policy is experimental, not a claim of early-intelligence or production qualification. A missing policy or mismatched forecast blocks the session rather than silently substituting passive opponents. Current Configuration identifies the player and rival policy; selection is fixed at launch. `--browser-test --clocks 4` exercises the default focal mode.

## SC29J6 — Map-first play

Run `python -m game_projects.space_captain.tools.mcel_space_captain_game_surface --open` from the repository root. Union is the default human player. The other civilizations use the SC29J5B deterministic policy. The game, NanoJev and main components must be present together.

Choose a star or use the destination list. A dashed green course previews the legal travel order and the fuel expected after travel. Press Travel to commit. A ship marker and progress bar track the trip as you advance time. After arrival, inspect the next available orders. A recommendation ranks a question and does not select a destination. Only the engine determines which actions are legal.

Drag to pan, use the wheel or minus/plus to zoom, and turn the map in 15-degree steps. Fit restores the initial framing of the active plane. Layers & replay exposes other planes, overlays, fog, spatial readouts and the journal. Historical frames are read-only. Use Return to live before ordering. The camera is local to the smoke page. Motion follows the browser reduced-motion setting.

The generated MCEL navigator, workspace, activity region, mode state and instruments remain mounted. The local bridge places navigation above the map and activity below it, superseding the earlier side-rail arrangement. The existing visualization projects the same coordinates for lanes, ships and systems. The shared experimental instrument shim defers responsive size updates to the next animation frame. No production compiler or game law changes are required.

Design references include the [Civilization VI manual, interface chapter](https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/289070/manuals/CIV_VI_25TH_ONLINE_MANUAL_ENG.pdf#page=28) for map focus and contextual controls and [Game Accessibility Guidelines](https://gameaccessibilityguidelines.com/ensure-no-essential-information-is-conveyed-by-a-fixed-colour-alone/) for pairing color with labels and symbols.

Run `python -m game_projects.space_captain.tools.mcel_space_captain_game_surface --browser-test --clocks 4` for native Chromium acceptance. Inspect browser-acceptance.json, captures and the replay result in the reported run directory. These checks measure behavior and geometry. Player comprehension and campaign balance still need playtesting.

## SC29J5A7 — Functional browser campaign

The game-surface browser harness now drives the configured campaign to its clock limit in focal-ai mode. The existing `--browser-test` first performs its interaction/layout regressions (including the scripted refuel and next pass/boundary), then completes the remainder of that same session. For a clean playthrough, `--play-test` skips those scripted regression orders and starts SC29I control of the focal civilization from revision zero. Both use the actual generated MCEL question cards, selects, order buttons, pass button and advance-time button. The existing SC29I deterministic rivals remain unchanged. The test reads the current native legal view and own-economy forecast to choose the focal action; it never submits orders directly to the session or HTTP endpoint. Presentation recommendation rank is not an action policy. A policy abstention or WAIT uses the visible pass button. Normal interactive `--open` remains manual.

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_game_surface --play-test --headed --step-delay-ms 300 --clocks 64
python -u -m game_projects.space_captain.tools.mcel_space_captain_game_surface --browser-test --clocks 4
```

`--play-test` supports any focal polity in focal-ai mode. `--headed` (or `--open` with a browser test) shows the automated browser; `--step-delay-ms` is optional viewing time, not a readiness mechanism. Headless is the default. The run records every verified browser submission in `browser-playthrough.json`, including selected native action, policy reason, revisions, clock and state hashes; `campaign-complete.png` captures the terminal surface. It checks the actual HTTP request, response, committed human decision and time-boundary receipt, refuses revision or action drift, fails on page errors, and bounds progress by the configured clock count and actor population. The existing native journal replay still runs at the end. Browser failures retain the playthrough evidence and, where possible, a failure screenshot. Fixture tests verify the read-only plan, abstention and complete simulated transport campaign; they are not evidence of native engine or live Chromium success. The supplied main repository snapshot does not include NanoJev, so run the native browser acceptance locally. Completion is not proof of strategic competence or game balance.

## SC29J5A8 — Spaceopedia and functional campaign audit

The game navigation now exposes a read-only **Spaceopedia** modal. It uses the standings projected from the exact immutable native receipt currently displayed, not UI estimates, and does not advance time or submit orders. It also works on historical receipts and at campaign completion. While the modal is open, automatic boundary pacing is suspended. Fog-on displays the player's own exact values and public comparative ranks across all civilizations; fog-off exposes all rows for observer analysis. This is deliberate aggregate-rank disclosure; it does not change the existing experimental fog security boundary or native captain knowledge.

Standings include owned systems, populated non-capital colonies, population, infrastructure capacity, fleet, technology, legitimacy, unrest, internal routes, captain fuel, surveyed systems, known-depot fuel margin and individual goods stocks. Ties share competition rank; lower unrest is better; missing values never become zero. Overall rank is the lowest sum of seven equal-weight competition ranks: population, colonies, capacity, fleet, technology, legitimacy and unrest. It is a descriptive index, not a native victory condition, and is unranked if any core dimension is missing. Fuel margin uses the SC29I eligible-depot rule and known navigation costs, with the capital reserve of two fuel; no margin is claimed when travelling or no eligible depot cost is available. Legal travel counts and native global metrics are retained in the audit, not used in the overall score.

The functional campaign retains `campaign-audit.json` with initial/final standings, a full receipt timeline, last checkpoint per clock, action counts by civilization/role, focal automated policy reasons, risky choices and their offered alternatives, and the first measured negative fuel margin or no-safe-mission policy decision when present. Native world production and losses are recorded as global metrics; they are not misattributed to individual civilizations. The audit identifies candidate failure points but does not prove that a different action would have prevented the outcome. Native replay is still required for qualification. `--play-test` checks the actual modal at the initial and terminal receipts, verifies both fog modes at start and writes `spaceopedia-final.png`. `--browser-test` includes the same initial modal checks. No native simulation or policy weights are changed.

### Spaceopedia naming

The visible navigation, dialog, accessibility labels, browser checks and final screenshot use Spaceopedia. The existing `sc29j5.civopedia.v1` data schema and internal DOM and interaction identifiers remain unchanged for compatibility with existing campaign reports and consumers. This is a naming-only change; historical graph and sustainability enhancements are separate.

### SC29J5A9B — Spaceopedia strategic intelligence

Spaceopedia remains a read-only instrument on the existing MCEL game surface.
Its historical selector uses the same native receipt standings as the campaign
report, displaying the last available receipt of each clock at or before the
selected replay observation. Missing values interrupt the chart; rank 1 appears
at the top. The player can compare the current ranks and changes since the true
initial receipt, including the final campaign observation. Fog-on presentation
shows only the focal civilization's exact values, history and warnings; fog-off
adds rival values and series, and cumulative world activity counters. As before,
local fog is a presentation convention, not a security boundary.

The additive `strategic` object on each civilization contains measured changes
from initial state, rank improvement (positive is better), capital energy,
installed specialized capacity by resource, policy-eligible depot count and
return-margin status. The latter distinguishes travel, no eligible depot,
unmeasured margin, negative margin and nonnegative margin. The eight-energy
capital cutoff is the existing SC29I policy rule, not a native travel prohibition.
Installed specialized capacity is not measured output or a production forecast.
Warnings are descriptive tests on stocks, depots, fleet and population, not causal
attributions or policy inputs. Gross per-civilization production/consumption
remain null: the supplied native state exposes aggregate world counters, not a
verified per-polity resource-flow ledger. Stock changes are net changes and can
include transfers, expedition loading, production, consumption and ownership
changes. Population on owned systems excludes expedition population; a decrease
is not by itself a death count. Fleet strength is not the captain's ship.

`campaign-audit.json` retains its prior schema and adds `strategicComparison`
(final per-polity diagnostics) and `firstStrategicWarnings` (one first receipt
per polity and warning code). No ranking weights, game mechanics or AI decisions
change. Browser acceptance checks selected historical metrics against native
receipt data, both fog scopes, warning codes, existing standings, and unchanged
native revision/hash/receipt count. The automated campaign takes the final
Spaceopedia screenshot as before. Native play and replay must be rerun with
NanoJev present; isolated protocol/Chromium tests are not native qualification.

## SC29J5A9C — Performance instrumentation only

The live launcher and automated campaign emit `SC29J5 PERF` on stdout every 60 wall-clock seconds and at normal final reporting. No command, pacing, engine, policy, standings, ranking, checkpoint frequency or history logic changes. The heartbeat runs independently of native and browser waits; it reports the last observed clock/revision, transition/decision counts, replay progress, active operation ages and completed phase statistics. The compact stdout includes the largest interval phases and detailed timings; `performance.json` retains the full interval and cumulative tables in the existing run directory. Counts, sums, means, maxima, failures and measured HTTP response bytes are included. Timings are inclusive (nested/concurrent phases overlap); native round trips include IPC/serialization, report writes include serialization plus disk I/O, and Python process CPU excludes Node and Chromium. Browser JS counts separately time state acceptance, map replacement, UI updates, Spaceopedia rendering, body decode and MCEL settling; these are not GPU paint times. The automated browser drains bounded timing counters after each submitted revision and Spaceopedia checks; manual play does not collect those client-side counters into the report. Diagnostic collection itself is timed. Native replay is measured separately. The existing game report and audit remain unchanged except for updated source fingerprints. Full native performance evidence must come from the installed NanoJev engine.
