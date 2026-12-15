# NJHE09I functional minimum

[Experimental frontier, decision fidelity and encrypted cost estimates](../../docs/NJHE09I-experimental-frontier.md)

Run from repository root with Python and NumPy.

    python -u nanojev/docker/njhe09i/minimum.py
    python -m unittest discover -s nanojev/docker/njhe09i -p test_minimum.py

The default report goes to runtime/reports/nanojev-he/NJHE09I/report.json. F and H are included unchanged from the NJHE09H distribution.

The question is how much arithmetic is needed to preserve an eight-score ranking and its response to changes in history on synthetic teachers. Each of 3 shapes × 5 regimes × 2 seeds forms one independent fit per stage. Each evaluation uses 128 held-out sequences plus 128 replacements holding the last vector constant. The matched H uniform fit uses the first 192 calibration sequences. I uses 192, 768 or 1536 sequences, with a unit-norm history weighting proportional to position raised to minus the exponent, counting from one. Zero gives uniform weighting. H and I differ in regularization, scaling and residual treatment as well as sample count. Compare sample counts within I to isolate calibration.

Screening maximizes the sum of pair agreement, winner agreement and history cosine at full width. Each score retains the k largest standardized coefficients after common-score removal and is refit. The smallest qualifying power-of-two budget is frozen before fresh seeds. Provisional tolerances require mean pair, mean winner, pooled-by-cell mean history cosine and minimum cell pair to equal or exceed matched H and fall at most 0.01, 0.02, 0.03 and 0.02 below the unpruned I fit respectively. Aggregate qualification can hide subgroup failures. The extra confirmation budgets are diagnostic only. The shared divisor grid stops at 8. A minimum applies only to this grid and gate.

The input owner knows the feature indices, computes the weighted history and packs 8 rows of k selected values. A single elementwise plaintext weight product is followed by log2(k) cyclic rotations and as many additions, then a plaintext bias addition. Read only the first slot of each row. Other slots contain intermediate values and would need masking if only scores may be revealed. This assumes compatible input access and sufficient slots. Input preparation, transfers, output masking and cryptographic overhead are excluded. This is a float64 simulation. No trained model, real encrypted inference or application-level utility is certified.
