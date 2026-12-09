# BC02D4A — Disposable browser lifecycle correction

## Observed Windows acceptance failure

BC02D4 returned 703 passing and five failing regression tests. E57 timed out waiting for the HTTP response; its teardown reported DEPENDENCY_UNAVAILABLE and Windows refused deletion of an open SQLite database. E61, E68, S11 and S12 failed native browser thread shutdown verification. The six non-browser BC02D4 scenarios and 32 earlier scenarios passed.

## Corrected boundaries

- The isolated client accepts an explicit timeout (default remains 10 seconds). BC02D4 acceptance clients use 60 seconds, exceeding the incumbent browser call's 35-second deadline.
- BC02D4 opts into draining HTTP request handlers before closing the incumbent or deleting its disposable directory. A disconnected socket does not cancel a native operation. Expected response write disconnect errors are handled at the transport boundary only.
- Browser shutdown gives the original worker a total 60-second grace period. It remains a failure if that worker is still alive. The native production Browser module is unchanged. The inherited close method still owns Chromium cleanup; no global process termination or changes to installed browsers are performed.
- Native action timing, sanitized worker stack locations and shutdown status are recorded in successful browser scenario evidence. If an operation or shutdown fails, a browser-diagnostic.json is retained under runtime/reports/backend-discovery/BC02D4/<run_id>/, outside the disposable fixture.
- The surface retains an original request exception if teardown also fails, appending the teardown failure as an exception note. The previous authority close is still attempted.

## Acceptance

Apply after BC02D4. Run the BC02D4 test file first; all 20 tests should pass, including all five native browser scenarios. The three added regression tests check worker shutdown waiting, refusal to certify a live worker, and draining a disconnected request that holds a real SQLite transaction before database deletion. Run the cumulative BC02B through BC02D4 suite (711 expected passes) and the existing BC02D4 qualify command. A complete qualification on the full checkout should produce 43 isolated LIVE_PASS, 145 BLOCKED and four DEFERRED_CONDITIONAL, with no FAIL. A skipped browser test is not browser acceptance.

## Limitations

This fixes demonstrable deadline and teardown ordering defects, not a proven underlying Windows Playwright stall. The native bridge may still fail during startup or shutdown; consult retained diagnostics instead of overriding the acceptance gate. Thread termination and session-close observations are required, not a claim of OS-wide browser process auditing. No new production functionality, route mounting, external navigation or model-weight acceptance is provided.
