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

## D — Unified source Debug functional diagnostic (GLR10B6C4)

Run from the unified `main_computer` Git checkout (the parent contains `mcgl.py`, and Great Library is an independent nested checkout). Use the same shell in which the explicit Great Library Revision Service grants were configured for C.

```powershell
python -u -m tools.glr10b6_acceptance --stage D
```

D is opt-in. A/B/C and their qualification criteria are unchanged. D does not consult the installed Debug distribution for a candidate or invoke the installer. It uses only the canonical Debug HTTPS gateway `https://debug.main-computer.localhost:28875` and its loopback backend on port 28865. The primary Development ports are not selected. If an existing Debug host is proven to belong to this exact source checkout, reuse it and leave it running. An existing managed source-backed host must have an exact dedicated Debug policy and verified gateway process ownership. If both Debug ports are free, start the real Viewport and authenticated gateway from the unified source checkout in an isolated Debug functional profile. The child has separate test-owned private authentication and control state, and does not start the full supervisor, worker scheduler, Docker, Hub or ONLYOFFICE services. No global TLS trust or installed Debug authority is changed. If both ports belong to the separately managed installed Debug lane, D may stop that installation using the existing lane-aware installer shutdown helper (`stop_v2.bat --no-docker`), after checking the dedicated policy, installed identity and listener ownership. This is an explicit side effect of running D. Verify the stop before launching the unified source host. Do not restart the installed Debug instance after the test. Partial, unknown, stale-source or otherwise unproven listeners still block the test; no arbitrary PID termination or shared infrastructure shutdown is added.

Before any fixture edit, verify the actual authenticated runtime's absolute source and runtime roots and its live backend listener PID. Verify selected source file fingerprints, the Debug process identity, the actual Great Library repository observation and its registered, unlocked local write scope in the running application. The test does not install a grant or register a repository. When starting a child, it inherits only already configured exact Great Library production and origin grants, not authorization for another repository. If enrollment is unavailable, restore the already approved GLR10B6C1 session settings and retry. Do not weaken ingress or revision admission.

Edit only a unique disposable website under the unified source checkout through real authenticated Code Editor read/save endpoints. Observe the changed file through Revision Service and render the actual Web Studio repository readout using Playwright. Check that the actual Great Library HEAD, index, local manifest and Git status are unchanged during its read-only observation, and that the fixture's HEAD, index and manifest remain unchanged. The unregistered fixture cannot acquire a revision handoff. Remove only the fixture, revoke the test session, and stop the source host only if started by this test. The source-owned startup log is retained under `runtime/state/glr10b6-source-debug/run-*/host.log`; the test-owned private authentication profile is removed after the child exits. Normal application receipts and observation state can remain under the unified checkout. The driver still records the consolidated result under `runtime/reports/glr10b6/`.

This is a source-backed functional gateway test, not qualification of the complete Debug supervisor, installer or a live GitHub push. It verifies the real Great Library enrollment and scoped handoff API but does not claim a complete three-application UI navigation, a commit or publication against actual Great Library work. Those execution paths have disposable A/B evidence. No development restart, live deployment or push is authorized.


### C5 — Windows fixture cleanup and failure evidence

Disposable Git object files may be read-only on Windows. Cleanup now retries an unlink only for a nonredirected, singly linked, read-only file strictly within the exclusively owned fixture or test-owned profile. Other permission errors remain failures. The report retains the exception chain, traceback locations and OS error codes, without raw exception payloads, request bodies, credentials or locals. This allows an underlying save failure to remain visible even if cleanup also fails. The original Windows C4 result stopped after the editor read; neither a successful save nor the exact origin of its PermissionError is established by that result. No production editor or authorization code changes are made.
