# Official GitHub binary publication — BIN03B / BIN06 closure

GitHub is the current authority for `johnrraymond/mc_binaries`. No independent Ed25519 signing key, signature asset, key enrollment, or independent public readback acceptance is required. The incumbent Git HTTPS credential helper supplies the publisher credential for the admitted sibling binary repository. Receivers never obtain publishing credentials. Auto Update defaults on; disable it explicitly for publication. Public pulls require no token.

The December 7, 2026 source baseline retains UI01A–UI06 semantic workspaces. BIN03B2 adds the no-build preparation intent and exact binary publication confirmation without replacing source publication review or operation progress. Binary publication uses its own review/confirmation and durable journal; it is not yet an ordinary source publication working unit.

## Prepare and publish — current operating procedure

BIN06 closed on 2026-12-12 after live publication of `safe-2` and fresh-cache
managed acceptance of the exact downloaded executables. This procedure
supersedes the historical sequence-number and explicit approval-digest CLI
examples. Publication remains scoped native testing only; it is independent
of the integrated Main Computer release and production promotion.

From the Main Computer source checkout:

```powershell
python -m tools.revision_official_binaries auto-update off
python -m tools.native_distribution inventory
python -m tools.native_distribution prepare --no-build
python -m tools.native_distribution verify
python -m tools.revision_official_binaries stage-prepared --admit-scoped-testing
```

Inventory discovers and validates ordinary cached builds, enrolled local
admissions and reusable published artifacts using the existing preparation
authority. Each executable is resolved independently; current source,
origin-specific evidence and peer constraints are checked. The CLI handles
receipt paths, hashes and source revisions. An explicit selection that fails
must not silently fall back. Ambiguous or invalid current evidence blocks.
`prepare --no-build` refuses missing required build campaigns; it neither
compiles nor provisions the toolchain. When a new build is actually intended,
review inventory and use ordinary `prepare` without `--no-build`; only missing
or invalidated campaigns should execute. New specialized retained derivatives
must first have a trusted admission validator and receipt; automatic discovery
is not a qualification mechanism. See [preparation](revctrl-bin03a-publish-preparation.md)
for exceptional origin selection and cache rules.

Require `PREPARED_NOT_PUBLISHED` from preparation and verification. Staging
allocates the next available Safe Mode sequence or reuses the matching staged
plan, subject to incumbent checks; it does not reserve a sequence remotely.
Review and execute the emitted `BIN03B_GIT_COMMIT_PUSH_COMMAND` for the exact
metadata paths in the sibling `mc_binaries` checkout. Do not manually stage
ELFs, runtime reports, unrelated work or secrets. Executable bytes remain
outside Git objects. Return to the Main Computer source checkout:

```powershell
cd "$env:USERPROFILE\main_computer"
python -m tools.revision_official_binaries publisher-check
python -m tools.revision_official_binaries publish
```

Use the actual source checkout path if it differs from this example. Optional
`review` displays the staged plan. `publisher-check` verifies the exact
prepared pair, committed remote metadata, required source revisions in the
official Main Computer default-branch history, credential discovery and
remote release state. Successful preflight saves the reviewed approval;
plain `publish` authorizes that plan and revalidates it. A changed or missing
approval blocks publication. No operator-transferred digest, release sequence
or receipt path is required in the ordinary procedure. Explicit selection and
approval remain available for exceptional use; the browser approval contract
is unchanged.

The existing Git HTTPS credential helper supplies the credential for the
exact sibling HTTPS origin. No additional token or signing key is required.
Preflight does not test actual release mutation permission; API rejection is
authoritative. Never print credential values. If native source inputs are
uncommitted, use the generated scoped `BIN03A_GIT_COMMIT_PUSH_COMMAND` after
review. If required source commits are unavailable locally or not published,
use `BIN03B_GIT_CORRECTIVE_COMMAND` and `BIN03B_RETRY_COMMAND` when supplied.
The latter only suggests a verified safe fast-forward of an exact required
revision; unrelated intermediate commits, divergent history and out-of-scope
paths require manual resolution. Never force-push or unconditionally push the
current Main Computer branch. The machinery does not commit or push on the
operator's behalf.

The publisher reserves the exact tag, creates or reconciles a draft, uploads
five assets and verifies the release/tag identity, names, sizes and uploaded
state before publication. On interruption, run `publisher-check` to reconcile
the same staged plan, then `publish` only after successful preflight. A prior
uncertain draft creation must resolve to the reviewed release before further
writes; do not restage, allocate a new sequence, delete or overwrite to bypass
uncertainty. A completed publication returns `PUBLISHED_SCOPED_TESTING_ONLY`.
Same-name/same-size remote asset reconciliation is under the incumbent GitHub
authority, not independent remote digest verification.

After publication (on the intended acceptance installation):

```powershell
python -m tools.revision_official_binaries pull-latest
python -u -m tools.native_managed.run all
```

The ordinary receiver verifies the selected official manifest and assets.
The managed harness snapshots that exact active release, uses its own receiver
cache and isolated native execution. Require `PASS_REQUESTED_GATES_ONLY` and
check that the accepted tag/manifest matches the intended publication. A
receiver-only pass is not sufficient for managed operational acceptance.
See [managed acceptance and live BIN06 closure evidence](revctrl-bin04-bin05-managed-native-acceptance.md#bin06-closure--safe-2-live-acceptance).

No step implicitly promotes production service, enables production rollout,
or re-enables the operator's Auto Update setting. Full service and installer
qualification remain separate.

## Receiver

The receiver accepts the canonical `mc.revision.official-binaries.v2` manifest from the coded GitHub repository. Local SHA-256 and size checks against that manifest protect cache consistency, transfer integrity and evidence binding. They do not independently authenticate the GitHub manifest. Atomic pair selection, rollback/high-water rules, receiver-only default and cache reuse remain unchanged. Old signed v1 staging/release format is not admitted by v2; no automatic downgrade or migration of a signed release. This authority was introduced before the first publication and remains in force.

## Deferred independent checksum authority

`main_computer/revision_service/checksum_authority.py` is a non-networking stub. It reports `DEFERRED`, `verified: false`, `algorithm: sha256`, and `subject: official-release-manifest`. The publication receipt exposes the exact canonical official manifest digest and release tag for eventual independent anchoring. The future contract may record the latest monotonically increasing release sequence/tag and SHA-256 manifest digest, with restricted update authority. The manifest binds both binaries, source revisions and evidence; one independent digest is sufficient to authenticate that entire bundle against a trusted on-chain record. No chain address, RPC, contract, transaction, key or verification is provisioned now. The future receiver enforcement must obtain the trusted expected digest and refuse mismatch before activation; the stub does not claim or perform that enforcement. This is not an MD5 security mechanism.

BIN06 retains the existing preparation and official manifest schemas; origin-specific cache evidence and CLI discovery are extensions of the incumbent machinery. Gitea mirroring and full native service certification remain separate work.
