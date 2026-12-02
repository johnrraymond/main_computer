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
