# AntiGit command rehearsal and untracked preservation (ANTIGIT04)

AntiGit is a read-only production observer and a mutating experimental Git client in an external pocket. No real Git operation is approved or performed by AntiGit. The installed `antigit` console script from ANTIGIT03A remains the entry point.

## Invocation

- `antigit` / `antigit inspect`: local preservation inspection. Lists untracked paths and separately ignored files. Uses distinct pocket working copies to stage literal file paths and to execute `git stash push --include-untracked` followed by `git stash apply --index`. Verifies worktree bytes and status after restoration; staging is eligibility evidence, not semantic approval to commit. A stash with `--include-untracked` also captures tracked changes. Ignored files are neither staged nor stashed. Does not require remote access.
- `antigit auto`: previous automatic raw checkpoint workflow; `snapshot`, `signal`, `status`, and `pocket` continue to work as before.
- `antigit pull [--ff-only|--rebase|--no-rebase]`: actual pull in a full pocket, including fresh remote data.
- `antigit push [--force|--force-with-lease] [origin <upstream>]`: actual publication into the pocket bare GitHub replica, never to production. Reports remote refs and non-fast-forward replacement.
- `antigit merge [<commit-or-branch>]`, `antigit rebase [<commit-or-branch>]`: use specified target or configured upstream as native Git does. Cached tracking refs remain cached for operations that do not fetch; the fresh bare replica is separate.
- `antigit cherry-pick <commit>`, `antigit revert <commit>`: require a specific commit; no invented target.
- `antigit reset [--soft|--mixed|--hard|--merge|--keep] [<commit>]`: defaults to HEAD; only commit-level resets, no pathspecs.

The command accepts `--source <checkout>`, `--pocket-root <external-directory>` and `--json`. Supported native flags are explicitly bounded in `operation_args`; arbitrary Git options, URLs, refspecs, paths, interactive modes, ranges, scripts and executable hooks are not forwarded. `--force` is only a simulation. No production operation is automatically triggered by a successful rehearsal.

## Evidence and exit codes

Full pockets use independent file copies, actual commit objects, index and worktree, a freshly fetched bare remote and a peer clone where a supported origin exists. All mutating commands run on a pocket working copy or its bare remote. Reports include HEAD and remote ref transitions, history replacement, conflicts, committed file changes, changed worktree files, dirty tracked file changes, untracked/ignored overwrites, stash changes, native Git output and source byte-inventory equality. A concurrent source change refuses the result. Bare inspection uses a local-only pocket and independent staging/stash copies; it does not contact GitHub.

Exit 0: no untracked files, ordinary pull candidate or no operation change. Exit 1: untracked files need review, consequential change, or native Git refusal. Exit 2: setup/verification blocked. A zero exit is not authorization or a guarantee of future production behavior.

## Scope and limits

Ordinary attached, non-shallow SHA-1 checkout, no active sequencer or linked worktrees, symlinks, submodules, external filters, unusual remote mappings or unsupported configurations. Commit-level operations support one target. Full remote replicas require a readable direct GitHub HTTPS origin or disjoint bare fixture; private authentication, actual GitHub protections, server hooks, system Git configuration and credential helpers are not modeled. Remote state may change after observation. Local-only inspection does not require an origin but currently requires an existing commit. Pockets retain local contents, including ignored/private data; keep them in private storage and delete when no longer needed. Copies can be expensive. Windows executable runtime and live GitHub have not been verified in the Linux fixture environment.
