# SC14C — Action composition diagnosis

## Status

Recorded audit complete; live paired interventions pending. Diagnostic only. No changes to the game laws, existing planner, mathematical weights, nomination, dominance, neural readout or scoring. No model calls or autonomous games.

## Recorded findings

Both SC13 campaigns were read with the SC14A checkpoint/binding verifier (456 checkpoints total). SC13 and SC14B recorded runtime source hashes were compared to the local sources. SC14A physical references match the physical references repeated by SC14B. The recorded targeted recurring-route forecasts in both representations (four states, two hypotheses, two representations = sixteen branches) never nominally order the complete missing network or the selected pair. This examines orders, not a proof of execution or exhaustive search. In the serial cases the targeted root is a different route, so this evidence does not rule out discovering the pair when either member is the root.

| Position | A | B | Pair type | Final global shortages, wait / target route / full network |
|---|---|---|---|---|
| Math 78 | 2→3 energy | 5→4 energy | Parallel; upstream installed | 120 / 119 / 116 |
| Math 90 | 13→14 energy | 14→15 energy | Serial; both missing | 121 / 117 / 98 |
| Hybrid 60 | 1→5 energy | 5→4 energy | Serial; both missing | 131 / 130 / 122 |
| Hybrid 90 | 14→15 energy | 17→16 energy | Parallel; upstream installed | 123 / 120 / 115 |

All eight pair members are legal in the historical root states. The previous network interventions had two or three new orders, while a single-route intervention had only one. Their difference cannot be identified with synergy. Parallel pairs are useful controls, not assumed independent: they can compete for common supply and lanes.

## Live diagnostic

Use the original SC13A laboratory, SC14B representation and two existing response hypotheses. Every arm reserves two consecutive opportunities for the same commerce institution. All other orders in the physical arm wait; the physical state is the complete recorded state. In the prospective arm, the unmodified SC14B continuation policy acts except for the two reserved orders. Four economic forecast ticks, eight physical ticks. No hidden live stocks are introduced into the observation hypotheses.

Seven arms: WW, AW, WB, AB, BW, WA, BA (W = wait). Singletons at the second slot are explicitly separate from first-slot singletons. For any higher-is-better measure V:

- Interaction AB = V(AB) − V(AW) − V(WB) + V(WW).
- Interaction BA = V(BA) − V(BW) − V(WA) + V(WW).
- Sequencing contrast = V(AB) − V(BA).

Use negative shortage, attrition and population-loss counts as benefits; positive production. Physical global metrics are not polity-specific; report local final stocks/coverage/population/fleet/capacity separately. Compute the mathematical score using the original 75/25 component authority without ranking the alternatives or forcing dominance admission. Compare it with physical benefit; neither is a claim of superiority against all alternatives. Illegal forced orders fall back to wait, are explicitly recorded, and invalidate that arm's interaction calculation. Compare autonomous continuation for wait, A, B, original target and historical winner (deduplicated). Verify uninstrumented forecast parity and previously recorded forecast parity when available. Verify the physical WW trajectory against SC14A. The instrumented trace is an in-memory, pinned diagnostic derivative, not a replacement planner.

## Interpretations

- Physical positive interaction with prospective positive interaction but absent autonomous pair: continuation discovery / search or coordination issue.
- Physical positive interaction without corresponding forecast outcome: prediction issue (compare actual vs hypothesized trajectories and other orders).
- Forecast identifies benefits but composed value is unfavorable: examine existing faculties and legitimate tradeoffs.
- No physical positive interaction: do not claim synergy; a bundle may still improve additive outcomes.
- Invalid or conditional sequence: distinguish feasibility and scheduling from valuation.

Neither physical waiting nor forced prospective continuations establish a better autonomous policy. No correction to operational intelligence is authorized by this diagnostic alone.

## Commands

Run from `nanojev` after applying the patch, with all four original archives available in Downloads:

```powershell
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$base = "$env:USERPROFILE\main_computer\runtime\reports\space-captain-sc08b\SC14C-$stamp"
python -u -m tools.nanojev_sc14c_action_diagnostic `
    --math "$env:USERPROFILE\Downloads\SC13B-20261209-170148.zip" `
    --hybrid "$env:USERPROFILE\Downloads\SC13A-20261209-163148.zip" `
    --sc14a "$env:USERPROFILE\Downloads\SC14A-20261209-173934.zip" `
    --sc14b "$env:USERPROFILE\Downloads\SC14B-20261209-175143.zip" `
    --root "$base" --live
```

The supplied offline audit is at `runtime/reports/space-captain-sc08b/SC14C-recorded-audit/summary.json`. The command without `--live` reproduces that audit. Live output contains full per-case branches, progress and summary. Use a fresh root. The local game laboratory was not supplied to the offline environment; live branch execution and outcome qualification remain pending. Offline test suite: 22 passed (6 SC14C and 16 SC14B).
