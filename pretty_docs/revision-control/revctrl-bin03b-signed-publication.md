# REVCTRL-BIN03B — Signed paired binary publication

The prior BIN03A5 preparation acceptance remains authoritative. BIN03B does not change the native compiler, proof scheduler, preparation freshness scope, receiver selection rules, or service admission. A prepared pair is still only admitted for scoped native testing, not for production service operation. The official repository is `johnrraymond/mc_binaries`, the fixed local checkout is the sibling `../mc_binaries`, and the channel is `safe-mode`. The executable assets are Linux x86-64 ELF files. They are never committed as ordinary Git objects.

## Authority and separation

- The default Auto Update policy is on (receiver-only). Explicitly turn it off for the publisher. The Binaries workspace in an admitted Main Computer checkout exposes **Publish Preparation (no build)** and **Review and publish signed official release**. The no-build action calls the existing `Preparation.prepare(no_build=True)`; if actual build work becomes outstanding, use the normal preparation CLI. It never silently starts native compilation from the browser.
- Signing is local operator CLI work. A dedicated Ed25519 private key is stored outside both repositories in a protected directory; only the public key is enrolled in `main_computer/revision_service/official_binary_trust.json`. Key rotation is refused in this phase. No browser field accepts a key, credential, arbitrary checkout, sequence path or remote URL. On Windows the operator must protect the key with the directory's ACL; POSIX key permission bits must forbid group/other access. A key is not a service certification.
- The signed release is derived exclusively from `Preparation.verify()` (including live current dependency, toolchain and cached verification receipt checks). Arbitrary operator-supplied BIN02 staging is not a valid publication route. The old standalone signing helper is retained for compatibility with its local fixture workflow but cannot publish through BIN03B.
- The publisher manually commits and pushes the exact metadata in the sibling checkout. No automatic commit or push, no hook bypass, no new scanner and no ordinary Revision Control GitHub-source authority expansion. The binary tag is created only after an exact release approval and preflight verification. The explicit binary publisher requires `MAIN_COMPUTER_OFFICIAL_BINARY_GITHUB_TOKEN` and `gh`; no fallback to a generic GitHub login, Gitea credential, arbitrary server or token supplied by a browser. The token must be restricted to the binary repository with the appropriate Contents write permission. The source trust and prepared commit ancestry are checked independently through the incumbent source origin read transport and existing source credential helper; the binaries token is not used for source API requests.
- The remote `mc_binaries` repository must already exist, be public for the public receiver, and have `main` as default branch. Metadata must be visible at the exact pushed `main` HEAD. An unrelated remote history is a blocker, not a reason to force-push. Source must have its usual admitted HTTPS GitHub origin; the enrolled trust key and all manifest source commits must be in the official default HEAD's history. If that remote HEAD is not present in the local source object store, fetch it through the normal operator workflow before review/publication. No implicit fetch, pull or integration.

## First publisher setup (Windows PowerShell)

From the Main Computer source checkout, set up a protected external directory. Do not paste private keys or tokens into chat, logs, source, or command arguments. The private key is generated only on the publisher host. If a key already exists, skip generation; existing key files are never overwritten.

```powershell
Set-Location "$env:USERPROFILE\main_computer"
$publisherDir = "$env:USERPROFILE\.main-computer-tools\binary-publisher"
New-Item -ItemType Directory -Force $publisherDir | Out-Null
$key = Join-Path $publisherDir 'official-ed25519.pem'
python -m tools.revision_official_binaries generate-key $key
python -m tools.revision_official_binaries enroll-key $key
```

Check the directory ACL and follow protected credential practices. The enrollment command emits a standalone scoped commit/push command for the **public** trust JSON. Review it and execute it. The source default branch must contain the enrolled key. Receivers running an older installation with a null or different enrolled key must first receive the source/application update; there is no trust-on-first-use or remote key substitution.

Provision the dedicated token in the authorized process environment without echoing it, for example using a secure prompt in the publisher's PowerShell session. Use the same process environment for CLI publication, or launch the trusted development viewport with the publisher credential already available if using the UI. Do not configure the token on ordinary receiver installations. A protected Windows credential workflow may be used instead of the following session-only example:

```powershell
$env:MAIN_COMPUTER_OFFICIAL_BINARY_GITHUB_TOKEN = [System.Net.NetworkCredential]::new('', (Read-Host 'Dedicated mc_binaries publisher token' -AsSecureString)).Password
Get-Command gh
python -m tools.revision_official_binaries auto-update off
python -m tools.native_distribution verify
```

## Sign, commit, review, publish

For the first release use sequence 1 only if there is no existing higher/conflicting Safe Mode release or tag. Subsequent sequences must increase. Signing is distinct from committing, pushing and publishing.

