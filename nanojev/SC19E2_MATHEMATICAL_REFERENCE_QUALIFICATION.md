# SC19E2 — Mathematical reference qualification

Status: exact controlled mathematical reference passed; no NanoJev substitution, model training, or production admission.

## Contract

The SC19E1 synthetic deck has two equally weighted hypotheses, four ticks each and seven named faculties with integer scores 0..1000. For an explicit nonnegative integer bias vector b, define V_b(a) = sum over all eight rows and seven faculties of b[f] X[a,h,t,f] / 8. D_b(A,B) = V_b(A) - V_b(B). The denominator is eight, not 56 or sum(b); the raw units are weighted faculty-score units. Affix identity is metadata for this mathematical reference. It is deliberately independent of the explicit bias until a later representation-learning experiment. This is not an assertion that the production utility function has this form or that the form is strategically optimal.

SC19E1 `expected()` retained sign and rejected zero. Do not change its historical evidence or treat that sign-only test as magnitude qualification. SC19E2 establishes a separate exact reference using `Fraction` and independent integer contrast aggregation. For swaps between axes i and j, use b = 1 + max(s,0)e_i + max(-s,0)e_j; s from -5 through +5 expresses relative strength without negative absolute weights. Neutral equal aggregates are zero. A strict binary preference pair (D > 0, -D > 0) distinguishes positive, negative and equality in exact mathematics. A single negative response does not distinguish equality from a negative difference.

## Executed evidence

Twenty seeds 62027901..62027920, all 21 faculty pairings, eleven signed strengths, 1000 arbitrary multi-axis forecast/bias comparisons and retained SC19E1 decks: 41,923 assertion instances, including 5740 exact parity, identity and reversal checks each, 4620 strength and bias-exchange checks each, 420 neutral ties, 360 affix exchanges, 1000 each superposition, positive homogeneity, transitivity, faculty and scenario permutation, and zero-weight cases. These are correlated synthetic checks, not independent competitive trials. No neural calls.

## Identifiability

Define d_f = sum of A-B across the eight forecast rows; then 8D = d dot b. Stack the d rows into a design matrix. The original population/fleet swaps span rank one. All 21 pair swaps span rank six because every d sums to zero; a common offset to every weight is invisible. Add an absolute anchor with all seven scores increasing from 500 to 600 in every row. The design now has rank seven. Exact rational elimination recovered 200/200 hidden integer shards; predictions for 1000 independent held-out synthetic comparisons were exact. A rank-seven design alone cannot recover scale from zero-threshold binary signs: multiplying a nonzero vector by any positive scalar preserves all such signs.

## Binary threshold qualification

For the controlled weight domain 0..6, use a strict binary question: is 8D greater than integer q? Equivalently compare D against q/8. Search the known bounds +/-6 sum(abs(d_f)) with integer bisection. Unlike a single sign question, the sequence of binary threshold comparisons can recover magnitude. Use six independent faculty swaps against fleet plus the absolute anchor. With a separate seed and 200 hidden shards, exact oracle responses recovered 1400/1400 magnitudes, 200/200 full shards and 1000/1000 unseen forecast values in 22,346 binary queries. This establishes information sufficiency for this discrete mathematical domain, not efficiency, monotonicity, calibration or generalization of a neural head. A learned shard could instead use a calibrated magnitude readout; a zero-threshold binary label is not sufficient supervision to identify absolute strength. No activations were used to learn any shard here.

## Reproduction and admission

From NanoJev root, after SC19E1, run:

```powershell
python -m tools.nanojev_sc19e_bias_math --root ../runtime/reports/space-captain/SC19E2-math
python -m pytest -q --confcutdir=tests tests/test_sc19e_bias_math.py tests/test_sc19e_bias_smoke.py tests/test_sc19e_campaign.py
```

Use a fresh report directory. Executed here: 15 tests passed. Reports: `report.json`, `threshold-report.json`. Keep historical SC19E1 smoke and SC19E campaigns unchanged. Next, use the qualified mathematical oracle to test a frozen head in parallel; test direction, magnitude, equality, bias and affix transfer separately. Learn a shard from internal representations only with separate discovery/holdout partitions and no target leakage; compare recovery and unseen predictions against the explicit oracle. Do not replace production scoring until numerical substitution and competitive qualification succeed. No evidence here establishes the strategic adequacy of this weighted sum, a learned model's capabilities, or production non-regression.
