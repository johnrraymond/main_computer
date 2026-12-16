# MCEL Task Manager requirements

The paired sources in the canonical package are the deployed surface. The P3 generated candidate is a separate diagnostic fixture, not a second package authority. Enrollment and isolated acceptance do not establish full live controller certification.

```mcel-app
id: task-manager
title: Task Manager
status: specified
current_runtime_status: scope-limited-semantic-runtime
target_runtime_status: full-application-semantic-runtime
dominant_object: Observed process, service and schedule identities
primary_user_goal: Observe processes, connections and hardware and explicitly authorize bounded process, server and scheduling operations.
current_sources:
  - mcel_apps/task-manager/application.js
  - mcel_apps/task-manager/application.html
  - main_computer/mcel_semantic_other_apps_host.py
  - main_computer/task_manager.py
  - main_computer/task_http_authority.py
  - main_computer/web/applications/scripts/mcel-semantic-read-ports.js
verification:
  - tests/test_mcel_task_manager_functional_parity_frob.py
  - tests/test_mcel_task_manager_navigation_layout.py
  - tests/test_mcel_task_manager_operational_workspace.py
```

```mcel-acceptance
id: task-manager.acceptance.canonical-operations
app: task-manager
status: specified
requires:
  - Automatic first snapshot and bounded polling; navigation separates server processes, all processes, connections, hardware and operations.
  - Process mutations require explicit confirmation and bind observed PID and creation generation; stale or consumed targets are refused.
  - Server lifecycle and scheduling operations require explicit authorization; stale schedule revisions are refused.
  - AI analysis is advisory and cannot itself authorize a mutation.
  - Isolated functional acceptance and live controller acceptance remain separate.
```

## Planned agent lifecycle projection (LRA01)

The existing scheduler accepts declared server lifecycle actions only. Continuous mission execution is not a currently mounted Task Manager capability. A future integration should project mission ID, phase, heartbeat, outstanding request/session status, authorized budget and observed spend, and expose authorized lifecycle controls through the existing agent owner. Task Manager must not become the mission planner, paid requester or financial authority. This planning note does not add or change an enforceable `mcel-acceptance` binding. See [Agent Runtime and Recovery](agent-runtime-and-recovery.md).
