# Main Computer — repository guide for agents

## 1. Establish the working tree

The installed CLI is `main-computer` (`pyproject.toml` maps it to `main_computer.cli:main`). The project requires Python >=3.10. Dependencies, optional extras, packaged assets and pytest markers are declared in `pyproject.toml`; additional environment dependencies are in `requirements.txt`. Start at the repository root.

For a ZIP snapshot, use an independently trusted copy of `archive_agent.py`:

```sh
python archive_agent.py snapshot.zip --root main_computer_test --report runtime/reports/agent-differential/baseline.json
```

The root argument must match the actual archive prefix; omit it for a repository-relative ZIP. `inventory()` reads every central-directory entry, validates normalized paths, and returns the sorted file map, top-level counts, instruction paths and physical/logical SHA-256 identities. It rejects duplicate paths, case collisions, unsafe paths and file/directory conflicts. Do not substitute a UI listing or truncated preview for that inventory. Do not execute code from an untrusted archive. If a trusted tool is unavailable, use the ZIP central directory directly and state which validation was possible.

`export-main-computer-test.py` separates main, game, NanoJev and Py2Bend sources; `export-main-computer-test.ps1` delegates to it. Archive prefixes are `main_computer`, `game_mc`, `nanojev_mc`, and `bend_mc`; the default ZIP member root remains `main_computer_test`. `export-main-computer-test-deprecated.ps1` is the temporary, explicit legacy fallback. All four exports carry this guide; `main_computer` carries `archive_agent.py` and `new_patch.py`, and `bend_mc` carries the shared root `pyproject.toml`, `requirements.txt`, and `conftest.py`. Not every source path listed below exists in every component export. Check the inventory; an omitted component is not evidence of a deleted implementation. When testing cross-component integrations (such as Py2Bend service tests or Space Captain MCEL host tests), overlay matching-timestamp exports into the same extraction root. For a report archive, inspect its schema and producer rather than treating evidence as source code. Follow applicable nested `AGENTS.md` files if present (notably `nanojev/AGENTS.md`).

## 2. Locate the implementation and its contract

These are navigation entry points, not a second registry. Inspect the actual imports, dispatch branches, configuration, manifests and test bindings for the requested operation. A declaration alone does not establish that a path is reached in production.

