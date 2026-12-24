# WUI01A — Calibration lifecycle

Baseline: main_computer-20261223-141149-ebfa8421.zip.
Scope: calibration only. No alteration to GLM estimation, pricing, Hub or
wallet authority, or the generic MCEL runtime.

The backend owns an atomic lifecycle snapshot. IDLE, COMPLETED, CANCELED and
FAILED admit start; RUNNING admits cancel; CANCELLING admits neither.
The revision changes at lifecycle transitions, not every measurement window.
The UI sends the exact revision bound to the observed control. The local HTTP
route rejects an absent/invalid revision or unknown action; the backend
rejects a stale revision or inadmissible transition under its single-flight
lock. Duplicate and delayed starts cannot launch a subsequent run. An old
cancel cannot cancel a subsequent run. A successful POST acknowledges
admission, not completion. The server process owns one calibration flight;
this does not implement multi-process distributed ownership.

The cancellation is cooperative: once admitted it is honored at the next
calibration progress boundary (including model cleanup). If cancellation
arrives before final record commitment, it wins even if the runner has
returned a valid result. When commitment wins, the later cancel is refused.
Only successful GLM records are eligible for advertisement; failure/cancellation
remain observable even though they do not supply a GLM. Persist uses same-
directory atomic replacement. If persistence of even the failure record fails,
the process retains the failure in memory rather than claiming success.

Worker uses existing when, enabledWhen and labelByState declarations to expose
only one of Calibrate/Cancel at a time. While CANCELLING, the disabled control
reads Canceling…. Until a valid observation arrives both actions are hidden.
Both existing confirmations are retained. No immediate model abort is promised.
The lifecycle state is a read-only projection; command acknowledgements have no
result binding. Calibration transport no longer acquires the unrelated
marketplace exclusive guard. The existing MCEL dispatcher protects duplicate
intent invocations; backend revision checks provide the authoritative guard.
Read responses below the accepted revision are refused, including at MCEL's
synchronous read-commit boundary. A late mutation acknowledgement cannot regress
a lifecycle or dial state. While Worker is visible the host polls (including
idle), with a single local read sequence and follow-up on command settlement.
The former bespoke progress span is removed. The existing generic progress
record remains visible; richer structured presentation is out of scope.

Verification (from repo root):
```powershell
python -m unittest discover -s tests -p test_worker_wui01a.py -v
python -m pytest -q --confcutdir=tests tests/test_worker_calibration_dial.py
```

Tests use deterministic events with a synthetic calibration record, the real
compiled Worker and runtime contract, the isolated HTTP handler, and real
Worker port with an in-memory HTTP transport that holds the start response
until cancellation is admitted. The optional Playwright test uses the
generated Worker page with a fake transport, deliberately holds start POST
response, and checks actual controls. No model is loaded by qualification.
Full live viewport/actual model cancellation and browser geometry require
the applicable complete local installation. Revision is a safe integer based
on server clock at startup and monotonic increments thereafter. If a server
restart moves its clock backwards behind a previously accepted revision,
the current client fails closed until reopened.
