# MCEL mount self-test 001: presentation

## Scope

The first common lifecycle self-test observes the three existing Theme, Form and Chrome Law results. A refused, absent or unverified required Law is a failure, not a green check. The test also retains already-resolved canonical region references and Law root markers to catch the loss of a previously applied presentation during application post-mount initialization or subsequent region recomposition. It does not re-run the Laws, inspect computed colors, require the content of an embedded editor to be static, or attempt an automatic repair. A green result verifies this specific contract, not pixel-perfect rendering or all MCEL subsystems.

The self-test is enabled for registry-promoted hosts with presentation rollout enabled. Disabled rollout, legacy mounts and isolated Lab experiments are not certified by it. No application-specific diagnostic code is required. `mcel-mount-selftests.js` has a small internal registry; add future checks there only after a concrete requirement is established.

## Lifecycle and cost

- The unified presentation controller supplies the existing three Law outcomes, the bridge's already observed region targets, and refusal diagnostics. No second semantic scan is needed on the successful startup path.
- The initial check captures the mount result; a coalesced zero-delay task checks again after synchronous host initialization. A narrow MutationObserver watches only the direct ancestor edges of the retained canonical regions, their identity attributes, and the root markers. It does not observe the entire application subtree, text changes, arbitrary style changes, iframe documents, or embedded editor internals.
- Existing Theme refresh results feed the same check when their status changes. Supported Chrome preference changes update the expected marker. No polling, capability invocation, backend request or geometry/style read is added by the self-test. Observer and pending task are released with the controller.
- Scope is deliberately limited: this is not an exhaustive structural/visual audit. For example, arbitrary descendant CSS overrides or new duplicate identities away from the observed edges may require another future check. A new replacement region needs actual presentation reapplication before the old binding's failure can be considered resolved.

## Reporting

`McelMountSelfTests.snapshot(root)` returns the current result and bounded transition history (`mcel.mount-selftest.v1`). Failure is emitted once per changed result as `console.error('[MCEL SELFTEST:PRESENTATION] ...', report)`, including app, phase, law status, reason and available exact binding diagnostics. A return to green emits `console.info` with RECOVERED. The application continues running.

Existing E/W/G widgets retain their normal reports with the self-test added. For promoted hosts lacking an E/W/G widget, the common host mounts the existing counter in self-test-only mode after the host's mount, without starting its general audit, polling or structural-churn collector. Click the counter to copy the normal E/W/G JSON report; the current checks and bounded transitions are in `diagnosticEvidence.mountSelfTests`. E/W counts remain session-latched by existing E/W/G policy, so a recovered failure stays in history while the current error count clears. There is no automatic diagnostic upload by the self-test.

## Acceptance

`python -m pytest -v tests/test_mcel_mount_presentation_selftest.py tests/test_mcel_wallet_history_navigation.py tests/test_mcel_onlyoffice_native.py`

The dedicated battery deliberately reproduces the original Wallet missing-region bug with the real presentation Laws; checks console and E/W/G; exercises post-mount loss, recovery, deduplication, release and supported Chrome switching; tests an ONLYOFFICE iframe/workbook replacement using an isolated editor fixture; verifies that Calculator's existing E/W/G report remains intact; and instruments the synchronous check to reject selector scans, geometry reads and network requests.
