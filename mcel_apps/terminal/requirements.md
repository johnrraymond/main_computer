# MCEL Terminal requirements

The canonical application is `/applications/terminal`, authored in `mcel_apps/terminal`. It composes the shared registry-owned Terminal Surface and session navigation. The host explicitly supplies the authenticated Terminal port. The Terminal Server owns persistent session state and interactive PowerShell lifetimes; refreshing or leaving an application must not delete sessions. Code Editor uses the same surface and port. Command-mode staging and programmatic or pasted Enter must not execute a command; execution requires a trusted user Enter. Interactive input uses the explicitly attached PTY. Session deletion is explicit and must respect busy-state and backend authorization. A missing backend must not activate a different application. No claim of certification is made here.

```mcel-app
id: terminal
title: Terminal
status: specified
current_runtime_status: scope-limited-semantic-runtime
target_runtime_status: full-application-semantic-runtime
dominant_object: TerminalSession
primary_user_goal: Use independently owned command and interactive terminal sessions, preserving backend state across navigation.
current_sources:
  - mcel_apps/terminal/application.js
  - mcel_apps/terminal/application.html
  - main_computer/mcel_terminal_application.py
  - main_computer/web/applications/scripts/mcel-terminal-surface-element.js
  - main_computer/web/applications/scripts/mcel-terminal-sessions.js
  - main_computer/web/applications/scripts/mcel-terminal-port.js
  - main_computer/terminal_server.py
verification:
  - tests/test_mcel_terminal_surface.py
  - tests/test_viewport_terminal_routes.py
  - tools/mcel_terminal_lifecycle_smoke.py
```

```mcel-acceptance
id: terminal.acceptance.composed-surface
app: terminal
status: specified
requires:
  - Terminal and Code Editor compose the shared registry-owned Terminal Surface.
  - Staging and programmatic Enter do not execute commands.
  - Only explicit trusted command submission calls the supplied execution port.
  - Session selection preserves independent state; deletion affects only the selected session.
  - Invalid navigation targets are rejected.
  - Live persistence and interactive behavior require separate Windows lifecycle acceptance.
```

## Structured requirements

```mcel-region
id: terminal.region.session-workspace
app: terminal
status: specified
region: Terminal session workspace
role: shared-terminal-surface-composition
responsibility: Compose session navigation and the registry-owned Terminal Surface using the explicitly supplied authenticated Terminal port.
```

```mcel-requirement
id: terminal.requirement.session-authority
app: terminal
status: specified
type: safety
aspect: authorization
object: TerminalSession
requirement: The Terminal Server owns persistent session state and interactive PowerShell lifetimes. Navigation and refresh never delete sessions; deletion is explicit and respects busy-state and backend authorization.
acceptance: Staging and programmatic or pasted Enter never execute commands. Only trusted command submission invokes the supplied port; interactive input uses the explicitly attached PTY. Session selection preserves independent state and deletion affects only the selected session.
```

```mcel-intent
id: terminal.intent.execute-command
app: terminal
status: specified
intent: Execute a command through the existing Terminal Surface
risk: execution
requires: Trusted user Enter via the authenticated Terminal port; command staging or programmatic or pasted Enter is insufficient. This documents a shared-surface operation, not an app-level DSL intent or capability.
produces: Command output through the existing selected session.
```

```mcel-finding
id: terminal.finding.live-lifecycle-evidence
app: terminal
status: open
aspect: evidence
severity: info
problem: Live session persistence and interactive PowerShell behavior require Windows lifecycle evidence.
desired_behavior: Keep isolated surface and routing evidence separate from live persistence and interactive Windows lifecycle acceptance.
```

```mcel-use-case
id: terminal.use-case.persistent-session
app: terminal
status: specified
type: roadmap-use-case
primary_object: TerminalSession
user_goal: Maintain independent command and interactive terminal sessions across navigation.
acceptance: Preserve independent persistent backend state across navigation and refresh, reject invalid navigation targets, and require explicit authorized deletion of the selected session; a missing backend never activates another application.
```
