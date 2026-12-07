# REVCTRL-BIN02 — Official binary revisions

**Publication update:** BIN03B now supersedes the historical publication instructions in this document. Use [BIN03B signed publication](revctrl-bin03b-signed-publication.md) for the current verified-preparation-only workflow.

**BIN03A supersedes the old publication workflow below.** See [BIN03A — Publish Preparation](revctrl-bin03a-publish-preparation.md). The old direct publish route is deliberately blocked until BIN03B; existing receiver behavior and signature requirements remain.

## Policy

Revision Control owns source and binary revision distribution. Source remains `https://github.com/johnrraymond/main_computer` (already used by deployment). The designated companion release repository is `https://github.com/johnrraymond/mc_binaries`. This is a proposed official destination; the operator must create it and authorize publication. No separate application, Git LFS, or dedicated blob server is needed. The incumbent Gitea Generic Package Registry remains supported for pinned operator binary revisions; the official GitHub release provider downloads release assets directly through the same Revision Control authority, because Git mirroring does not mirror release assets. A physical Gitea proxy/mirror for GitHub release bytes is not implemented.

`/applications/revision-control/binaries` is a first-class addressable Management location. Auto Update is a persisted Boolean, initialized **true**. Its form defaults checked and loads the observed persisted value on entry. Apply Auto Update explicitly commits the setting. Pull Latest works in both modes. In receiver mode, publication and manual selection/rollback are disabled in the UI and refused by the backend (including legacy BIN01 publish/select). Disabling automatic updates does not confer publisher credentials or allow overriding official remotes/signatures. Browser input cannot name arbitrary repositories, URLs, filesystem paths, tokens or signing keys. Users require no GitHub credentials for public pulls. These are application policy controls, not protection from an administrator rewriting their own local installation.

## Official release contract

GitHub Releases carries paired Linux x86-64 ELF artifacts under monotonically increasing `safe-N` tags. The designated latest published non-prerelease release must contain:

- `manifest.json`, `manifest.sig`: canonical JSON manifest and raw 64-byte Ed25519 signature.
- `seh-linux-x86_64`, `slh-linux-x86_64`: exact binaries (each below 2 GiB).
- `seh-verification.json`, `slh-verification.json`: reviewed scoped evidence, bound by SHA-256 and byte count.

The signed manifest binds repository, channel, sequence, tag, exact artifact names, source commit, binary/evidence hashes, sizes, architecture and `scoped-native-testing-only` admission. An approved publisher must attest source revision accurately; a supplied commit is not a universal source-to-binary proof. Hashes are checked against the ELF evidence in the staging command. A SHA-256 digest does not prove executable safety; the signature authenticates the trusted publisher, not mathematical sufficiency. No production certification is implied. A remote downgrade or same-sequence equivocation is refused. Staging failures never move the active pair; verified bytes are reused when hashes agree, including across releases. The SQLite policy transaction changes the pair pointer atomically. Previously verified pairs remain available for explicit rollback when Auto Update is off. Offline use is limited to a previously verified selected pair (receiver mode also requires its high-water sequence). Invalid signatures, malformed metadata, unauthorized remote responses and integrity failures are not treated as offline availability.

The source-enrolled public key lives in `main_computer/revision_service/official_binary_trust.json`. The initial `null` value is a deliberate fail-closed provisioning blocker, not a development key. The publisher enrolls the actual public key in the source repository and distributes that source revision. Never ship a private signing key or GitHub publishing token. Retain the private key in a publisher-only protected location outside the repository; obtain its public key with `python -m tools.revision_official_binaries public-key <private-key.pem>`. Commit only the resulting JSON public key. Configure the dedicated `MAIN_COMPUTER_OFFICIAL_BINARY_GITHUB_TOKEN` on the authorized publisher machine, with write access to the single executables repository, using the existing protected credential practices. The CLI calls GitHub's `gh` executable with this dedicated credential and an exact repository name; the ordinary Gitea token is not forwarded. Publication is explicit, in manual mode, of a pre-signed fixed staging directory, draft first then publish after uploading the complete pair. No overwrite or silent retry of a failed remote draft. Inspect the draft before retrying. GitHub API rejection is authoritative. The token is not returned to the UI. No external repository creation or credential provisioning is performed by the patch.

