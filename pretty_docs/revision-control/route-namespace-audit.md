# REVCTRL-02A3 — API namespace and authority audit

Baseline: `main_computer_test-20261203-160141(1).zip`, source tree `main_computer_test/`. Static audit, not live route certification. Previous documentation patches were opened as the requirements baseline. No application or API is installed by this patch.

## Binding decision

Logical domain `/revision`; **only physical HTTP API mount `/api/revision` and `/api/revision/<resource>` (singular)**. Reserve exact root for authenticated discovery, and exact slash-delimited descendants. Standalone application candidate `/applications/revision-control`; it is not an API path. No `/revision/*` alias, `/api/revisions/*` alias, `/revision-control` redirect, legacy Git alias or public listener. Existing route names and state remain intact.

| Existing surface | Evidence | Disposition |
|---|---|---|
| GET `/revision`, `/revisions`, `/revision-control` | `viewport_route_dispatch.py:2290-2293`, `viewport_pages.py` loads `revision.html` | System-snapshot HTML; preserve all three. |
| GET `/api/revisions/status` | dispatcher 2498 | Preserve plural snapshot API. |
| POST `/api/revisions/snapshot`, `/diff`, `/restore`, `/restore-system` | dispatcher 3185-3196; `viewport_routes_revision.py` | Preserve existing snapshot and passcode rules; never remap. |
| GET/POST `/api/applications/git/*` | dispatcher 2486-2491, 2890-3006 | 2 GET + 39 POST legacy routes; frozen, separate. |
| POST `/api/applications/websites/site/git` | dispatcher 2753; `viewport_routes_applications.py:1421+`, 1540+ | Website Builder independently runs Git, including restore and commit; preserve route; migrate shared writer authority later. |
| `/api/applications/onlyoffice/*` | dispatcher and `viewport_routes_onlyoffice.py`; `hardened_ingress.py:DOC_ROUTES` | Save fences, signed file/callback, content persistence are editor-owned; never reuse callback exemption for revision API. |
| `/api/control-panel/*` | dispatcher 535-536, 1480 | Gitea status currently reads incumbent GitToolsService; later migrate dependency; no duplicate Gitea daemon. |
| `/applications/*`, `/apps/*`, `/app/*` | `viewport_state.py:209+`, `_application_route_target` | Application routing uses explicit names, currently no revision-control entry; native UI registration later, in coordination with navigation campaign. Do not add aliases by default. |
| `/api/auth/bootstrap/*`, `/auth/*`, `/api/heartbeat/*` | `auth_bootstrap.py:1134+`, 1256+, 1337+ | Gateway-owned auth routes and heartbeat routing; never intercept. |
| `main_computer/revision.py:RevisionControl`, `server.revisions`, `<debug_root>/revision_control/` | `viewport_server.py:130-135`, `revision.py:12+` | Existing snapshot class/storage. New package candidate `main_computer/revision_service/`, handler `viewport_routes_revision_service.py`, server attribute `revision_service`, new private durable store candidate `runtime/revision-service/` subject to installation-root/ACL review; never reuse the old class, mixin, attribute or snapshot directory. Exclude new store from its own managed changes and system-snapshot restore where necessary, with explicit owner review. |

## Static dispatch evidence

Scanned 522 Python files under `main_computer` for literal singular `/api/revision` paths, `/revision/` descendants and `/applications/revision-control` paths: no matches for those expressions. This is a lexical check (not proof against composed strings, runtime registrations, outside services or newer code). Dispatcher AST found 105 GET and 189 POST distinct slash-leading string literals (includes non-route strings, not an endpoint count); Git counts are 2/39. Existing prefix predicates below do not encompass the proposed singular mount. Application target is explicitly allowlisted. The gateway forwards nonreserved authenticated paths to the registered installation viewport; it is not a wildcard authorization to write.

