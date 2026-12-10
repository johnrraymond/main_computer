# Document Editor
The canonical paired application consumes one registry-mounted rich-text Document Surface. The element owns document content, history, selection, pagination, formatting and geometry. The application owns document identity, backend draft persistence, AI proposals and export. The native document workspace fills its available viewport with stationary controls and a single document scroll owner. Library/outline and AI panes may be independently collapsed. Document paint must be independent of application chrome. Explicit saves use optimistic concurrency in the native draft store and never overwrite original source. Unsupported imports refuse without changing the active document. AI proposals require revision-checked explicit apply. Explicit EPUB export packages the validated current document snapshot as reflowable XHTML without changing the draft or contacting external services. PDF content export remains unchanged; vector/raster diagnostic captures are scoped to the canonical document surface. Scene embedding remains unsupported by the native importer. The retired scene controller has no production mount. The opt-in `mcel-document-scene-reference.js` library preserves inert reference serialization, exact project-scene resolution and an explicit viewer adapter; it is not loaded by the editor and confers no scene import, insertion, snapshot, or live-update capability. Future integration requires a declared MCEL capability, authorized scene reads and owned viewer lifecycle. No legacy application parity or legacy draft import is required.

## Structured requirements

```mcel-region
id: document.region.workspace
app: document
status: specified
region: Native document workspace
role: document-surface-composition
responsibility: Compose one authoritative Document Surface with library and outline, AI companion, saved revision history and activity; retain stationary controls and a single document scroll owner.
```

```mcel-requirement
id: document.requirement.persistence
app: document
status: specified
type: safety
aspect: persistence
object: Native document draft
requirement: Use the authoritative Document Surface, revision-checked draft persistence and explicit AI proposal application. Explicit saves never overwrite the original source; unsupported imports leave the active document unchanged.
acceptance: Save with optimistic concurrency; refuse stale writes and unsupported imports without source overwrite. AI proposals require revision-checked explicit apply. Saved revision inspection, confirmed group checkpoints and historical restore as a new copy retain existing Revision Control authority.
```

```mcel-intent
id: document.intent.save-candidate-draft
app: document
status: specified
intent: Explicitly save the current native document draft
risk: local-file-mutation
requires: Explicit save of the current draft through the native draft store with its existing optimistic concurrency check.
produces: Native draft save result or conflict refusal; original source remains unchanged.
```

```mcel-finding
id: document.finding.certification-scope
app: document
status: open
aspect: evidence
severity: info
problem: Isolated acceptance does not establish live AI or PDF-provider certification; native scene embedding remains unsupported.
desired_behavior: Keep live provider evidence separate. Preserve the unsupported scene-import boundary and do not infer a scene capability from the inert reference library.
```

```mcel-use-case
id: document.use-case.edit-save-export
app: document
status: specified
type: roadmap-use-case
primary_object: Document
user_goal: Create, edit, save and export a native document.
acceptance: Use the registry-mounted Document Surface with revision-checked persistence, explicit proposal application and source preservation. EPUB export uses the validated current snapshot without mutating the draft or contacting external services; PDF content export retains its existing path.
```
