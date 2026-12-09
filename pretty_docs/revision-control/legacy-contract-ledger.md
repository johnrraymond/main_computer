# Revision Control — incumbent contract coverage ledger

This is a traceable inventory of every fenced MCEL record in `pretty_docs/mcel-git-tools-requirements.md`. The source status is historical documentation, not new certification. Each record is preserved by ID and connected to its relevant target requirement; consult the original record for exact acceptance wording.

| Source record type | Source ID | Source status | Replacement requirements / treatment |
|---|---|---|---|
| mcel-app | `git-tools` | specified | R21 R22 R23 R24 — service authority and acceptance |
| mcel-form-primitive | `git-tools.form.subject.repository-project` | specified | R22 R23 R24 — preserve intent; redesign layout |
| mcel-form-primitive | `git-tools.form.action.governed-repository-change` | specified | R22 R23 R24 — preserve intent; redesign layout |
| mcel-form-primitive | `git-tools.form.work-surface.repository-workflow` | specified | R22 R23 R24 — preserve intent; redesign layout |
| mcel-form-primitive | `git-tools.form.context.evidence-and-preflight` | specified | R22 R23 R24 — preserve intent; redesign layout |
| mcel-form-primitive | `git-tools.form.feedback.risk-and-operation-state` | specified | R22 R23 R24 — preserve intent; redesign layout |
| mcel-form-primitive | `git-tools.form.transient.confirmation-and-recovery` | specified | R22 R23 R24 — preserve intent; redesign layout |
| mcel-use-case | `git-tools.use-case.push-current-branch-local-gitea` | partially-implemented | R11 R12 R13 R14 R19 R20 |
| mcel-use-case | `git-tools.use-case.add-ignore-rule` | planned | R06 R07 |
| mcel-use-case | `git-tools.use-case.switch-branch-safely` | planned | R05 |
| mcel-use-case | `git-tools.use-case.select-files-stage-commit` | planned | R03 R04 R07 R20 |
| mcel-requirement | `git-tools.repository.evidence-first` | specified | R02 R03 R20 R24 |
| mcel-requirement | `git-tools.push.governed` | partially-implemented | R11 R12 R13 R14 R19 R20 |
| mcel-requirement | `git-tools.project-card.primary-publishing` | planned | R11 R12 R13 R14 R19 R20 |
| mcel-requirement | `git-tools.remote-sync.explicit` | specified | R11 R12 R13 R14 R19 R20 |
| mcel-requirement | `git-tools.manual-command.prohibited` | specified | R10 — explicit advanced delegation/prohibition |
| mcel-requirement | `git-tools.file-triage.explicit-selection` | planned | R02 R03 R04 R06 R07 |
| mcel-requirement | `git-tools.secrets-filter.required-gates` | planned | R07 |
| mcel-requirement | `git-tools.adapter.truth-gated-readiness` | specified | R21 R22 R23 R24 — service authority and acceptance |
| mcel-requirement | `git-tools.recovery.receipts` | partially-implemented | R20 R24 |
| mcel-region | `git-tools.region.identity` | specified | R22 R23 R24 — preserve intent; redesign layout |
| mcel-region | `git-tools.region.navigation` | specified | R22 R23 R24 — preserve intent; redesign layout |
| mcel-region | `git-tools.region.primary` | specified | R22 R23 R24 — preserve intent; redesign layout |
| mcel-region | `git-tools.region.inspector` | specified | R22 R23 R24 — preserve intent; redesign layout |
| mcel-region | `git-tools.region.evidence` | specified | R22 R23 R24 — preserve intent; redesign layout |
| mcel-region | `git-tools.region.actions` | specified | R22 R23 R24 — preserve intent; redesign layout |
| mcel-region | `git-tools.region.status` | specified | R22 R23 R24 — preserve intent; redesign layout |
| mcel-region | `git-tools.region.advanced` | specified | R22 R23 R24 — preserve intent; redesign layout |
| mcel-intent | `git-tools.intent.refresh-status` | implemented | R02 R03 R20 R24 |
| mcel-intent | `git-tools.intent.inspect-working-tree` | implemented | R02 R03 R04 R06 R07 |
| mcel-intent | `git-tools.intent.inspect-remotes` | implemented | R11 R12 R13 R14 R19 R20 |
| mcel-intent | `git-tools.intent.inspect-patch-inventory` | implemented | R08 |
| mcel-intent | `git-tools.intent.prepare-push` | implemented | R11 R12 R13 R14 R19 R20 |
| mcel-intent | `git-tools.intent.push-current-branch` | partially-implemented | R11 R12 R13 R14 R19 R20 |
| mcel-intent | `git-tools.intent.run-manual-command` | prohibited | R10 — explicit advanced delegation/prohibition |
| mcel-intent | `git-tools.intent.commit-selected-files` | implemented | R03 R04 R07 R20 |
| mcel-intent | `git-tools.intent.prepare-local-gitea-target` | implemented | R11 R12 R13 R14 R19 R20 |
| mcel-intent | `git-tools.intent.preview-ignore-rule` | implemented | R06 R07 |
| mcel-acceptance | `git-tools.acceptance.semantic-readiness` | specified | R21 R22 R23 R24 — service authority and acceptance |
| mcel-acceptance | `git-tools.acceptance.governed-push` | specified | R11 R12 R13 R14 R19 R20 |
| mcel-acceptance | `git-tools.acceptance.project-publishing` | specified | R11 R12 R13 R14 R19 R20 |
| mcel-acceptance | `git-tools.acceptance.file-triage` | specified | R02 R03 R04 R06 R07 |
| mcel-acceptance | `git-tools.acceptance.recovery` | specified | R20 R24 |
| mcel-finding | `git-tools.finding.declared-only-read-intents` | deprecated | R02 R03 R20 R24 |
| mcel-finding | `git-tools.finding.prepare-push-gap` | deprecated | R11 R12 R13 R14 R19 R20 |
| mcel-finding | `git-tools.finding.project-card-publishing-contract` | open | R11 R12 R13 R14 R19 R20 |
| mcel-finding | `git-tools.finding.file-triage-semantic-model` | open | R02 R03 R04 R06 R07 |
| mcel-requirement | `git-tools.non-goal.git-terminal` | specified | R10 — explicit advanced delegation/prohibition |
| mcel-requirement | `git-tools.non-goal.remote-by-default` | specified | R11 R12 R13 R14 R19 R20 |
| mcel-runtime-check | `git-tools.runtime-check.default-primary-workflow` | specified | R22 R23 R24 — preserve intent; redesign layout |
| mcel-runtime-check | `git-tools.runtime-check.default-required-regions` | specified | R22 R23 R24 — preserve intent; redesign layout |
| mcel-runtime-check | `git-tools.runtime-check.default-overlay-policy` | specified | R22 R23 R24 — preserve intent; redesign layout |

