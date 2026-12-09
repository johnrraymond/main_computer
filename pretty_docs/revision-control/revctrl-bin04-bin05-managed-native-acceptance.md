# BIN04–BIN05 — Managed native release acceptance

## Scope and invocation

The first official `safe-1` release is pinned to the reviewed publication manifest SHA-256 `095a86a891b83e6451668b1774fb89fd8584397c8dd280780874defdd71affc1`, source revision `fd5f4ae5b555ab484c54e14f448d1194e5292f24`, and all five reviewed asset sizes and hashes. The harness uses the installed BIN03B3 v2 public receiver; it does not obtain the publisher's credentials, use the sibling prepared directory, compile, publish, promote, or select a production binary. Independent blockchain checksum authority is still deferred. A later latest release is refused rather than silently substituting it for `safe-1`.

From the Main Computer repository:

```powershell
python -m pytest -q --confcutdir=tests tests/test_native_managed_bin0405.py --junitxml=runtime/reports/native-managed/BIN0405-unit.xml
python -u -m tools.native_managed.run plan
python -u -m tools.native_managed.run all
```

Run `receiver`, `seh`, `slh`, or `combined` instead of `all` to execute just that lane. Every execution revalidates the pinned release and the independent receiver cache. Repeated runs reuse verified payloads; no compilation or release mutation occurs. `all` runs the full SEH campaign and the three-native-Stable-Hub campaign including the pair transport check. Completed runs retain independent evidence. Runtime tests are rerun rather than trusting stale certificates from earlier runs. A nonzero exit is failure or incomplete acceptance, not production admission. A receiver-only pass is not a service pass.

## Isolation and dependencies

The host downloads through the existing receiver into `runtime/reports/native-managed/safe-1/receiver-state`, not the installed revision-service state. A disposable separate empty receiver tests interrupted installation; the good cache is preserved. The receiver verifies the complete manifest, both ELFs and evidence; the harness additionally compares each with the reviewed fixed digest and size. The offline case injects a receiver error; it is not a real network-outage experiment. Repeat retrieval must not download either binary or evidence again. The first run reports whether its cache really was empty.

The host uses `git archive` of the reviewed source revision to stage only tracked Python source for the independent reference and the checked-in smoke topology. The established compiler-side wire peers come from the current `tools/python3_to_bend2` source; their original and generated hashes are recorded. Dirty working-tree reference application changes are not used. There is no host home, credentials, application configuration, runtime directory, or Docker socket mount. Only the reviewed receiver artifact directory and staged input directory are mounted read-only. The Docker dependency image builds from its own minimal context, with Ubuntu 24.04, FoundationDB 7.4.6 server and client packages, and the scoped Python peer dependencies. Network is required for the initial image build and public release retrieval; the test containers run with `--network none`, no published ports, nonroot user, dropped capabilities, no-new-privileges, limits of 4 CPUs, 12 GiB RAM and 512 PIDs. No application service is built into the image. Local RPC and storage paths are disposable. The guest copies the admitted ELF into its isolated workspace, checks its digest, and executes it directly. Python is an independent probe or differential reference, never a fallback candidate. The managed Docker daemon must be in Linux container mode; initial dependency download and image creation are not native compilation.

BIN0405A corrects the FoundationDB 7.4.6 Debian server path to `/usr/sbin/fdbserver` in both the dependency image and guest launcher. The build also invokes both executable version checks and loads the actual C client library with ctypes. These are image provisioning checks, not service certification. A changed Dockerfile selects a new dependency-image cache key; the verified receiver cache is unaffected.

BIN0405B corrects the initial disposable FDB cluster connection string: description `native_lab`, random eight-character hexadecimal ID and loopback coordinator `127.0.0.1:4500`. The initial string is retained in `fdb-initial-cluster.txt`; cluster creation refuses to overwrite an existing file, and restart uses the existing cluster file. No image change or receiver cache reset is required.

BIN0405C removes the guest HTTP module/function name collision by explicitly aliasing the standard library HTTP client. A loopback HTTP fixture exercises the real readiness request, a transient protocol failure and retry, identity validation and wrong-identity refusal. This is harness validation, not native SLH acceptance.

