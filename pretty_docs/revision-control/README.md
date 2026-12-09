# Revision Control — product specification and implementation charter

Status: proposed product contract; documentation only. Baseline: `main_computer_test-20261203-160141` export. No implementation or acceptance result is claimed.

Revision Control is a new native MCEL application and a shared revision-management capability. It replaces Git Tools after real functional parity is established. It also makes scoped revision history, commits and Gitea synchronization available to document and spreadsheet applications. Git is an execution technology, not the organizing concept for the user interface.

Read in order:

1. [User requirements](requirements.md) — what must be possible, including the inherited Git Tools inventory and newly requested capabilities.
2. [UI contract](ui.md) — standalone and embedded views, visual hierarchy, controls, navigation, lifecycle and state behavior.
3. [Shared service contract](service.md) — proposed authority, scopes, operation semantics and integration boundaries.
4. [Implementation and acceptance](acceptance.md) — executable acceptance objectives and delivery sequence.

Existing source specifications remain intact: `pretty_docs/mcel-git-tools-requirements.md`, `pretty_docs/git-tools-project-level-publishing.md`, `pretty_docs/git-tools-backend-decomposition.md`. The first is parsed by the requirements registry and describes the incumbent semantic runtime; do not reinterpret its preflight evidence as executed mutation. The new documents are deliberately outside the top-level MCEL requirements registry pending actual application enrollment. The old specifications are inputs to parity, not instructions to copy the old frontend.

The proposed application identity is `revision-control`, package `mcel_apps/revision-control/`, standalone route `/applications/revision-control`. These are design targets, not assertions of registration. Use the campaign label REVCTRL to avoid colliding with the repository's existing `rc01a-certification-assurance.md` and `rc01b-harness-acceptance.md` release-certification documents. Earlier discussion called this campaign RC.

## Decisions and constraints

- Preserve all currently working Git Tools capabilities and explicitly review all previously specified but unimplemented capabilities. No silent drops.
- New native MCEL UI; no legacy bridge, HTML clone, giant startup orchestration, independent editor-side Git implementation or dual production authority.
- Three use cases: Main Computer project revision management, other projects, and optional application-managed document/spreadsheet revision groups. Automatic commit is a proposed configurable capability for document/spreadsheet groups, not a mandate for Main Computer or every save.
- One service authority for repository operations and Gitea access; shared scoped workspace for editor ingestion.
- Respect the active MCEL navigation campaign. Isolated development can proceed; production route integration and cutover require the navigation contract to be ready. See `pretty_docs/mcel/navigation-law-v1.md` and `pretty_docs/mcel/navigation-e1c-durable-export-receipts.md`.
- No backend rewrite for its own sake; preserve working execution paths and improve boundaries where necessary. Keep system snapshot recovery and editor save-concurrency controls until a separate equivalence decision establishes otherwise.

## Official binary revisions

See [REVCTRL-BIN02 — official distribution](revctrl-bin02-official-distribution.md). Binaries is a native Revision Control location; Auto Update defaults on.

See [REVCTRL-BIN03A — Publish Preparation](revctrl-bin03a-publish-preparation.md) for the local compile-to-copy phase and sibling `mc_binaries` repository. Publication is a separate phase.