## Source implementation inventory

Public methods of the legacy GitToolsService (source line, not a guarantee of capability):

- `patching_available` — line 64
- `git_operation_status` — line 67
- `cancel_git_operation` — line 73
- `run_git_operation` — line 90
- `capabilities` — line 279
- `repo_path` — line 354
- `git_server_capabilities` — line 375
- `git_server_status` — line 478
- `git_server_action` — line 510
- `git_server_remote_url` — line 565
- `git_server_target_prefunk` — line 663
- `configure_git_server_remote` — line 730
- `git_remotes` — line 779
- `setup_local_git_server` — line 803
- `push_local_git_server` — line 967
- `configure_external_git_remote` — line 1052
- `plan_gitea_push_mirror` — line 1102
- `setup_gitea_push_mirror` — line 1131
- `git_projects` — line 1254
- `add_git_project` — line 1267
- `select_git_project` — line 1287
- `archive_git_project` — line 1299
- `restore_git_project` — line 1316
- `lock_git_project` — line 1333
- `inspect_git_project` — line 1343
- `save_project_gitignore` — line 1585
- `git_status` — line 1781
- `list_git_shims` — line 1833
- `read_git_shim` — line 1836
- `run_git_shim` — line 1842
- `delete_git_shim` — line 1848
- `ordain_git_shim` — line 1854
- `unordain_git_shim` — line 1860
- `git_ai_brief` — line 1866
- `ask_git_ai` — line 1872
- `extract_git_console_shims` — line 1889
- `git_project_secrets_filter_job_events` — line 2818
- `git_project_archive_files_status` — line 2923
- `archive_git_project_files` — line 3046
- `start_git_project_commit_job` — line 3242
- `git_project_commit_job_events` — line 3256
- `cancel_git_project_commit_job` — line 3259
- `run_git_project_panel_action` — line 3470
- `run_git_console_command` — line 3694
- `plan_git_control` — line 3705
- `list_patches` — line 3711
- `read_patch` — line 3749
- `list_dry_runs` — line 3762
- `read_dry_run` — line 3800
- `apply_patch` — line 3846

