# Main Computer — Linux Portability and Full Acceptance Plan

By John R. Raymond

Status: proposed production roadmap; Linux acceptance not yet achieved.

Baseline: `main_computer_test-20261207-114710.zip` (December 7, 2026) and the separate `LINUX01-docker-smoke-patch.zip` diagnostic harness.

## 1. Purpose and governing requirements

Main Computer shall run natively on supported Linux hosts from a clean installation, without Windows, WSL, compatibility impersonation, or manual source repairs. Linux is a second reference environment for the same production architecture, not a fork of the application. Docker is initially a controlled test laboratory and a shared execution/service backend, not a substitute for native host acceptance.

The primary development objective is to improve shared production code wherever a Linux failure exposes an invalid abstraction. Windows remains supported throughout. Each change must be small, reversible, attributable to a specific contract, and accompanied by regression evidence. Do not rewrite working subsystems merely to make them appear platform-neutral. Do not expand scaffolding instead of completing real execution paths.

Out-of-the-box means a documented supported host can provision prerequisites, install, start, authenticate, execute its advertised functions, update, recover and stop through the delivered product. A missing optional capability must be explicitly diagnosed, not silently simulated. Required capabilities must actually work. No source edits, development-machine secrets, pre-existing personal workspace, or manually invented environment variables may be required for the normal installation path.

## 2. Existing evidence and production concerns

| ID | Evidence or concern | Classification | Consequence / required action |
| --- | --- | --- | --- |
| P01 | `start.sh` unconditionally checks `tools/linux/wsl.exe`, copies it into a runtime bin directory and exports a WSL command. The shim is absent from the inspected export. | Verified source behavior; absence established only in export | Native startup can exit before the application starts. Determine export versus repository omission; remove unnecessary WSL dependency for Docker or disabled execution. |
| P02 | `main_computer/executor_backend.py` provides a shared protocol and selects Docker (default) or WSL. | Verified source behavior | Preserve the existing interface. Separate host OS from backend selection; reject unsupported enabled combinations explicitly. Do not add an unrestricted native shell backend. |
| P03 | `stop.sh` accepts `--with-docker` but explicitly leaves Docker stacks running; it uses supervisor shutdown and owned PID fallback. | Verified incomplete implementation | Provide truthful shutdown results and converge ownership-aware teardown with existing production lifecycle authority. |
| P04 | The earlier native import probe failed with `GameWebLoaderError` for `game_projects/webgl-demo/game.json`. The game source is separately exported. | Observed probe failure; distribution defect versus import coupling unresolved | Test complete source assembly first; establish required versus optional application components. Do not fabricate a manifest. |
| P05 | `docker-compose.dev.yml` launches the viewport directly and disables executor by default; host dependencies use `host.docker.internal`. | Verified configuration | Dev container success cannot establish ordinary startup, executor or native Linux networking. |
| P06 | `docker/dev/app.Dockerfile` uses Python 3.11; LINUX01 uses Python 3.12. `requirements.txt` guards `pywinpty` with `sys_platform == "win32"`. | Verified configuration | Establish supported Python version and dependency policy; test real Linux wheels, native libraries and browser dependencies. Do not assume successful pip installation implies runtime usability. |
| P07 | `start.sh` resolves Python, normalizes an executor script to LF and attempts `chmod`. | Verified source behavior | Audit checkout line endings, executable bits, writable locations and install-time provisioning; avoid runtime source mutation where practical. |
| P08 | Filesystem case, symlink confinement, path conversion, locking, PID reuse, signal delivery and process-tree termination. | Audit concerns, not confirmed defects | Test real behavior before making targeted corrections. |
| P09 | Docker contexts, socket access, Compose, rootless operation, UID/GID mappings, bind mounts, DNS and host discovery. | Audit concerns | Discover the existing Docker authority; verify supported engine and permissions without weakening isolation or requiring Docker Desktop. |
| P10 | Desktop integration, key storage, TLS trust, browser launching, native libraries, GPU inference, service persistence and installer/update recovery. | Uncertified capabilities | Explicit Linux product support contract and native host acceptance required. |

Existing shared entrypoints include `main_computer.app_control` and `main_computer.service_supervisor`. Audit and reuse these before creating another lifecycle or capability authority. The existing executor artifact confinement checks must remain intact. Windows-specific functionality may remain in Windows adapters; platform neutrality does not mean eliminating legitimate platform-specific implementations.

## 3. Baseline: LINUX01 and its limitations

From the complete repository root, with Docker configured to use Linux containers:

```powershell
python new_patch.py "$env:USERPROFILE\Downloads\LINUX01-docker-smoke-patch.zip"
docker info --format '{{.OSType}}'
python -u tools/linux_smoke/run.py
```

On Linux, run the same Python harness from a complete checkout after installing its prerequisites. The harness creates a disposable image, installs Python requirements, runs isolated from the host network, host workspace mounts and Docker socket, and collects evidence under `runtime/reports/linux-smoke/LINUX01/`. Image build requires dependency access; build cache is not globally pruned. Use a clean source tree without private source-directory files. No unrelated Docker resources should be removed.

