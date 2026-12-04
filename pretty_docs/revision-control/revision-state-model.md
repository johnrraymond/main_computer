# REVCTRL-02A3 — State, transitions and decision authority

Observe independently: registry active/archived/locked; repo absent/unborn/attached/detached; index and worktree clean/dirty/conflicted; in-progress merge/rebase/cherry-pick; remote unknown/unreachable/equal/ahead/behind/diverged with timestamp; credential available/unavailable; security not checked/clean/findings/unavailable; editor saved/unsaved/stale; policy disabled/enabled/revoked; operation queued/running/awaiting decision/cancel requested/partially applied/completed/failed/unknown/reconciling. These are dimensions, not mutually exclusive global status. Missing evidence is unknown, not clean. Observation must not implicitly fetch or mutate.

| State condition | Semantic disposition |
|---|---|
| Unknown repository or wrong scope | Refuse; no fallback to current project |
| Unborn HEAD | Initial commit plan possible, no history implied |
| Unrelated staged changes | Safe refusal baseline; isolated index only after exact index/ref preservation certified |
| Unsaved or stale editor | Require editor-owned persisted receipt; no revision of stale bytes |
| Dirty worktree before switch/integration/restore | Offer preservation plan or refuse; no automatic cleanup |
| Remote behind local | Verify exact outgoing reachability/effect and destination before push |
| Remote ahead/diverged | Offer explicit integration alternatives; never silent merge/rebase/force |
| Scanner unavailable or required check missing | Block governed execution; no false clean |
| Existing operation or writer lock | Return busy/conflict or queue by explicit policy; replan when facts change |
| Partial failure or timeout | Journal known effects; reconcile exact refs/remote before retry; no rollback claim without proof |
| Cancel after irreversible effect | Report partial/committed truth; do not rewrite history to pretend cancelled |

Planning and execution: observed → planned → decision required / approved → queued → running → verified terminal or reconciling. Revalidate expected ref, content, index, scope, policy, destination and lock; if stale, expire approval and return new evidence. Lock by canonical Git common directory for refs and index/worktree identity for local changes; acquire ordered scopes, avoid deadlock. External writers not cooperating with lock remain possible: recheck refs/index/content and deny unsafe concurrency; no claim of atomic multi-system commit. Persist receipt with effects and recovery references. No scheduler policy can bypass authorization.

Authority: user decides destructive changes, publication beyond scope, branch integration choices, retention/destruction, remote changes, force operations, policy opt-in and group overlap. Service decides safe observation, deterministic typed plan construction and execution of approved effects only. Editor owns save/restore fence, native comparison and live-document coherence. Git primitives execute validated narrow operations only. Gitea credentials remain server-side. Main Computer manual revision management is default; document/spreadsheet automation only after explicit policy decision. AI suggestions and UI widgets cannot enlarge authority. Terminal delegation remains explicit and outside ordinary semantic workflows.
