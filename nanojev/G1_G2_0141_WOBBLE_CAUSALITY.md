# 0141 — Matched two-move Wobble counterfactuals

Research experiment; depends on the installed 0140 patch and sealed 0140 control blocks 110 and 120. Does not require 0140 to finish, and never writes to its output directory. Do not run concurrently on the same occupied RTX 3060. Audit is read-only; the live command refuses to load a model with less than 3.5 GiB free VRAM. This is a minimum admission check, not a guarantee of sufficient memory.

## Hypothesis

The strong historical correlation between weight-magnitude alternation and paired functional convergence may simply reflect total displacement. Test whether changing how a fixed movement budget is distributed across two simultaneous full-model updates changes cumulative convergence. This is a local causal intervention on magnitude scheduling; it does not independently test simultaneous versus sequential layer updating, or prove global Wobble causality.

## Predeclared design

Use checkpoint 100 as a moderate historical comparison, and reconstruct checkpoints 112 and 118 from sealed 110, because 113–114 and 119–120 showed exceptionally large improvements. These parents were deliberately chosen after observing the history; they are not independent random samples. Replay requires matching historical committed alpha, weight displacement (0.1% tolerance), common and targeted residual, fit counts, KL and full sealed functional and targeted coordinate vectors. Reconstructed checkpoints are separately hashed and sealed; they are not claimed to be byte-identical to historical intermediate weights that were not saved. A mismatch stops reconstruction rather than substituting an approximate parent.

Let historical actual step lengths be a,b; S=a+b and signed contrast c=(a-b)/S. Every arm is assigned lengths S(1+c')/2 and S(1-c')/2:

- natural: c'=c; replay the exact historical alpha, not an arbitrary new baseline.
- suppressed: c'=c/2.
- amplified: c'=sign(c)*(1+abs(c))/2.
- reversed: c'=-c (reverse large/small order, not the direction of the weight vector).
- equal: c'=0.

All arms use the same inherited 0137 inverse with radius 0.0005, recomputed after the first update. Non-natural arms rescale the proposed weight vector to the fixed assigned length. Up to three norm-only attempts handle floating-point rounding, without extra derivative products or searching on functional quality. A research-only per-move cap of 0.00075 permits the amplified arm to redistribute more of a fixed path to the first move; all arms have the same cap. The original solver radius is unchanged. No alternative schedule is substituted if a requested length cannot be achieved.

Matching requires each realized movement within 1% of its target, total path matched within 1%, achieved signed contrast within 0.02, and exactly five derivative pairs per move and identical actual JVP/VJP counts across compared arms. Each intermediate and final state must pass inherited fit guards and retain all previously observed fit-correct cases. Intermediate aggregate residual need not monotonically improve in the manipulated arms. This allows a productive two-move trajectory to pass without confusing monotonicity with safety. Guard rejection or mismatch is not evidence for or against causality; the arm is unqualified. No arm can update the control or production model.

## Measurements

Report aggregate residual reduction over the pair and per derivative pair, per realized path length, and per measured solver second; first and second-step efficiency; targeted residual change; actual normalized and absolute magnitude contrast; net weight displacement and inferred adjacent direction cosine; functional increment cosine and net-to-path ratio; fit accuracy, preservation KL and lost cases. A fixed, new 24-case arithmetic/preservation diagnostic deck is scored independently at each parent and qualified endpoint. The entire design is fixed before evaluation; each arm's fitting evidence is written and hashed before that arm's independent scoring. The fresh deck never feeds into any direction, rescaling, stopping rule, or arm nomination. It is a diagnostic, not previously sealed confirmation.

## Run

From the repository `nanojev` directory, using the existing NanoJev venv:

```powershell
& $py -m pytest -q tests/test_nanojev_wobble_causality_0141.py
& $py -u -m tools.nanojev_gamer_v1_wobble_causality_0141 selftest --device cpu
& $py -u -m tools.nanojev_gamer_v1_wobble_causality_0141 audit --device cuda
# Only once an appropriate GPU is idle:
& $py -u -m tools.nanojev_gamer_v1_wobble_causality_0141 run --device cuda
```

Default: three parents, five arms, two moves per arm, up to eight replay moves. This is up to 190 derivative pairs plus fitting and independent observations, rather than another 100-step training campaign. Completed arms and reconstructed parents are restartable using their receipts. An interrupted arm may be repeated; sealed arms are not overwritten. If desired, use `--parents 118 --output ../runtime/reports/gamer-v1/g1-g2-wobble-causality-0141-118` for a single-parent experiment. Use identical arguments for audit and run. Default does not keep candidate endpoint weights: retains two reconstructed parent checkpoints, per-arm fit/independent evidence and state hashes. `--retain-endpoints` opts into potentially substantial additional disk use. Identity includes this setting and selected parents; changing it requires a separate output directory.

Report: `runtime/reports/gamer-v1/g1-g2-wobble-causality-0141/result.json`. Inspect `contrasts` for each matched comparison. The fit gain difference is in fractions (0.01 means a one-percentage-point difference). Positive amplified differences across parents would support a useful causal effect of amplitude scheduling under this specific solver and budget; mixed results imply state dependence; a negative result would not falsify all possible oscillatory methods. No automatic promotion or certification.
