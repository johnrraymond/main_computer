# MCA12H3E2B — Calculator workspace convergence and Code Editor certification

Baseline: main_computer_test-20261205-101503.zip. Code Editor's production repository/session implementation is conserved, not replaced. Calculator now participates in the existing shared workspace address authority; no alternate history writer or computation engine is introduced.

## Address contract

The canonical Calculator route accepts mode (`basic`, `graphing`, `symbolic`, `help`), and the last successfully submitted pure expression in the active computational mode. Graph expressions require all four finite, ordered bounds. A mode-only address is valid. Python admission and browser codecs reject duplicate, foreign, malformed or inapplicable fields. The expression address budget is 512 Unicode code points and the existing 2048-character href bound; an otherwise successful but nonportable computation still works, and the address becomes mode-only with a diagnostic. Expressions entered but not successfully computed are not published to history. Explicit Clear of the computed result revokes its retained submission. The current active mode is the address; the other mode's retained state remains local to the mounted workspace. Calculator results are recomputed, never serialized in the address.

The canonical runtime binds through `McelResourceNavigation.bindWorkspaceAddress`. Restoration revokes stale result ownership, restores the addressed fields and invokes only the existing pure arithmetic or graph intent through its validated capability port. The embedded helper remains mounted and retains its existing Calculator-owned context. Symbolic expressions/results, notebook content, model prompts, credentials, and service operations are not portable address state. Address restoration does not prepare Mathics, submit a symbolic computation or issue an AI request. Explicit symbolic mode selection and subsequent explicit evaluation retain their existing preparation behavior. Noncanonical candidate hosts retain prior behavior.

## Acceptance

The targeted local suite passed 36 tests (26 Calculator convergence, 3 shared workspace address authority, 5 Code Editor write-receipt and 2 runtime authority tests). Calculator isolated Chromium witnesses substitute only URL/history transport; the real generated host, runtime, core and capability authority execute. The dedicated real-shell HTTP witness failed to start in the build environment because Chromium reports ERR_BLOCKED_BY_ADMINISTRATOR; do not count it as passed. Full Code Editor repository/session certification was blocked at collection by the export omitting `game_projects/webgl-demo/game.json`. A broader Calculator regression run timed out before returning a complete result; it is not certified. No live service or write was performed. Existing Code Editor source is unchanged.

Run from the repository root:

```powershell
python -m pytest -q --confcutdir=tests tests/test_mcel_calculator_workspace_e2b.py tests/test_mcel_calculator_workspace_e2b_http.py tests/test_mcel_workspace_address_authority.py tests/test_mcel_code_editor_workspace_completion.py tests/test_mcel_code_editor_workspace_completion_http.py tests/test_mcel_code_editor_session_startup.py tests/test_mcel_code_editor_write_receipt_validation.py tests/test_mcel_code_editor_runtime_authority.py --junitxml=runtime/reports/MCEL-E2B.xml
python -m tools.mcel_mount_acceptance
```

The shared mount gate adds the 26-case Calculator suite; the full HTTP witness remains separately mandatory. E2B is not fully certified until these checks pass on the user's repository. Remaining migrations: Wallet, Worker, SLH, Email; legacy application inventory and retirement remain later phases.
