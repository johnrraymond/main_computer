# SC29J7 — First integrated contested-alliance encounter

## Objective

Qualify one complete native strategic encounter and its prospective Holodeck rehearsal before generalizing arrival generation. The independent settlement requests food and diplomatic contact. A rival captain independently seeks exclusive access to its fuel. The player can deliver aid, propose an alliance, trade, wait, or leave via existing travel orders. A successful alliance changes usable native fuel and depot stock; a rival treaty denies the same access to the player.

## Run

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_game_surface --arrival-encounter --open
python -u -m game_projects.space_captain.tools.mcel_space_captain_arrival_integration --seeds 5
python -u -m game_projects.space_captain.tools.mcel_space_captain_arrival_integration --browser --headed
```

The opt-in flag is deliberately restricted to the Union / focal-ai interactive campaign. The dedicated integration tool uses the same authority and checks matched intervention and waiting branches; browser mode drives real UI controls and verifies their HTTP/native results. The ordinary game retains the existing native authority; its Holodeck now loads the same 3D renderer and generates local rescue encounters. If Chromium cannot load the local server, the browser run reports failure rather than substituting a protocol fixture.

## First playable sequence

1. The opening public beacon identifies the independent settlement's system. Select that system in the native Travel card. The rival independently issues an ordinary native travel order.
2. Before departure or during travel, click Holodeck. It generates a prospective contested-alliance decision tree from the captain's observation, not the rival's hidden state. The generated exercise launches a walkable first-person diplomatic chamber through the existing WebGL geometry writer, camera, shader and gameplay-pack command harness. Approach the physical relief depot, local authority, trade officer, fuel depot, observation console or departure airlock to perform the legal action. Aid, trade, negotiation, and withdrawal produce different consequences; the server grades and records the trajectory. Closing or completing the rehearsal cannot mutate the live campaign.
3. Advance time and arrive. Use the native diplomacy cards to deliver food, offer a treaty, trade, wait, or travel elsewhere. Native receipt replay covers the rival's actual actions as well as the player's actions. The local authority accepts an offer only if the offer meets its threshold and exceeds the competing trust score.
4. When aligned, the settlement grants exclusive access to its finite fuel reserve. The captain's actual fuel increases on refueling, the settlement stock decreases, and the native energy ledger records the transfer. The relationship persists after advancing the clock. Waiting lets the rival act, which can foreclose the player's alliance opportunity.

## Authority and limitations

The historical SC13A/Origins engine fixes three major polities, eighteen institutions, and eighteen systems. SC29J7 does not pretend that a fourth polity can be added to that array without revising its institutional scheduler. Instead, a game-owned Node entry point delegates to the existing Origins authority and extends its hashed native state with one independent sovereign settlement. The location is reserved from native claim/colonize operations in the opt-in law. Legacy map geometry remains in the system table; its unowned sentinel is not an invitation to annex the settlement. This entity is not yet a full economic/institutional civilization or a participant in the legacy pacts table.

The local law is `native/sc29j7_encounter.js`. Live orders and forecast branches use the same `transition`, `localLegal` and `tick` functions. The resident protocol delegates ordinary native commands, maintains before/after hashes, and validates the full native state plus the settlement ledger. Food aboard each captain comes from the respective native home stock at initialization, recorded as a native food sink and in the separately conserved encounter ledger. Local stock is explicitly initialized in that ledger; exported energy is debited there and credited in the legacy energy source ledger. No food or energy is created by a treaty. Local production, consumption, population loss and exported fuel are explicit. The rival's alliance priority applies to its legal native captain slot; otherwise the established deterministic policy is retained. Its offsite priority uses the public beacon and its own visited-system knowledge.

Holodeck projections are bounded three-tick hypotheses. They do not execute live commands. They vary rival arrival timing and use the bulletin or local observed facts, with hypothetical counterpart cargo and local ledger reconciliation. They use a known return-cost estimate and require a viable player-alliance path; if none exists or the destination is elsewhere, the Holodeck generates a prospective spatial rescue encounter instead. Navigation decision trees remain available to the preparation laboratory but are not launched by Holodeck. This is not a probability model or an exact future-state predictor. Rival fuel, long-term settlement economics, general dynamic treaty rules, other civilizations' institutional policies and full four-dimensional causal forecasting remain unqualified. The prototype favors reachable, balanced travel distances rather than attempting to populate the entire universe with independent civilizations.

The live encounter still uses existing strategic cards. SC29J7D adds the first bounded three-dimensional Holodeck presentation. The native forecast provides typed actions, rival presence, departure state and local inventories; the browser composes a diplomatic chamber from shared renderer primitives, enables only legal nearby interactions, and advances the existing pack harness. It sends the resulting action sequence to the existing authoritative rehearsal grader. It does not invent new simulation rules. Layout is a fixed reusable room template, with generated actors, legal interactions, supplies and treaty state; arbitrary 3D level synthesis, animated character dialogue and first-person live arrival remain unimplemented. See the controls and qualification boundary below. SC29J7F still requires a controlled preparation/no-preparation experiment with held-out arrival conditions. No preparation benefit, human usability, or production admission is claimed.

## Evidence

The qualification tool retains initial/final state, native journal, decisions, generated plans, graded trajectories, and per-branch integration summaries under `runtime/reports/space-captain/SC29J7-arrival-integration/`. The matched intervention branch delivers aid and offers a treaty; the waiting branch allows the competing captain to win. The test checks the actual alignment, persistent rights, native fuel transfer, rival independent action, sovereign claim prohibition, replay equality, and isolation of both successful and unsuccessful rehearsals. Browser mode additionally exercises the real click-to-launch and actual decision UI. These checks do not establish general emergent scenario diversity or preparation efficacy.

## SC29J7D — First-person Holodeck controls and acceptance

Use the opt-in launch command above. Click Holodeck at the opening, at the independent settlement, or while traveling toward it; the eligible contested-alliance forecast opens the 3D chamber. An unrelated journey launches a first-person distress-craft rescue instead; no navigation-dialog fallback remains. The regular `--open` launch also supports the 3D rescue without the opt-in diplomatic law.

- Walk with WASD or arrows, turn with Q/R or drag the viewport, and approach a named station. Press E, Enter or Space (or the enabled nearby interaction control). Movement is continuous in world coordinates via discrete steps; merely moving does not consume a strategic tick. Each actual interaction consumes a forecast decision.
- Characters, food crates, depot stock and the alliance indicator derive from forecast nodes. A rival appears according to the selected hypothetical timing. Withdrawing moves the presentation to a shuttle observation room and removes settlement interactions.
- Generate another scenario disposes the previous viewport and obtains a new server forecast. Close discards the viewport. A terminal trajectory is graded by the server; no live command is submitted. A WebGL failure is explicit, not silently replaced with a purported 3D success.
- The dedicated browser integration must click Holodeck, confirm nonempty WebGL draw geometry, walk using actual keyboard controls, interact at stations, grade both terminal outcomes, and prove the live hash/revision/journal are unchanged. It saves screenshots and verifies live strategic consequences separately.
- `test_mcel_space_captain_encounter_3d.py` exercises the real DOM/input, native generation and server-side grading with an explicitly mocked GPU/transport. This is not GPU or hosted HTTP qualification. The real `--browser --headed` run is required to establish rendering and browser acceptance on the target machine.

## SC29J7D1 — Ordinary-arrival 3D launch correction

The original SC29J7D only selected the 3D adapter when the native contested-alliance forecast was eligible. An ordinary committed flight (for example, seed 62028417, System 5 to 11) fell through to the old navigation dialog. Normal startup also omitted the renderer scripts. Both conditions are corrected.

The fallback now generates a bounded hypothetical distress craft at the observed destination, not a fabricated event in the live universe. The layout is a reusable cabin with a mirrored compartment arrangement, a physical jammed bulkhead, two generated crew members, a life support console and the shuttle airlock. The scene reflects the current oxygen, door, and rescue state. The player walks to the actual physical objects and interacts. A closed bulkhead blocks the trapped crew action; restoring life support prevents oxygen loss; evacuation succeeds only after recovering both crew members. Every interaction consumes one tick; physical walking is not separately charged. The solver checks that successful and unsuccessful paths exist. This is a local turn-based rescue, not an arbitrary generated FPS mission, and does not establish a real distress event or mutate live state.

Use `python -u -m game_projects.space_captain.tools.mcel_space_captain_game_surface --open`. Click Holodeck during any legal flight or at opening. The opt-in diplomatic law still selects the contested-alliance 3D scenario where eligible. Use `--browser-test --headed --clocks 4` to exercise the normal hosted game and its first-person encounter. If WebGL cannot initialize, the UI reports the failure explicitly rather than opening a text exercise. The native browser input fixture covers both outcome branches at the exact System 5 to 11 flight, default startup, and diplomatic startup, with mocked GPU/transport; real GPU qualification is separate.

## SC29J7D2 — Functional Holodeck qualification (not art)

Run from the repository root, after SC29J7D1:

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_holodeck_acceptance --headed
```

