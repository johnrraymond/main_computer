# REVCTRL-02A3 — Semantic intent catalog and composition matrix

Stable I IDs describe user outcomes; every intent has an object scope, typed parameters, admissible states, effect summary, recovery/denial witness. G IDs refer to `git-primitive-catalog.md`. R IDs preserve earlier user requirements; P/S ledgers retain atomic detail and are not replaced. See `intent-coverage.json` for explicit per-requirement traceability. Every intent has one planner and one execution authority, usable without UI. All proposals below are targets, not implemented behavior.

| ID | User-facing objective / scope | R | Primitive families and conditional execution |
|---|---|---|---|
| I01 | Enroll or inspect project/repository | R01 R02 | G01–G10, G71–72; select boundary, detect existing repo, initialize only separately approved; registry lock/archive is not file deletion |
| I02 | Review outstanding work / project or change set | R02 R03 R15 | G06–10, G16–20, G74; observe only; expand selection and base; distinguish untracked/ignored/conflicted |
| I03 | Preserve selected work / change set or document | R03 R04 R15 R17 | G06–15, G53–54, G66–70; saved receipt for editor; scan, plan exact tree, refuse unrelated pre-stage or use certified isolation; commit then verify |
| I04 | Start or switch line of work / project | R05 | G06–10, G21–25, G26–30; safe switch or offer shelf; never discard dirty work |
| I05 | Set aside or recover unfinished work / project | R05 R09 R20 | G26–30, G61–65; verify capture before cleanup; conflict plan on apply |
| I06 | Exclude or protect content / repo | R06 R07 | G09–14, G51–55; inspect, preview, explicit update, verify; no raw secrets |
| I07 | Inspect/apply/reverse supplied patch / project | R08 | G46–48, G26–27; digest/target dry-run, explicit plan, apply, verify |
| I08 | Archive selected content / repo | R09 | G49–50, G21, G26–27; distinguish registry/archive branch/recovery; verify preservation |
| I09 | Advanced delegated tooling / repo | R10 | separate governed shim/Terminal/AI surface; no generic command under `/intents`; typed capabilities only, no implicit execution |
| I10 | Configure or inspect hosting / service | R11 R12 R13 R14 | G36–45; existing Gitea service, explicit remote/provision/mirror change; no startup sweep |
| I11 | Publish selected revision / project, document, group | R04 R12 R13 R14 R17 R19 | G06–10, G15, G36–40; verify exact destination and outgoing commit ancestry/tree effects; if divergent present integration choices, if other commits would publish refuse or ask broader authorization; never claim path-limited push |
| I12 | Review/compare/open historical state / document or project | R15 R17 | G16–20, G67 G69 G70; authorized revision and stable identity, render native editor history where supported |
| I13 | Restore historical content / document or project | R15 R17 | G17–19, G26–28, G66–68; protect current changes and save fence; materialize as new working content; commit separate |
| I14 | Configure optional editor revision group / group | R16 R18 R19 | G71–73; policy version, explicit membership, opt-in, independent push; do not enable Main Computer automation |
| I15 | Process authorized automatic checkpoint / group | R16 R18 R19 R20 | G73 G66 G06–15 G36–40; durable trigger receipt, coalesce according to agreed policy, recheck consent, no open UI dependency |
| I16 | Track/cancel/recover operation / actor scope | R20 R22 R23 | G61–65; journal, ordered events, idempotency, reconcile unknown outcomes; cancel only at safe boundaries |
| I17 | Incorporate incoming work / project | R05 R13 R19 | G36–40, G26–31; explicit fetch then observe divergence, authorized integration plan, conflict stop; no automatic rebase or force push |
| I18 | Establish named checkpoint / project/document | R04 R15 | G15 G17 G23 G61; explicit immutable revision binding; optional tag according to policy |
| I19 | Maintain pending named change sets / project | R03 R04 R21 | G06–10 G74; persist exact selection/base, revalidate when file changes, no commit on edit |
| I20 | Understand and recover repository graph / project | R02 R05 R15 | G16–25 G26–28; ancestry, reflog and search; restore/revert/branch recovery separately approved |
| I21 | Manage advanced repository layout / repo | R02 R05 | G56–60; worktree/submodule boundary and locks; explicitly approved changes |
| I22 | Access revision workspace / application | R17 R21 R22 R24 | scoped discovery and reads; MCEL owns navigation, embedded receives authorized document identity, no Git startup work |
| I23 | Certify and transfer revision authority / installation | R22 R23 R24 | G61–65 G71–72; isolated tests, registry reconciliation, writer quiescence, migrate dependencies, explicit cutover; no data deletion by default |

## API interaction

`POST /api/revision/intents` takes a known typed intent kind, explicit object reference, typed parameters and optional observed evidence token. Resolve/authorize before returning a plan or concrete decision request; read-only objectives use typed GET resources. `GET /api/revision/plans/{p}` returns approved-visible scope, required decisions, predicted effects, expected state, expiration and plan digest. `POST /api/revision/plans/{p}/execute` consumes matching approval and idempotency key; no client-provided steps or raw commands. `GET /api/revision/operations/{o}` and bounded events report progress. Plan alternatives have IDs and constraints; selection generates a new bound plan, not mutable approval. Every resource-specific mutation in earlier ledgers is a typed facade on the same executor. No plan is silently revised after approval. Semantic operation graph is conditional and deterministic for known state; AI may explain but cannot authorize or execute.

## Witness rule

For each I intent use positive, invalid scope, stale observation and failure/retry tests. Compare repository tree, refs, index, remotes, local files and editor saved version before/after as relevant. For I11, verify both local revision and actual remote ref; Gitea unavailable means local preserved, publication not proven. For I13, verify stale editor save refused. For I15, verify independent consent, no cross-group effects and revocation. For I22, prove startup request allowlist and deep URL reconstruction. P and S witnesses remain mandatory individually; intent coverage is not proof of their runtime parity.
