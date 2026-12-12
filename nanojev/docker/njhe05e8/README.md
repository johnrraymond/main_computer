# NJHE05E8 — canonical compiled square reuse

E7 observed identical stage signatures but distinct independently generated
artifact identities; no resident program reuse was exercised. E8 eliminates
separate compilation of square1..3 rather than weakening artifact admission.
The source-pinned Coarse3 builder uses identical normalization specifications
for square0..3. The four fixed stages must each have one level-6 input, one
level-6 output and one bootstrap. All other stages retain their own cache keys.

`docker\njhe05e8\run.ps1` uses the accepted E4 and E6 report chain, the same
qualified image, exact native input fixtures, source guards and one disposable
Linux container. There are five requests in a fresh key context: cold fixture
0, warm reload fixture 0, warm resident fixture 0, warm resident fixture 1,
warm reload fixture 1. All have fresh ingress ciphertexts; no intermediate
decryption. Both warm variants use exactly the same canonical executable,
public constants and evaluation keys. They differ only in GPU program reuse.

The first request compiles 15 distinct main programs rather than 18, with
three intra-request cache hits. Subsequent requests must have 18 cache hits.
The square signature includes ordered input names/levels, output levels,
public constants and scales, bootstrap count, ciphertext scale and register
profiles. Source hashes pin the fixed circuit builder and E7 backend; this
is not a generic compiler graph equivalence claim. The complete canonical
artifact digest includes evaluation keys. Each logical square checks the
same cache signature and digest; the stable GPU program directory is copied
once from the verified canonical snapshot and checked on every invocation.
It is separate from the per-stage active workspace. Bootstrap assets remain
shared within the same key context and are verified at each request boundary.
A mismatch or missing resident handle stops the experiment, not a silent
reload. There is never a second concurrently retained GPU program.

The existing E7 evaluation path copies each stage's current ciphertext to the
loaded program and retrieves its outputs before advancing. A resident request
must load exactly 15 programs and reuse square0 for square1,2,3. Reload
controls load 18 programs. Every logical stage and the 13 bootstraps remain
present. Terminal slot checks, relative L2 <= 1%, cosine >= .999, profile
admission and native fixture comparison are unchanged. Both fixture pairs
must show >=10% reduction in actual worker load time AND actual warm wall
time. Report records one canonical full digest, exact compile/hit counts,
residency events and native/worker/wall comparisons. A successful numerical
request without actual reuse or speed gain cannot pass the final gate.

The patch adds only the experiment and its regression tests. Existing patches,
production code, GPU drivers and Docker image are untouched. Runtime safety
and numerical compatibility of repeated GPU execution must be established by
the live test. No security audit, cross-key caching, full-block or full-model
performance claim. Disk/time/memory guards and disposable volume cleanup
remain as in E7. A separate stable copy of the one square artifact adds about
104 MiB based on E7; three independently cached square artifacts are removed
from this experiment's cache layout, reducing total retained main artifacts.

Reports: `runtime/reports/nanojev-he/NJHE05E8/`.
Target: `PASS_CANONICAL_SQUARE_REUSE`.
Tests: `python -m pytest -q --confcutdir=tests tests/test_nanojev_he05e8_canonical.py`.
