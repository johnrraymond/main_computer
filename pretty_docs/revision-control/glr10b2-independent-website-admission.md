# GLR10B2 — Independent website production admission

Revision Service remains the sole Git authority. GLR10B1 discovers repository ownership; discovery is not write permission. GLR10B2 admits explicitly configured independent website repositories for local preservation, without granting remote publication or deployment authority. GLR09 remains halted.

## Admission law

The existing host environment variable `MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS` remains the exact, platform-path-separated production allowlist. There is no additional registry or recursive path grant. The only new installation-descendant exception is an exact direct `runtime/websites/<site-id>` checkout, subject to all of the following:

- The website registration exists, is direct, and resolves to that exact directory.
- The shared GLR10B1 repository ownership resolver proves an independent supported Git boundary. The installation itself must have a proven Git boundary.
- The parent Git index and current revision do not own the website directory or its contents. The parent ignores the directory.
- The website's local `site.json` is a direct, bounded manifest, untracked in the index and current revision and excluded from the website repository. This preserves GLR10A installation metadata.
- The exact project is registered in the existing Revision Service registry and unlocked before an approved operation. New production website registrations start locked; existing registry restrictions are retained. Neither startup nor discovery auto-registers or unlocks a website.

An installation root and its separately admitted independent websites may coexist in the explicit list. Other overlapping production paths remain prohibited. No arbitrary installation descendants or isolated writable directory grants are introduced. Admission is rechecked at service construction and before operations; loss of boundary or exclusion evidence revokes mutation permission. Selected work still uses the existing exact digest, version, hooks, identity, index, content and recovery checks.

## Qualified scope

This tranche allows selected work and change-set preservation, precise work preservation, checkpoint and branch creation, and the existing explicitly confirmed repository-local identity setting. It does not allow production website worktree switching, historical file restoration, ignore-rule modification, other composition intents, remote fetch or publication, provisioning, or release creation. The underlying Revision Service may refuse incompatible Git configurations or content transformations; do not weaken these checks to force a commit. An independent website is not the trusted main-computer source checkout and does not inherit its origin or credential authority. GLR10B3 will address separately authorized remote publication. Existing main-checkout and isolated-repository policies are retained.

## Operator configuration (Windows, unified installation)

Apply GLR10B1 first. After applying GLR10B2, set the environment variable in the shell that will start the Viewport process:

```powershell
$env:MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS = "$env:USERPROFILE\MCGLUnified\main_computer\runtime\websites\great-library"
```

This explicit value overrides the existing default main-source checkout admission; only Great Library is granted production local preservation by this example. If other exact production projects are intentionally needed, include those existing approved paths in the same semicolon-separated list. Do not include an entire websites directory. A running server will not inherit environment changes made in a different shell; restart it through the normal launch workflow with the intended configuration. Register the exact Great Library directory in Revision Control, select it, and explicitly unlock it. No local production commit is automatically performed.

## Qualification

`tests/test_revision_service_website_production.py` exercises genuine disposable Git repositories, exact admission alongside the parent, scoped handoff, local metadata exclusion, selected commit isolation, invalid boundaries, revoked admission and remote/worktree refusals. It does not perform a commit or remote action in the real Great Library repository. Windows live integration remains a separate acceptance step.

GLR10B3 subsequently extends only exact, individually granted GitHub origin publication. The B2 local-admission and all other restrictions remain authoritative. See [Independent website origin publication](glr10b3-independent-origin-publication.md).
