# BIN04–BIN05 — Managed native release acceptance

## Scope and invocation

BIN06H generalizes the published-release harness. The normal CLI resolves the exact verified active release from the incumbent `runtime/revision-service` receiver at the start of every run. The selected tag, sequence, manifest digest, per-artifact source revisions, asset sizes and SHA-256 values are derived from that receiver's verified manifest, not operator-supplied pins. If there is no valid active release, use `python -m tools.revision_official_binaries pull-latest` to retrieve one before starting the harness. The harness does not change the active release or Auto Update policy. It uses the installed BIN03B v2 public receiver; it does not obtain publisher credentials, use the sibling prepared directory, compile, publish, promote, or select a production binary. Independent checksum authority is still deferred.

Historical candidate/ELF research commands continue to use their original `safe-1` constants (`095a86a891b83e6451668b1774fb89fd8584397c8dd280780874defdd71affc1`, peer source `fd5f4ae5b555ab484c54e14f448d1194e5292f24`). These are not the release selection for the normal CLI. A newer remote release does not change the release under test: the lab's public reads are scoped to the selected tag and exact manifest digest. This tests retrieval of the selected release, not latest-release discovery (which is the ordinary receiver's responsibility).

From the Main Computer repository:

```powershell
python -m pytest -q --confcutdir=tests tests/test_native_managed_bin0405.py --junitxml=runtime/reports/native-managed/BIN0405-unit.xml
python -u -m tools.native_managed.run plan
python -u -m tools.native_managed.run all
```

Run `receiver`, `seh`, `slh`, or `combined` instead of `all` to execute just that lane. Every execution snapshots and revalidates the verified active release and the separate receiver cache. Repeated runs reuse verified payloads; no compilation or release mutation occurs. `all` runs the full SEH campaign and the three-native-Stable-Hub campaign including the pair transport check. Completed runs retain independent evidence. Runtime tests are rerun rather than trusting stale certificates from earlier runs. A nonzero exit is failure or incomplete acceptance, not production admission. A receiver-only pass is not a service pass.

## Isolation and dependencies

The host downloads through the existing receiver into `runtime/reports/native-managed/<selected-tag>/receiver-state`, not the installed revision-service state. A disposable separate empty receiver tests interrupted installation; the good cache is preserved. The receiver verifies the complete manifest, both ELFs and evidence; the harness additionally compares each with the selected manifest digest and asset identities. The offline case injects a receiver error; it is not a real network-outage experiment. Repeat retrieval must not download either binary or evidence again. The first run reports whether its cache really was empty.

The host uses `git archive` of the selected SEH source revision to stage only tracked Python source for the independent reference and the checked-in smoke topology. This preserves the established peer-source choice for the pair acceptance; it is not the SLH artifact source revision. Both executable source revisions and the chosen peer revision are separately recorded in the host and guest evidence. Missing historical source objects fail closed, without substituting the current checkout. The established compiler-side wire peers come from the current `tools/python3_to_bend2` source; their original and generated hashes are recorded. Dirty working-tree reference application changes are not used. There is no host home, credentials, application configuration, runtime directory, or Docker socket mount. Only the reviewed receiver artifact directory and staged input directory are mounted read-only. The Docker dependency image builds from its own minimal context, with Ubuntu 24.04, FoundationDB 7.4.6 server and client packages, and the scoped Python peer dependencies. Network is required for the initial image build and public release retrieval; the test containers run with `--network none`, no published ports, nonroot user, dropped capabilities, no-new-privileges, limits of 4 CPUs, 12 GiB RAM and 512 PIDs. No application service is built into the image. Local RPC and storage paths are disposable. The guest copies the admitted ELF into its isolated workspace, checks its digest, and executes it directly. Python is an independent probe or differential reference, never a fallback candidate. The managed Docker daemon must be in Linux container mode; initial dependency download and image creation are not native compilation.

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

Every host run prints its unique `runtime/reports/native-managed/<selected-tag>/runs/<id>/report.json`. The report includes pinned identities, both artifact source revisions, peer source revision, receiver download list, source and probe hashes, image ID, per-lane results, per-gate verdicts, and container receipts. A passing guest must echo the exact selected release provenance and all asset identities. A mismatched guest receipt fails the lane. Guest phase boundaries are flushed before potentially blocking calls; asset retrieval emits byte-count progress. `seh/` and `combined/` (or `slh/`) contain guest JSON and logs. Each managed container has a unique label and ID; the runner stops, retrieves reports, and removes only that exact container and its anonymous volumes. No global prune or deletion of existing services. A killed host may leave the exact recorded container and the managed receiver lock; inspect the run's `*-container.json` and confirm no active run before manually removing the exact abandoned container or empty lock directory. The receiver cache and reports remain. The image is retained for reuse.

The offline harness boundary tests use fixtures (including a disposable loopback HTTP server) and mock Docker control, not live ELFs. Docker and published artifact execution must pass on the operator's managed test machine before any installer integration.

### BIN0405E — Stable Hub native argument boundary

