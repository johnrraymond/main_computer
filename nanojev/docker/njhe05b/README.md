# NJHE05B — numerical defect isolation

Requires previously applied NJHE05 and NJHE05A, the pinned accepted NJHE03 plan,
and NJHE04I's live-qualified Cerium image/volume. Uses the existing native fixture
preparer and isolated direct-Docker launcher. No system, production or upstream
source modifications. All trials use public test fixtures. No actual user secrets.

Run `docker\njhe05b\run.ps1` from nanojev. Optionally select independent cases via
`-Cases arithmetic,bootstrap_64,bootstrap_8,bootstrap_1` or
`-Cases norm_zero,norm_filled` or
`-Cases q_one,q_16,q_128,q_128_second,q_128_compressed,q_handoff`.
All cases run by default; select `-Offset 1` to repeat on the second fixture.
Each case uses a disposable volume; disk/time guards remain enabled.
Reports live at runtime/reports/nanojev-he/NJHE05B/diagnose-*/report.json.

The confirmed domain defect is zero-filled unused SIMD lanes in RMSNorm: epsilon
alone is outside all four calibration intervals. The common degree-7 polynomial
is compared with exactly the same packed operation with duplicate valid tokens
in the unused lanes. This is a diagnostic candidate correction, not a certified
change to the complete backbone. Full-slot checks include padding, repeated
periods and complex error, not only the originally decoded token lanes. The
zero-padding inverse RMS output is explicitly out of the approximation domain;
inspect active versus inactive lane errors rather than expecting it to pass.

Arithmetic emits independent terminal observations of scaling, shifting, rotation,
squaring and variance. Bootstrap roundtrips compare the same public magnitudes
under three fixed public divisors; divisor 1 is a diagnostic, not a general
replacement for divisor 64. Normalization emits variance, inverse RMS, and final
weighted output as separate terminal outputs of one encrypted program. No decrypted
value is used to drive another computation. The query trials check a single
actual diagonal, one BSGS group, the first and second 128-diagonal chunks separately,
compressed encoding of the first chunk, and encrypted accumulation of both.
The query reference uses direct NumPy diagonals, not the BSGS algorithm.

`DIAGNOSTICS_COMPLETE` means all requested cases reached a reportable outcome,
including numerical failures and compiler frontiers; it does not mean accuracy
passed. Per-output `accepted`, `first_bad_output`, lane errors, and bootstrap
counts are evidence for root-cause isolation. `DIAGNOSTICS_INCOMPLETE` means a
resource/host/other failure interrupted the requested scope. A diagnostic uses
terminal requester-side decryption; the colocated fixture is not production
security qualification. No full-model ratios are admitted by this tranche.

Run local math tests from nanojev: `python -m pytest -q tests/test_nanojev_he05b_diagnostics.py`.
