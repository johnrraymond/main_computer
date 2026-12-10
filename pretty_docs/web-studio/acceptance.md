# Web Studio — migration and operational acceptance

**Final status update (2026-12-10):** WS10A passed the actual authenticated post-cutover acceptance (39 passed, 0 failed, 0 skipped). The native app is operationally retired. [Final closure](ws10-closure.md) supersedes earlier pending-cutover statements below; historical requirements and evidence boundaries remain recorded.

WS00 replaces the implementation sequence proposed in WB01; the incumbent audit and findings remain the evidence baseline. WS00 does not certify any runtime gate. Existing WB-A identifiers are retained so that no requirement disappears during the identity change.

| Tranche | Deliverable | Exit condition |
| --- | --- | --- |
| WS00 | Independent product identity, requirements, authority and acceptance documents | Documentation only; no incumbent code or registration changes |
| WS01 | First-class canonical MCEL application registration, paired package/compiler/host and actual port contracts | A01–A03 in isolation; unsupported intents explicitly unavailable |
| WS02 | [Project discovery, resource identity, create/archive, draft/save and shared concurrency](ws02-project-management.md) | A04–A10, A13; cross-client stale writes refused |
| WS03 | [GrapesJS and source authoring](ws03-authoring.md) | A11–A13; synchronization and artifact integrity |
| WS04 | [Isolated preview and execution boundary](ws04-preview.md) | A14–A15; no parent authority or writes |
| WS05 | [Runtime, blog/CMS and database management](ws05-runtime.md) | A16–A20; no fixture success |
| WS06 | [Publishing plan and explicit execution](ws06-publishing.md) | A21–A25; read-only plan and admitted live target |
| WS07 | [Revision Control convergence](ws07-revision-control.md) | A26 and no direct Git mutation in Web Studio; A27 final retirement at WS10 |
| WS08 | [Website-scoped AI authoring](ws08-ai-authoring.md) | A28–A29; review and conflict proof, shared Chat Console mounting and site/thread lifecycle; model qualification is recorded separately. WS08A2 live model failure and conditional schema gap remain open. WS08C adds bounded conversation context, scoped multiple threads, explicit file-task batch review and cooperative cancellation. Arbitrary artifact parity, coordinated multi-file reasoning, immediate provider cancellation and full production-shell exit certification remain open. |
| WS09 | [Full operational and architectural acceptance](ws09-operational-convergence.md) | A01–A26, A28–A34, A35 for successor; prove retirement prerequisites, no native fallback |
| WS10 | Explicit production replacement, legacy dependency retirement and regression | All A01–A35 including removal of direct Git mutation and incumbent app; no fallback |

## Inherited acceptance gates

Axx in the sequence refers to WB-Axx below. These are requirements, not passing results. Interpret canonical route, package and application references as Web Studio; native retirement refers to Website Builder.

| Gate | Required witness |
| --- | --- |
| WB-A01 | Canonical paired application compiles |
| WB-A02 | Exact capability/port correspondence; no unbound success |
| WB-A03 | Canonical route mounts without native application |
| WB-A04 | Saved website discovery |
| WB-A05 | Direct deep-link selection |
| WB-A06 | Create and archive disposable site |
| WB-A07 | Protected website archival refused |
| WB-A08 | Cross-site file isolation |
| WB-A09 | Concurrent selection rejects stale results |
| WB-A10 | Dirty drafts preserved or explicitly disposed |
| WB-A11 | GrapesJS mounts correctly |
| WB-A12 | Visual/source editing synchronizes |
| WB-A13 | Save persists intended artifacts only |
| WB-A14 | Draft preview cannot mutate backend |
| WB-A15 | Authored preview cannot access application authority |
| WB-A16 | Runtime configuration persists |
| WB-A17 | Blog setup reports actual backend results |
| WB-A18 | Backend failure never yields fixture success |
| WB-A19 | Existing Directus storage preserved |
| WB-A20 | Destructive storage operation requires explicit confirmation |
| WB-A21 | Preflight changes no source or deployment state |
| WB-A22 | Local publish executes and verifies |
| WB-A23 | Dev publish executes and verifies |
| WB-A24 | Remote publish executes and verifies on admitted target |
| WB-A25 | Failed deployment never verifies lane |
| WB-A26 | Revision Control handoff preserves registered repository and site scope |
| WB-A27 | Direct Git mutation retired |
| WB-A28 | AI edits constrained to selected project |
| WB-A29 | Stale AI proposals cannot overwrite new drafts unnoticed |
| WB-A30 | Navigation Law conformance incl back/forward/refresh |
| WB-A31 | Form Law conformance |
| WB-A32 | Chrome and theme apply/unapply reversible |
| WB-A33 | Unmount disposes owned resources |
| WB-A34 | Existing website artifacts compatible |
| WB-A35 | No native Website Builder fallback |

## Additional coexistence gates

| ID | Required witness |
| --- | --- |
| WS-A36 | Distinct application IDs and routes; incumbent remains available before retirement; successor never loads incumbent application code |
| WS-A37 | Cross-client concurrency: two clients load same revision; first saves, second stale save is refused; unrelated source and storage unchanged |
| WS-A38 | Both clients' relevant shared mutation boundaries audited; unsafe incumbent operations cannot bypass successor safeguards when simultaneous access is admitted |
| WS-A39 | Old deep links resolve exact site through approved shared navigation migration after retirement, without replaying writes or loading incumbent app |
| WS-A40 | Dependency/consumer audit before deletion; shared services, website assets and other applications survive; no obsolete app registration or direct Git mutation path remains |

WS-A36 is required in WS01, WS-A37–A38 in WS02 before concurrent mutation admission (and reverified in WS09), WS-A39–A40 in WS10. If a gate is unavailable, record BLOCKED rather than PASS. No test weakening to preserve obsolete frontend fixture success or native DOM layout assertions.

## Evidence policy

Write successor acceptance reports under `runtime/reports/web-studio/`. Retain historical WB01 reports under their original locations. Use disposable site projects and isolated service/remote targets; do not mutate `hub-site` or `johnrraymond` for smoke tests. Test actual port correspondence, observed backend effects, browser lifecycle and navigation, exact scope, failed-operation refusal and persisted state. Mocked tests are useful for contracts, not live acceptance. Keep incumbent functional regression and successor evidence separate. Existing WB01 reported 87 passes, two failures and separate collection blockers; WS00 does not rerun or claim those tests as successor acceptance.

## Completion and cutover

WS09 must prove the replacement capabilities and identify all retirement dependencies. WS10 requires a separate cutover decision and full regression after removal. Do not turn a pending acceptance gate into permission to retain a native fallback. If the successor is incomplete, leave incumbent independently available and mark the successor incomplete rather than simulating readiness.
