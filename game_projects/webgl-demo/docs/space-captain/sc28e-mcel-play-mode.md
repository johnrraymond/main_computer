# SC28E — Play mode and functional game acceptance

SC28E adds a local experimental command host to the existing generated MCEL Space Captain app. The original SC28D replay path and map geometry remain intact. The live surface uses the same map, semantic instruments, observation collections and native law; a separate experimental command shim sends player choices to the local host. It does not grant write authority to the existing MCEL observation capability or register a production route.

## Launch

From the repository root, after applying SC28D and SC28E:

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke --play --open
```

The terminal stays open while the browser is connected to the loopback server. Ctrl+C stops the host and replays the recorded game for verification. Choose `--polity 0`, `1` or `2` (Union, League, Directorate); `--seed` selects the scenario seed; `--play-turns` bounds the game to 1–30 rounds (default 30).

- Select a system on the existing map, then choose **Selected system orders** to filter the actual legal order list to orders affecting that system. **Show all legal orders** removes that filter.
- **Delegate plan** accepts the institution's proposed order and advances to the next eligible institutional decision.
- **Veto and replace** substitutes the selected native legal order. The captain consumes one veto for the current civilization round. Remaining orders are executed automatically until the next player decision. There is no additional veto within that round.
- **Advance round** delegates the rest of the current round without consuming a veto. The game stops at the next eligible player decision.
- The existing timeline exposes committed actions and consequences. Historical frames disable command submission. **Return to live** synchronizes the current authoritative state.

The browser is not the game authority. The server checks the current revision, pending actor, legal keys and veto quota before committing an order through the existing resident native authority. It rejects stale, illegal, no-op replacements, and unknown commands without changing the game. The host listens only on 127.0.0.1, checks Host and Origin, and requires a per-session token for commands and state. A browser reload does not reset a running session. The journal is retained, but restarting the server does not resume a prior session.

## Functional smoke

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke --play-test
```

Runs an isolated three-round game in Chromium. The automated player clicks the same controls as a human: selects a star, filters orders, delegates, vetoes and substitutes, advances a round, inspects the veto receipt in history, returns live, reloads, vetoes in a new round and completes the game. It checks the native result, 57 replayed transitions, all map glyphs, the five generated regions and compact layout. Use `--play --open --play-test` to qualify the disposable game first and then launch a separate fresh human session. It never advances the human's game on their behalf.

Artifacts are under `runtime/reports/space-captain/SC28E-play/run-*/`. A functional report and screenshots are under `functional/`; human journals and reports under `player/`. The existing `--run --open` remains the visual replay smoke.

Container validation: 19/19 browser functional checks, 57 replay-verified transitions, 4 authority tests, 79/79 ordinary visual replay checks. Direct Chromium localhost navigation was blocked by the container administrator; the functional run used a test-only browser-to-HTTP bridge exercising the actual host endpoints. The normal `--play-test` command uses direct browser navigation, which remains to be verified on Windows.

## Boundary

This is a first playable institutional/captain intervention test, not a completed real-time game. All institutions use the existing scripted native policy, NPC captain providers abstain, and the HUD remains omniscient. No autonomous neural captain actions, ship movement in continuous time, information masking, Fast-3 live planning, or production admission is claimed. Fast-3 is unchanged and remains available in the existing replay smoke. The native law has not been modified. The command surface is a bounded experimental shim, not a production MCEL write capability. Subsequent functional tests should grow with each player-visible action and be run against the actual browser controls.
