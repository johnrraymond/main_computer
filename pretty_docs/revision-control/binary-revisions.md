# Binary revisions (REVCTRL-BIN01)

For the current receiver-default policy and official releases see [REVCTRL-BIN02](revctrl-bin02-official-distribution.md). Legacy operator publication and selection require Auto Update off.

Binary revisions belong to Revision Control. Git tracks source and documents; the incumbent Gitea generic package registry stores binary bytes. No additional application, server, Git LFS dependency, or automatic execution is introduced.

## Operator workflow

Use the existing configured Gitea account/token (the existing Revision Control non-default credential policy applies). The registry is owner-scoped, not repository-scoped: verify the incumbent account's package visibility before publishing proprietary material. Publishing is a deliberate local operator action; do not publish secrets or sensitive artifacts. Full verification logs are not uploaded; only the evidence file digest is included.

From the Main Computer root:

```powershell
python -m tools.revision_binary publish slh $elf --source-revision $sourceCommit --evidence $lawReport --platform linux-x86_64
python -m tools.revision_binary fetch slh $binaryRevision
python -m tools.revision_binary select slh $binaryRevision
python -m tools.revision_binary selected slh
```

The arguments are actual paths to the native executable and LAW report, the full Git source commit associated with the build, and the manifest digest returned by publish. Use `seh` for the relay. Use `opaque` for non-executable assets, such as model weights. `fetch` can run on another installation using the same configured Gitea endpoint (currently incumbent loopback only). `select` requires a verified cached revision; rollback selects an older exact digest. It is a local selection, not activation. `verify NAME REVISION` verifies cached bytes. Do not infer a source commit from current HEAD if the binary was built from another revision or dirty source; the source association is operator-supplied and not independently certified.

## Identity and transport

Package: `mc-binary-NAME`; version: SHA-256 of canonical `manifest.json`; files: `artifact.bin`, `manifest.json`. The manifest binds name, declared source commit, evidence digest, blob digest, byte count, declared platform, and an explicit non-certification designation. The blob is snapshotted and verified before upload. The blob is read back before publishing the manifest completion marker. Existing objects are never deleted or overwritten remotely; HTTP 409 requires exact readback. Partial publications can be retried. Downloads use a pinned manifest digest supplied via a trusted channel and verify both manifest and blob before replacing cache files. The CLI uses the existing Gitea account identity and rejects redirects. The cache lives under `runtime/revision-service/binary-revisions/`. Transfer is streamed with a 64 GiB size ceiling. No automatic upload, cleanup, or pruning.

The digest is not a publisher signature. Authentic distribution requires trusted out-of-band revision selection or a future signed release policy. ELF checks validate the file header, not executable correctness, ABI dependencies, full platform compatibility or operational readiness. Binary selection cannot authorize execution. Safe Mode integration must independently admit a certified pair of native executables, validate runtime dependencies and isolation, and fail closed. This tranche is a CLI/shared-authority implementation; browser publication controls and Safe Mode service lifecycle are not yet implemented. Gitea package integration is tested against a local HTTP fixture, not the user's live Gitea server.

## Acceptance

```powershell
python -m pytest -q --confcutdir=tests tests/test_revision_binary_revisions.py --junitxml=runtime/reports/revision-control/REVCTRL-BIN01.xml
```

Verify upload, retry, readback, cache, rollback, digest corruption, malformed identity, platform mismatch, and actual HTTP request semantics. Production live acceptance remains separate: publish an explicitly approved binary, fetch it into a separate verified cache, and compare its SHA-256.
