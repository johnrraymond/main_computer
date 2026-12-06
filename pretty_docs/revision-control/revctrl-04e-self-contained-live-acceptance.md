# REVCTRL-04E — Self-contained Gitea live acceptance

The existing development-only HTTPS acceptance command now includes a real Gitea publication gate when fixture writes are explicitly approved. No operator-managed target JSON, additional global remote write target, manual Gitea repository, installer configuration, or per-run service restart is needed. The prior configured isolated fixture root and running group scheduler remain prerequisites. The read-only default is unchanged; `--local-only` explicitly requests only scheduler certification. An explicitly configured `--gitea-target` is still accepted for compatibility but is no longer needed.

## Execution and authority

The harness verifies the actual development source/runtime roots, signed HTTPS admission, native route, scheduler PID, and incumbent Gitea health. An authenticated read-only Gitea identity preflight uses the server's existing credential authority before creating fixture files. No credential is returned, minted, reset, guessed or copied into a fixture. If the existing account lacks authenticated repository access, the harness fails before provisioning with the actual refusal. The script does not modify the managed debug installation.

For each approved run the harness generates a fresh `revctrl-fixture-<12 lowercase hex>` local repository and document/group. A typed POST reserves a one-use, 15-minute server-side grant for the exact newly registered empty repository directly below an approved isolated write root. The server derives the remote name, alias, owner (`local`) and URL itself. It refuses any production or managed installation scope, existing binding, nonempty local repository, configured target collision or existing remote repository. The reservation is committed before any remote request. A lost creation response is never automatically retried. Provisioning uses the incumbent Gitea client, verifies a new empty private repository and numeric account/repository identities, and installs only a project-specific binding. There is no global target-list mutation. Reserved aliases cannot be manually bound to other projects or resolved via the ordinary operator target list.

The existing group scheduler and remote executor still own the exact saved bytes, commit, immutable plan, outgoing-history scan, journaled worker, exact CAS ref publication and verification. The grant authorizes only initial publication of `main`; remote tags, releases, provisioning through ordinary intents, fetch and publication to a nonempty fixture are denied. The executor checks the project-bound grant and remote account/repository identities, records the gated child PID durably and serializes final release with revocation. Expiration or revocation prevents an unreleased child from receiving the release byte. A child already released before revocation may finish; ambiguous effects are not blindly replayed.

The harness verifies the saved history digest, local commit, durable publication receipt, remote branch readback and private numeric repository identity. On success or exception it attempts revocation of the fixture grant and pauses its fixture group, and retains cleanup evidence in `runtime/reports/revision-control/REVCTRL-04-live.json`. A cleanup failure is not reported as full success. The grant also expires automatically if the client dies or loses connectivity. A previously released operation may require explicit investigation; the report identifies active operation presence. The private remote repository, local repository, document, paused group and ledger are retained for reproducibility rather than deleted (including on a failed or uncertain remote outcome). No incumbent repository or existing target authorization is changed.

## Apply and certify

From the development checkout:

```powershell
python new_patch.py "$env:USERPROFILE\Downloads\revision_control_REVCTRL04E_self_contained_gitea_acceptance.zip"
python -m tools.revision_control_04e_mount --check
python -m tools.revision_control_04e_mount
python -m pytest -q --confcutdir=tests tests/test_revision_control_revctrl04e.py tests/test_revision_control_revctrl04d.py tests/test_revision_control_revctrl04c.py tests/test_revision_control_revctrl04b.py --junitxml=runtime/reports/revision-control/REVCTRL-04E.xml
```

Restart the development CLI once to load the new routes and executor checks. With the already configured fixture root and scheduler:

```powershell
.\start -cli
# Detach from CLI, then:
python -m tools.revision_control_live_acceptance --fixture-root "$env:USERPROFILE\revision-fixtures" --confirm-fixture-writes
```

Full success requires `scheduler_editor_group`, `live_gitea_publication`, `fixture_cleanup` and session revocation to pass. Local regression uses actual Git smart HTTP transport and a local REST protocol fixture, not a live incumbent Gitea server. Live Windows certification remains required. If credentials are missing or insufficient, the authenticated preflight returns the existing authority's refusal instead of modifying the incumbent account. No production authorization or legacy retirement flags are changed by this patch.
