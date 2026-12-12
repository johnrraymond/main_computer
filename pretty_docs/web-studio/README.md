# Web Studio — product specification and implementation charter

Status: **Operational migration CLOSED (2026-12-10).** WS10A post-cutover hosted acceptance: 39 passed, 0 failed, 0 skipped. See [final closure and retained source inventory](ws10-closure.md) for the governing current disposition, operator evidence and bounded residual requirements. Older tranche documents record historical evidence.

Web Studio is a new first-class canonical MCEL application for website authoring, management, runtime configuration and publishing. It replaces native Website Builder only after accepted capability conservation. It follows the Revision Control successor strategy: establish a new application, migrate legitimate capabilities and retire the predecessor after operational proof. The user approved the name Web Studio.

| Identity | Incumbent | Successor |
| --- | --- | --- |
| Display name | Website Builder | Web Studio |
| Application ID | `website-builder` | `web-studio` |
| Standalone route | `/applications/website-builder` | `/applications/web-studio` |
| Application package | Native application files | `mcel_apps/web-studio/` |
| Presentation | Native | Canonical MCEL |
| Status | Operationally retired; no native fallback | Canonical successor; post-cutover hosted acceptance PASS |

Read in order:

1. [Requirements](requirements.md): product outcomes and binding laws.
2. [Application authority](authority.md): ownership, coexistence, navigation, backend integration and retirement boundaries.
3. [Migration and acceptance](acceptance.md): WS00–WS10 and inherited WB-A01–WB-A35 gates.
4. [Incumbent WB01 audit](../website-builder-wb01-mcel-migration.md): detailed source, capabilities, endpoints, defects and historical baseline.
5. [WS02 project management](ws02-project-management.md): implemented operations and open coexistence gates.
6. [WS03 authoring](ws03-authoring.md): shared draft, engine restrictions and acceptance.
7. [WS04 isolated preview](ws04-preview.md): snapshot, security boundaries and open gates.
8. [WS05 runtime and CMS](ws05-runtime.md): actual configuration and dependency preparation, storage safeguards and live acceptance.
9. [WS06 publishing](ws06-publishing.md): read-only planning, guarded execution, receipts and open live gates.
10. [WS07 Revision Control](ws07-revision-control.md): exact repository scope, guarded handoff and revision acceptance.
11. [WS08 AI authoring](ws08-ai-authoring.md): proposal-only generation, review, staged save shared Chat Console mounting, scoped conversation context, explicit multi-file review, cooperative cancellation, and separate model qualification and remaining parity gates.
12. WS09 operational convergence: see the status ledger above.
13. [Incumbent requirements](../mcel-website-builder-requirements.md): existing machine-readable requirements and inherited obligations.
14. [WS09D9D1 configuration conformity](ws09d9d1-configuration-conformity.md): SLH and Email reference patterns, Web Studio operation mapping, configuration UI and final browser-to-Coolify acceptance contract.

15. [WS09D9D2 configuration UI](ws09d9d2-configuration-ui.md): implemented runtime declarations and Mother placement selection, implementation smoke and remaining browser/live gates.

16. [WS09D9E functional UI-to-Coolify acceptance](ws09d9e-ui-coolify-acceptance.md): actual browser publication, runtime transitions and managed CMS continuity; live operator gate passed; see closure.
17. [WS09D9 closure](ws09d9-closure.md): final operator receipts, topology and certification boundaries.
18. [Residual requirements](ws09-residual-requirements.md): historical 15-requirement and 40-gate audit; see final closure for the subsequent evidence and residual limits.

The website projects remain the same resources under `runtime/websites/<site-id>`. Web Studio owns its own application state, intents, navigation, lifecycle and semantic composition. Shared website-domain backend services are retained; GrapesJS and preview are bounded engines. The websites produced by Web Studio are independent of the MCEL application running the editor. No duplication of backend authority and no import or fallback to the native Website Builder application.

Documentation registration, canonical application enrollment, and operational acceptance remain distinct. Do not infer full runtime readiness from documentation or package registration.

19. [WS09E Revision Control parity audit](ws09e-revision-parity-audit.md): existing authority, tested scoped operations, semantic decisions and remaining production admission.

20. [WS10 final closure](ws10-closure.md): final acceptance, operational retirement, source-retention decision and known boundaries.

21. [GLR07G Great Library packaged runtime](glr07g-closure.md): local and remote runtime qualification, reference website, acceptance enrollment and residual gates.
22. [GLR08 external runtime binding](glr08-external-runtime.md): installation registration, external package verification and reverse merge.