| Area | Start with these repository paths |
| --- | --- |
| CLI, configuration, routing | `main_computer/cli.py`, `main_computer/config.py`, `main_computer/router.py` |
| HTTP / Viewport | `main_computer/viewport.py`, `main_computer/viewport_server.py`, `main_computer/viewport_route_dispatch.py`, `main_computer/viewport_state.py` |
| Installed domains and mode isolation | `main_computer/gateway_domains.py`, `main_computer/viewport_bind_policy.py` |
| Application identity and promotion | `tools/fixtures/mcel_semantic_applications_shell/registry.json`, `main_computer/mcel_applications_registry.py`, `main_computer/mcel_application_authority.py` |
| MCEL authored packages and validation | `mcel_apps/`, `main_computer/mcel_application_packages.py`, `main_computer/mcel_scaffolding/package_validator.py`, `main_computer/mcel_dsl_compiler.py` |
| MCEL presentation and requirements | `main_computer/web/applications/scripts/mcel-unified-presentation-controller.js`, `main_computer/web/applications/scripts/mcel-app-surface-registry.js`, `main_computer/web/applications/scripts/mcel-requirements-registry.js` |
| MCEL browser build | `main_computer/mcel_application_build.py`, `main_computer/mcel_application_runtime_projection.py`, `main_computer/mcel_application_package_browser_catalog.py` |
| MCEL navigation and guarded editing | `main_computer/mcel_navigation_contract.py`, `main_computer/mcel_navigation_receipts.py`, `main_computer/mcel_project_edit_transaction.py` |
| Revision Control | `main_computer/viewport_routes_revision_service.py`, `main_computer/revision_service/`, `mcel_apps/revision-control/` |
| Web Studio | `main_computer/mcel_web_studio_application.py`, `mcel_apps/web-studio/` |
| AI, retrieval and execution | `main_computer/ai/context.py`, `main_computer/ai/rag/control.py`, `main_computer/ai/rag/orchestration.py`, `main_computer/ai/rag/artifacts.py`, `main_computer/executor_service.py`, `main_computer/model_execution_contract.py` |
| Hub networks and runtime | `main_computer/hub_networks.py`, `main_computer/config/hub_networks.json`, `main_computer/hub_interface.py`, `main_computer/stable_hub.py`, `main_computer/stable_hub_temporal.py` |
| SLH, SEH and worker lifecycle | `main_computer/slh/authority.py`, `main_computer/slh/`, `main_computer/seh/`, `main_computer/worker_runtime_supervisor.py` |
| Deployment and persistent operations | `tools/mother/common/`, `tools/hub_control/`, `tools/fdb_control/`, `main_computer/slh/coolify.py`, `deploy/`, `contracts/` |
| Requirements and evidence | `pretty_docs/`, `main_computer/mcel_acceptance_bindings.json`, `main_computer/mcel_acceptance_runner.py`, `main_computer/mcel_evidence_provenance.py`, `tools/release_acceptance.py` |
| Smoke tests (which smoke answers which question) | `pretty_docs/smoke-testing-map.md` — read before naming or running a smoke; names collide across domains (canon file contains monitor phases, byzantine head contains canon seat, checking-vs-generating timing is `tools/wec06c_smoke.py`) |
| Backend inventory and binding probes | `tools/backend_completeness.py`, `tools/backend_completeness_bc02b.py`, `tools/backend_completeness_bc02d.py` |
| Py2Bend compiler & certification (`bend_mc`) | `tools/python3_to_bend2/`, `tools/python3_to_bend2/EXPORT.md`, `tools/seh_lifetime_certify.py`, `deploy/py2bend/README.md`, `tests/fixtures/python3_to_bend2/` |
| Game projects & Space Captain (`game_mc`) | `game_projects/schema/`, `game_projects/space_captain/`, `game_projects/webgl-demo/`, `mcel_apps/space-captain/` |
| NanoJev research & selection (`nanojev_mc`) | `nanojev/AGENTS.md`, `nanojev/AI18_FACULTY_WHITELIST.md`, `nanojev/tools/`, `nanojev/tests/`, `nanojev/docs/` |

## How MCEL apps work together
Owner preference: repo is source of truth, no hidden agent files; be verbose, explain exactly what files/what change before asking "do it".
Answer template, no titles/headings except one titled area "next step: " at bottom if it makes sense: longer answers not shorter; restate heard, evidence/source, uncertainty, reasoning/alternatives, exact plan before asking "do it", audit explains expected next step (who, exact action, success/failure, what to paste back). When offering/delivering a patch, always give new_patch command as its own copyable PowerShell code block, not buried inline in next step prose.
See `pretty_docs/mcel-apps-how-they-work.md` for flow, embedding/context, twiddle, and open questions.
 