Live `safe-1` startup failed in `argparse` with 1,416 objects and 474,950 bytes, far below the global store caps. The native scanner reads `/proc/self/cmdline` and rejects tokens outside the declared application options. The previous harness appended `+RTS --threads 1 --gpu off -RTS`, which are not Stable Hub flags. Launch only the actual application arguments, preserving topology, hub identity, bind address, port and failure tracing. Do not weaken the scanner, alter runtime limits, rebuild the release or change SEH. The managed container retains its CPU, memory and PID limits; the explicit per-process Bend switches are omitted, not silently emulated. The observed primitive does not prove this is the only startup defect. Rerun `combined` against the exact published ELF.


## BIN06 closure — safe-2 live acceptance

Decision date: 2026-12-12 (Pacific time). **CLOSED — published and accepted
for scoped native testing only.** The ELF optimization and retained binary
distribution campaigns are complete; no further optimization, rebuild,
publication framework or managed harness expansion is required for this
closure. Future native releases use the [current operator procedure](revctrl-bin03b-signed-publication.md#prepare-and-publish--current-operating-procedure).

### Published identity

- Official repository: `johnrraymond/mc_binaries`; channel `safe-mode`;
  release `safe-2`, sequence 2; GitHub release ID `479918968`.
- Metadata commit `0075ec0d3a739c8b28767c794f47f24db81c059c`.
- Preparation digest `d1758c0c0eb11cdabb533c3fee38134aeb6e4454186dbff6bba459ae802f5ac9`.
- Official manifest digest `aabc58a5071dcd9dc68bc25a4d1412659b8e85329f5d2debdb9d6901722a3a55`.
- SLH is the exact ELF07F derivative; SEH is the previously published safe-1
  executable, with its original evidence and source revision preserved.
- SLH source correspondence revision `2b421cfb077ad5731f7f0953384e9e839bc228f1`;
  SEH source and managed reference peer revision `fd5f4ae5b555ab484c54e14f448d1194e5292f24`.
  These are the admitted source identities, not a claim that both ELFs were
  originally compiled from the same checkout.

| Published asset | Bytes | SHA-256 |
|---|---:|---|
| `manifest.json` | 827 | `aabc58a5071dcd9dc68bc25a4d1412659b8e85329f5d2debdb9d6901722a3a55` |
| `seh-linux-x86_64` | 4,867,328 | `6ba2f093a1b00666e88ab26a15ff7a5d8dc5ec135dd603a8ccbeeb254df675ea` |
| `seh-verification.json` | 1,712 | `aeea2a832645b67c96fb4d536951b9d3ce4ef86ed960cf1b78711ae76097e468` |
| `slh-linux-x86_64` | 109,811,792 | `7cc08d423f5b1b1fbcd496946055136ad55f4a1bf4b3b74a8c17758115001766` |
| `slh-verification.json` | 1,498 | `d07f3822ae12ebea7954c60bbf8e560d130ad2799d2c9106bfa16cc133c47c8d` |

Combined executable payload: 114,679,120 bytes. SLH reduction from the original
599,102,080-byte ELF: 489,290,288 bytes (81.67%). ELF07G remains unselected
research; its sample was not published. See [optimization closure](../../docs/py2bend/elf-optimization-closure.md).

### Recorded operations

These are historical evidence anchors, not operator inputs or newly generated
certificates. Paths are relative to the Main Computer source root.

| Operation | Recorded result / receipt |
|---|---|
| BIN06B1 | `BIN06B1_AUDIT_COMPLETE_WITH_FINDINGS`; byte-identical Bend, 61 retained partition recipes, no recorded pin discrepancies; `runtime/reports/native-distribution/fingerprint-audits/run-8dd7fcd93ea049b4861c589419f113f5/report.json` |
| BIN06C | `BIN06C_SLH_RETAINED_SCOPED_ADMITTED`; `runtime/reports/native-distribution/retained-slh/admission.json`, recorded SHA-256 `4a91a4e32b5dbec2f7b28806f943e48965e6ddfd12e2b6a7fb13d6e465977fdb`; operation `run-40e3353f292746ac91b03b41d51c644d` |
| BIN06D/E | `PREPARED_NOT_PUBLISHED`; `REUSED_RETAINED_ADMISSION` SLH, `REUSED_PUBLISHED` SEH; operation `run-ee33f28e9f724379a7f54ef47773f0e8` |
| BIN06DE1 | Automatic inventory `run-b1844e097db746cba6723e8f5289cc63`; repeated prepare `run-f94b7549591f4c75953725f32768f6e5`; verify `run-48e9c387b7044f339a9c75a30f8e3650`; same preparation digest, zero campaigns, native/proof stages and copied binaries on repeat |
| BIN06G | `PUBLISHED_SCOPED_TESTING_ONLY`, `step=COMPLETE`, all five assets uploaded; `runtime/reports/native-distribution/publication/operations/551f0f6c14470594d2d4b7182aed13f6e84ec735cfffd7863b632bbee921a9ab/report.json` |
| Ordinary receiver | `pull-latest`, `highest_sequence=2`, `cache=VERIFIED_SCOPED_BUILD`, active exact safe-2 manifest; publisher installation remains in manual update mode |
| BIN06H | `PASS_REQUESTED_GATES_ONLY`; `runtime/reports/native-managed/safe-2/runs/02cfdf879ee44c08b160663e2a11a53d/report.json` |

Preparation operation receipts named above are under
`runtime/reports/native-distribution/operations/<run-id>/report.json`.
Publication initially returned `BINARY_PUBLICATION_REMOTE_UNCERTAIN` after
creating the draft. BIN06F3 reconciled the existing draft (release ID above,
reserved tag, zero assets) through preflight and completed the same publication
without creating a second release. This is observed live recovery, not just a
mock test. BIN06F1's Git recovery mechanism was not needed for this successful
preflight; its separate regression evidence remains distinct.

### Managed acceptance outcome

The supplied live report identifies the manifest and both executable hashes
in the receiver and guest receipts; it records `OFFICIAL_ACTIVE_RELEASE`,
matching per-artifact source revisions, and `production_promotion=false`.
The receiver starts with a fresh cache and retrieves all five assets from
GitHub, verifies the bytes, repeats retrieval with only the manifest download,
reuses the cache under an injected offline error, and refuses interrupted
first installation. This is an independent receiver state on the same test
machine, not a separate physical host or a real network-outage experiment.

| Lane | Result |
|---|---|
| Receiver | PASS |
| SEH | 12/12 PASS |
| Combined | 8/8 PASS (7 SLH gates + 1 native pair transport gate) |
| Overall | `PASS_REQUESTED_GATES_ONLY` |

Native gate results (seconds are recorded individual gate durations, not
end-to-end release latency or comparative performance):

| Gate | Status | Seconds |
|---|---|---:|
| `SEH_AUTH_JSON_DOMAIN` | PASS | 3.025 |
| `SEH_BOUND_ENDURANCE` | PASS | 8.847 |
| `SEH_EXTENDED_FRAME` | PASS | 3.830 |
| `SEH_FRAGMENTATION` | PASS | 3.631 |
| `SEH_LAB_ISOLATION` | PASS | 5.072 |
| `SEH_MAX_FRAME` | PASS | 4.330 |
| `SEH_OVERSIZED_FRAME` | PASS | 3.778 |
| `SEH_PENDING_CAPACITY` | PASS | 3.176 |
| `SEH_REGRESSION` | PASS | 4.229 |
| `SEH_STREAM_CAPACITY` | PASS | 7.240 |
| `SEH_UNBOUND` | PASS | 0.518 |
| `SEH_UNBOUND_ENDURANCE` | PASS | 6.442 |
| `NATIVE_PAIR_OPAQUE_HTTP` | PASS | 0.702 |
| `SLH_CONCURRENT_HTTP` | PASS | 0.471 |
| `SLH_CROSS_HUB_MSK` | PASS | 3.606 |
| `SLH_FDB_RESTART_PERSISTENCE` | PASS | 31.932 |
| `SLH_HUB_RESTART_PERSISTENCE` | PASS | 2.270 |
| `SLH_NATIVE_START` | PASS | 1.956 |
| `SLH_REAL_FDB` | PASS | 22.196 |
| `SLH_WORKER_SESSION` | PASS | 4.428 |

The isolated Docker image was `sha256:2e517933737cfc5d74c64c8934c248e4898db3510fc1074025ba11a3342cf6e6`; both guest lanes used `network=none` and returned successful execution, report-copy,
stop and cleanup receipts. FoundationDB API 740 performed a real transaction;
three native Stable Hubs validated cross-hub MSK, 60 concurrent HTTP requests
across six workers, worker WebSocket sessions and persistence after both hub
and FoundationDB restarts. Native pair transport exercised one authenticated
opaque HTTP roundtrip. SEH covered the 4,100-request unbound endurance probe,
bound tunnel endurance and 64-stream capacity over three rounds. These are
bounded observations, not a general throughput or endurance guarantee.

### Scope and outstanding obligations

This closes binary distribution and managed scoped acceptance, not Main
Computer 0.1.0 certification. The published SLH is the Stable Hub entry;
organization-SLH/SEH TLS integration, Temporal, full paid dispatch and
settlement, broader proof/test coverage, production configuration and
resource endurance, full service certification and installer integration
remain outside the demonstrated scope. The exact historical ELF03B script
fingerprint was not recorded; retained recipes/outputs and subsequent
qualification support the admitted derivative, not a fabricated historical
pin. Independent manifest checksum authority is `DEFERRED`; GitHub remains
the trust authority. No production promotion, automatic production rollout,
new binary release or policy change is authorized by this closure.

Retain the original runtime reports, build and admission receipts, published
assets, managed acceptance evidence and historical research unchanged. This
documentation records supplied live results; it does not rerun the tests,
reverify remote GitHub assets or alter their evidence. Historical run IDs and
digests belong in evidence, not routine operator commands.
