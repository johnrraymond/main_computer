# GLR10B6 — Integrated repository federation acceptance

Status: Acceptance harness implemented; complete campaign qualification requires evidence from the installed environment. GLR09 remains halted.

Run from the Main Computer checkout:

```powershell
python -u -m tools.glr10b6_acceptance
```

The default executes A, B and C sequentially and writes a consolidated report under `runtime/reports/glr10b6/run-*/report.json`. Each test stage also preserves its own log and JUnit XML. Select one stage with `--stage A`, `--stage B` or `--stage C`. `--timeout` sets the per-test-group limit in seconds (default 3600). Run with the normal Main Computer Python environment, Git, Node and a supported Playwright browser. The report distinguishes skipped, failed, incomplete and unexecuted evidence; a successful requested subset is not full campaign qualification.

## Live progress and timing

The driver mirrors verbose pytest output (test names, outcomes and progress percentages) to the terminal while keeping complete stage logs. A heartbeat every 15 seconds reports elapsed time and confirms the child process is still active; it does not certify that an individual test is progressing. The report marks the active stage RUNNING before launching it. Each test group prints its ten slowest tests and its elapsed time; stage C prints its authorization observation. The test set and qualification criteria remain unchanged except for the additional driver regression tests. No parallel execution, timeout relaxation or success inference from progress text is introduced. Use `--stage B` or `--stage C` for a targeted rerun when prior stage evidence is already available; a targeted pass is not full campaign qualification.

## A — Disposable integrated workflows

Two new real Git workflows connect website observation, canonical editor target resolution, the actual reviewed editor transaction service, website-scoped Revision Service handoff, selected commit, and refreshed observation. The independent case also exercises explicit admission, locked-project refusal, full-repository origin preflight, digest-bound publication to a disposable local bare Git remote and verified receipt. The native case proves selected-file isolation with unrelated staged work and a neighboring repository. Native publication is witnessed separately using the existing trusted-checkout publication test. Publication is repository-wide, not a website-scoped mutation. Neither case uses actual GitHub credentials or pushes to GitHub.

Existing ownership, production admission, origin, source checkout, archive protection and frontend build/readiness regression tests are reused. The edit witness uses the canonical transaction service directly, not a claim of clicking the editor's UI. Test Git configuration is isolated. The GitHub endpoint is substituted by a disposable bare Git destination in the existing publication fixtures. No user source is edited and no deployment is performed.

## B — Browser and application transport witnesses

Existing Web Studio semantic readout and Revision Control handoff tests, the opt-in real loopback WS07 navigation test, Code Editor repository tests and File Explorer HTTP handoff test are executed. Browser fixtures use disposable project authorities. The loopback test exercises actual paired application pages and HTTP transport, not the running production gateway; the editor HTTP tests use a disposable ViewportServer. Browser skips or collection errors are not passes. This is not a single live production-browser traversal of all three applications.

## C — Installed checkout observation

The canonical nested Great Library path, independent ownership and exclusions, site identity, registered runtime package and frontend checkout ownership are verified. Current process configuration and existing Revision Service registry are read without enrollment, unlocking, grant changes, credential lookup or network preflight. HEAD, Git index and local site manifest are checked for changes during observation. The registry is opened read-only when it exists. Missing, archived or locked registration, absent local authorization, or an absent/mismatched origin grant prevents C from being marked PASS. This does not imply the running application process has the same configuration. No authorization is installed by the harness. Use the already documented GLR10B2/B3 configuration procedures if authorization is intentionally required.

## Qualification boundary

The driver reports `PASS_REQUESTED_SCOPE`, `INCOMPLETE` or `FAIL`, with nonzero exit for incomplete or failed requested stages. Nonselected stages are NOT_RUN. An interrupted process can leave RUNNING evidence; it is not a pass. Full hosted gateway acceptance and an explicitly authorized live GitHub publication remain NOT_RUN. A production push is intentionally not a test harness feature. Complete campaign qualification is never inferred from these disposable/read-only witnesses alone. Existing user changes, Git histories, remote configuration and deployment state are not modified by the intended harness.
