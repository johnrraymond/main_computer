# WS09D9 — Runtime composition and publication closure

**Disposition (2026-12-09, operator local date): WS09D9 CLOSED within its admitted remote-prod scope. Web Studio replacement/cutover remains blocked pending the residual WS09 and WS10 gates.**

This is a documentation-only consolidation. Baseline: `main_computer_test-20261209-154943.zip`, overlaid with the applied WS09D9C, WS09D9D1 configuration-conformity, WS09D9D2, WS09D9E and WS09D9E1 archives. The earlier un-applied runtime-selection draft is excluded. Evidence below is the operator's console output, interpreted against the actual acceptance source in these archives. The report files and current checkout have not been independently retrieved; earlier historical witnesses are inherited from the repository documents. No new deployment, runtime test, mutation, cleanup or cutover is performed by this closure.

## Certification ledger

| Tranche | Disposition | Operator evidence |
| --- | --- | --- |
| WS09D9A | Foundation conserved; exercised by later composition acceptance | Declaration validation and private runtime contract; no separate A run claimed here |
| WS09D9B/B1 | PASS — isolated Docker composed publication | 14 passed, 108.44 s; `PASS_COMPOSED_PUBLICATION`; run `d5bd265b9ac84b67`; two publications |
| WS09D9C | PASS — isolated Docker topology | 13 passed, 310.25 s; `PASS_RUNTIME_TOPOLOGY`; run `b2d73b36b855470b`; five publications |
| WS09D9D1 | Complete — configuration conformity specification | SLH controller authority and Email placement pattern mapped; docs only |
| WS09D9D2 | PASS — configuration browser and backend contracts | 11 passed, 76.15 s; actual controls with simulated Coolify inventory in this suite |
| WS09D9E/E1 | PASS — actual browser-to-Coolify functional pathway | Original run verified revision 0; resumed same fixture at revision 1; 3 passed, 960.57 s; `PASS_UI_COOLIFY_PUBLICATION` |

D3 (additional standalone browser configuration acceptance) was consolidated into E for the functional pathway. E demonstrates successful configuration and live publication, not every D1/D2 proposed negative UI edge case. Do not invent a separate D3 pass or rerun duplicate backend tests absent a demonstrated need. The original WS09E revision/AI tranche is distinct from WS09D9E.

## Live publication evidence

Site: `ws09d9e-c5b552d48d604ca4`.

Coolify resource UUID: `ficc3agazqf2jdbe0uvdweqo` (unchanged across every verified revision).

| Revision | Selected application runtimes | Verified receipt ID |
| --- | --- | --- |
| 0 | FastAPI | `06fed40802db4141b1f5dc022e23fb4c` |
| 1 | FastAPI, Express, worker | `decd82e125354b49a60d209cde2fe25e` |
| 2 | Express, worker | `3d2516d83e304ca282c51f2f0c19e1fd` |
| 3 | Express | `19aee32f8ae945bda3738c90e53964d5` |
| 4 | None (static frontend with managed CMS retained) | `4c36866ad25b4cedb23341c2e03c848e` |

Report locations (operator checkout, not embedded in this patch):

- `runtime/reports/web-studio/WS09D9B/d5bd265b9ac84b67/report.json`; `runtime/reports/web-studio/WS09D9B1-runtime-publication.xml`
- `runtime/reports/web-studio/WS09D9C/b2d73b36b855470b/report.json`; `runtime/reports/web-studio/WS09D9C-runtime-topology.xml`
- `runtime/reports/web-studio/WS09D9D2-configuration-ui.xml`
- `runtime/reports/web-studio/WS09D9E/c5b552d48d604ca4/report.json`; `runtime/reports/web-studio/WS09D9E-ui-coolify.xml` (initial failure); `runtime/reports/web-studio/WS09D9E1-ui-coolify.xml` (successful continuation)

The initial E failure was a disabled runtime-save control after the semantic observation freshness window expired. A fresh session returned consistent source/runtime revisions and an enabled button. E1 reproduces expiry offline, uses the existing Inspect runtime action, and admits continuation only at a verified checkpoint. The actual continuation reverified revision 0 and preserved the existing resource. No change to semantic freshness law or production publication logic was needed. Asynchronous publication was reconciled by observation, not write replay. The final success marker is emitted only after the test verifies the owned workload stopped with storage retained; this is test-source-backed evidence, not an independent inventory of retained storage. Do not delete or rerun the fixture as part of documentation closure.

## What the pass establishes

- Real semantic browser controls → actual website route handlers → canonical saved-revision publisher → existing Mother-registered Coolify API authority → verified HTTPS release. Site placement is independent of SLH and Email; credentials remain with Mother. No SSH or alternate deployment mechanism.
- Both API runtimes serve fixture health and echo requests; FastAPI parameterized routing and worker completion are tested. Removing a runtime withdraws its fixture routes. Selected private runtime source and designated undeclared routes are not public.
- The same site, domain, placement, owner, resource, CMS component identity and managed CMS/volume declaration digest survive all five releases. The same published Directus/SQLite post ID and body survive; draft remains private. The worker's readiness is tied to fixture execution, not generalized job semantics.
- Live component observations permit retired records only in explicitly stopped/exited/dead states and require current services to run. The isolated Docker C gate separately inspects container inventory and external PostgreSQL/Directus identities and content. These are different environments and evidence classes.

## Explicit certification boundaries

- The browser test uses the real generated UI and an in-process fetch-to-handler bridge. It does not certify the authenticated hosted Main Computer parent shell or its session/HTTP dispatch. That belongs to the existing WS09F gate.
- Real Coolify verification is API-only, with independent public HTTPS observations. No direct host container inventory, physical volume identity or remote upload-byte persistence is claimed. C's physical inventory is isolated Docker evidence, not a substitute for host access. Do not introduce SSH or broaden authority to prove it.
- Local/dev *composed* publication remains blocked by design. Earlier local/dev CMS and static publication witnesses are distinct. Legacy composed adoption, arbitrary dependency/build specifications, arbitrary runtime instances, independent per-runtime lifecycle, WebSocket/streaming, durable job scheduling, and hostile-code sandboxing are not certified. Capability flags are declarations, not blanket execution of authentication, database, forms or webhooks. The live fixture is managed Directus/SQLite, not every CMS topology or storage recovery case.
- No destructive storage reset, incumbent retirement, external writer exclusion, full revision parity, or live model qualification is inferred. Existing source-only restrictions are not silently promoted to parity. See the [residual requirements ledger](ws09-residual-requirements.md).

The closure is complete for the agreed runtime composition and live remote publication tranche. Do not schedule a redundant composition harness or speculative deployment redesign. Continue the original migration only where the residual ledger identifies an actual unmet requirement or missing witness.
