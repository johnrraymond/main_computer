# REVCTRL-04F — Incumbent Gitea fixture authentication

The 04E Windows suite passed, but live acceptance refused before contacting Gitea for authenticated identity: `CREDENTIAL_REQUIRED`. The existing Git Tools account resolver uses the shared GiteaLifecycle default when no password override is configured; the ordinary Revision Control resolver deliberately excluded it. This change reuses that incumbent credential for the already guarded development acceptance workflow only. It does not prove the live account still uses the default.

Credential precedence is existing configured token, existing configured non-default password, then the shared legacy default only for the isolated live fixture. Explicit credential refusal never triggers a second credential attempt. The incumbent loopback origin is resolved from existing server configuration; proxy and redirect refusal remain intact. API identity must still identify the local account; private fixture identity, scope, expiry, exact ref publication, scan, readback and revocation remain mandatory. The fallback applies to the fixture preflight, provision, resolve and identity-pinned publication transport; normal targets and production publication continue to refuse default-only credentials. The credential source label (not its value) is included in successful preflight evidence and a sanitized HTTP 401/403 refusal. No password reset, account creation, new token, new credential store, global target change or installer access occurs. Existing default credentials are not a substitute for stronger explicit production credentials.

Run from the repository root:

```powershell
python new_patch.py "$env:USERPROFILE\Downloads\revision_control_REVCTRL04F_incumbent_fixture_auth.zip"
python -m tools.revision_control_04f_mount --check
python -m tools.revision_control_04f_mount
python -m pytest -q --confcutdir=tests tests/test_revision_control_revctrl04f.py tests/test_revision_control_revctrl04e.py tests/test_revision_remote_transport_revctrl02d.py --junitxml=runtime/reports/revision-control/REVCTRL-04F.xml
```

Restart the development CLI once to load server code. Then run the unchanged self-contained live acceptance command with the existing `--fixture-root` and `--confirm-fixture-writes` flags. No account or environment configuration is required if the incumbent default is still valid. If Gitea returns `GITEA_AUTHENTICATION_REFUSED`, the existing account credential or API permission was actually rejected; the harness does not attempt to change the account. The local HTTP fixture verifies both credential paths using real Git transport; it does not certify the actual incumbent account on Windows.
