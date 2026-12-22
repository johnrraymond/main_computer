# NJLV26: aggregate residual (poisoning) check — measurement prototype

Research only. Run from nanojev.

    python -m unittest discover -s tests -p test_nanojev_aggregate_check.py
    python -u -m tools.nanojev_aggregate_check

Report lands under runtime/reports/nanojev-latent/NJLV26/.

## Why

NJLV25: a one-bad-cell forgery at any layer defeats sampled cell
auditing (random-16 miss 98.1%, tail-1 accepts early injection).
Aggregate checking changes the arithmetic: the verifier picks secret
random weights after commitment and checks one weighted sum of all cell
residuals (committed output minus recomputed output). One bad cell makes
the sum nonzero; secret post-commitment weights prevent cancellation.
Detection ~100% instead of ~2%.

## The catch this prototype measures

Computing residuals naively means recomputing every cell — exhaustive
checking in costume. The relation version avoids recomputation: each
cell decomposes into linear pieces (down/o/head projections, attention
weighted sum) checkable by Freivalds random projection, and elementwise
pieces (silu, norms, rotary) checkable directly — but only if the
worker opens every intermediate activation. That trades verifier
compute for communication: ~17,400 elements per cell at Qwen3-0.6B
dims, ~15 MB int8 per 12-token response, against a 144-byte
teacher-forced payload baseline (NJLV11B).

This prototype measures the ceiling before any compression/commitment
design: exact aggregate detection against the NJLV25 gradient attacker,
exhaustive residual compute time, activation-opening bytes (int8 and
fp64), verifier dot-product count, and int8 state-quantization error
(false-reject risk proxy). If the ceiling loses to matched
teacher-forced verification on total defender cost, compression
research is moot and cell auditing closes as exhaustive-or-deterrence.

## Limits

- Exact residual aggregate here recomputes cells; it proves detection
  arithmetic, not cheap verification. The relation/Freivalds verifier
  itself is not implemented in this prototype — its cost is estimated
  from dimensions (bytes, dot ops), not measured.
- W8A16 canonical semantics and exact comparison; int8 activation
  opening would need a tolerance/false-reject qualification.
- No homomorphic commitment, transport, authentication, or penalty
  logic.