## Local operator workflow

From the Main Computer root:

```powershell
python -m tools.revision_official_binaries status
python -m tools.revision_official_binaries auto-update off
python -m tools.revision_official_binaries prepare --sequence 1 --admit-scoped-testing --signing-key $publisherKey --seh $sehElf --seh-evidence $sehNativeReport --seh-source-revision $sehCommit --slh $slhElf --slh-evidence $slhFullBuildReport --slh-source-revision $slhCommit
python -m tools.revision_official_binaries publish
python -m tools.revision_official_binaries auto-update on
python -m tools.revision_official_binaries pull-latest
```

The variables are actual publisher-supplied paths and exact full source commit IDs. For SEH use the successful LAW-SEH report or the B01/B02 native report containing `stages.actual_seh_service_entry.binary_sha256` (under `stages.native` in LAW-SEH). For SLH use the full B03V6/V9 build report containing `stages.FULL_BINARY.linked.sha256`, not just the outer LAW-SLH summary. The SLH native binary is `full/linked.bin` in that build directory. Review and redact sensitive logs before publication, retaining the matching status and executable digest; do not publish credentials, private source or unnecessary private runtime details. The publisher is responsible for review and admission. A previous `publish-staging` directory must be archived by the operator before preparing a new release. Staged assets are verified again at publication. No claims of live GitHub or Gitea service acceptance are made by local fixture tests.

Receiver commands: `status`, `pull-latest`, `history`; use `select <verified manifest digest>` for manual rollback. The `safe-mode` command runs preparation only. The cache is `runtime/revision-service/binary-revisions/official/releases/<manifest digest>/`. The policy database is `runtime/revision-service/binary-revisions/official/policy.sqlite3`. Keep it and its high-water record across upgrades. This does not prevent a local administrator deleting or rewriting the database. No expiry, remote revocation list, or rollback-resistant hardware root is claimed.

## Lifecycle boundary

On viewport startup the lifecycle-owned receiver checks the official release when Auto Update is enabled, including in Safe Mode, and repeats on an hourly cadence. It observes shutdown and refuses activation if automatic updates were disabled during a transfer. The viewport is not blocked by a remote outage; the receiver emits explicit status and failure evidence. On a manual Safe Mode start it checks the verified selected pair without fetching. This is **distribution preparation only**. The current SLH full ELF report explicitly records `ACTUAL_SERVICE_ENTRY_TEMPORAL_EXCLUSION_NEGATIVE_ONLY` and no whole service execution; it does not establish a functioning isolated service. This patch does not change service startup or claim that Safe Mode runs native SEH/SLH. Actual native process lifecycle, Docker/runtime dependencies, health, isolated financial endpoints and positive service acceptance must be integrated before executing the official pair as the Safe Mode default. No execution fallback is introduced by this patch; existing service controllers are unchanged. Publication is of scoped testing artifacts, not production-ready services.

## Acceptance

Run from the repository root:

```powershell
python -m pytest -q --confcutdir=tests tests/test_revision_official_binaries.py tests/test_revision_binary_revisions.py tests/test_revision_control_revctrl03.py::test_native_package_and_route_contract tests/test_revision_control_revctrl03.py::test_browser_binaries_receiver_policy tests/test_revision_control_navigation_n01.py::test_project_codec_parity_and_private_fields tests/test_revision_control_navigation_n01.py::test_addressed_project_observation_and_departure_port --junitxml=runtime/reports/revision-control/REVCTRL-BIN02.xml
```

Tests include persistence, receiver locks, signed pair installation, reuse, tamper rejection, rollback, equivocation, offline rules, concurrent mode change, missing trust, publication credential gate, legacy regression, MCEL route/intent contract, and real isolated browser DOM behavior against the actual dispatcher. The live loopback browser test is separate; the build environment refused navigation with `ERR_BLOCKED_BY_ADMINISTRATOR`. Run on the user's admitted runtime. Live release publication and retrieval require the configured repository and real key.
