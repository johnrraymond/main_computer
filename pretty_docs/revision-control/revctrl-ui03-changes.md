# REVCTRL-UI03 — Changes and commit workflow

Baseline: accepted REVCTRL-UI01A applied on MAIN02E. This is an application-level
semantic change, not a shared renderer or Git backend change.

- `changes`: observe changed files, highlight one, toggle explicit commit basket.
- `changes-preview`: inspect diff, choose working files or staged index, supply
  message, review the exact selected paths, approve, observe commit and hook outcome.
- `changes-advanced`: precise edits, shelf and archive selection, with their own
  scoped review and execution surfaces; the selection remains visible.
- Repository context retains state-dependent Lock/Unlock. Locked/active/reviewing
  conditions disable commit forms. Approval retains its existing digest,
  confirmation, idempotency key and backend revalidation.
- The review reports hook intent only; a successful receipt reports actual hook
  execution, selected path count and new revision. A refusal does not display a
  newly committed revision. Successful locally submitted commits request a
  read-only refresh of the current changes view.

Acceptance: `python -m pytest -q --confcutdir=tests tests/test_revision_control_ui03.py tests/test_revision_control_ui01a.py tests/test_revision_control_main02d.py tests/test_revision_control_main02e.py --junitxml=runtime/reports/revision-control/REVCTRL-UI03.xml`.
The UI03 browser test uses the real MCEL renderer, application port, isolated
Revision Service dispatcher, disposable Git checkout and incumbent hook. Only
browser HTTP transport is bridged. It tests clean and refused commits, exact
selected-path scope, no mutation before approval, and unrelated staging
preservation. Full installed Windows navigation, automatic post-commit reload,
visual and theme/chrome acceptance remain live checks.

## UI03A — browser acceptance lifecycle correction

The Windows UI03 report failed in both rendered hook cases after approval,
while observing the operation. The same Playwright exception was reproduced
locally with a successful durable commit and no observed main-frame navigation
or crash. The exact underlying Chromium protocol error is unconfirmed.

The browser driver and browser now launch with the original home environment;
Git fixture execution remains isolated. Test calls retain their promises in
the page and observe settlement independently, rather than awaiting Git-backed
promises directly through a DevTools evaluation. Each intent is dispatched
once. The test still clicks the real approval control and requires the same
hook, selected-file, staging-preservation and rendered outcome assertions.
Unexpected navigation, context destruction and crashes remain test failures;
the diagnostic includes the browser, navigation events and existing durable
operation state. No production application code or hook changes are included.
