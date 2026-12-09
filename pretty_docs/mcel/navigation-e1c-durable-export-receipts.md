# MCA12H3E1c — Durable export receipt authority

This patch is the production integration of the independently tested E1c
reservation/publication protocol. It targets the source export dated
2026-12-03 13:43:58, after E1b nested enrollment. The installed export path is
no longer a blob producer followed by a workbook-creating URL.

## Effect, receipt and address

An explicit Chat Console export freezes its notebook variables and linked
thread, allocates a random operation ID and persists the pending intent in
origin-local storage before sending it. A pending retry uses precisely that
snapshot and ID; the user's subsequent edits do not change its meaning.
The authenticated source endpoint reserves the operation and creates the native
XLSX plus existing program metadata. The receipt returned only after completion
names the original workbook. Opening a receipt address is a read, not a write.
The existing `chat_vars` URL key is retained for link compatibility, but now
identifies a receipt, not an executable blob. The shared resource navigation
library validates the typed completed receipt and permits only its exact local
OnlyOffice new-tab destination. The destination keeps its receipt address on
refresh and reopens the previously completed workbook. The source mount,
workbook, child lease, and history are not replaced to open an export.

Both standalone and embedded notebooks expose Export/Recover/Open and an
explicit New spreadsheet export control. New export is refused while the
previous intent is unresolved. A completed receipt has an ordinary link if a
popup was blocked. Pending browser storage includes the original export
snapshot (bounded to 1 MB) until completion; completed storage retains only
its ID, thread and state. Same-origin Web Locks serialize a thread's requests
when available. Server-side operation identity is authoritative even without
Web Locks; different explicit operation IDs represent different intentions.
Recovery depends on retaining either the operation ID or its link; clearing
browser storage can lose the source's recovery pointer. There is no automatic
replay on a page load. The old blob-only import route is now read-only; old
unreceipted blob IDs fail closed, rather than silently migrating/executing.

## Server authority and crash ordering

Only the body-bound assertion verifier can set the handler's receipt owner.
Ownership derives from the existing local OS-owned bootstrap authority key,
not a cookie or user-provided owner string. A newly authenticated session of
the same authority can recover the operation; anonymous, revoked, body-tampered,
or foreign authority requests cannot. There is one local OS authority, not a
new multi-user tenancy system. Receipt endpoints deliberately fail closed on
legacy unauthenticated ingress. The existing signed gateway and authenticated
mode must be active. The ledger is scoped to the configured resolved workbook
library and lives under `runtime/mcel_navigation_receipts/<scope>/exports.sqlite3`.
Back up that directory together with the workbook library; do not purge it as
reports. Keep the original authority key to recover receipts across reinstall.

1. SQLite FULL-synchronous transaction commits the immutable request hash,
   reserved random workbook path, and exact encoded XLSX and metadata bytes.
2. A second `BEGIN IMMEDIATE` transaction and native program lock serialize
   publication. Verify both destinations before writing either. Flush and
   publish the metadata first, then the workbook with atomic no-overwrite hard
   links. Matching already-published bytes can reconcile a reserved operation;
   conflicting bytes or symbolic destinations refuse without overwrite.
3. Commit completed state, retaining receipt identity and request hash, not the
   duplicate payload in the active database row. Return the typed receipt.
4. Completed receipts never re-create missing workbooks or replace edited files.
   Completion proves publication at the recorded library path, not perpetual
   physical file identity after external deletion/recreation. A reserved receipt
   requires explicit source recovery; the destination cannot repair it.

There are no application-level writes on receipt navigation. Native editor
configuration/open remains the existing external-read capability. The legacy
import intent ID is kept for compatibility but its declaration and port now use
workbook-reader/external-read; stale read settlement cannot select a workbook.

## Installation and tests

Apply the ZIP from the repository root using `new_patch.py`, run
`python -m tools.mcel_navigation_e1c_apply --check`, then
`python -m tools.mcel_navigation_e1c_apply`. The guarded installer checks the
latest source export fingerprints before editing. Restart Main Computer so the
backend and inlined host assets both load the new code.

```
python -m pytest -q -s -o addopts= tests/test_mcel_durable_export_receipts.py tests/test_mcel_durable_export_gateway.py tests/test_mcel_durable_export_browser.py tests/test_mcel_durable_export_http.py
```

The scoped suite contains ten source-linked handler tests (including four real
process exits and four concurrent processes), one actual disposable TLS gateway
with AAA login, revoke and re-login, and four generated-host browser witnesses
using a controlled document transport and actual signed handler calls. The
additional actual browser-over-TLS witness uses the real gateway and native
shell; the external Docs editor and unrelated server endpoints are fixtures.
The export omits the game manifest, so handler tests compile exact production
methods instead of importing the whole Viewport/game initialization. The full
HTTP browser witness was blocked before startup by Chromium administrator
policy in this environment. No production installation, live Docs server,
financial transaction, or Windows power-loss certification is inferred.
The shared infrastructure gate minimum becomes 148 (133 + 15 scoped tests).
The independent HTTP witness is not silently skipped in the explicit command.

The verified durability claim is one workbook per admitted operation through
process termination and retry. It is not a universal exactly-once guarantee
for arbitrary external effects, OS power-loss or storage corruption. The
same filesystem must support atomic hard links (as demonstrated in the earlier
Windows smoke); pending conflicts require investigation. No automatic ledger
pruning or unverified cleanup of historical blob files is performed. E2 remains
application convergence, followed by consolidated certification and retirement.
