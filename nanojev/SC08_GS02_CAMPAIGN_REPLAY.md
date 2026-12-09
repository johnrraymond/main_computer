# GS02 — Recorded strategic campaign replay

## Purpose

Couple the current GS01 experiment authority to the existing Space Captain strategic laboratory presentation. The test system is the producer; the replay viewer is a read-only consumer. Do not generate a second campaign, rerun inference, or derive invented states from aggregate metrics. The initial state and each committed action/tick checkpoint are the playback authority. Existing pilot, screen and held-out competition recordings are discoverable without changing the test runner.

## Launch

From `main_computer/nanojev`, with the existing Python environment active:

```powershell
$base = "$env:USERPROFILE\main_computer\runtime\reports\space-captain-sc08b"
& $py -m tools.nanojev_sc08b_replay --root "$base\GS01-bakeoff-01"
```

A loopback-only server opens the default browser and prints the local URL. Keep the process running while using the viewer; Ctrl+C closes it. Optional `--no-browser` prints the URL only; `--port 0` (default) chooses a free port. No GPU, Node process, model load or new report is required by the viewer.

Select a campaign, step forward or backward by individual order or complete turn, play/pause, change speed, or seek directly to a recorded state. Inspect different civilizations and institutional roles through the existing observation interface. The observer toggle exposes recorded world metrics; the decision panel is explicitly an after-action audit and exposes orders and plan commitments regardless of selected observation perspective. It is not an information boundary for live play. The campaign selector defaults to supply-F if present. Refresh the list to discover new worlds; open/refresh a campaign to load newly committed steps, retaining position. This is manual refresh rather than a continuous live stream. Recorded decisions include the policy, decision source, order, model calls, elapsed decision time and selected plan/commitment events. Timing is presentation-controlled, not a reproduction of the original wall clock.

## Integrity and scope

The loader checks the GS01 sealed plan, original lab.js source hash, initial campaign binding, checkpoint numbering, payload hashes, state and commitment chains, recorded actor/turn/policy, conditioning identity, model-call consistency, and recorded invariant receipts. It refuses missing or inconsistent checkpoints. This is structural/integrity verification of the saved data, not a cryptographic signature, full external evidence-file audit, or independent execution of the recorded transitions. A complete six-turn world has 114 committed steps plus its initial state. A running world's committed prefix can be inspected without issuing orders. The viewer never writes to the report tree. It serves only the selected local replay UI and named APIs; it must remain loopback-only.

This additive patch targets the GS01 three-polity, twelve-system, eighteen-actor schema and reuses the existing strategic laboratory renderer. It is not yet the production 3D tactical replay, a human takeover facility, or a universal adapter for older SC08 archives. The original game authority, GS01 runner, model and reports are unchanged. Do not treat the UI as certification of strategic superiority.

## Acceptance

```powershell
& $py -m pytest -q --confcutdir=tests --rootdir=. tests/test_sc08b_replay.py
```

Tests use the existing GS01 runner and deterministic injected scores to create two-turn campaigns (no native inference). They verify exact state/commitment identity, completed and partial timelines, corruption and missing-step refusal, HTTP access boundaries, twelve rendered map nodes, three selectable polities, disabled command controls, stepping, seeking, play/pause, and observation switching. Browser test requires Playwright and Chromium; it is skipped if Playwright is unavailable. Browser rendering consumes actual HTTP response content using an isolated in-page fixture because the development container blocks browser loopback navigation. Windows browser launch and the user's complete GPU archive require local acceptance. Check supply-F at state 114/114 and six completed turns; then switch to supply-A and coordination-F. A successful replay should show recorded, differing states and decisions, not a fresh simulated world.