```powershell
python -m tools.revision_official_binaries stage-prepared --sequence 1 --signing-key $key --admit-scoped-testing
```

This revalidates current prepared inputs and writes immutable signed metadata at `mc_binaries/releases/safe-1/`: `manifest.json`, raw 64-byte `manifest.sig`, two compact verified evidence JSON files, `preparation.json`, and `.gitattributes` to preserve signed bytes on Windows. Only metadata paths (and required payload-ignore file if needed) are included in the printed standalone Git commit/push command. No executable is copied into the metadata directory or staged in Git. The existing content-addressed prepared executables remain the upload sources. An exact retry stages no new metadata and emits only a push command if the metadata is already committed. A conflicting local sequence is refused, not overwritten.

Review and run the printed command. Return to the source checkout and request an exact publication review:

```powershell
Set-Location "$env:USERPROFILE\main_computer"
python -m tools.revision_official_binaries review
```

The plan binds the prepared digest, canonical signed manifest digest, public key, exact source revisions, binary metadata commit, Safe Mode tag and every upload size/hash. Review it. Only after approval invoke:

```powershell
python -m tools.revision_official_binaries publish --approval <exact-review-approval-digest>
```

Replace the placeholder with the real review digest. Alternatively, use the Binaries workspace's Review and publish action; it obtains a fresh review and displays the exact plan before submitting that same approval. The backend recomputes the review, verifies local preparation and committed metadata again, then checks the exact source and binary remotes. Credentials are never returned to the browser. No compiler, proof-stage or preparation command is launched by publication.

## Draft transaction and recovery

The publisher reserves an exact lightweight tag pointing at the already manually pushed metadata commit, creates a draft release and uploads the six assets expected by the existing receiver. The remote tag, release identity, body-bound approval, uploaded state, size and GitHub-reported SHA-256 must match. No `--clobber`, delete, force-push, automatic downgrade, or replacement of existing remote content. An interrupted upload can leave a draft or reserved tag, never an admitted partial public release. The same approval can reconcile a lost response after tag reservation, draft creation, any asset upload or final publication. An existing exact asset is reused; an incomplete or conflicting remote asset is a blocker for operator inspection. No automatic deletion of a failed GitHub asset or foreign draft.

Only after all six assets are verified and preparation/source/remote preflight is repeated does the publisher make the draft public and latest. Verify the public release again from remote observations. `PUBLISHED_SCOPED_TESTING_ONLY` is the successful terminal result. A publication interruption records `RECONCILIATION_REQUIRED`, not success. The local durable journal is under `runtime/reports/native-distribution/publication/operations/<approval>/report.json`, with individual event records, and `publication/latest.json`. It is exposed in the Binaries status view. This dedicated Binaries journal is separate from the ordinary source repository Operations list. Browser publication is an explicit request; for large uploads CLI is preferred, and after a browser disconnect inspect the durable journal before explicitly retrying the same approval. Only one local writer holds the native preparation lock. This design assumes a single authorized publisher across machines; remote exact-tag checks and monotonic sequence checks reject conflicts, but do not provide a cross-machine distributed lock. If Auto Update is switched on during an already-authorized in-flight asset upload, no further upload/finalization is admitted; completed remote draft assets remain for recovery.

After successful publication exercise an isolated public receiver with the enrolled public key. This requires disk space for one additional pair (about 566 MiB for the current pair) and does not change the operator’s active selection. Repeating the acceptance reuses the cache. The public read transport does not use the publisher token:

```powershell
python -m tools.revision_official_binaries accept-receiver --approval <exact-review-approval-digest>
```

Expect `PUBLIC_RECEIVER_ACCEPTANCE_PASS`. On an ordinary receiver installation with the enrolled key and no publisher token, use:

```powershell
python -m tools.revision_official_binaries pull-latest
python -m tools.revision_official_binaries status
```

Check that `active` is the signed manifest digest (not the unsigned preparation digest), the release tag matches, and `cache` is `VERIFIED_SCOPED_BUILD`. The receiver verifies both binary/evidence pairs before switching the active pointer. Auto Update remains on by default for new receivers. Nothing here starts SEH or SLH. Physical Gitea mirroring, native service-controller integration, and production admission remain distinct work; this release uses the existing public GitHub release receiver.

## Acceptance

Tests use real local Git, cryptographic signing, native preparation fixture receipts, actual route/MCEL contract and receiver logic, but a simulated GitHub API/transport for publication. The incumbent source origin read proof is exercised against actual local Git objects with a simulated remote HEAD. No external credentials or network mutation occur in local tests. A real first release and an independent public receiver pull are the remaining live acceptance gates. The live unchanged-input preparation result remains `REUSED_CURRENT` with zero native builds, proof stages and copies. No live production claim is made.