The harness checks Linux identity, launcher syntax, game and shim source presence, app-control import/help, direct startup, viewport and applications HTTP responses, workspace timestamp API, heartbeat, supervised startup, expected child-process states and shutdown/listener closure. It disables executor execution and automatic chain, FDB, Coolify, auth bootstrap and SLH startup. A child running is not proof that its service functions. HTML response checks are not browser/MCEL interaction tests. The harness currently gates supervised startup on shim presence; update that gate in the same change that removes the artificial requirement. Verify process ownership and cleanup more deeply in later phases; listener closure alone is insufficient.

Current evidence: repository inspection, harness packaging and Python compilation were reported successful; native import was blocked by missing game source; shim absent from export; Docker execution was unavailable in the assistant environment. No Docker runtime PASS is claimed. Run against the actual full repository and retain the initial failure reports unchanged.

## 4. Production convergence plan

| Phase | Production work and safety boundary | Exit evidence |
| --- | --- | --- |
| LINUX01 | Execute existing diagnostic baseline; reconcile complete source inventory; no production behavior change. | Build and run evidence, failures classified by cause, Windows baseline recorded. A blocked baseline is evidence, not certification. |
| LINUX02 | Inventory platform branches and existing host/capability authorities. Consolidate observational capability detection for OS, architecture, Python, executable resolution, engine and supported backends; no default changes. | Unit contracts on both OSes, real Linux capability report, existing Windows behavior unchanged. |
| LINUX03 | Remove mandatory WSL impersonation from Linux startup when using Docker or disabled execution. Preserve Windows WSL path; validate unsupported explicit requests without silent fallback. | Linux starts without shim for both supported configurations; Windows Docker and WSL regression; unsupported WSL selection diagnosed. |
| LINUX04 | Correct demonstrated filesystem and executable assumptions: paths, case, spaces/Unicode, permissions, symlinks, line endings, locking, temporary files and atomic writes. | Cross-platform filesystem suite; traversal and symlink refusal; data survives restart; no unrelated writes. |
| LINUX05 | Converge bootstrap responsibilities in existing app-control authority; keep platform launchers thin and migrate one responsibility at a time. | Normal start, duplicate-start conflict, invalid config, cold/warm startup, real readiness and controlled failure on both OSes. |
| LINUX06 | Converge process lifecycle through existing supervisor. Address child crashes, stale PID files, timeouts, signal handling, descendant ownership and restart. | Graceful and forced stop, recovery, no orphan processes, no unrelated termination, correct failure receipts. |
| LINUX07 | Consolidate Docker engine discovery and managed service ownership. Support selected native Linux Docker configurations; preserve Windows behavior. Implement requested managed teardown without global cleanup. | Actual executor jobs, stack startup/recovery/teardown, data retention, negative permissions test and unrelated-container survival. |
| LINUX08 | Certify application dependency boundaries and real application operations. Reconcile separately distributed components with installer manifest; required missing components fail clearly; optional failure contained only where product contract permits. | Complete bundle and intentional missing-component tests; browser MCEL flows and backend effects; infrastructure functional gates below. |
| LINUX09 | Deliver native Linux installation, provisioning, update and uninstall/recovery paths using existing installation authorities where possible. | Fresh supported host installs as ordinary user with authorized prerequisite provisioning; no source repair; safe update, rollback and uninstall. |
| LINUX10 | Full native host production acceptance and cross-platform release gate. | All required scenarios PASS on declared Linux targets and Windows regression; signed-off scope and evidence, no required skips or unresolved blockers. |

Run an incremental Windows regression after each production change, together with the corresponding Linux contract and cumulative smoke. For destructive lifecycle or installation tests, use disposable hosts or fixtures. Preserve rollback paths and data. If a gate fails, correct the shared authority or documented adapter before proceeding with dependent changes. Unrelated work may proceed independently.

## 5. Full functional acceptance matrix

The following defines proposed minimum coverage; reconcile it with the current application and backend authority registries before release. Inventory every advertised capability, not just the examples below. A product capability already supported on Windows must either pass on Linux or be explicitly excluded from the declared Linux release scope; an excluded required feature prevents a claim of full parity.

