# REVCTRL-MAIN01 — User source checkout and lock lifecycle

The source repository is the ordinary independent Git checkout at `Path.home() / "main_computer"`, not an installed executable's working directory. The Viewport registry and Gitea lifecycle continue to use the actual installation root. The source checkout is enrolled on startup and pinned in the repository list. No repository is created, Git metadata is not rewritten, and existing project identity and lock state are preserved.

## Authority

The exact direct user checkout is admitted for local production preservation by default. An explicit `MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS` value overrides that default, including an empty value. No recursive home-directory permission is granted. The directory and `.git` must be direct, not symlinked/reparse points, and must not overlap the separate installation. Git repository proof and existing operation gates still apply. New registration starts locked; select it even while locked, then explicitly unlock in the Current repository section. Lock/unlock use the same versioned registry operations, confirmation, and durable registry state as before. A startup or selection never unlocks or pushes. Re-observe both registry row and workspace after lock/unlock.

Both the running installation and the designated source checkout retain the preservation/publication-only worktree protection when production-admitted. Existing restrictions on special metadata, hooks, identity, content conversion, security scanning, plan approval, remote identity and fast-forward publication are not bypassed.

## Navigation

The shared MCEL row handler excludes interactive descendants of the row, not enclosing disclosure/layout elements. Native row selection continues to commit the canonical project address, reset departed state and observe the chosen repository. A refused selection surfaces the receipt in the application status. No separate click navigation authority is introduced. Current repository lock controls are common across views rather than buried in repository management.

## Publication

Local scope and unlocking do not imply authorization for a remote. The existing Remote view binds a server-allowlisted named target, and production publication continues to require the exact existing private Gitea repository, numeric repository identity, configured credential and approved alias. Direct production HTTPS and ungoverned Gitea mirror fanout are not newly enabled. No destination is inferred from an untrusted or absent Git configuration.

Run `python -m tools.revision_main_checkout_preflight` from the user checkout to obtain the actual origin/pushurl descriptors (without userinfo or query strings), local Git compatibility, local commit identity presence, lock state and configured publication aliases/pins. The report is written under `runtime/reports/revision-control`. This does not contact a remote, modify Git, unlock, or publish. Use `--installation-root` for the actual running Viewport directory when it differs from the user checkout. Existing `tools.revision_gitea_probe` can separately verify an explicitly configured Gitea target. Live production push remains an independent acceptance gate.

## Acceptance

`tests/test_revision_control_main_checkout.py` exercises exact per-user scope distinct from installation, preservation blocked while locked, actual selected-file commit after unlocking, durable relock, denied unrelated checkout and denied unpinned publication. The rendered application test clicks the real locked repository row under a disclosure and performs confirmed unlock/relock via the controls; it uses a fixture API bridge, not live Viewport ingress. Main registration and existing navigation/production target regressions remain applicable.
