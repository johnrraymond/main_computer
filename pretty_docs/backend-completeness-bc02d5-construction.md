# BC02D5 — Construction and simulation authority (bounded document tranche)

## Objective and admission boundary

Use the BC02B loopback incumbent surface, BC02D2 execution records and BC02D3
persistent receipts. BC02D4A is a prerequisite. No production route is mounted,
no game is launched, no production project or renderer is modified, no new
Docker deployment is requested. Only disposable per-principal roots are used.

## Implemented endpoint scope

| Contract | Implementation and limits |
|---|---|
| P09 | Native Game Editor starter and directory/atomic file primitives; immutable version 1, stable receipt and replay. No caller-selected template. |
| P11 | Name-only edit from an exact pinned artifact, native hash precondition and atomic file publication. Monotonic adapter revision, not game scene version. |
| P12 | Duplicate a pinned historical document, assign new project identity/name, keep source unchanged. No asset tree copying. |
| P13 | Import only the native canonical starter document (identity/name variations) in a bounded two-member ZIP with an independently verifiable manifest. No raw extraction or executable entry. |
| P14 | Export a pinned historical document plus manifest with byte count, SHA-256 and revision. No full-world bundle claim. |
| E84 | Bounded closed unit-cube invariant verification with explicit metre units and tolerance. Checks eight corners, twelve boundary triangles, planar face membership, paired oriented edges and volume. Not a general geometry or physics verifier. |

P08/P10/P15 retain existing discovery and metadata behavior. For managed projects
P08/P10 expose the adapter revision with native byte hash; P10 returns a pinned
document reference retrievable via E87 and S10. E13/E16 retrieve job records and
receipts for import/export/invariants through the established persistence adapter.

The version ledger is disposable SQLite, not Git, FoundationDB or a production
project owner. A file and the ledger are distinct effect authorities. A file
write before failed ledger commitment can leave a divergent head or orphan.
The adapter detects that mismatch and refuses further project operations, even
replayed requests; it does not automatically repair, retry or delete files.
Per-principal database transactions serialize cooperating instances. No claim is
made about competing writers outside the adapter. Untracked project files are
refused rather than silently omitted from an export. The project document format
is native; the two-member historical bundle format is new and deliberately
narrow, not a substitute for the full native Game Editor import/export protocol.

## Independent native kernel diagnostics (not endpoint acceptance)

`python -u -m tools.backend_completeness_bc02d5 probe-native --admit-disposable`

Astrometric's existing CPU null-ray solver: capture for zero impact, escape for
positive/negative impact and mirror symmetry. This is not E82's massive-particle
circular orbit or E83's flat-space scene/ray rendering. GPU Forge's explicit local
SVG generator: parse native atlas, compare frame count and dimensions to native
metadata, hash actual bytes. Its spell-bolt atlas is 1536x128 with 12 frames, not
E73/P19's 16x16 raster fixture. No sidecar request, fallback selection, live GPU
renderer, or WebGL runtime is involved. Diagnostic report lists zero accepted
endpoint IDs.

## Remaining construction / simulation gaps

E69/E70/E71/E72 need native geometry construction, transforms, format import and
unit/axis/material identity; E73/P19 require a real admitted dimension-controlled
atlas bake; E74 needs transactional scene edits and asset checks; E75/P23-P26
need admitted render ownership, frame identity, camera isolation, stream and
lifecycle. E76-E80 require actual pinned game start, deterministic tick and input
control, independent snapshots and runtime restoration. E81 remains conditional.
E82/E83 need the specified numerical contracts and independent oracles, not a
renamed null-ray computation. P16-P18 and P20-P22 retain existing outstanding
entry, annotation, pack, proposal and tactical authority requirements.

## Verification

From repository root, after BC02D4A:

```
python -m pytest -q --confcutdir=tests tests/test_backend_completeness_bc02d5.py
python -u -m tools.backend_completeness_bc02d5 qualify --admit-disposable
python -u -m tools.backend_completeness_bc02d5 probe-native --admit-disposable
```

13 additional tests (six scenario drivers and seven focused regressions); full
cumulative target 724 tests if all prior tests and dependencies are available.
The source export used for development lacks the game WebGL manifest; normal
focused suite produced five passes and eight dependency skips. A separate local
test run isolated only the missing WebGL bundle loader at import time and ran the
actual native Game Editor document methods, producing 13 passes. This is
source-level verification, not a native game-runtime acceptance result. The
full cumulative run did not complete within the tool deadline. The real Windows
checkout must run without the import fixture. A dependency-blocked scenario
must not be marked accepted. The qualification catalog includes all 192 contracts
and reruns prior drivers. Expected if all six new and 43 prior cases pass:
49 isolated passes, 139 mandatory blocked, four deferred conditional, 50 defined
bindings, zero production bindings. E43 remains a deterministic model transport
fixture, not model-weight acceptance. Reports under runtime/reports/backend-discovery/BC02D5.
