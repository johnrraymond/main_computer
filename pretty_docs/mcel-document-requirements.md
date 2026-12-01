# MCEL Document Editor requirements registry projection

The canonical package requirements in `mcel_apps/document/requirements.md` remain authoritative.

```mcel-app
id: document
title: Document Editor
status: specified
current_runtime_status: scope-limited-semantic-runtime
target_runtime_status: full-application-semantic-runtime
dominant_object: Document
primary_user_goal: Create, edit, save and export a document using the registry-mounted Document Surface.
current_sources:
  - mcel_apps/document/application.js
  - mcel_apps/document/application.html
  - main_computer/mcel_document_candidate_host.py
  - main_computer/web/applications/scripts/mcel-document-surface-element.js
  - main_computer/web/applications/scripts/mcel-document-candidate-port.js
  - main_computer/web/applications/scripts/mcel-document-workspace.js
  - main_computer/mcel_document_candidate_drafts.py
verification:
  - tests/test_mcel_document_candidate.py
  - tests/test_mcel_document_surface_element.py
  - tests/test_document_editor_mcel_layout_binding.py
  - tests/test_mcel_document_purge.py
```

```mcel-acceptance
id: document.acceptance.canonical-workspace
app: document
status: specified
requires:
  - Canonical route and desktop launcher select the same MCEL workspace.
  - A single registry-mounted Document Surface owns editing, selection and layout.
  - Library and AI companion can be collapsed independently.
  - Draft saves enforce expected revision and preserve original source.
  - AI proposals require explicit revision-checked application.
  - Unsupported imports leave the active document unchanged.
  - Isolated browser and storage acceptance is not live AI or PDF-provider certification.
```
