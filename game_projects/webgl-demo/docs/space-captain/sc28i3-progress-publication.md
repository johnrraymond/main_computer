# SC28I3 — Progress publication isolation

## Evidence

Windows Fast-3 functional run `run-20261214T183507Z-351065000` completed the Union's six decisions and the League ruler and industry computations. The game failed before committing actor 7 at `captain-review`, revision 7, with WinError 5 during replacement of `progress.json`. The browser test read the same file every 500 ms. A sharing conflict is plausible, but the exact process holding the file is not identified by the traceback. The error is not evidence of failed neural inference.

## Correction

- The in-process functional runner obtains the completed immutable-by-convention progress snapshot directly from the session; it no longer opens the progress file. UI revision/error checks still operate through the browser.
- JSON replacement uses a uniquely named closed sibling temporary file, and retries Windows errors 5, 32 and 33 with bounded delays totaling at most 1.175 seconds. Other errors propagate immediately. No truncate-in-place fallback.
- Progress and separate failure diagnostic files are best effort. Exhausted I/O errors are recorded on the console, in the session's telemetry error count and latest error, and in the final report. Live progress remains available in memory. Original command failure remains authoritative.
- Required report publication and native trajectory writes remain strict. No changes to game law, player controls, institutional preferences or inference profile.

## Qualification

17 authority/diagnostic tests passed on Linux, including forced Windows-style replacement errors throughout a full round (19 replay-verified transitions), preservation of an existing report when replacement fails, immediate unrelated I/O error propagation, and original exception retention. Scripted browser regression through the explicit test-only bridge passed 26/26 checks with seven injected WinError 5 replacement failures. The closed game recorded a telemetry warning and completed 57 transitions. Windows native sharing and live Fast-3 complete-game acceptance remain pending. Direct browser navigation was already proven in the supplied Windows run.

From repository root:

```powershell
python -m pytest -q --confcutdir=game_projects/space_captain/tests game_projects/space_captain/tests/test_mcel_space_captain_telemetry.py game_projects/space_captain/tests/test_mcel_space_captain_failure.py game_projects/space_captain/tests/test_mcel_space_captain_play.py
python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke --play-test --advisers fast-3 --nanojev-python ..\NanoJev\.venv\Scripts\python.exe
```
