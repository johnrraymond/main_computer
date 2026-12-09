# REVCTRL-MAIN02A — configured remotes and origin publication preflight

## Authority and scope

Revision Control owns remote discovery and preflight. Its existing authenticated
`/api/revision` dispatcher exposes the two operations below. The Terminal and
legacy Git Tools applications are not dependencies. MAIN02A grants no actual
push authority, does not change remotes, does not create commits or provision a
Gitea repository, and does not alter upstream tracking. The existing journaled
publication executor and its security policy are unchanged.

### GET /api/revision/repositories/{project_id}/remotes

Read the registered repository's actual attached/detached/unborn HEAD, named
fetch and effective push URLs (redacted descriptors only), branch tracking,
project version/lock, and eligibility for the new preflight. No network call.
The exact admitted user checkout also reports effective author/committer
identity using normal Git configuration. The current commit executor still
requires a repository-local name and email, reported separately; discovering
a global identity does not relax that requirement.

Other registered projects remain under isolated Git configuration; they do
not gain access to the user's global credential helpers. A locked checkout
remains inspectable. Gitea remotes are inventoried, not provisioned or tested.

### POST /api/revision/repositories/{project_id}/publication-preflight

Request fields (no others accepted):

```json
{
  "remote": "origin",
  "expected_version": 1,
  "branch": "main",
  "revision": "<exact observed HEAD oid>",
  "destination": "github.com/johnrraymond/main_computer"
}
```

Use the exact registered Main Computer checkout, its existing configured HTTPS
GitHub origin, one effective push URL, the observed registry version and current
attached HEAD. Refuse a changed destination, arbitrary URL, embedded credentials,
multiple push destinations, destination rewrites, custom origin transport,
archived project, or stale HEAD/version. The browser never supplies a token.
A locked project may run a read-only preflight; it cannot thereby acquire
modification authority.

The service invokes Git directly with its normal system/global credential
configuration (including Git Credential Manager on Windows), no terminal
prompts, HTTPS-only transport, bounded time and output, explicit committed OID
and branch, and `--dry-run`. The pre-push hook is not executed for this diagnostic.
No `-u`, forced push, tag publication or submodule push. No raw Git output is
returned. Credential helpers may perform their usual credential cache/refresh
operations. The registry version, HEAD and destination are rechecked on return.
A successful result is `PASS_ORIGIN_PUSH_DRY_RUN`; a nonzero Git result is
`ORIGIN_PUSH_DRY_RUN_REFUSED`. This is evidence of dry-run access, not proof that
branch protection, server hooks or a real push will accept the revision.

The actual outgoing-history security scan, explicit approval, journaled push,
remote readback, and receipt remain required in MAIN02B. MAIN02C adds the
independent Gitea destination. No existing publication restrictions are removed.

## Acceptance

Run `tests/test_revision_control_main02a.py`. The fixture uses real local Git
commands and the production dispatcher; only the outbound GitHub exchange is
simulated. After applying the patch and restarting Viewport, exercise both
routes through authenticated same-origin browser requests to certify actual
credential availability. No live push is part of this acceptance.