Shell registry (tools/fixtures/mcel_semantic_applications_shell/registry.json + mcel_applications_registry.py) owns identity/route/theme; mcel_application_authority reconciles registry/dispatch/requirements/acceptance. mcel_application_packages discovers/validates mcel_apps/* packages; mcel_application_build materializes browser projections/catalog (edit authored inputs, not generated). Presentation controller + surface/requirements registries render bound surfaces; navigation contract/receipts guard editing/handoff. Acceptance runner joins requirements to bindings/tests; package validity != promotion/live mount.
Each app: mcel.app.json + application.js defineApp (fields, rendererLocal view/mode, derived, capabilities/operations, intents incl selectView, surface.bindHtml) + application.html regions + requirements + tests. Calculator is canonical example: read it first, copy shape, rename/adapt. Nav highlight is local view state immediate, never backend. Effects via capabilityRequest resultTo derived.
Debug: backend dev loop first when a scenario exists: `python -m main_computer.mcel_dev_loop --app calculator --scenario mode-switch --json` emits claim-ledger JSON on stdout (progress on stderr), enables `mcel-app-parity` + `mcel-hover-pointer` before exercising, uses a fake fetch/capability host with no live effects, and pairs state/surface with computed style + geometry. Missing Playwright/Chromium is SMOKE (exit 2), named claim failures are FAIL (exit 1, including parity app unknown), and PASS is scenario evidence only, not semantic-runtime-proven certification. Supported scenarios: calculator/mode-switch, code-editor/list-files, file-explorer/load-roots, task-manager/refresh, code-editor/open-source, file-explorer/preview-entry, task-manager/query-refresh, code-editor/open-source, file-explorer/preview-entry, task-manager/query-refresh. Knowing an app works right: a test knows only claims it instruments; package valid != mounted, ready text != intent completed, backend http-ok != capability contract satisfied, visible control != declared intent, hidden control != intent broken. Classify intents: activation/restore intents asserted from parity trace disposition (parity recording before activation via explicit init script; ?mcel_trace=1 alone can be too late), manual intents driven through visible controls, hidden declared controls inventoried not clicked blindly. Fake capability host must match operation contract; identity must match authored appId (file-explorer, host kind file-manager). Hover asserted recording on mounted root, not before scope exists. Manual code-editor open-source uses a fake Monaco adapter; real Monaco asset load is a separate boundary. Twiddle remains fallback: detect (working app then mine, plugins on) -> output -> update twiddle proof -> output -> patch proven change only -> rerun detect.

## Smoke testing

See `pretty_docs/smoke-testing-map.md` for the question-to-smoke index. In particular: checking-vs-generating timing and corruption detection are WEC06C (`python -u -m tools.wec06c_smoke`, raw GGUF, no Ollama service); Monitor dispatch conduct is `tools/byzantine_agent_monitor.py` plus its repo tests (no standalone CLI); Hub settlement/blackball monitoring is canon-probe phase10 (`--probe --hub`) or the byzantine head in Ring 0 mode; canon consumability is canon-probe phase9 (`--probe --live-ai`). WEC and the Monitor are separate verification systems with no code join yet. Never run live AI without an explicit flag, and never blur assumed/canon/fallback/RAG sources.

## 3. Preserve implemented boundaries

- Application identity comes from the existing shell registry and canonical route allowlist. `mcel_applications_registry.py` validates classification and owns shared theme/form/chrome policy; `mcel_application_authority.py` reconciles the registry, actual dispatch, requirements and acceptance declarations. An inventory is static evidence, not live mount proof. Change the existing owner instead of creating a parallel registration or presentation mechanism.
- `mcel_application_packages.py` discovers and validates direct-child packages in `mcel_apps/`. Read the package manifest, authored files, requirements and bindings before changing a package. Follow the actual host dispatch: package validity is not proof of canonical promotion. `mcel_application_build.py` materializes browser runtime projections and catalog beneath `runtime/build`; modify authored inputs rather than generated outputs.
- `mcel_project_edit_transaction.py` admits complete UTF-8 text replacements for create/modify, checks exact before hashes, stages validation and dry-runs the patch engine before reviewed apply. `mcel_navigation_receipts.py` reserves a durable handoff before publication and refuses destination overwrite. Preserve transaction, authorization, replay and recovery boundaries when changing callers.
- `revision_service/service.py` uses typed Git argv, controlled environment and scoped checkout operations. Trace route authorization and service ownership before editing a Git or publication path. Do not bypass revision guards with raw browser shell commands.
- `ai/rag/control.py` gates evidence and mutation, treats retrieved content as untrusted and delegates artifact operations; keep retrieval, model output, authorization and actual execution distinct. Trace the configured provider and execution backend, not merely the model name.
- `gateway_domains.py` separates primary/debug/safe domains and checks installation identity. `hub_networks.py` resolves network profiles. Do not substitute endpoints, credentials, chain IDs, wallets, signers or deployment identities across scopes. Follow the existing typed controllers and transport adapters; inspect the actual authorization and effect flags before operating a live service.
- `mcel_evidence_provenance.py` defines source fingerprint scope independently of the archive logical identity. Runtime reports, mutable state and build/cache outputs are not interchangeable with source authority. Preserve exact hashes, signed material and existing evidence; never use newline equivalence to satisfy a byte-level integrity check.
- `tools/python3_to_bend2/EXPORT.md` and `deploy/py2bend/README.md` define Py2Bend's compiler/Docker boundaries. Compiler sources (`tools/python3_to_bend2/`) and SEH/Stable Hub service sources (`main_computer/seh/`, `main_computer/stable_hub*.py`) remain separate across exports. Run live proof/native campaigns through the enrolled Linux Docker runner (`python -m tools.python3_to_bend2 docker run ...`) without direct WSL or host toolchain overrides; do not claim kernel or native certification from local source-only analysis.
- `game_projects/` and `mcel_apps/space-captain/` follow GCR02 ownership and `game_projects/schema/` contracts. Keep game-project definitions separate from `main_computer` host/MCEL application code, and regenerate evidence rather than rewriting historical source-identity reports.
- `nanojev/AGENTS.md` and `nanojev/AI18_FACULTY_WHITELIST.md` govern NanoJev work. Consume existing evidence first via `tools.ai18_whitelist_review` (zero inference), respect graylist/blacklist exclusions, and treat `nanojev/AGENTS.md` as authorizing no runtime code changes or blanket inference audits.

## 4. Verify at the affected boundary

Read the matching test before editing, and verify that it exercises the actual caller, contract and effect under investigation. Use explicit test selectors from the repository root. The root `conftest.py` limits automatic collection to `tests/` and `game_projects/<project>/tests/` and materializes MCEL browser artifacts at session start when `main_computer/` is present (skipping that step in component-only exports). `--confcutdir=tests` skips the root conftest; use it only for isolated tests that do not require that setup. Package-local acceptance selectors are discovered by the MCEL acceptance runner, not assumed to run in default collection. Similarly, `nanojev/tests/` and `mcel_apps/*/tests/` are excluded by root `conftest.py`'s `pytest_ignore_collect` and require `--confcutdir` (and for NanoJev, running from `nanojev/` with `PYTHONPATH=.` so `from tools import ...` resolves to `nanojev/tools/` rather than repo-root `tools/`).

Representative entry points (choose the affected scope, not every suite):

| Boundary | Tests |
| --- | --- |
| Archive and patch | `tests/test_archive_agent_differential.py`, `tests/test_archive_line_endings.py`, `tests/test_new_patch_py.py`, `tests/test_py2bend_export.py` |
| MCEL identity and packages | `tests/test_mcel_application_authority.py`, `tests/test_mcel_application_packages.py` |
| MCEL backend dev loop | `tests/test_mcel_dev_loop.py`; scenario command `python -m main_computer.mcel_dev_loop --app calculator --scenario mode-switch --json` |
| Acceptance and provenance | `tests/test_mcel_acceptance_runner.py`, `tests/test_mcel_evidence_provenance.py`, `tests/test_release_acceptance.py` |
| Navigation and edits | `tests/test_mcel_navigation_contract.py`, `tests/test_mcel_project_edit_transaction.py` |
| Installed domains | `tests/test_gateway_domains.py` |
| Revision and Web Studio | `tests/test_revision_control_main02a.py`, `tests/test_mcel_web_studio_ws01.py` (locate the specific subsequent tests for the operation) |
| Hub runtime and durability | `tests/test_stable_hub_runtime.py`, `tests/test_stable_hub_fdb_atomic_accounting.py` |
| Py2Bend compiler & certification (`bend_mc`) | Standalone compiler suites: `python -m pytest tests/test_python3_to_bend2_cli.py` (and matching `tests/test_python3_to_bend2_*.py`). With `main_computer` overlaid: `tests/test_seh_lifetime_certify.py` and Docker campaigns (`python -m tools.python3_to_bend2 docker run seh\|stable-hub\|compile`) |
| Game projects (`game_mc`) | Standalone WebGL demo: `python -m pytest -q game_projects/webgl-demo/tests`. With `main_computer` overlaid: `python -m pytest -q --confcutdir=game_projects/space_captain/tests game_projects/space_captain/tests mcel_apps/space-captain/tests/test_source_contract.py` and `python -u -m game_projects.space_captain.tools.mcel_space_captain_game_surface --selftest --seeds (62028417..62028418) --clocks 16` |
| NanoJev (`nanojev_mc`) | From `nanojev/` with `PYTHONPATH=.` (e.g., `python -m pytest -q --confcutdir=tests tests/test_ai18_whitelist_review.py`); read-only evidence check: `python -m tools.ai18_whitelist_review` |

The MCEL acceptance runner joins enforceable requirements to central and package-local bindings; a contract requires a unique binding, collected tests and passing results. Draft/planned/open requirements remain obligations, not proven effects. Use its repository-bound evidence instead of interpreting an isolated pytest result as certification. `tools/release_acceptance.py` inventories historical functional evidence by default; its `--certify` mode requires candidate-specific review and deployment identity. Certification automatically refreshes missing or rejected proofs with existing allowlisted isolated producers; use `--certify --report-only` for read-only inspection. Testnet readiness signing requires `--authorize-testnet-org-signing`; no automatic paid work, deployment, resident restart or release approval.

Record the exact selectors/commands, exit codes, failures, skips and unavailable dependencies. Distinguish source inspection, isolated tests, hosted/live behavior and candidate certification. Do not infer success for unexercised branches. Live acceptance must respect its own opt-in and authorization flags; read the harness before execution.

## 5. Build and compare changes

`new_patch.py` is the replacement-file and verified-bundle application authority. Raw ZIPs contain complete replacement files; omitted paths are not deletions. Verified bundles carry declared operations and exact payload hashes. Keep archive member paths repository-relative, including component directories where present; do not add reports, staging trees or unrelated unchanged files. Use the patch engine rather than direct extraction onto a checkout.

```sh
python new_patch.py candidate.zip --dry-run
python new_diff.py candidate.zip --root . --names-only
```

`--dry-run` verifies and produces a run report without copying files into the target repository. `new_patch.py` also constructs an undo bundle from original file bytes. Inspect the report before applying; do not use `--allowfuzz` to hide baseline drift. Apply with `python new_patch.py candidate.zip` only to the intended tree.

`newline_comparison_bytes()` in `new_patch.py` defines CRLF/LF equivalence for its recognized UTF-8 filenames/suffixes when control-character checks permit it. `new_diff.py` and `archive_agent.py` import that policy. It does not strip whitespace, lone CR, BOMs or final newlines and does not rewrite stored bytes. Use `--exact-bytes` when representation is significant, including textual fixtures with byte-level contracts. Do not assume that a recognized extension means a file is safe to rewrite. Preserve unrelated bytes and existing hashes.

For two independent raw replacement ZIPs against one source snapshot:

```sh
python archive_agent.py snapshot.zip --root main_computer_test --compare agent-a.zip agent-b.zip --report runtime/reports/agent-differential/report.json
```

`effective_changes()` ignores omitted and unchanged files; `differential()` compares the resulting path/hash maps and separately reports representation-only differences. Exit 0 means equal effective changes, 1 means different changes, and 2 means admission refused. This does not apply either ZIP, prove correctness, establish common task intent, or prove behavioral equivalence. Resolve actual differences using the requirement, reachable implementation and corresponding acceptance evidence.
