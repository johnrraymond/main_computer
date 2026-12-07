# WS04 — Isolated website preview

Status: implementation candidate. WS03 and WS03A accepted in the operator environment. WS04 does not certify WB-A14 or WB-A15 until the live browser security gate succeeds and the remaining limitations are addressed. No incumbent frontend or existing website is changed.

## Authority and execution

The canonical `open-preview`, `resize-preview` and `close-preview` intents are read-only project-reader operations. Preview observes the selected site and its last observed content revision. Draft mode captures unsaved HTML, CSS and JS, including the current serialized visual design when it is active. Saved mode captures saved artifacts without applying local changes. Neither mode invokes save, publish, Git, runtime generation, deployment, CMS or a backend execution API. Builder JSON is not executed; unsaved builder configuration does not regenerate runtime.js. The current saved page runtime is served as a static file. Published/local/dev visits remain WS06 obligations, not simulated by WS04.

A preview session consists of an immutable in-memory file map with a content digest, a 192-bit random host capability, a 15-minute expiry and an exact website/repository/revision binding. The shared project lock covers capture; the existing observed revision is checked before and after capture. This is not a transaction over other noncooperating filesystem writers. The service is loopback-only, with at most six active snapshots, 1,000 files and 32 MiB per snapshot. It has no runtime filesystem route, mutation route, proxy or upstream fetch. A session is revoked on close, replacement, resource transition or app disposal; TTL limits abandoned sessions. The listener remains process-owned. Preview release is best effort at browser teardown.

`http://<random-token>.localhost:<ephemeral-port>/` is a dedicated website execution origin. Root-relative and ordinary relative URLs can resolve against the snapshot. The static map admits index.html, style.css, script.js, runtime.js, favicon.ico and recognized public resource extensions under assets/, blog/, src/, and data/public/. It excludes manifest, builder JSON, hidden metadata, database files, dist, recognized private/credential names and linked files. Extension/name rules are not content-based secret detection: admitted directories must contain public website artifacts, not private data. Unsupported resources return failure, not fixture content. No production Directus, SQLite, API or form execution is provided. Dynamic routes and server-side rendering are not simulated. Actual localhost resolution, local-network browser permissions and deployment topology must be verified. The current transport supports a browser on the same machine as the Main Computer process; remote browser support is not implemented.

A trusted separate-origin wrapper admits only the snapshot origin as its frame source. The inner authored iframe has `sandbox="allow-scripts"` without same-origin, forms, popups or top-level navigation. Response CSP adds opaque sandboxing, resource allowlists, form denial, no workers, no nested frames, no external connections, no base substitution. The trusted embedded wrapper alone has same-origin permission to operate its static origin and expiry polling. Credentialless is requested; it is not a cross-browser guarantee. Separate-window preview opens the trusted wrapper, not raw authored HTML, with no opener. A release invalidates resource requests and the wrapper removes its iframe on the next poll. Browser diagnostics from authored code are advisory, not proof of execution; messages cannot invoke intents. Browser load events are explicitly labeled as unverified, not a runtime-success receipt.

Browser CSP and sandbox are not a general network-egress sandbox. Self-navigation, browser-specific behavior, resource side channels and hostile inputs need negative acceptance; do not certify complete network isolation from policy text alone. If a browser permits external document self-navigation, the gate fails. Dedicated browser-process/network isolation or further application request admission may be needed before untrusted active content is admitted. Never treat this candidate as a safe untrusted-code execution service.

## Acceptance ledger

| Gate | Evidence required | Candidate status |
| --- | --- | --- |
| WS04-A01–A03 | Unsaved HTML, CSS, JS execute | Live integration pending; narrow opaque-script browser witness passes |
| WS04-A04–A05 | Local assets and navigation | Static HTTP contract passes; integrated browser pending |
| WS04-A06 | Actual viewport responsive CSS | Live browser pending |
| WS04-A07–A09 | Parent authority, intents, privileged requests denied | Opaque parent and CSP fetch witness passes; live navigation/forms/intent security pending |
| WS04-A10 | Other projects and private files unreachable | Static HTTP contract passes; integrated browser pending |
| WS04-A11–A12 | No save, publish or deploy | Read-only route and disposable source regression; full operational acceptance pending |
| WS04-A13–A14 | New snapshot, no stale site content | Snapshot and revocation contract passes; browser transitions pending |
| WS04-A15 | Separate-window isolation | Wrapper contract; browser gate pending |
| WS04-A16 | Disposal/revocation | HTTP revocation passes; integrated lifecycle pending |
| WS04-A17 | Runtime errors accurately reported | Advisory diagnostic mechanism implemented; comprehensive error capture not certified |
| WS04-A18 | MCEL theme independent of website styling | Separate origin architecture; theme lifecycle acceptance pending |

Run `tests/test_mcel_web_studio_ws04.py` with ordinary acceptance for static HTTP and narrow browser boundary witnesses. Set `MCEL_WS04_LIVE_PREVIEW=1` and select `-k browser_live_preview` to exercise the integrated actual browser transport. The latter intercepts the MCEL host and project API transport while invoking the real project handlers and actual loopback preview server; this is not full production shell/HTTP acceptance. Failure diagnostics go under runtime/reports/web-studio/WS04-diagnostics/. Do not substitute mocked success or browser route fulfillment for this gate. Use disposable sites only. Previously accepted WS03A actual GrapesJS remains unchanged. Full asset parity, bidirectional shared writers, crash atomicity, live shell routing and remaining WS04 security gates are still open.
