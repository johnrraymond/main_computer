# SC29J5A — Question-driven live game surface

## Requirement

Space Captain must be the experimental laboratory for self-organizing MCEL applications. The existing smoke surface must evolve into the game, not be replaced by a second game implementation. The player should encounter interesting, actionable questions as they emerge. The native execution clock, simulation clock and human presentation clock are distinct.

## Evidence and design

SC29J4 evaluated 21 presentation arms on seed 62028417; 42/43 requirements have candidate source evidence, not qualified implementations. Nearly all workspace switches occurred within a single simulation clock. Thus this first live experiment does not hardcode a winning policy or force an automatic full-screen change. A generic question arbiter accepts semantic question identities and alternatives, tracks observed openings by participant and role, and recommends workspace priority with the seven SC29J4 candidate policies and three retention intervals. The application-specific provider maps observed native kinds to provisional human-readable questions and related workspaces; unrecognized operations are retained in an explicitly named workspace. Same-clock past workspaces and pending institutional roles remain visible as context, not falsely current legal actions. No hidden observer state is used in the recommendation. Live forecast-survival inputs are unavailable: the arm records unknown and uses stable fallback. The rank-fusion default is an experimental setting, not a qualified winner.

The existing MCEL compiler/host, generated observation regions, native map, instruments, fog and replay are reused. A local experimental question-workarea adapter mounts alongside the existing map. This is a shim, not yet a canonical MCEL command capability or navigation runtime law. The user can follow the suggested workspace, choose another, or see all questions. Native action alternatives are selected and committed by the host; stale revisions are rejected. Selecting a star can select a matching alternative if the user has not already chosen one. No legal native action is hidden solely because it lacked an SC29I rank. The historical map is read-only; earlier presentation records are shown when available at the exact receipt. The separate presentation revision ledger retains no-action decisions, including multiple checkpoints at one receipt. Per-revision history scrubbing and interactive fork creation are not yet implemented. SC29J1 remains the existing counterfactual branch tool.

The map and questions are composed side by side at wide viewports and stacked at narrow viewports. Experimental controls are collapsed by default. Priorities and pacing are candidate settings, not evidence of enjoyment. Manual pacing pauses at actionable human slots and at explicit clock/round boundaries. Advance-boundaries mode automatically advances only at boundaries, never selects a human action. Empty/passive slots are recorded; an observed idle captain with no legal action is shown as an unresolved question, not inferred to be stranded. Institutional legality is established at the actual turn; no future role is granted an actionable preview that could become stale.

## Start

```powershell
python -u -m tools.mcel_space_captain_game_surface --open --clocks 64
```

The default hotseat mode gives the human the native captain and institutional decisions for all three civilizations. This is manual calibration, not single-player AI competition. A focal-control mode allows play as one polity while the other polities explicitly pass/wait; it is a passive control, not a competent opponent:

```powershell
python -u -m tools.mcel_space_captain_game_surface --open --clocks 64 --mode focal-control --polity 0
```

The separate launcher invokes the same generated MCEL surface, rather than altering the installed SC29I replay launcher or authoring a second engine. Use Ctrl+C in PowerShell to stop and independently verify all committed native receipts. The session is local; existing fog is a presentation filter, not an information-security boundary. Hotseat is intended for deliberate inspection of all participants. Do not expose the host on a network.

## Acceptance

```powershell
python -m pytest -q --confcutdir=tests tests/test_mcel_space_captain_game_surface.py
python -u -m tools.mcel_space_captain_game_surface --browser-test --clocks 4
```

Local evidence: six protocol/arbiter tests pass. Generated MCEL host compiled using the supplied repository snapshot. Actual Chromium document rendering and interactive question navigation, command, historical lock, live return, pass and three viewport overflow checks passed using an explicitly mocked fetch/native protocol fixture. Direct localhost browser navigation was blocked by the sandbox. The native SC29I engine and full current source were not available for live execution; native browser acceptance is outstanding. The `--browser-test` runner uses the real engine and direct HTTP; it does not fall back to the fixture. A failure is retained and reported. Current acceptance is an initial native command/browser smoke, not qualification of every operation or of fun.

## Reports

`runtime/reports/space-captain/SC29J5-game-surface/run-...` retains the source fingerprints, compiler report, workspace plan, native initial/final state, committed journal, all decisions with offered alternatives, presentation checkpoints and interactions (elapsed wall time, workspace, policy, retention, pacing, question selection, map selection, seek and return). Native command outcomes are never replaced by telemetry. Replay is verified on session exit. The UI does not train on historical selected AI actions. A fresh start uses native origins v2.

## Remaining work

Bind the exact installed SC29I policy for autonomous rivals and human delegation after inspecting its callable contract. Do not silently substitute the earlier navigation-only pilot or a scripted AI. Bind actual conditional forecasts and information/urgency operands to the shared arbiter; mine human interaction evidence and compare multiple seeds. Extend cross-institution question aggregation and explain mathematical feasibility, including the unmatched `unresolved-question:institution-feasibility` requirement. The current shim does not implement a complete dependency explanation, canonical MCEL navigation or full question resolution. Qualify these mechanisms before transferring them into the shared MCEL runtime. No production, L27, human usability or early-intelligence admission is made.
