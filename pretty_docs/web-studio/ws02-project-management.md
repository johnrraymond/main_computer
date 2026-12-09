# WS02 — Project management implementation and open gates

WS02 adds an independently authored MCEL workspace and a bounded project transport at `/api/applications/web-studio/projects`. It delegates to existing project manifest, local-platform registration and archive/save functions. The inventory does not create default sites as a side effect. Canonical navigation uses the shared MCEL workspace-address law with a validated `site` query. The incumbent application, launcher, and existing website artifacts are unchanged by patch installation.

| Operation | Contract |
| --- | --- |
| List | GET base; read-only inventory, no automatic seeding |
| Open | GET `/open?site=<id>`; exact canonical site and source observation |
| Create | POST `/create`; exact requested id and name; authority may allocate a unique id; return actual allocated id |
| Save | POST `/save`; site_id, revision, file, body; one admitted source field; conflict is HTTP 409 |
| Archive | POST `/archive`; site_id, revision, confirm=true; protected hub-site refused |

The revision hashes site identity and presence/content of site.json, index.html, style.css, script.js, builder.json and generated runtime.js. A shared in-process reentrant lock serializes project operations, including existing legacy project callers. Web Studio refuses stale observations before writing; two simultaneous guarded writes using the same changed revision cannot both succeed. The established save authority may normalize HTML and builder JSON and regenerate managed assets; the browser adopts actual returned source when no newer draft intervened. No deployment, Git mutation, CMS installation or AI edit is implied by a save.

## Acceptance status

The isolated Chromium workflow exercises the compiled host and real Python project handlers against disposable storage via an intercepted fetch transport. It is not an authenticated live HTTP or shell-navigation witness. Legacy Website Builder remains operational. WS02 does **not** establish full two-way stale-write protection: tokenless incumbent writes and independent AI/CMS/filesystem writers can still race or overwrite; multiple server processes are not covered by the process-local lock. The original WS00 acceptance requirements are not weakened. Full coexistence requires a later shared-writer convergence decision (including the incumbent write contract), before the associated gate can pass. Underlying save/creation/archive multi-file failure atomicity is not certified by this tranche.

WS03 will supply the specialized visual/source editor, WS04 preview, and WS05 manifest/runtime configuration. Generated runtime is inspect-only here. No native application is removed.
