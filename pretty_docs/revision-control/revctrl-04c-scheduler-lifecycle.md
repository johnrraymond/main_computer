# REVCTRL-04C — Development Viewport scheduler lifecycle

The development CLI imports `main_computer.viewport.serve`, a compatibility entry point distinct from `main_computer.viewport_server.serve`. REVCTRL-02E previously attached the scheduler to only the latter. The signed status API could therefore report `configured: true` and `not_observed` after a successful development restart, despite the opt-in environment being correctly inherited. Both paths now call the same scheduler lifecycle authority and stop it before server close. The opt-in, source root and write-scope restrictions are unchanged. No installer discovery, deployment mode, managed installation, service registration or Gitea configuration is involved.

The scheduler publishes `starting` before its first tick. Any startup refusal is recorded with the current process ID, error code, bounded diagnostic detail and report path in both the registry status file and retained report, with independent attempts at each destination. The authenticated read-only status route checks process identity and freshness, exposes the current refusal if present, and never treats another process's record as live. The live harness waits a bounded 15 seconds only when the verified process is starting, then requires the configured running scheduler to belong to the same verified development process before any fixture writes. It does not retry blocked, stale or absent scheduler states or weaken any existing authorization.

## Acceptance

The targeted lifecycle tests run both actual `serve` functions using a test server and real scheduler thread, verify start/stop and correct process status, verify disabled and duplicate-start behavior, verify missing-root refusal visibility and previous-process rejection, and drive the existing live fixture workflow against a real Git repository and persisted editor document through the real revision dispatcher. No live gateway, Gitea publication or installer mutation occurs in these local tests. The Linux source export omitted separately exported game assets; unrelated game bundle HTML includes were substituted only in the local test process to allow Viewport import. The shipped tests use normal imports and do not substitute game assets on the user's installation.

Local regression: 41 passed (6 new 04C tests, 8 04B tests, 20 group-core tests, 6 integrated group tests and the incumbent Viewport PID lifecycle test). The installed Windows development HTTPS and Gitea publication checks remain separate.

Apply from the development repository:

```powershell
python new_patch.py "$env:USERPROFILE\Downloads\revision_control_REVCTRL04C_scheduler_lifecycle.zip"
python -m tools.revision_control_04c_mount --check
python -m tools.revision_control_04c_mount
python -m pytest -q --confcutdir=tests tests/test_revision_control_revctrl04c.py tests/test_revision_control_revctrl04b.py --junitxml=runtime/reports/revision-control/REVCTRL-04C.xml
```

Restart the development CLI under its already configured supervisor (`.\start -cli`), detach as usual, then rerun `python -m tools.revision_control_live_acceptance --fixture-root "$env:USERPROFILE\revision-fixtures" --confirm-fixture-writes`. If startup is refused, the live report includes the actual startup code and diagnostic rather than hiding it behind `not_observed`. The existing scheduler and production write authorization settings are not changed by this patch.