- `dispatch_get` L1975: `route_path.startswith('/api/local/authenticator/')`
- `dispatch_get` L2234: `route_path.startswith('/applications/vendor/')`
- `dispatch_get` L2322: `route_path.startswith('/api/executor/artifacts/')`
- `dispatch_get` L2440: `urlsplit(self.path).path.startswith('/api/applications/chat-console/attachments/')`
- `dispatch_get` L2098: `route_path.startswith('/applications/browser/')`
- `dispatch_get` L2229: `route_path.startswith('/applications/mcel-packages/')`
- `dispatch_get` L2309: `route_path.startswith('/api/sites/')`
- `dispatch_get` L2088: `route_path.startswith('/applications/')`
- `dispatch_post` L2582: `route_path.startswith('/api/local/authenticator/')`
- `dispatch_post` L3131: `self.path.startswith('/api/applications/game/tactical-ai/')`
- `dispatch_post` L3134: `self.path.startswith('/api/applications/game-editor/')`
- `dispatch_post` L2762: `route_path.startswith('/api/sites/')`
- `dispatch_post` L2765: `route_path.startswith('/api/sites/')`

## Gateway and routing constraints

`auth_bootstrap.py:_page_navigation` classifies `/api/` as API rather than browser page; `_proxy` checks session, registered lane, origin for writes, body bounds and issues fresh body/path/method/host-bound assertion in hardened mode. It forwards original path to loopback viewport (heartbeat special case). `hardened_ingress.py:admit` runs before `dispatch_get/post`; only public health and two signed ONLYOFFICE capability paths are exempt. `auth_bootstrap_service_deployment.py:RegisteredHandler` frames only authorized application HTML. Do not widen exceptions, route around ingress, accept raw local unauthenticated writes or introduce a second server. Non-hardened legacy ingress is opt-in bypass in baseline; new revision routes must fail closed absent verified actor/authorized service capability, even if legacy mode allows other routes. Identity, scope and operation authorization remain service obligations after transport admission.

Both gateway and viewport implement only GET/POST. `_proxy` buffers upstream responses (2,000,000 bytes for API) and uses finite 60s hardened upstream timeout. Existing legacy streams do not establish that an unbounded stream works through this gateway. Use bounded polling of persisted operation events and paginated evidence; no gateway enlargement or verb expansion in initial tranche. Body cap is not entitlement to upload arbitrary files. See `transport-contract.md`.

## Mandatory runtime gate before declaring namespace certified

N01 source route inventory on actual target commit (including installed lane config, dynamic routes, gateway rules and application route manifests); fail if another owner claims root or descendants. N02 authenticated GET `/api/revision` returns revision-service JSON identity, not HTML or snapshot content. N03 unknown descendant returns structured 404, no fallthrough; sibling `/api/revisions/status` retains its own identity and snapshot pages retain HTML. N04 exact boundary rejects `/api/revisionary`, encoded separators, dot segments, repeated separators and unexpected trailing slash according to documented canonical rule; no alias/rewrite into snapshot/legacy. N05 no session/direct backend/forged assertion/replay/wrong Host/wrong origin/revoked session all denied; no effects. N06 explicit GET read/no mutation, POST typed commands; unsupported verbs denied; gateway responses remain JSON and bounded. N07 prove actual legacy Git and Website Builder routes still select their old handlers using disposable fixture or read-only probes, no production mutation. N08 all registered installation lanes resolve to their own roots; wrong lane repository ID refused. N09 shared writer audit and write exclusion; isolated disposable repositories and remote namespace only until handover. N10 MCEL root, deep URL and embedded scope acceptance deferred to UI tranche; keep snapshots and existing navigation untouched. N11 verify no new state leakage into snapshot/restore, Git changes, exports or logs; test cleanup with disposable roots. N12 bounded job retrieval and recovery across gateway timeout/restart; no duplicate mutation on retry.

No runtime route, ingress, Gitea or mutation tests performed here. Baseline is older than the user's current working tree; rerun N01 before registering any route. No production cutover authorized.
