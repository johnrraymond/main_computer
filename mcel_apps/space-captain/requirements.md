# Space Captain — MCEL observation candidate

The native game is the only authority. The MCEL paired source compiles the workspace and typed observation collections; a specialized Astrometric map projection displays native entities. No game mutation or player knowledge claim is authorized by the smoke candidate.

```mcel-app
id: space-captain
title: Space Captain
status: specified
current_runtime_status: paired-source-compiled
target_runtime_status: full-application-semantic-runtime
dominant_object: Native star system, captain and committed action identities
primary_user_goal: Observe a living game and inspect its actions in context.
current_sources:
  - mcel_apps/space-captain/application.html
  - mcel_apps/space-captain/application.js
  - mcel_apps/space-captain/instruments.json
  - game_projects/space_captain/mcel_space_captain_host.py
  - game_projects/webgl-demo/web/scripts/mcel-space-captain-visualization.js
  - game_projects/space_captain/tools/mcel_space_captain_smoke.py
  - game_projects/space_captain/tools/mcel_space_captain_origins_replay.py
  - game_projects/space_captain/tools/mcel_space_captain_game_surface.py
verification:
  - mcel_apps/space-captain/tests/test_source_contract.py
  - game_projects/space_captain/tests/test_mcel_space_captain_origins_replay.py
  - game_projects/space_captain/tests/test_mcel_space_captain_game_surface.py
  - game_projects/space_captain/tools/mcel_space_captain_smoke.py
  - game_projects/space_captain/tools/mcel_space_captain_origins_replay.py
  - space-captain.acceptance.generated-smoke (specified; hosted acceptance not proven)
```

```mcel-use-case
id: space-captain.use-case.observe
app: space-captain
status: specified
type: roadmap-use-case
primary_object: Star system and committed native action
user_goal: Navigate the map and inspect economic, military, diplomatic and captain activity.
acceptance: Actual native replay, generated MCEL regions and selectable spatial markers.
```

```mcel-region
id: space-captain.region.galaxy
app: space-captain
status: specified
region: Astrometric command map
role: primary-workspace
responsibility: Present native system anchors, ownership, lanes, fleet strengths and semantic action targets.
```

```mcel-requirement
id: space-captain.requirement.receipts
app: space-captain
status: specified
type: functional
aspect: observation
object: Native game receipt
requirement: Represent every native action type and world tick without inventing ships, destinations or simulated travel.
acceptance: A source-bound action vocabulary audit, replay coverage and actual browser evidence.
```

```mcel-intent
id: space-captain.intent.read-observation
app: space-captain
status: specified
intent: Read a selected immutable native game frame
risk: read-only
requires: Existing SC28A receipt and map identity
produces: Typed system, civilization and activity observations.
```

```mcel-acceptance
id: space-captain.acceptance.generated-smoke
app: space-captain
status: specified
requires:
  - Compile the canonical paired source through MCEL.
  - Generate and mount the actual semantic surface, using native frame data.
  - Select a world, event and star; show a captain veto and all observed state changes.
  - Capture browser screenshots across desktop and compact viewport sizes.
```

```mcel-finding
id: space-captain.finding.host-route
app: space-captain
status: open
aspect: evidence
severity: info
problem: Isolated observation candidate is not a playable hosted application or a player-authorized knowledge projection.
desired_behavior: Adopt the canonical route only after actual hosted and interactive acceptance.
```

```mcel-requirement
id: space-captain.requirement.semantic-instruments
app: space-captain
status: specified
type: functional
aspect: observation
object: Typed civilization observations and comparative semantic instruments
requirement: Preserve numeric units and domains; generate comparable graphical readouts from the typed collection under actual compact, standard and expanded allocation constraints.
acceptance: Schema-bound instrument declaration, exact observed values, signed event deltas, shared scales, browser renders and no raw flattened civilization readout in the normal path.
```
