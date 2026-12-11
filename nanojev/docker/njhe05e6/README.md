# NJHE05E6 — same-context warm artifact reuse

Purpose: eliminate repeated compilation and public encoding from the qualified
Coarse3 isolated attention circuit. No mathematical changes, no production
changes, no persistent cache across processes, and no new Docker image.

Run from nanojev: `docker\njhe05e6\run.ps1`. The host selects the accepted E4
report, checks its exact evidence chain, regenerates the two native fixtures and
runs fresh native attention timing. Source guards use normalized text hashes
from the actual E5 runtime audit and the supplied E4/E3/E2/E patch sources.

One disposable container, one key context, four requests in order 0,1,0,1.
The first request builds all 18 main stages and one shared bootstrap program.
The next three requests use fresh ciphertext ingress and reuse the artifacts
for the same fixed stage names in this exact Coarse3 builder. Stage signatures
bind ordered input names/levels, output levels, public constant contents and
numeric scales, bootstrap count, ciphertext scale and register profiles.
This is a process-local deterministic builder identity, not a general graph
canonicalizer or a cross-context cache. Context and key object identity are
checked. Main artifacts are snapshotted before request ciphertext introduction;
working copies are reconstructed from integrity-checked snapshots. Bootstrap
artifact integrity is checked at each completed request. No cache hit is
allowed on a new stage or changed signature. The cache retains no request
ciphertexts; hashes are recorded to detect repeated ciphertext ingress.
The shared bootstrap program and evaluation keys remain inside the same
cryptographic context. This is not a cryptographic security audit or a proof
of safe cross-key reuse. Runtime GPU programs still load afresh for each stage;
no multiple resident programs are assumed safe on the 6 GiB GPU.

Each request must pass the original E4 terminal acceptance, 18/18 stages,
13 bootstraps, zero intermediate decryptions, same input digest, and 18/18
warm hits (compile and public artifact reuse). The final host checks actual
container exit and cleanup. Actual cold-to-warm wall comparison on fixture 0
includes cache copying, hashing, encryption, terminal checks and loading.
Both fixtures are compared to the E4 four-phase timing sum, explicitly not
historical wall time. At least 10% actual wall improvement is required.
The report also contains native comparison, actual measured worker timing,
and cache-specific overhead. No full-block or full-model performance claim.

Additional retained main stage artifacts are approximately 1.5 GiB based on
E4, in addition to the existing approximately 5.54 GiB shared bootstrap
artifacts; actual size is measured. The original disk, memory, heartbeat and
trial limits remain. Only the disposable volume is removed on completion.

Reports: `runtime/reports/nanojev-he/NJHE05E6/`. Target:
`PASS_WARM_ARTIFACT_REUSE`. Test: `python -m pytest -q tests/test_nanojev_he05e6_warm_cache.py`.
