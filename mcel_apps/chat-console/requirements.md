# MCEL Chat Console requirements

The canonical paired application declares the notebook layout only. The actual notebook template and shared runtime implement thread, cell and execution behavior. Desktop and embedded notebooks use the same shared runtime; no new execution authority is granted by the layout. Isolated acceptance does not certify live providers or tools.

```mcel-app
id: chat-console
title: Chat Console
status: specified
current_runtime_status: scope-limited-semantic-runtime
target_runtime_status: full-application-semantic-runtime
dominant_object: Conversation threads and notebook cells
primary_user_goal: Compose, save and evaluate notebook cells and manage conversation threads.
current_sources:
  - mcel_apps/chat-console/application.js
  - mcel_apps/chat-console/application.html
  - mcel_apps/chat-console/notebook.html
  - main_computer/mcel_chat_console_host.py
  - main_computer/chat_console.py
  - main_computer/web/applications/scripts/chat-console.js
verification:
  - tests/test_mcel_chat_console_canonical_promotion.py
  - tests/test_mcel_chat_console_functional_parity_frob.py
  - tests/test_mcel_chat_console_p4_canonical_mount.py
```

```mcel-acceptance
id: chat-console.acceptance.canonical-notebook
app: chat-console
status: specified
requires:
  - Standalone and embedded notebook composition preserves the shared cell and thread runtime, stable thread and cell identities, local storage, attachments and output lineage.
  - Layout source grants no capabilities, effects or intents; provider and execution requests retain their existing authorization boundaries.
  - Code-cell workers remain available to embedded and standalone notebook hosts.
  - Isolated browser and parity evidence is distinct from live model, tool and streaming certification.
```

## Structured requirements

```mcel-region
id: chat-console.region.notebook
app: chat-console
status: specified
region: Notebook workspace
role: shared-notebook-surface
responsibility: Present thread navigation, the active thread and notebook cells through the shared notebook runtime.
```

```mcel-requirement
id: chat-console.requirement.runtime-authority
app: chat-console
status: specified
type: safety
aspect: runtime authority
object: Conversation threads and notebook cells
requirement: Preserve stable thread and cell identities, storage, attachments and output lineage. Layout confers no execution authority; existing runtime authorization remains authoritative.
acceptance: Standalone and embedded notebook composition preserves the same thread and cell runtime, storage, attachments, output lineage and code-cell workers; provider and execution requests retain existing authorization boundaries.
```

```mcel-intent
id: chat-console.intent.evaluate-cell
app: chat-console
status: specified
intent: Explicitly evaluate a notebook cell through the shared runtime
risk: execution
requires: Explicit evaluation via the existing notebook runtime and its provider and execution authorization boundaries. This documents a shared-runtime operation, not an app-level DSL intent or capability.
produces: Cell output with existing thread and cell lineage.
```

```mcel-finding
id: chat-console.finding.live-evidence
app: chat-console
status: open
aspect: evidence
severity: info
problem: Isolated notebook acceptance does not establish live model, tool or streaming certification.
desired_behavior: Keep isolated browser and parity evidence distinct from live model, tool and streaming certification.
```

```mcel-use-case
id: chat-console.use-case.notebook-workflow
app: chat-console
status: specified
type: roadmap-use-case
primary_object: Conversation threads and notebook cells
user_goal: Compose, save and evaluate notebook cells and manage conversation threads.
acceptance: Standalone and embedded notebooks preserve the same shared runtime, stable identities, local storage, attachments, code-cell workers and output lineage without granting execution authority to layout.
```
