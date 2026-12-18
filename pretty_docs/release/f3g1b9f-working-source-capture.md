# F3G1B9F — Harness-owned working-source candidate capture

## Operational contract

Use the existing release harness from the development checkout, even with
uncommitted changes:

```powershell
python -u -m tools.release_acceptance --version 0.1.0 --certify --preflight
python -u -m tools.release_acceptance --version 0.1.0 --certify
```

The first executing operation without `--candidate-commit` captures the current
working files into an independent candidate. Later operations reuse that
candidate, including when the development repository has changed. The default
candidate remains the sibling `main_computer-rc-0.1.0`. Explicit
`--candidate-commit HEAD` still selects committed files only. A new candidate
requires a different unused `--candidate-root`; existing candidates are never
refreshed or overwritten. Read-only inspection cannot create a candidate.

## Source selection and identity

The default selection is current working bytes of tracked files (including
staged additions and unstaged changes), plus Git-visible untracked files that
are not excluded by the existing portable-source generated-path policy.
Missing tracked files are captured as deletions. Tracked source is preserved
also outside the portable manifest, including versioned runtime websites;
nonignored new website source is eligible there. Git-ignored untracked inputs
are not copied, even if the full development preflight manifest might include
them. A required ignored input must be deliberately enrolled as source before
capture. This is necessary to avoid blindly copying local state. Common local
credential filenames in the selected source are rejected. This is not a
content-based secret scanner. Reports, environments, ignored credentials and
other ignored untracked state are not transferred from development. No source
component is excluded merely because it has an independent development cadence.

The capture authority:

1. Reserves the candidate destination with an exclusive sibling capture lock.
2. Reads and copies the selected bytes to a disposable sibling staging directory,
   checking file identity during reads, byte/file limits and the source index
   selection. Rejects unsafe paths, links, submodules, unmerged or hidden index
   entries and incomplete/sparse input selections.
3. Reads the selected source again and requires exactly the same source HEAD,
   selected paths, hashes, lengths and executable modes. This is a bounded
   double-read stability witness, not an OS-level atomic filesystem snapshot.
4. Creates an independent synthetic Git commit **only in the candidate** and
   detaches HEAD. Preserves Git executable modes, including on Windows. Does
   not modify development HEAD, staging, configuration or history.
5. Verifies the candidate's exact captured bytes, including CRLF/LF representation,
   and original full portable-manifest authority; records both identities in
   the existing candidate receipt, then publishes the prepared checkout.
6. Revalidates captured and portable identities on reuse, including before and
   after existing release operations. Git clean status remains required within
   the candidate. Neither identity is a release proof or signed attestation.

Capture failures before publication remove only their own temporary staging
files and release the capture lock; a retry may use the normal destination.
An abruptly terminated process may leave a lock/staging directory; inspect it
rather than forcing removal. A published candidate that fails verification
remains blocked and is never automatically overwritten. The existing environment
provisioning, exact package validation, evidence admission, deployment and
approval rules remain unchanged. Previous receipts are not transferred or
promoted automatically. Component-level cross-candidate proof reuse remains
outside this change.

## F3G1B9F1 — Capture-specific scan budget

Working-source copy and verification each have a separate 900-second scan
budget. The original 120-second release-harness witness and full portable
manifest budgets are unchanged. Copy and read-only verification now emit
phase, elapsed time, file and byte totals and current path, including start
and completion. Directory creation is performed once per destination parent
rather than once per file. The byte/file ceilings, per-file identity checks,
second source read and candidate verification remain mandatory. A scan budget
is checked at cooperative boundaries; underlying Git calls retain their own
subprocess timeouts. It is not a total preflight deadline. The existing
`--preflight-timeout` still controls the preflight producer, not source capture.
A timed-out pre-publication capture is discarded and can be retried normally.

## Qualification

```powershell
python -m pytest tests/test_f3g1b9d_release_candidate.py -q
```

The existing suite now includes real Git working-capture tests for dirty
first-run selection and preflight routing, committed-only opt-in, staged and
unstaged edits, new files, deletions, ignored private/local state, tracked files
outside the portable manifest, index/HEAD preservation, executable modes,
Windows-like Git settings, CRLF preservation, concurrent capture locking,
source changes between scans, retry, hidden index rejection and later candidate
byte drift. These are disposable source-level tests; no Windows installer,
live service, paid work, publication or release approval is performed.


## F3G1B9F2 — Unified source scan budgets

Portable manifest and narrower instrumentation witness scans now also have a
900-second per-pass deadline, with their existing file, byte, directory and
per-file identity checks intact. The witness subprocess and the frozen
candidate manifest subprocess share a 960-second outer deadline, including
startup and serialization. Candidate manifest progress goes to stderr so its
JSON result on stdout remains machine-readable. Timeouts block, never admit
partial manifests. The preflight step budget remains separate.

Existing candidates retain their original scanner code and must not be patched
in place. Select a fresh unused `--candidate-root` to capture the corrected
source if a candidate was already published, or retry the default location if
no candidate was published. Use the same selected root for subsequent operations.
