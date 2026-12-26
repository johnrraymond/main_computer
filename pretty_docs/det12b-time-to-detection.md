# DET12B: time to 95% detection

Apply after DET12. Replacement files: tools/det12.py and tools/det12_strategies.py.
New metrics, resume, isolated state probe, and test module. No production changes.

    python -m unittest discover -s tests -p "test_det12*.py"
    python -u -m tools.det12 --smoke
    python -u -m tools.det12 --replay --target-detection 0.95

Fast native state probe (one capture, two checkpoint mechanisms, three repeats):

    python -u -m tools.det12 --state-bench --limit 1

Native pilot:

    python -u -m tools.det12 --native --target-detection 0.95

Use --limit 1 --policies A0_serial B2_adaptive_exponential C1_binary D1_cantor for
a smaller pilot. Native inference is intentionally explicit. State probe
tests R0 serial prefix reconstruction against R1 checkpoint at target and R2
earlier checkpoint plus replay. It saves the last prediction row and absolute
position with the native bytes; verifies exact byte count, then perturbs and
clears the live state before restoring; compares full raw logits and scores.
It measures costs but does NOT change native policy scoring. This is a bounded
local serial-state probe, not cross-batch/recurrent-state qualification for
every graph or sequence. Even a PASS does not enable checkpoint-backed arms.

## Policy and metric changes

All original nine policy functions remain; E1 exponential -> binary,
E2 exponential -> Cantor, E3 binary -> Cantor add three experimental hybrids.

Default experiment gives each nonserial policy a search allowance of 0.5
times that capture's complete serial scoring time. If not adjudicated and
not fully audited, the policy falls back to serial scanning from the start,
including any duplicated work. The overall horizon is 4 times serial time;
an in-flight call may finish after the horizon, but earns no detection credit
beyond it. Defaults are experimental, not optimized. --fallback-after changes
the search allowance; --horizon changes the maximum budget; --no-fallback
preserves the original stopping behavior (use --horizon 2 and the original
nine policies for old DET12 comparison). A0 is always serial. Raw fixed-budget
frontier stays in summary.json for regression comparison.

T50/T90/T95/T99 and configurable T_target are empirical order statistics from
ALL counterfeit trials (misses are infinite, not excluded). No interpolation;
a crossing that fails to occur is JSON null and NOT_REACH in the table.
T_target_minimax is worst of every observed subject x attack stratum; a
single noncrossing stratum makes it null. A_target is serial/strategy crossing
time. Rankings require the aggregate empirical target and full-horizon
honest false alarm <= --false-limit (default 0.01). Real false-alarm requirement
has not been agreed by user. Qualification always remains false: data is
dev-only in the existing capture bank and repeated attacks are dependent.
Task-cluster bootstrap is descriptive, resampled within subject; null interval
upper bound means insufficient crossings. Neither the bootstrap nor the
observed minimum is a formal Byzantine guarantee.

Native policy elapsed is measured from the first strategy decision to each
completed observation, including scheduling and reconstruction. Reference
construction, warmup, model loading, result serialization and journal IO are
outside individual trial time. Native reference receives warmup then two
measured serial passes with repeat gate; median time determines deadlines.
Replay uses the existing DET11B endpoint cost proxy and does not establish
actual intermediate batch speed. Synthetic claims are still perturbed serial
log probabilities, not independent real malicious Worker computations.

## Resume

Run with --output runtime/reports/det12/my-run to select a stable run directory.
Repeat the identical command adding --resume after interruption. Manifest
checks settings, capture content and runtime metadata; partial final record
is truncated, duplicate completed trial IDs rejected. Native per-capture
reference scores, token IDs and reference timing are persisted before use;
partial-capture resume requires identical freshly measured reference scores.
Completed trials are not repeated. Interrupted in-flight operations restart
from the beginning of that trial. Run only one process per output directory.
The separate state probe is not resumable; use a fresh directory.

## Deliberate remaining gates

Automated parameter optimization, genuinely held-out native Worker captures,
coherent alternate completions/state attacks, statistically supported
minimax qualification, and enabling a qualified checkpoint scorer are not
implemented here. The CLI exposes fallback deadline, cap, detection target
and horizon for controlled comparison. The state probe is the prerequisite
to replacing prefix reconstruction. The next native run is an experiment,
not release approval.