The dedicated acceptance runner opens the actual hosted game in Chromium through
Playwright. It uses the normal game host, actual HTTP generation and grading,
and the existing physical movement helper. It never installs a mock GPU, replaces
fetch, or submits grades directly. If the installed Playwright Chromium is
unavailable, use `--channel msedge` or `--channel chrome` (or an explicit
`--chromium` executable path). A single-case diagnostic can use
`--context ordinary-flight`.

The full run covers three contexts on the reference seed 62028417: normal
stationary startup, ordinary committed flight System 5 to 11, and committed
flight toward the independent settlement using the opt-in native authority.
Each context completes one successful rehearsal and uses **Generate another
scenario** to play an unsuccessful rehearsal. It verifies fresh scenario IDs,
source observation, correct destination and committed fuel where applicable,
actual WebGL framebuffer content and change under camera rotation, physical
proximity, successful rescue (restore power, open bulkhead, recover both crew,
evacuate), oxygen exhaustion on repeated diagnostic waits, and the competing
alliance outcome. It checks the authoritative grade receipt and exact live state,
observations, digest, journal/revision counts and native replay. No live order may
be issued during rehearsal. The dialog must dispose the encounter on close.

Evidence is under `runtime/reports/space-captain/SC29J7D2-holodeck-acceptance/`:
`report.json`, per-context rehearsal receipts, native journals and screenshots.
All six rehearsals must pass for `realWebGLQualified: true`; a single-context
pass does not establish full qualification. Missing browser, host connectivity,
WebGL, nonblank frames, or wrong outcomes fail closed. The regression tests with
a mocked GPU are separate and cannot establish real rendering qualification.
Art quality, more scenario families, live first-person arrivals and measured
preparation benefits are explicitly outside this gate. No gameplay or art assets
are changed by this qualification patch.

