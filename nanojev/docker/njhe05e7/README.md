# NJHE05E7 — resident square reuse

Keep the qualified E6 same-context artifact cache and unchanged Coarse3
attention mathematics. Cerium's pinned Program::make_program owns register
files, BCUs, evaluator contexts and parent/child functions together. There is
no verified independent bootstrap detach/reattach API. Do not retain two
programs on the 6 GiB card or modify the qualified runtime.

Instead, qualify repeated calls to one resident main/bootstrap program for
square0..square3 only. These use the same reciprocal spec and input/output
levels in E6. Each stage still lowers and obtains the qualified artifact.
Compare the ordered input/output level/scale/constant signature and exact
compiled artifact bytes (including executable, schedules, input manifest,
public plaintexts; excluding separately randomized evaluation keys in the
same key context). Only adjacent matching stages reuse the live program. If
identity differs, explicitly report incompatibility and destroy the old
program before creating another. Each evaluation copies the current encrypted
inputs and retrieves the output, with no intervening decryption. Release
before square4 and every unrelated stage. No cross-request resident handle.

One disposable container: cold fixture0, warm reload fixture0, warm resident
fixture0, warm resident fixture1, warm reload fixture1. All five use fresh
ciphertext ingress and the same key context. Both fixture pairs require
three actual resident hits, unchanged terminal numerical checks, 13 bootstraps,
18 stages, no intermediate decryptions, and >=10% actual wall AND load time
reduction. No claim of native replay compatibility until the live experiment
passes. Artifact equality can fail due to compiler nondeterminism: that is
reported, not bypassed. The isolated prior E6 report is validated and preserved.

No production files, Docker image changes, CUDA configuration changes or
cross-context caching. Existing resource guards and disposable volume remain.
Reports: runtime/reports/nanojev-he/NJHE05E7/.

Run from nanojev: docker\njhe05e7\run.ps1
Target: PASS_RESIDENT_SQUARE_REUSE.
