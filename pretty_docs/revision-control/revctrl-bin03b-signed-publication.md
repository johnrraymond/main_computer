# BIN03B3 — Official GitHub binary publication (supersedes signed BIN03B and unrebased BIN03B1)

GitHub is the current authority for `johnrraymond/mc_binaries`. No independent Ed25519 signing key, signature asset, key enrollment, or independent public readback acceptance is required. The incumbent Git HTTPS credential helper supplies the publisher credential for the admitted sibling binary repository. Receivers never obtain publishing credentials. Auto Update defaults on; disable it explicitly for publication. Public pulls require no token.

The December 7, 2026 source baseline retains UI01A–UI06 semantic workspaces. BIN03B2 adds the no-build preparation intent and exact binary publication confirmation without replacing source publication review or operation progress. Binary publication uses its own review/confirmation and durable journal; it is not yet an ordinary source publication working unit.

## Prepare and publish

Run commands from the Main Computer source checkout. Use the existing incremental preparation; the following verification never compiles:

```powershell
python -m tools.native_distribution verify
python -m tools.revision_official_binaries auto-update off
python -m tools.revision_official_binaries stage-prepared --sequence 1 --admit-scoped-testing
```

Use sequence 1 only for the first release; choose the next unused monotonically increasing Safe Mode sequence thereafter. Staging consumes only the exact verified prepared pair and writes canonical release metadata in the sibling `mc_binaries/releases/safe-N/` directory. Run the emitted scoped Git commit/push command manually. The binary blobs remain in their prepared content-addressed directory, excluded from Git objects. Return to Main Computer afterwards. The source revisions must already be in official Main Computer origin history; the metadata commit must be pushed to `mc_binaries` main.

BIN03B3 uses the same incumbent Git credential helper as ordinary Revision Control publication, scoped to the exact sibling HTTPS origin. No extra token, environment variable or GitHub CLI installation is required. The publisher requests a credential only in an explicit preflight or approved publication, never during receiver operation or local review. Never print or paste credential values. The read-only `publisher-check` confirms repository access, reported push permission and committed metadata/source provenance; it cannot prove the token has every release mutation permission. GitHub API rejection remains authoritative. A missing or rejected existing credential is reported without revealing the credential or provisioning a replacement.

```powershell
python -m tools.revision_official_binaries review
python -m tools.revision_official_binaries publisher-check
python -m tools.revision_official_binaries publish --approval <exact-review-approval-digest>
```

The Binaries application also supports reviewing and approving the exact staged publication. Its preparation control is no-build only. The publisher claims the exact tag, creates a draft, uploads five assets (`manifest.json`, two ELF files, two evidence files) and checks release/tag identity, names, sizes and uploaded state before making the draft public. No remote SHA-256 comparison, independent readback, overwrite or forced update. The exact approval and journal support reconciliation after interruption; an already uploaded same-name, same-size asset is trusted under this temporary GitHub authority policy, not independently authenticated. Do not reuse a sequence with different metadata. Publication does not deploy or certify either service for production.

## Receiver

The receiver accepts the canonical `mc.revision.official-binaries.v2` manifest from the coded GitHub repository. Local SHA-256 and size checks against that manifest protect cache consistency, transfer integrity and evidence binding. They do not independently authenticate the GitHub manifest. Atomic pair selection, rollback/high-water rules, receiver-only default and cache reuse remain unchanged. Old signed v1 staging/release format is not admitted by v2; no automatic downgrade or migration of a signed release. This is the pre-first-publication change of authority.

## Deferred independent checksum authority

`main_computer/revision_service/checksum_authority.py` is a non-networking stub. It reports `DEFERRED`, `verified: false`, `algorithm: sha256`, and `subject: official-release-manifest`. The publication receipt exposes the exact canonical official manifest digest and release tag for eventual independent anchoring. The future contract may record the latest monotonically increasing release sequence/tag and SHA-256 manifest digest, with restricted update authority. The manifest binds both binaries, source revisions and evidence; one independent digest is sufficient to authenticate that entire bundle against a trusted on-chain record. No chain address, RPC, contract, transaction, key or verification is provisioned now. The future receiver enforcement must obtain the trusted expected digest and refuse mismatch before activation; the stub does not claim or perform that enforcement. This is not an MD5 security mechanism.

Native preparation schema, compiler, proof stages and build inputs remain unchanged. Gitea mirroring and native service certification remain separate work.
