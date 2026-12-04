# REVCTRL-02A3 — HTTP transport binding

Normative addendum to previous ledgers: all relative methods use `/api/revision` (singular). Earlier PUT/PATCH/DELETE and streaming shorthand are logical methods only. Initial transport is authenticated GET and POST; no HTTP method override, arbitrary action/command endpoint or dual alias.

| Semantic method | Physical HTTP method/path (relative to `/api/revision`) |
|---|---|
| Discovery | GET (exact root) |
| Read repository/project/group/history/plan/operation | GET resource path; bounded query/cursor |
| Create or initiate named resource | POST collection or typed subresource |
| Replace identity (S012) | POST repositories/{r}/identity/set |
| Replace exclusions (S021) | POST repositories/{r}/exclusions/rules/set |
| Replace security policy (S025) | POST repositories/{r}/security/policy/set |
| Update security rule (S026) | POST repositories/{r}/security/policy/update-rule |
| Delete shim (S052) | POST advanced/shims/{id}/delete |
| Ordain/unordain (S053/S054) | POST advanced/shims/{id}/ordination/set (explicit boolean) |
| Set remote (S069/S071) | POST repositories/{r}/remotes/{name}/set |
| Group membership (S082) | POST groups/{id}/members/set |
| Group policies (S084/S085) | POST groups/{id}/policy/set (independent commit and push fields) |
| Other future replacement/deletion methods | Explicit typed POST subresource, registered in matrix before exposure |
| Operation events (S018/S034 and other event readers) | GET operations/{o}/events?after_seq=...&limit=...; bounded JSON page, not SSE initially |
| Plan execution | POST plans/{p}/execute (typed server-stored plan only); resource-specific execution paths must resolve the same authority, not duplicate execution |

All updates include expected state/policy version; consequential operations require plan approval and idempotency. Return durable operation ID promptly after acceptance (202), GET status and ordered events; terminal outcome is verified receipt. Cursor includes stable sequence and scope; reconnect never starts operation. For response sizing, bound page count and bytes strictly below gateway limit, not just item count. Large diff/artifact retrieval uses separately authorized bounded pages/chunks with digest and expiry; do not route large files through a new unauthenticated port. No timeout means cancellation of committed work: a transport error can mean unknown outcome, so read by idempotency key/operation before retry. Implement authenticated operation lookup by idempotency key (scope-bound) and test race/restart. Do not allow long Git subprocesses to occupy HTTP request lifecycle. User may explicitly cancel at safe boundaries; commit or remote side effects already made are reported truthfully.

Canonical path matcher: exact `/api/revision` or `/api/revision/` followed by nonempty validated segments; reject trailing slash, empty segment, backslash, dot segments, encoded slash/backslash/dot traversal and ambiguous decoding. Query separately parsed once, never used in routing or authority decisions; reject unknown/duplicate fields when contract requires. A prefix match must be slash-delimited. Unknown revision paths return API JSON 404, unsupported verbs 405 where transport permits, not fall through. Existing unrelated paths unchanged. Root discovery advertises only implemented capability versions; an unshipped method cannot return success.

The prior resource-specific API ledger remains the coverage baseline. The semantic intent API is the ordinary consumer interface; typed resource endpoints and intent handlers both call one plan/execution authority. No client receives raw argv as an execution capability. All Git primitives are internal unless explicitly exposed as a scoped read or named semantic contract.
