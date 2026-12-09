# Revision Control — legacy API replacement matrix

All literal Git routes dispatched by `main_computer/viewport_route_dispatch.py` in the baseline are listed below. This is an exhaustive static route inventory for that dispatcher, not an exhaustive inventory of dynamically generated user operations. Target resources are proposed, not installed. A method listed in the service column is a direct call found in the handler AST, not proof that execution succeeds.

Legacy prefix: `/api/applications/git/`; target HTTP prefix: `/api/revision/` (singular; see `route-namespace-audit.md` and `transport-contract.md`).

| Source line | Verb | Legacy suffix | Handler | Direct service method(s) | Requirement | Proposed target |
|---:|---|---|---|---|---|---|
| 2486 | GET | `project/secrets-filter/stream` | `_handle_git_project_secrets_filter_stream` | `git_project_secrets_filter_job_events` | R07 R20 | operations/{id}/events |
| 2489 | GET | `project/commit/stream` | `_handle_git_project_commit_stream` | `git_project_commit_job_events` | R04 R20 | operations/{id}/events |
| 2890 | POST | `status` | `_handle_git_status` | `git_status` | R02 | repositories/{id}/status |
| 2893 | POST | `projects` | `_handle_git_projects` | `git_projects` | R01 | projects |
| 2896 | POST | `project/add` | `_handle_git_project_add` | `add_git_project` | R01 | projects |
| 2899 | POST | `project/select` | `_handle_git_project_select` | `select_git_project` | R01 | projects/{id}/context |
| 2902 | POST | `project/archive` | `_handle_git_project_archive` | `archive_git_project` | R01 | projects/{id}/archive |
| 2905 | POST | `project/restore` | `_handle_git_project_restore` | `restore_git_project` | R01 | projects/{id}/restore |
| 2908 | POST | `project/lock` | `_handle_git_project_lock` | `lock_git_project` | R01 | projects/{id}/lock |
| 2911 | POST | `project/unlock` | `_handle_git_project_unlock` | `lock_git_project` | R01 | projects/{id}/lock |
| 2914 | POST | `project/inspect` | `_handle_git_project_inspect` | `inspect_git_project` | R01 R02 R03 R06 R07 | projects/{id}/evidence |
| 2917 | POST | `project/archive-files/status` | `_handle_git_project_archive_files_status` | `git_project_archive_files_status` | R09 | archives/candidates |
| 2920 | POST | `project/archive-files` | `_handle_git_project_archive_files` | `archive_git_project_files` | R09 | archives/plan; archives/execute |
| 2923 | POST | `project/action/run` | `_handle_git_project_action_run` | `run_git_project_panel_action` | R03 R04 R05 R06 R07 R10 R12 R13 | typed plans and operations; see multiplexing gate |
| 2926 | POST | `project/gitignore/save` | `_handle_git_project_gitignore_save` | `save_project_gitignore` | R06 | exclusions/rules |
| 2929 | POST | `project/commit/start` | `_handle_git_project_commit_start` | `start_git_project_commit_job` | R04 R20 | commits; operations |
| 2932 | POST | `project/commit/cancel` | `_handle_git_project_commit_cancel` | `cancel_git_project_commit_job` | R04 R20 | operations/{id}/cancel |
| 2935 | POST | `patches` | `_handle_git_patches` | `list_patches` | R08 | patches |
| 2938 | POST | `patch/read` | `_handle_git_patch_read` | `read_patch` | R08 | patches/{id} |
| 2941 | POST | `patch/apply` | `_handle_git_patch_apply` | `apply_patch` | R08 R20 | patches/{id}/apply |
| 2944 | POST | `dry-run/read` | `_handle_git_dry_run_read` | `read_dry_run` | R08 | patches/dry-runs/{id} |
| 2947 | POST | `shims` | `_handle_git_shims` | `list_git_shims` | R10 | advanced/shims |
| 2950 | POST | `shim/read` | `_handle_git_shim_read` | `read_git_shim` | R10 | advanced/shims/{id} |
| 2953 | POST | `shim/run` | `_handle_git_shim_run` | `run_git_shim` | R10 R20 | advanced/shims/{id}/execute |
| 2956 | POST | `shim/delete` | `_handle_git_shim_delete` | `delete_git_shim` | R10 | advanced/shims/{id} |
| 2959 | POST | `shim/ordination` | `_handle_git_shim_ordination` | `ordain_git_shim`, `unordain_git_shim` | R10 | advanced/shims/{id}/ordination |
| 2962 | POST | `console/extract` | `_handle_git_console_extract` | `extract_git_console_shims` | R10 | advanced/plans/extract |
| 2965 | POST | `console/run` | `_handle_git_console_run` | `run_git_console_command`, `run_git_operation` | R10 | advanced/console (governance decision) |
| 2968 | POST | `control/plan` | `_handle_git_control_plan` | `plan_git_control` | R10 | advanced/plans |
| 2971 | POST | `ai-shim` | `_handle_git_ai_shim` | `ask_git_ai` | R10 | advanced/ai |
| 2974 | POST | `server/status` | `_handle_git_server_status` | `git_server_status` | R11 | gitea/status |
| 2977 | POST | `server/operation/status` | `_handle_git_operation_status` | `git_operation_status` | R20 | operations/{id} |
| 2980 | POST | `server/operation/cancel` | `_handle_git_operation_cancel` | `cancel_git_operation` | R20 | operations/{id}/cancel |
| 2983 | POST | `server/action` | `_handle_git_server_action` | `git_server_action`, `run_git_operation` | R11 | gitea lifecycle/logs/image operations |
| 2986 | POST | `server/target-prefunk` | `_handle_git_server_target_prefunk` | `git_server_target_prefunk` | R12 | gitea/targets/plan |
| 2989 | POST | `server/remote/configure` | `_handle_git_server_remote_configure` | `configure_git_server_remote` | R12 | remotes |
| 2992 | POST | `server/setup-local` | `_handle_git_server_setup_local` | `run_git_operation`, `setup_local_git_server` | R12 | gitea/repositories; remotes |
| 2995 | POST | `server/push-local` | `_handle_git_server_push_local` | `push_local_git_server`, `run_git_operation` | R12 R19 | sync/push |
| 2998 | POST | `server/external/remote` | `_handle_git_server_external_remote` | `configure_external_git_remote` | R13 | remotes |
| 3001 | POST | `server/mirror/plan` | `_handle_git_server_mirror_plan` | `plan_gitea_push_mirror` | R14 | gitea/mirrors/plan |
| 3004 | POST | `server/mirror/setup` | `_handle_git_server_mirror_setup` | `run_git_operation`, `setup_gitea_push_mirror` | R14 | gitea/mirrors |