BIN0405D enables the existing `PY3_SERVICE_FAILURE_TRACE=1` diagnostic only in native Stable Hub child processes. If the reviewed ELF contains the compiler diagnostic hook, a rejected native primitive can emit its command and object/byte usage against the native store limits. The guest retains the marker in process receipts and console output when the process exits. Missing markers are reported explicitly and do not establish the cause. No changes to native runtime semantics, limits, GC, receiver cache or image.

## Acceptance gates

- **BIN04 receiver**: default Auto Update, actual public v2 retrieval, exact pinned bytes and ELF architecture, cache reuse, simulated offline cache selection, simulated interruption before first payload prevents partial activation.
- **BIN05 SEH**: the existing B01/B02 unbound peer and 4,100-request GC witness, plus all ten existing bound/reference cases (regression, extended/max frame, fragmentation, isolated lab channels, oversized frames, pending and stream capacities, bound endurance, auth JSON domain). No rebuilding the compiler or native service; peer drivers are extracted as literal source from the established campaign.
- **BIN05 SLH**: actual FoundationDB process, client read/write witness, three direct native Stable Hub processes on the existing loopback smoke topology, `/health` and public identity, exact `/proc/PID/exe` digest, existing cross-hub signed MSK oracle, 60 concurrent health requests, existing worker WebSocket session oracle, revalidation of the same MSK after native Hub restart and after FoundationDB SSD restart. Failures block dependent gates and do not substitute a Python server. All stable service stdout/stderr, FDB logs and resource snapshots are retained.
- **Combined native transport**: direct native SEH process with disposable signer; existing independent authenticated tunnel/wire peer forwards one opaque HTTP exchange from a relay client to the real native Stable Hub and returns the exact response bytes. Both serving executable identities are checked. This is a joint native transport check, not the organization-SLH TLS connector or end-to-end paid work.

The compiled `slh` binary is `main_computer.stable_hub`, not `main_computer.slh.organization_service`. The native profile excludes Temporal; the existing full dispatch verification requires Temporal metadata and the paid/settlement lanes require additional chain and funding infrastructure. These are deliberately not claimed by these gates. Full organization service integration, production traffic, paid dispatch/settlement, comprehensive failure recovery and Safe Mode installer integration remain separate acceptance work. No default execution path changes.

## Reports and cleanup

Every host run prints its unique `runtime/reports/native-managed/safe-1/runs/<id>/report.json`. The report includes pinned identities, receiver download list, source and probe hashes, image ID, per-lane results, per-gate verdicts, and container receipts. Guest phase boundaries are flushed before potentially blocking calls; asset retrieval emits byte-count progress. `seh/` and `combined/` (or `slh/`) contain guest JSON and logs. Each managed container has a unique label and ID; the runner stops, retrieves reports, and removes only that exact container and its anonymous volumes. No global prune or deletion of existing services. A killed host may leave the exact recorded container and the managed receiver lock; inspect the run's `*-container.json` and confirm no active run before manually removing the exact abandoned container or empty lock directory. The receiver cache and reports remain. The image is retained for reuse.

The offline harness boundary tests use fixtures (including a disposable loopback HTTP server) and mock Docker control, not live ELFs. Docker and published artifact execution must pass on the operator's managed test machine before any installer integration.

### BIN0405E — Stable Hub native argument boundary

Live `safe-1` startup failed in `argparse` with 1,416 objects and 474,950 bytes, far below the global store caps. The native scanner reads `/proc/self/cmdline` and rejects tokens outside the declared application options. The previous harness appended `+RTS --threads 1 --gpu off -RTS`, which are not Stable Hub flags. Launch only the actual application arguments, preserving topology, hub identity, bind address, port and failure tracing. Do not weaken the scanner, alter runtime limits, rebuild the release or change SEH. The managed container retains its CPU, memory and PID limits; the explicit per-process Bend switches are omitted, not silently emulated. The observed primitive does not prove this is the only startup defect. Rerun `combined` against the exact published ELF.
