# WS09D9C — Runtime topology changes

WS09D9B certified fixed-topology composed publication through an isolated Docker destination. WS09D9C admits additions and removals through the same canonical planner, confirmation, publisher, receipt and reconciliation authority. No new deployment transport, runtime engine, gateway, credential source, storage owner or application UI is introduced.

## Transition law

- The saved `builder.json` composition remains the only declaration authority. Each route belongs to a selected runtime. Reject invalid or conflicting declarations before save. Removing a runtime removes its declared routes from the executable gateway; removing the last runtime returns to the static website execution path. Blog and other website-owned routes retain their existing behavior.
- The plan exposes `runtime_topology` when the active set changes or historical retired services remain relevant. It binds sorted `before`, `after` and `retired` service names to the previous verified receipt and saved Compose digest. The previous active set is derived from that receipt; the retired set is derived only from previously verified runtime identities. The plan and confirmation must agree on the target, source and prior transition evidence. No unverified or unresolved deployment authorizes a subsequent transition.
- Inspect the incumbent using its previously verified topology, not the desired topology. Require the same owner, resource, controller origin, placement and exact prior Compose digest before mutation. Retain existing HTTPS verification of the prior release. Update the same resource through the canonical PATCH and restart requests; no delete/recreate, destructive storage reset or additional deployment transport.
- Compose may replace only the prior admitted runtime set. Preserve the exact managed CMS service declaration (including credential environment) and named volumes; an independent existing CMS remains external to the website Compose project. Foreign services, operator-modified Compose, storage changes and legacy adoption with composed runtimes remain refused.
- Verification requires the new saved Compose digest and public release witness, including all selected runtime readiness witnesses. Component inventory must contain exactly one active web identity and every admitted service. Known retired runtime records may remain only if private and explicitly exited, stopped or dead. Unknown state, continued execution, public route, duplicate identity, never-admitted service or missing active component refuses verification. An uncertain result requires observation-only reconciliation; no automatic repeated PATCH or restart.
- The controller is still the authority for its runtime status. Local Docker tests independently inspect all project containers, including stopped orphans. Actual Coolify orphan removal and its inventory/status semantics are not certified until the live UI-to-Coolify gate (now WS09D9E). No production SSH, direct Docker access, or guessed API cleanup endpoint is introduced. Local/dev composition and legacy adoption remain outside this tranche.

## Acceptance

| Revision | FastAPI | Express | Worker |
| --- | --- | --- | --- |
| Initial | Yes | No | No |
| Add runtimes | Yes | Yes | Yes |
| Remove FastAPI | No | Yes | Yes |
| Remove worker | No | Yes | No |
| Return to static | No | No | No |

Offline tests exercise the full sequence, re-admission, single owner/resource, prior-receipt binding, stale plans, invalid retained routes, component inventory, exact managed CMS configuration preservation, and reconciliation without writes. The opt-in Docker fixture reuses the independently owned PostgreSQL/Directus and HTTPS witness from WS09D7D, executing the canonical delivered Compose commands in a separate disposable website project. Only the test transport adds a private fixture CA and joins the website to the external fixture network. The mock controller uses Docker Compose `up --remove-orphans` to exercise the required lifecycle semantics, not to claim that a real Coolify restart already supplies them. There are no public host ports or real controller calls. Image/dependency downloads may occur.

At every revision, check exact active container identities (no removed or stopped orphan containers), nonce-bearing HTTP and worker execution, removed routes returning 404, private source refusal, public website and Blog readiness, existing CMS published/draft/upload data, and unchanged backend container, volume, database-system and schema identities. Cleanup is scoped to disposable fixture projects. Reports contain identity/hash evidence, not CMS credentials. The operator ran the isolated Docker gate on 2026-12-09: `WS09D9C PASS_RUNTIME_TOPOLOGY`, 13 passed in 310.25 seconds, report `runtime/reports/web-studio/WS09D9C/b2d73b36b855470b/report.json`. Live Coolify remains pending. The remaining sequence is [configuration conformity](ws09d9d1-configuration-conformity.md) (WS09D9D1), [runtime and Mother placement UI](ws09d9d2-configuration-ui.md) (WS09D9D2), expanded browser acceptance (WS09D9D3), then the actual UI-to-Coolify publication gate (WS09D9E).

```powershell
$env:MCEL_WS09D9C_DOCKER = "1"
python -m pytest -q -s --confcutdir=tests tests/test_mcel_web_studio_ws09d9c.py --junitxml=runtime/reports/web-studio/WS09D9C-runtime-topology.xml
```

Report: `runtime/reports/web-studio/WS09D9C/<run>/report.json`. Success marker: `PASS_RUNTIME_TOPOLOGY`.
