# Web Studio — product specification and implementation charter

Status: WS01 and WS02/WS02A accepted in the operator environment (25, 44 and 47 passing tests respectively); WS03/WS03A authoring and actual GrapesJS accepted; WS04 isolated preview implemented for acceptance. Live preview transport/security, live HTTP/shell and full shared-writer convergence remain open. Source baseline: `main_computer_test-20261206-155056.zip` plus WB01, WS00, WS01, WS02 and WS02A.

Web Studio is a new first-class canonical MCEL application for website authoring, management, runtime configuration and publishing. It replaces native Website Builder only after accepted capability conservation. It follows the Revision Control successor strategy: establish a new application, migrate legitimate capabilities and retire the predecessor after operational proof. The user approved the name Web Studio.

| Identity | Incumbent | Successor |
| --- | --- | --- |
| Display name | Website Builder | Web Studio |
| Application ID | `website-builder` | `web-studio` |
| Standalone route | `/applications/website-builder` | `/applications/web-studio` |
| Application package | Native application files | `mcel_apps/web-studio/` |
| Presentation | Native | Canonical MCEL |
| Status | Remains active until retirement | Canonical foundation, project management and authoring candidate |

Read in order:

1. [Requirements](requirements.md): product outcomes and binding laws.
2. [Application authority](authority.md): ownership, coexistence, navigation, backend integration and retirement boundaries.
3. [Migration and acceptance](acceptance.md): WS00–WS10 and inherited WB-A01–WB-A35 gates.
4. [Incumbent WB01 audit](../website-builder-wb01-mcel-migration.md): detailed source, capabilities, endpoints, defects and historical baseline.
5. [WS02 project management](ws02-project-management.md): implemented operations and open coexistence gates.
6. [WS03 authoring](ws03-authoring.md): shared draft, engine restrictions and acceptance.
7. [WS04 isolated preview](ws04-preview.md): snapshot, security boundaries and open gates.
8. [Incumbent requirements](../mcel-website-builder-requirements.md): existing machine-readable requirements and inherited obligations.

The website projects remain the same resources under `runtime/websites/<site-id>`. Web Studio owns its own application state, intents, navigation, lifecycle and semantic composition. Shared website-domain backend services are retained; GrapesJS and preview are bounded engines. The websites produced by Web Studio are independent of the MCEL application running the editor. No duplication of backend authority and no import or fallback to the native Website Builder application.

Documentation registration, canonical application enrollment, and operational acceptance remain distinct. Do not infer full runtime readiness from documentation or package registration.