## Multiplexed routes — mandatory expansion before closure

- `project/action/run`: `run_git_project_panel_action` normalizes project state, selects a specialized secrets/filter runner or HEAD-fix runner or a generic disk-backed panel runner, and accepts sanitized command lists. Enumerate every generated wizard step and command variant, including read-only evidence, Git initialization/HEAD repair, branch/selected work, exclusions and publishing; map each to a typed action or explicit delegation. Do not reproduce the generic command-list API.
- `server/action`: actual allowed actions in `git_server_action`: status, start, stop, restart, logs, pull (container image). These are not repository fetch/pull. Each needs its own witness.
- `project/commit/start`: preserve selected-set vs per-file modes, dry-run, author identity, message and exact path boundaries; correlate cancellation and event stream by operation identity.
- `project/archive-files`: preserve dry-run vs actual effect, selected paths and branch behavior.
- `shim/ordination`: preserve both ordain and unordain. `control/plan`, `console/extract`, `ai-shim`, `console/run` require separate planning, execution and safety policy; never silently discard them or expose unrestricted commands.
- `server/setup-local`, `server/push-local`: distinguish provisioning from publishing; `switch_origin` is an explicit separate decision, default false. Preserve owner, repository, remote, protocol and repo scope.
- `server/mirror/setup`: distinguish mirror direction, interval and sync-on-commit; secure credentials and avoid logging secrets.

Every route inherits the acceptance witness from its requirement rows; distinct positive/negative tests for each variant are still required. New APIs must have scoped resource IDs, authorization, state identity, expected revision and typed errors as appropriate.
