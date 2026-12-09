# SC00 — Gameplay assembly smoke and playable mock

## Purpose
Prove a small end-to-end gameplay design before investing in individual production systems. The prototype is isolated from existing Space Captain production code and NanoJev. The mocked rules and numbers are proposed test fixtures, not changes to canon, physics or balance. Do not treat a passing smoke as proof of production readiness or entertainment value.

## Run from the main_computer repository root

```powershell
node .\game_projects\webgl-demo\tools\gameplay-prototype\smoke.js
Start-Process (Resolve-Path .\game_projects\webgl-demo\tools\gameplay-prototype\index.html).Path
```

Node is required for the smoke; the HTML opens directly in a browser without a server. The browser and automated smoke consume the same game-core.js. Browser storage is optional; copy the snapshot field to preserve it if file-origin storage is unavailable. Do not use snapshots as production saves.

## Reference loop
Observe a distress signal at Origin, travel or bypass the encounter, make an intervention choice, face an independent response from the raider, carry the costs or benefits into later travel and repair, debrief at Harbor, accept a dispatch and deliver it to Origin. The player may also promise an escort, honor or break the promise, and face a reputation consequence. The freighter and raider can resolve their conflict and travel without the player's presence. The player learns the offscreen result when the freighter reaches the same port.

## Authority and mock substitution boundaries
- `start`: authored state, character and world fixtures. Future production replacements: existing scenario/project data and persistent world state.
- `observe`: player-visible knowledge, ship and commitment state, and legal actions; no hidden NPC characteristics or omniscient event trace. Future replacement: production observation/projection contracts.
- `decideRaider`: deterministic utility mock selecting from reachable alternatives, using observed cargo, threat, risk and offer. Future replacement: qualified decision provider; exact deterministic scoring remains the baseline. No AI17 checkpoint is loaded and no learned policy is simulated as if it were measured.
- `step`: mock authoritative transition: validates action, applies resource costs, advances turn, records decisions and consequences, advances autonomous world. Future replacements: real navigation, tactical, economy, social and session authority. Combat damage is a simplified fixture, not the tactical combat model.
- `save` / `load`: simple versioned JSON snapshot for replay. Not a secure production save format.
- `index.html`: deliberately low-fidelity player interface. Presentation issues orders and reads observations; it does not assign world outcomes. Debug snapshot export intentionally includes hidden world state.

## Acceptance
| Case | Required causal evidence |
| --- | --- |
| Negotiate and escort | Payment transfers, safe freighter, fulfilled escort, reward and dispatch continuation |
| Fight | Both ships sustain fixture damage, repair consumes credits, follow-up retains costs |
| Ignore | Encounter resolves offscreen, cargo changes hands, no false rescue credit; outcome learned at port |
| Character counterfactual | Same intervention, changed raider risk, different decision and consequences |
| Refusal and betrayal | Low offer refused without charging credits; broken promise reduces reputation; NPC continues independently |
| Commitment and replay | Expired promise persists after reload and repeated action sequence reproduces state |
| Authority and knowledge | Illegal action rejected without mutation; NPC provider cannot invent actions; hidden state not included in player observation |

The smoke emits expected-versus-observed checks, failure tracebacks, world state, action/event traces and a consolidated JSON report under `runtime/reports/space-captain-gameplay-prototype/`. Any failure returns nonzero. A PASS covers only these mocked cases. It does not certify production integration, AI17, browser compatibility or human enjoyment.

## Human playtest
Play once without reading the acceptance table. Identify the objective, make an informed choice, explain its consequence, continue to the next objective. Repeat using different orders. Judge whether alternatives are understandable, tradeoffs matter, outcomes make sense, and continuation feels worthwhile. Record failures in those areas as design defects, not automatically as AI research requests.

## Promotion
Only after the basic experience makes sense, replace mock boundaries individually with production implementations and rerun equivalent causal cases. Keep the prototype as a stable design witness, not a second production game. Production acceptance requires real runtime execution, save/restore and player-visible integration; AI17 requires independent qualification and comparison with exact scoring. Add new systems only where they support a concrete gameplay decision, and add new cross-system scenarios before expanding the universe.

## SC00 visual pass
The browser presents a schematic three-node navigation chart with fuel costs, a local sensor diagram using simple SVG shapes, status meters and a current objective. Contact positions are symbolic, not physical distances. The only new observable world fields are local contact summaries, including visible freighter hull and status; hidden captain objectives, risk, cargo and offscreen outcomes remain private. `view.js` is a read-only projection; action buttons still use `step`. The revised smoke includes local contact, route, damage, persistence and offscreen knowledge checks. A Chromium DOM interaction test was executed in the preparation environment with the same HTML and JS inlined; direct file navigation is blocked by that environment, so the actual file-origin launch and browser-local storage must still be checked on the target system. No production game code is changed.