## SC29J7D3 — Compound encounters and observable acceptance

D2 was locally qualified on Windows: six real-WebGL rehearsals passed. That
proved the mechanics and isolation, not depth or human preparation benefit.
D3 preserves the existing renderer and assets, deliberately leaving art deferred.

The generated rescue now couples oxygen, injury deterioration, a jammed
bulkhead and an eleven-interaction deadline. The fault is not disclosed until
inspection. Main repair consumes a spare part after isolation; battery bypass
consumes the emergency battery instead and takes one fewer interaction. The
injured survivor must be stabilized before recovery. Both solutions are
verified in the same decision graph; waiting can cause oxygen or medical
failure. The compartment side and bulkhead depth are generated from the plan
identity and used by both collision geometry and station placement. This is
bounded layout variation, not unrestricted procedural architecture. Walking
remains free of simulated interaction ticks.

Diplomatic forecasts now span five interactions, with three possible rival
arrival delays (unless already observed present), while retaining the existing
native food/trust/treaty rules. Trade and treaty refueling can materially change
fuel and depot inventory. The live crisis duration, native policy, and real
arrival law are unchanged. Rival timing is hypothetical, not a disclosure of
the hidden live state. No new autonomous character planner is introduced.

Run nine real-WebGL branches (main repair, bypass and oxygen failure for each
rescue context; alliance success, rival success and trade/treaty success):

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_holodeck_acceptance --watch
```

`--watch` opens a headed browser and adds 100 ms per walking step and 800 ms
before and after each interaction. Adjust `--watch-ms` as needed; omit `--watch`
for full-speed acceptance. The delay is playback-only, not simulation time.
The report is under `runtime/reports/space-captain/SC29J7D3-holodeck-acceptance/`.
Real-WebGL D3 qualification requires the new local run; D2 results do not
qualify D3. Preparation benefits and live first-person encounters remain open.

### SC29J7D4 — Initial ten-encounter diversity sample

Run from the repository root:

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_holodeck_diversity --headed
```

