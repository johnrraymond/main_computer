# MCA12H3E1a — staged spreadsheet activation

This consolidated delivery supersedes the unapplied D2–D3 foundation candidate. It includes D2a acknowledged view navigation, D2b resource resolution, D2c handoff ledger, D3 containment contracts and the first actual E1 resource activation path.

## Production behavior

Embedded canonical File Explorer spreadsheet Open With requests use the shared resource resolver and an identity reservation. A temporary hidden native OnlyOffice frame is prepared while the source remains mounted. OnlyOffice obtains the request from the parent shell, prepares the existing confirmation UI, and acknowledges readiness. The shell verifies exact source document, listing generation and destination document, commits its history, then exchanges the frames. A refusal, source replacement or timeout before commit leaves the original application intact unless the user intentionally navigates away. A history exception is uncertain, not success. The receipt `presented` means the confirmation was presented, **not** that the workbook was opened or imported. No transient file parameters are written into browser history by this path. User confirmation remains required; a staged prompt allows only one import attempt, including after an uncertain import result. Verify the workbook library before initiating another import. The existing standalone direct-link and Chat Console new-tab export paths are preserved.

The 15-second staging timeout is a pilot policy. One staged receiver is allowed; the shell returns to its existing single primary iframe after commit. Session-scoped receipt reservation is shared with resource delivery; this does not certify durable cross-session domain receipts. Same-origin document checks are continuity checks, not an authorization boundary; authenticated backend capability validation remains required.

## Installation

From the repository root use `python new_patch.py <downloaded zip>` then `python -m tools.mcel_navigation_pilot_apply --check` and `python -m tools.mcel_navigation_pilot_apply`. Source edits accept only known fingerprints; the installer refuses unexpected drift. No earlier foundation candidate is required. Restart the application after applying.

## Acceptance

Run `python -m pytest -q -o addopts= tests/test_mcel_resource_activation_http.py` for the real HTTP browser witness. It serves generated host HTML with isolated API fixtures and does not perform live workbook writes. The development container blocked HTTP navigation by administrator policy. The permanent scoped gate (`python -m tools.mcel_mount_acceptance`) now has a 127-test floor; the complete gate has not been rerun. Isolated tests substitute iframe transport/address admission and history/storage, while exercising actual generated host bootstrap and application capability dispatch.

## Outstanding

The actual nested OnlyOffice/Chat Console enrollment, external-editor dirty-state contract, durable authenticated import reconciliation, additional resource handlers, and general browser history restoration are outstanding. The source export lacks the deployment workbook capability script; do not infer an external editor dirty-state witness from an application-level busy flag. Recursive spreadsheet embedding remains disabled. The existing embedded-chat flow is not rewritten by this patch.
