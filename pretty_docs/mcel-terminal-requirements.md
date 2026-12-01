# MCEL Terminal requirements registry projection

The package requirements are authoritative; this document registers the same acceptance obligations for the existing documentation-first registry.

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
