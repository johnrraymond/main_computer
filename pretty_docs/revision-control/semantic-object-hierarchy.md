# REVCTRL-02A3 — Semantic object hierarchy

Revision Control is a semantic revision management system implemented with Git, not a graphical command runner. Preserve OxFxM IDs R01–R24, P001–P074 and S001–S102. This addendum introduces hierarchy and method composition without renumbering incumbent obligations.

| Level | Owns | Must not own |
|---|---|---|
| 4 objective | User-facing outcomes: preserve, publish, recover, incorporate, review | Git syntax, global selected repo |
| 3 semantic | Typed intent and object scope; desired effect and policy | UI-specific orchestration, direct process invocation |
| 2 planning | Observation, state version, prerequisites, bounded alternatives, effect set, authorization, recovery plan | Raw arbitrary scripts; unapproved mutation |
| 1 primitive | Narrow typed Git/filesystem/Gitea operations with inputs, outputs, failure modes and tests | User workflow or browser state |
| 0 adapters | Git executable invocation, remote HTTP, filesystem, credentials, locking and persistence | Independent business decisions |

Objects form a containment/reference graph, not a forced folder tree. Installation/authority owns registered repositories; repository references worktrees, refs, remote bindings and revisions; projects refer to a repository/worktree plus allowed subtree; document/spreadsheet groups refer to authorized logical objects and versioned policies; change sets identify pending exact changes and their base; historical revisions refer to immutable trees/commits and scoped paths; shelves/recovery objects preserve pending work; plans and operations reference all relevant objects and actor. A project or group cannot grant itself repository ownership. Multiple worktrees may share common Git storage and ref locks. A document identity is not a Git path; rename reconciliation and versioned path binding must be explicit. A group is persistent, a change set is pending work, a checkpoint is a named semantic state (may be a commit/ref with metadata), and a system snapshot is independently owned. Main Computer campaigns use manual change sets, not automatic groups by default.

Semantic UI is hierarchical: installation → project/repository → change set or managed document/group → desired outcome → only necessary decisions/evidence. Show exact intended effects and terminology progressively; Git graph and advanced operations available to users who need them. Editors ingest the same scoped service, with native historical rendering; no git credentials or raw Git in editor. UI navigation state is owned by MCEL and not a mutable global service selection. Opening an application observes only its active scope.
