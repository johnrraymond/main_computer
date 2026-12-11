# SC15K — Matched hybrid bundle experiment

Apply from Main Computer root using `python new_patch.py <zip>`.
Requires the SC15H/H1-era NanoJev and standard Game source, Node, Python environment,
and the same frozen model/report inputs used by SC13A and SC15C. The patch carries
the corrected SC15H1 integration JS (including SC15I snapshot/measurement repair)
and its Python integration entry point to avoid a missing incremental patch.

Run from nanojev: `python -u -m tools.nanojev_sc15k_hybrid --root <new-report-directory>`.
Defaults: seed 62027018, 12 turns, width 4, 75/25, V3, Wide influence 5,
wait-relative. Begin from the initial game state, not the mathematical checkpoint.
As in SC15J, turns 1–6 use four-tick forecasts; from turn 7, a valid multistage
nominee triggers an eight-tick forecast for the entire compared frontier. Each
extended forecast must reproduce its four-tick prefix exactly. The existing
mathematical faculties consume the full forecast. The frozen Wide readout receives
only the first four ticks, preserving its original 2 x 4 panel, prompt and gate.
No eight-tick neural representation is claimed. No weights or game laws changed.
`--shadow-intention` is optional and observational only; default off.

Each strategic receipt records the same-state mathematical winner and hybrid
winner, including whether either is a virtual undertaking. Summary counts separate
new multistage authorizations from continuation/abandonment decisions. Same-state
comparisons isolate the direct score increment, not a full hybrid atomic-only
campaign counterfactual. SC15J math control is the prior comparison, and a fresh
hybrid atomic-only matched control can be run later if warranted.

Rerun with identical arguments and root to resume a stopped campaign (source,
parent-report fingerprints and checkpoint chain must match). `--verify --root
<report-directory>` verifies recorded scores and independently replays completed
campaign without loading the model. Failed invocation evidence is retained.
Do not delete checkpoints or change scoring configuration to resume a run.

Backend evidence: 19 passed in the final focused regression suite, including
archived SC15J score parity, exact native forecast prefix, receipt replay, four-tick
prompt contract with simulated readouts, and SC15H/I regressions. One-turn math
smoke completed 18 actions and one tick, 20 checkpoints, zero invalid orders,
independent replay PASS (before adding the explicit turn-seven gate, which does
not change that first-turn behavior). Actual frozen-model inference not tested
here. Model-readout doubles are tests of interfaces only, not evidence of neural
judgment or performance. No production cutover.
