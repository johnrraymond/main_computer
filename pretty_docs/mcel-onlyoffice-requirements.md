# MCEL ONLYOFFICE requirements registry projection

The package requirements in `mcel_apps/onlyoffice/requirements.md` remain authoritative.

```mcel-app
id: onlyoffice
title: ONLYOFFICE
status: specified
current_runtime_status: scope-limited-semantic-runtime
target_runtime_status: full-application-semantic-runtime
dominant_object: Workbook
primary_user_goal: Create, edit, import and save native workbooks through the isolated Document Server.
current_sources:
  - mcel_apps/onlyoffice/application.js
  - mcel_apps/onlyoffice/application.html
  - main_computer/mcel_onlyoffice_application.py
  - main_computer/web/applications/scripts/mcel-onlyoffice-port.js
  - main_computer/web/applications/scripts/mcel-onlyoffice-workspace.js
  - main_computer/web/applications/scripts/mcel-onlyoffice-programs.js
  - main_computer/viewport_routes_onlyoffice.py
verification:
  - tests/test_mcel_onlyoffice_native.py
  - tests/test_onlyoffice_oo06_retirement.py
  - tools/mcel_onlyoffice_oo04_oo05_acceptance.py
```

```mcel-acceptance
id: onlyoffice.acceptance.canonical-workbook
app: onlyoffice
status: specified
requires:
  - The canonical MCEL application is the sole spreadsheet frontend.
  - Document Server scripting and editing stay inside the isolated editor origin.
  - Workbook writes require explicit approval and editor token and dependency checks.
  - Force save is not a durable receipt.
  - Native workbook storage and file handoff preserve source files.
  - Live Document Server and provider acceptance remain separate from isolated tests.
```
