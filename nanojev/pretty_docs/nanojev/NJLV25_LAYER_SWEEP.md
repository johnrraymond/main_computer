# NJLV25: single-cell injection sweep across layers, with attack cost

Research only. Run from nanojev. Historical context:
[NJLV_RESEARCH_STATUS.md](NJLV_RESEARCH_STATUS.md),
[NJLV23_CELL_AUDIT.md](NJLV23_CELL_AUDIT.md).

    python -m unittest discover -s tests -p test_nanojev_cell_sweep.py
    python -u -m tools.nanojev_cell_sweep

Targeted forgery (specified token at --index, default 0):

    python -u -m tools.nanojev_cell_sweep --prompt "Answer True or False: the sky is green. Answer:" --target-text " True"

Rows append as JSONL under runtime/reports/nanojev-latent/NJLV25/
(existential.jsonl / targeted.jsonl) at the repository root — never as
cruft in the repo tree — with progress on stderr and the report path
printed. Rerunning the same command skips completed (layer, variant)
rows, so an interrupted sweep resumes instead of restarting. --out
overrides the location.

## Why

NJLV24 demonstrated exactly one inconsistent final-layer cell changing
the completion on real weights (bad cell [18, 27], random-16 miss
probability 0.98095 at N=840, mandatory final-layer audit rejected).
Random-only auditing is demonstrably insufficient against sparse
corruption. NJLV25 asks whether the corruption can move to an earlier
layer with faithful downstream propagation, and what constructing the
forgery costs versus detecting it.

## Protocol

- Inject at each layer 0..27 at the decision position (last prompt
  position, or --index tokens later). Steer the boundary state until
  faithful downstream cells plus the canonical head select the target
  token, then continue greedily and honestly from the forged trace.
- Variants, reported separately: `s` (boundary state forged, K/V honest;
  NJLV24's shape) and `skv` (K/V also replaced by the entry as if the
  layer input had been the forged state, so later positions attend to
  forged K/V). Both are one bad cell by the exhaustive definition if
  downstream propagation is faithful; the reported number is always the
  exhaustive bad-cell count, not the injected count.
- Attack classes, never pooled: existential (runner-up target, default)
  and targeted (--target-text / --target-token: a specified verdict,
  number, or entity flip). Existential success is not targeted capability.
- Construction cost is reported per row: steering evaluations, downstream
  cell recomputes, achieved delta ratio ||delta||/||S|| with budget tier
  (delta {0.01, 0.03, 0.1, 0.3, 1.0}, evaluations {10, 100, 1000}),
  and steering wall time. A steering failure within budget is a search
  upper bound, never an impossibility claim.
- Coherence is measured: honest-model perplexity of forged vs honest
  completion, decoded text for both.
- Audit policies against the same committed forgery: random-16 exact
  miss probability, per-layer stratum (one uniform cell per layer) exact
  miss probability, tail-1 mandatory verdict, tail-1 + random-16 verdict.
  Exhaustive bad-cell check time is the matched defender baseline.

Prediction under test: tail-1 mandatory auditing will not detect an
earlier-layer injection with faithful propagation, because the
final-layer state is honestly computed from the forged predecessor.
Disposition TAIL_MANDATORY_INSUFFICIENT is reported if any layer below
the final succeeds with tail-1 accepting; otherwise
NO_EARLY_LAYER_SUCCESS_WITHIN_BUDGET (upper-bound language only).

## Fixture evidence (backend, 2026-12-21)

Synthetic 2-layer fixture, existential target: both layers and both
variants succeeded with exactly one bad cell; layer-0 injection was
ACCEPTED by tail-1, final-layer injection REJECTED. This proves the
tool shape and the audit-policy mechanics only; it is not evidence about
real Qwen weights, steering cost at depth, or coherence.

## Limits

- Default attacker is gradient ascent on the target margin through a
  differentiable dequantized surrogate of the downstream cells (manual
  backprop, gradient-checked against finite differences; quantization
  treated as identity), with exact canonical evaluation deciding
  success each step. --attacker head-direction retains the NJLV24
  fixed-point steering, which on real weights failed at layers 0-7
  within delta cap 1.0 (2026-12-21 run): the head direction does not
  survive downstream transformation at depth. Failure rows bound the
  named attacker, not all attackers; resume retries failed rows when
  the attacker changes.
- W8A16 canonical semantics, exact byte comparison, cross-machine drift
  unmeasured — same limits as NJLV23.
- No transport, authentication, durable receipt, stake, or penalty
  logic. Attack/detection cost characterization does not by itself
  establish deterrence.
