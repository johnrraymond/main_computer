# Web Studio — product specification and implementation charter

Status: WS01–WS07 scoped operational witnesses passed; WS08A model-independent contract, WS08B shared Chat Console and WS08C conversation/batch/cancellation acceptance passed in the operator environment. WS09A begins the final retirement audit; [convergence ledger](ws09-operational-convergence.md) records remaining gates. Retirement is blocked. Baseline reconstructed from `main_computer_test-20261207-133319.zip` plus WS08A1, WS08A2, WS08B and WS08C.

Web Studio is a new first-class canonical MCEL application for website authoring, management, runtime configuration and publishing. It replaces native Website Builder only after accepted capability conservation. It follows the Revision Control successor strategy: establish a new application, migrate legitimate capabilities and retire the predecessor after operational proof. The user approved the name Web Studio.

| Identity | Incumbent | Successor |
| --- | --- | --- |
| Display name | Website Builder | Web Studio |
| Application ID | `website-builder` | `web-studio` |
| Standalone route | `/applications/website-builder` | `/applications/web-studio` |
| Application package | Native application files | `mcel_apps/web-studio/` |
| Presentation | Native | Canonical MCEL |
| Status | Remains active until retirement | Canonical successor; final convergence required |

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

The website projects remain the same resources under `runtime/websites/<site-id>`. Web Studio owns its own application state, intents, navigation, lifecycle and semantic composition. Shared website-domain backend services are retained; GrapesJS and preview are bounded engines. The websites produced by Web Studio are independent of the MCEL application running the editor. No duplication of backend authority and no import or fallback to the native Website Builder application.

Documentation registration, canonical application enrollment, and operational acceptance remain distinct. Do not infer full runtime readiness from documentation or package registration.