Omit `--headed` for headless throughput. Neither mode adds pacing delays. The existing D3 acceptance runner remains a separate regression gate. The diversity runner opts its isolated session into eight new bounded compositions and uses the existing compound rescue and native contested alliance for the other two. Ordinary gameplay generation outside this sample is unchanged. It runs one successful browser trajectory per family, requiring actual WebGL, physical movement and interaction, host-side receipt matching, and unchanged native state. A failed browser or incomplete sample cannot qualify. The regression suite separately exercises both success and failure for every family.

The new compositions use a shared finite-state compiler for prerequisites, consumable resources, degrading conditions, deadline, objective predicates, and a physically located departure action. Each uses the same production Holodeck graph and 3D adapter; placeholders are deliberately retained. The sample includes scientific survey, commercial exchange, derelict salvage, missing expedition, medical quarantine, station power, environmental containment and diplomatic mediation alongside the two existing families. Generated locations, conditions and supply margins are explicitly hypothetical. These are bounded mechanical compositions in a common chamber, not ten independent procedural environment engines, autonomous NPCs, live incidents or evidence of generalized narrative generation. Sample selection is explicit; distinct IDs and layout changes alone do not establish diversity. The report records each objective trajectory and its real WebGL evidence under `runtime/reports/space-captain/SC29J7D4-holodeck-diversity/`.

Local development verification: 18 targeted Python tests passed, including native receipt grading of both outcomes for all ten families and browser keyboard interactions for the eight new families using a mocked GPU. The broader regression attempt did not finish within its execution budget; the real WebGL sample remains to be executed on the operator's machine. No art review or preparation-benefit claim is made.


### SC29J7D5 — Automatic compound encounter sample

D4 passed ten distinct families in the operator's real WebGL browser. D5
combines existing reusable D4 component rules instead of adding ten more
mission definitions. An observation-seeded permutation of all 28 unordered
pairs of the eight generic components chooses the composition on each request.
The test does not specify the families. The first ten generations at a fixed
arrival context are unique; the full cycle repeats after 28. All task
identifiers and state variables are namespaced, but both components draw
from one service-supply budget and one decision clock. Shared power and
safe-access prerequisites are imposed when applicable. Each component's
critical conditions decay on every interaction, including interactions
with the other component. Completion requires both objectives, surviving
critical conditions, and departure; the bounded state graph includes
withdrawal, exhaustion, alternative orders and resource expenditures.

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_holodeck_compound --headed
```

Omit `--headed` for headless execution. No playback delay. `--count` accepts
1 through 28 and defaults to 10. The isolated sample session enables
compound generation; the normal campaign Holodeck is unchanged. The browser
uses the production generation endpoint, gameplay pack and WebGL renderer,
keyboard movement, proximity checks, real framebuffer checks, and authoritative
receipt grading. It requires ten distinct successful compounds with at least
two viable opening actions each, native-state isolation, and exact replay.
Reports retain the full generated graph in the session's `holodeck/` folder,
composition dependencies, shared budget, deadline, successful/failed path
counts, per-encounter screenshots and trajectories under
`runtime/reports/space-captain/SC29J7D5-holodeck-compound/`. Counts of paths
include different action orders and waiting, not distinct narratives.

The reference native run (seed 62028417, system 5 to 11) evaluated 12,037
unique graph states across ten compound graphs in approximately 0.33 seconds
(including generation, graph grading and local receipt writes; not browser
execution). Every graph has a success path and a failure path; all shortest
success paths take seven interactions. Two reference compositions have explicit
cross-system dependencies; the rest share time and resources. The specialized
rescue and native contested-alliance engines are not yet composed by this
generic compiler. The encounter conditions are hypothetical; physical locations
and NPCs are still bounded placeholders, not generated persistent entities.
No art, live encounter mechanics, or preparation-benefit claims are changed.
Real WebGL acceptance of D5 must be established by the real browser runner.