| Domain | Required evidence on native Linux (and corresponding Windows regression) |
| --- | --- |
| Host and installation | Clean checkout and release installation; dependencies, executable bits, ordinary-user ownership, repeat install, offline/missing dependency diagnosis, no developer-machine state. |
| Core lifecycle | Direct and supervised startup, readiness, duplicate start refusal, orderly stop, restart, injected child crash, stale PID safety, persistence, bounded timeouts and truthful status. |
| Deployment modes | Raw development and Unleashed share the primary 8765 lane, never concurrently; Debug 28865 and Safe 38865 coexist with either primary choice where supported. Verify shared ONLYOFFICE and one per-user authentication authority according to `main-computer-installation-modes.md`. |
| Security and ingress | Loopback/default binding, authentication, authorization, credential isolation, TLS/hostname trust where required, session persistence, negative access and cross-user tests. No insecure shortcuts for Linux. |
| MCEL and application surfaces | Real browser navigation, workspace addresses, theme lifecycle, task manager, calculator, terminal, file explorer, code editor, Web Studio, document/spreadsheet editors and all other registered apps; consequential effects verified independently. |
| Files and data | Create/read/edit/rename/delete in disposable workspace, atomic save, concurrent access, Unicode and spaces, case distinctions, symlink and traversal refusal, backup/restore. |
| Executor | Docker image build, real bounded execution, inputs/outputs, artifact receipts, timeouts, cancellation, resource and network confinement, path safety and cleanup. Windows WSL path separately retained. |
| Managed Docker services | Real engine/Compose discovery, startup, health, owned resource teardown, persistent volumes, restart and failure recovery; no global prune or unrelated resource interference. |
| Revision Control and binaries | Gitea access, Git operations, application-driven commits, authorized publication and receiver/auto-update behavior; Linux artifact selection and integrity; no assumption that Windows EXEs run on Linux. |
| AI and Worker | Configured inference provider, local model where supported, MCP and tool execution, retrieval, worker lifecycle and delivery; real effects and scoped credentials. GPU support separately certified for advertised configurations. |
| Email and deployment | Gofer, managed Coolify and other advertised services; real disposable account operations, credential replacement, outage recovery and deployment ownership. |
| SLH/SEH and blockchain | Enrollment, lifecycle, identity, remote UI/network, controlled work delivery, chain/FDB/credit settlement, wallet and reserve behavior in approved isolated environments; no accidental live transactions. |
| Great Library and games | Complete required source/package assembly; actual application operations, persistence and applicable economic authority in isolated environment. |
| Update and recovery | Release integrity, version/architecture selection, failed update rollback, Safe/Debug recovery, backup compatibility, uninstall without deleting user data or unrelated services. |

## 6. Test environments and release rules

1. Windows production-equivalent baseline: protect current supported behavior; do not replace the user's live installation for a smoke test.
2. Linux Docker laboratory: clean reproducible image, no inherited host state, isolated startup; later service integration only in a separately authorized environment. No host Docker socket in the basic smoke. A socket-enabled container is not equivalent to an isolated test.
3. Native Linux VM or dedicated machine: real host Docker, filesystem, process lifecycle, browser/desktop, authentication, network and installer. Proposed first qualification target is a supported x86-64 Linux distribution; select and record exact distro/version and Python support before LINUX09. Additional architectures, distributions, rootless configurations and GPU combinations require explicit qualification; none are currently certified.
4. Release regression: repeat from a clean machine using the actual distributable, not a hand-prepared development environment. Test upgrade from an accepted prior version when available. For a first Linux release, record why an upgrade-from-prior-Linux test is not applicable and exercise failed-install recovery instead.

A clean Linux install should eventually be as straightforward as the following proposed interface (not a claim that `install.sh` currently exists or works):

```bash
./install.sh
./start.sh
./stop.sh
```

Prerequisites, privileges and external credentials must be explicit. Installer must not silently escalate, change host security or time settings, install unrelated services, or overwrite data. No weakening of executor sandbox, auth, TLS, or path confinement is permitted as a portability workaround.

## 7. Evidence and admission policy

For every phase preserve a report under `runtime/reports/linux-smoke/<phase>/<run-id>/` or the established subsystem report location referenced by its phase manifest. Record source revision or snapshot digest, patch identity, platform/distro/architecture, Python and Docker versions, selected capabilities, exact invocation, duration, test inventory, expected and observed effects, log references, cleanup result and final disposition. Redact secrets. Existing subsystem acceptance receipts may be reused only when attributable to the tested source and target; historical Windows PASS is not Linux evidence.

Use PASS for executed and satisfied requirements, FAIL for violated requirements, BLOCKED for unavailable prerequisites, and NOT RUN for missing execution. Any NOT APPLICABLE requires a documented scope justification. No required skips, placeholder receipts, mocked-only effects, HTTP-only functional claims or historical evidence may be promoted to full acceptance. Classify failures as production defect, legitimate platform difference, packaging/provisioning defect or test defect. Retain failed evidence and show the subsequent correction and rerun.

Release requires actual native installation, operation, security, restart, recovery and shutdown evidence on the declared Linux support matrix, plus Windows regression. Full acceptance is not the same as basic startup or limited Linux preview. A narrower preview may be labeled as such with an explicit scope and outstanding blockers; it must not be advertised as full Linux support.

## 8. Immediate next actions

- Run LINUX01 against the complete repository and inspect the reports; confirm whether the missing game source and WSL shim are export omissions or repository issues.
- Start LINUX02 as a read-only authority and platform-dependency audit with observational tests. Inventory existing platform detection before adding a module.
- Implement LINUX03 as the first targeted behavior change after evidence review; preserve the Windows execution choices and adjust the smoke gate to match the real contract.
- Proceed through filesystem and lifecycle corrections one contract at a time, with reversible patches and cumulative tests. Do not introduce native execution, change release defaults or redesign security boundaries without separate evidence and authorization.

The deliverable of this roadmap is a production qualification process. It does not certify Linux today or authorize untested production changes. The intended outcome is a single Main Computer whose Windows and Linux implementations satisfy the same architectural laws and functional contracts.