## Acceptance source inventory

Relevant existing Git-named test files, to characterize before replacing or retiring tests (not executed here):

- `tests/test_antigit.py`
- `tests/test_git_commit_command_scope.py`
- `tests/test_git_commit_runner.py`
- `tests/test_git_control_cli.py`
- `tests/test_git_dirty.py`
- `tests/test_git_page_wizard_workflow.py`
- `tests/test_git_tools.py`
- `tests/test_git_tools_backend_decomposition_documentation.py`
- `tests/test_git_tools_entrypoint.py`
- `tests/test_git_tools_file_basket_contract_view.py`
- `tests/test_git_tools_gitignore_workbench.py`
- `tests/test_git_tools_legacy_bridge_split.py`
- `tests/test_git_tools_legacy_ui_bridge.py`
- `tests/test_git_tools_patch_inventory.py`
- `tests/test_git_tools_project_panel.py`
- `tests/test_git_tools_project_workflow.py`
- `tests/test_git_tools_server_panel.py`
- `tests/test_git_tools_status_api.py`
- `tests/test_mcel_git_tools_layout.py`
- `tests/test_mcel_git_tools_semantic_adapter.py`
- `tests/test_mcel_git_tools_semantic_panel.py`
- `tests/test_seh_git_publication_safety.py`
- `tests/test_seh_git_remote_deployment.py`
- `tests/functional_installed/test_mcel_git_file_basket_view_modes.py`

## Other source surfaces requiring atomic discovery

- `main_computer/web/applications/scripts/git-tools-archive-workbench.js`
- `main_computer/web/applications/scripts/git-tools-commit-workbench.js`
- `main_computer/web/applications/scripts/git-tools-file-basket-contract-view.js`
- `main_computer/web/applications/scripts/git-tools-file-basket.js`
- `main_computer/web/applications/scripts/git-tools-gitignore-workbench.js`
- `main_computer/web/applications/scripts/git-tools-layout-contract.js`
- `main_computer/web/applications/scripts/git-tools-legacy-ui-bridge.js`
- `main_computer/web/applications/scripts/git-tools-mcel.js`
- `main_computer/web/applications/scripts/git-tools-page-wizard.js`
- `main_computer/web/applications/scripts/git-tools-patch-inventory.js`
- `main_computer/web/applications/scripts/git-tools-project-card-subscreen.js`
- `main_computer/web/applications/scripts/git-tools-project-panel.js`
- `main_computer/web/applications/scripts/git-tools-project-shared.js`
- `main_computer/web/applications/scripts/git-tools-project-wizard-rendering.js`
- `main_computer/web/applications/scripts/git-tools-project-workflow.js`
- `main_computer/web/applications/scripts/git-tools-secrets-filter-workbench.js`
- `main_computer/web/applications/scripts/git-tools-semantic-adapter.js`
- `main_computer/web/applications/scripts/git-tools-semantic-panel.js`
- `main_computer/web/applications/scripts/git-tools-server-panel.js`
- `main_computer/web/applications/scripts/git-tools-shim-console.js`
- `main_computer/web/applications/scripts/git-tools-status-api.js`
- `main_computer/web/applications/scripts/git-tools-status-refresh-bridge.js`
- `main_computer/web/applications/scripts/git-tools.js`
- `main_computer/web/applications/scripts/mcel-supercut-packs-git-tools.js`

Also review `pretty_docs/git-tools-project-level-publishing.md`, `pretty_docs/git-tools-backend-decomposition.md`, `main_computer/git_commit.py`, `main_computer/git_panel_runner.py`, `git-control.py`, `new_patch.py`, CLI and other callers, editor snapshots and ONLYOFFICE save fences. A separate closure pass must inspect each feature and action inside these surfaces, not merely count files.

## Coverage status

Static route enumeration and MCEL record inventory complete for the specified sources; feature-level coverage remains provisional pending exhaustive dynamic wizard and caller characterization and exact OxFxM convention confirmation. No production code or runtime certification.
