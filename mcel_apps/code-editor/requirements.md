# MCEL Code Editor requirements

The deployed Code Editor is authored exclusively by the paired `application.html` and `application.js` in this package, compiled and mounted at `/applications/code-editor` by `main_computer/mcel_semantic_other_apps_host.py`. The shared Terminal surface is supplied by the host through the authenticated Terminal port. The old shell facade is not a second runtime or fallback.

The selected project source and its independent dirty documents must be preserved. Source writes require explicit intent, observed path, stale-source protection and a verified receipt. Review and Aider preview are non-mutating; approved reviewed changes and asynchronous Aider jobs have separate authority and evidence. Documentation script execution is sandboxed. SCM proof operations remain bounded to their declared authority.

The paired-source compiler and isolated 70-case browser acceptance establish bounded evidence, not live Windows source writes, native Monaco, real Aider, or full MCEL certification. Detailed specification obligations remain in `pretty_docs/mcel-code-editor-requirements.md`; historical host-bound proof fixtures are not current implementation authority.

```mcel-app
id: code-editor
title: Code Editor
status: specified
current_runtime_status: scope-limited-semantic-runtime
target_runtime_status: semantic-runtime-proven
dominant_object: SourceWorkspace
primary_user_goal: >
  Inspect, edit, preview, and safely change project source with AI assistance
  while preserving explicit write, patch, execution, and remote-mutation boundaries.
current_sources:
  - mcel_apps/code-editor/application.html
  - mcel_apps/code-editor/application.js
  - main_computer/mcel_semantic_other_apps_host.py
  - main_computer/web/applications/scripts/mcel-semantic-read-ports.js
current_runtime_authority:
  - main_computer/web/applications/scripts/mcel-semantic-operational-runtime.js
verification:
  - tests/test_mcel_code_editor_4b12_unification.py
  - tests/test_mcel_code_editor_functional_parity_frob.py
  - tests/test_mcel_code_editor_4b3_semantic_workspace.py
```
