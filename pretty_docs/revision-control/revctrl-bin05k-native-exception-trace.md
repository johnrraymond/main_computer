# BIN0405K — Native exception-origin tracing

## Evidence and scope

Candidate `751f0627c9a54e35aec7c1a2003dfa4e` passed real FDB, all three native hub health/identity probes, native SEH opaque HTTP transport and 60 concurrent health requests. Both MSK issue POSTs entered `do_POST` after `_preflight_post`, logged `started`, and disconnected without a response; all processes survived. Worker session failed at the same issue request, and persistence was blocked. No fatal primitive failure was reported. The generated `SOWs.connection_task` receives the handler result but does not report it before retiring the connection. An escaping exception is a plausible explanation, not an established root cause.

The native object runtime encodes Python exceptions as successful ERROR references. Existing failure tracing only observes dispatch refusal. This patch adds an independent opt-in `PY3_SERVICE_EXCEPTION_TRACE=1` (enabled solely for the disposable SLH guest). Each newly observed ERROR reference is logged with its primitive, class, opaque identity, argument metadata and up to eight preceding primitive metadata rows. No exception message, object content, signed payload, credential, or request data is printed. The process-wide 256-identity budget emits one explicit limit marker when reached. Trace history is per native thread, not a guaranteed logical task stack. An exception can be handled normally, and errors created and consumed entirely inside a primitive need not be observed; these diagnostics are not proof of a terminal exception.

The guest captures bounded new stderr metadata separately for each failed MSK or worker gate, even if the service remains alive. It preserves the original gate results and full per-process stderr files. An empty excerpt does not prove absence of exceptions.

## Baseline and execution

`service_objects.h` preimage SHA256 `77eea4b996989187087e7cc25fb0fd6ec0c3d0ac1bb7f9fc0ca4dca64311c54c` (BIN0405J). `guest.py` preimage SHA256 `61c3b0205926ee146cd171c528c8a2602a317d14c101f203762d6a5f602061f7` (BIN0405I). Prior fixes are preserved. No application source, Bend lowering, worker ABI, authentication, database policy, or publication changes.

Apply via `python new_patch.py "$env:USERPROFILE\Downloads\REVCTRL-BIN0405K-native-exception-trace.zip"` and run `python -u -m tools.native_managed.candidate all`. The retained worker eligibility checks remain authoritative. Only the root runtime is expected to rebuild. The prior candidate cannot emit the new trace. No production promotion. Local C and Python harness selected regression: 4 passed, 14 deselected. Actual SLH MSK behavior remains unverified.
