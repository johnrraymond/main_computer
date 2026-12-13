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

## Structured requirements

```mcel-region
id: task-manager.region.operations
app: task-manager
status: specified
region: Task Manager operations workspace
role: observation-and-operations-surface
responsibility: Present separate server processes, all processes, connections, hardware, schedules, operations and advisory AI.
```

```mcel-requirement
id: task-manager.requirement.mutation-authority
app: task-manager
status: specified
type: safety
aspect: authorization
object: Observed process, service and schedule identities
requirement: Require explicit confirmation for process mutations bound to observed PID and creation generation. Refuse stale or consumed targets. Server lifecycle and schedule operations require explicit authorization; stale schedule revisions are refused. AI remains advisory.
acceptance: Bounded polling and automatic first snapshot; mutations retain target identity and authorization checks and reject stale targets. AI analysis never authorizes a mutation.
```

```mcel-intent
id: task-manager.intent.server-lifecycle
app: task-manager
status: specified
intent: Explicitly authorize a bounded server lifecycle operation
risk: remote-mutation
requires: Explicit authorization through existing controller operations and existing target checks.
produces: Existing operation result or refusal.
```

```mcel-finding
id: task-manager.finding.live-controller-evidence
app: task-manager
status: open
aspect: evidence
severity: info
problem: Enrollment and isolated functional acceptance do not establish full live controller certification. The P3 generated candidate is diagnostic, not a second package authority.
desired_behavior: Keep the canonical paired package authoritative and live controller acceptance separate from isolated acceptance.
```

```mcel-use-case
id: task-manager.use-case.system-administration
app: task-manager
status: specified
type: roadmap-use-case
primary_object: Observed process, service and schedule identities
user_goal: Observe system resources and explicitly authorize bounded process, server and scheduling operations.
acceptance: Separate process, connection, hardware and operations views; preserve observed identity and revision checks for authorized mutations; AI remains advisory.
```

## Host telemetry freshness

The Viewport starts a shared in-memory telemetry service before serving requests. Process inventory and server status refresh every 60 seconds, connection inventory every 120 seconds, and CPU and GPU independently every 30 seconds (intervals measured after collection completes). Monitoring requests filter the latest inventory without running OS collection commands. Schedules remain direct local storage reads. Each category reports its successful observation time, age, collection state and stale/unavailable status. Failed observations retain the last successful value. A cold start reports pending data until collectors complete. The browser reports the age of the selected monitoring view's displayed observation; its five-second read cadence does not trigger collection. Process and lifecycle mutation checks remain live and independent of monitoring snapshots.
