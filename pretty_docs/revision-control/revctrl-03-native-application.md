# REVCTRL-03 — Native MCEL Revision Control

## Application authority

Canonical app identity `revision-control`, route `/applications/revision-control`, plus fourteen addressable workspaces. The paired semantic package `mcel_apps/revision-control/application.html` and `.js` is compiled at mount; its IR and inferred workspace plan govern the surface. No legacy Git Tools imports or API fallbacks. Shared MCEL presentation, shell, layout, navigation, and disposal infrastructure remain authoritative. Git Tools stays installed until the consumer cutover campaign.

The launcher extension is canonical-only; the pinned legacy desktop reference is unchanged. The common runtime previously generated addressable navigation receivers only for up to six choices. All declared addressable views now receive links and the standard navigation binding, regardless of that display threshold. Non-addressable controls retain the existing threshold.

## Workspace contracts

| Workspace | Native scope |
|---|---|
| Overview | Explicit repository identity, current head and authority; recent history and durable operations |
| Changes | Observed working/staged changes, bounded paging, named selection basket, precise diff, exact selected preservation, shelf and archive preparation |
| History | Anchored paging, revision inspection, tree/file comparison, bounded historical chunks, restore/reverse/checkpoint plans |
| Branches | Observed local refs, create, rename, switch and retire plans |
| Integrate | Exact revision/branch integration and separately reviewed materialization |
| Change sets | Persisted named selections, update/close and preservation |
| Shelves | List, preserve, restore and retire |
| Patches | Standard and portable patch export and reviewed application/reversal |
| Archives | List, preserve and verified removal/restoration |
| Remote | Authorized target binding, status, fetch, publication, checkpoints, releases, Gitea inventory and publication policy |
| Groups | Explicit membership, local commit policy, opt-in publication, pause/resume/checkpoint/archive, saved history, scheduler evidence and jobs |
| Operations | Bounded project-scoped queue, receipt/event inspection, cancellation/reconciliation |
| Repositories | Registry registration, initialization, lock/unlock/archive/restore and local identity |
| Exclusions | Exact ignore evidence, edit and stop-tracking preparation |
| Recovery | Reflog inspection and exact revision recovery |

99 typed external capabilities are explicitly matched to the compiler's intent/effect/argument contracts. 14 local interaction intents handle workspace and record selection. Most consequential repository operations use a separately prepared server plan; registry and policy operations use explicitly confirmed typed requests and backend version checks. Planning is never execution approval. Review displays plan ID, digest, expiry, exact evidence and effects. Blocked publication plans cannot execute. The submission key remains stable for retries of a held plan, and an unverified response is reconciled against the existing durable operation lookup. Selection changes invalidate the plan and repository-scoped observation caches. Initial load requests the bounded project inventory only; it does not contact Gitea, start a service, or perform a repository mutation. Operations polling runs only in its active visible workspace; disposal releases the timer and observers.

Two new GET projections (`repositories/{id}/workspace`, `repositories/{id}/operation-list`) are admitted by the existing revision API dispatcher, not a new server/listener. Workspace write-scope display is evidence only, never authorization. All consequential effects still use the accepted B1–E authorities; production write authorization is unchanged.

## Acceptance and limitations

The original mockup guides the navigation, selection, diff/review and supporting workspaces. Native MCEL inferred layout and inherited chrome determine the rendered arrangement, not literal screenshot geometry. Some advanced operations expose exact revision IDs, newline/JSON path lists, JSON edit-unit selections or base64/JSON patch contents, rather than graphical patch editing and file-picker widgets. Historical binary chunks are shown with metadata and base64; no Office rendering or editor overwrite is implied. Native editor embedding, native ONLYOFFICE history, installed signed HTTPS witness, live Gitea write acceptance, comprehensive security parity and production cutover are REVCTRL-04 obligations. Global generated requirements-registry enrollment is not added here; the application package requirements and acceptance binding are present and the surface registry marks runtime-baseline only. Static inventory passes with this requirements-registry warning (and existing baseline warning). No complete MCEL-wide runtime or visual certification is claimed.

## Mount and testing

Shared files are edited by an idempotent guarded mount using exact, unique source anchors from the submitted 2026-12-04 14:56:39 export. All edits are preflighted before mutation. No shared file is replaced wholesale. If a concurrent campaign changed an anchor, the mount refuses and prints its path and expected source evidence. Run from the repository root:

```powershell
python new_patch.py "$env:USERPROFILE\Downloads\revision_control_REVCTRL03_native_application.zip"
python -m tools.revision_control_mount --check
python -m tools.revision_control_mount
python -m pytest -q --confcutdir=tests tests/test_revision_control_revctrl03.py tests/test_mcel_icon.py tests/test_mcel_mount_inventory.py tests/test_mcel_application_authority.py --junitxml=runtime/reports/revision-control/REVCTRL-03.xml
```

Restart Main Computer using its normal lifecycle, then open Revision Control from Applications. Existing protected API ingress must be enabled; if the API denies access, the UI does not bypass it. Linux acceptance uses browser DOM and an explicit fixture bridge to the actual revision dispatcher, with two disposable Git repositories. This is not an installed gateway/TLS test. Browser fixture verifies startup demand loading, selected preservation through review and approval, unrelated staging preservation, native view selection and isolated operation lists. Other advanced intent routes have source/contract validation and prior backend acceptance, not exhaustive browser interaction certification.
