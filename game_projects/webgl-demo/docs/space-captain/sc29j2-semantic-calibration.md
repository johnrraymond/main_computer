# SC29J2 — Semantic calibration simulation

## Governing purpose

Space Captain must become the experimental laboratory for self-organizing MCEL applications. The playable smoke surface and mathematical intelligence consume one semantic authority. Calibration is intended to discover the systems, capabilities, dependencies, interesting questions and temporal pacing needed by that surface, then reconcile them with the code on disk. Do not introduce a separate game engine or implement static navigation priorities in anticipation of evidence.

## Stage delivered

This additive capture runner uses the existing SC29I campaign and SC29J1 archive/identity validation. It can replay the historical control or generate additional seeds through the existing origins smoke entrypoint. Fresh generation currently includes that entrypoint's existing browser acceptance; the calibration stage itself does not open a browser. A native campaign can be used if browser acceptance fails, provided the native report, source identity, journal alignment and native replay all validate. No changes to the native engine, MCEL application, planner, or navigation authority.

At every committed transition and the initial state, query the native participant view separately for each civilization. Retain complete legal captain actions and all observable knowledge, resources, contacts and activity, plus state hash and frame index. Observer state is kept in a separate file, not a player data source. Institutional native legal lists are queried at actual decision boundaries, alongside recorded policy candidates, rankings, forecast coverage and final selection. Busy/idle captain episodes with no committed action have clock-level evidence, not invented exact receipt positions. Use native simulation clocks and event indices, never wall-clock execution speed, for pacing.

### Reports

| File | Purpose |
|---|---|
| report.json, summary.md | Run status, counts, source identity and readable scope summary |
| campaign-*/observer-states.jsonl | All full native states and receipt references; observer-only |
| campaign-*/participant-frames.jsonl | Native visible perspective, legal actions, candidate questions, semantic changes and recorded committed decisions |
| campaign-*/institution-opportunities.jsonl | Active institutional legal actions, ranking/forecast/selection distinctions, and candidate questions |
| campaign-*/captain-decision-episodes.json | All original captain decisions, including abstention |
| campaign-*/notable-moments.json | Candidate moments, changes and elapsed simulation clocks since prior moment for that participant |
| campaign-*/capability-windows.json | Captain action-kind availability intervals, including zero-clock intervals and right-censored final windows |
| campaign-*/semantic-scope.json | Observed action kinds, question candidates, first/last clock and examples |
| campaign-*/unresolved-questions.json | Missing feasible institutional options or recorded resupply abstentions; evidence for further investigation |
| campaign-*/capability-observations.json | Native legality vs ranked feasibility, coverage and selection discrepancies |
| campaign-*/information.json | Empirical entropy, conditional entropy and mutual information of selected action kind by actor role and context, with support |
| scope-across-campaigns.json | Cross-run observed scope and distinct seed coverage |
| repository-anchors.json | Explicit file paths and hashes, not proof of implementation completeness |

The full capture can be large. Use the compressed run directory for analysis. Full observer files must not be wired into a live player perspective or treated as a security boundary.

## Mining and calibration discipline

Question families are provisional labels, not quests, rewards, a navigation ranking, or claims of human interestingness. Unrecognized action kinds are emitted as unclassified, not suppressed. Raw action alternatives are preserved; grouping by kind/target is for capability identity only. Native action availability can disappear during transit or institutional turn changes; distinguish temporary unavailability from a missing system. Candidate question exposures in frame counts are not independent decisions. Native legal keys are not necessarily scored candidates. An omitted forecast is not proof that the action is impossible. No unavailable participant information is filled using observer truth.

Information estimates use committed captain episodes (not idle decisions) and actual institutional decision episodes, split by role, with context categories derived from observed legal action kinds and captain activity/expedition state. These are descriptive plug-in estimates; sparse groups and repeated observations can inflate apparent predictability. They do not establish causation or a calibrated interestingness function. The full records support later mining and matched modulation. Distinct seeds are reported, not claimed statistically independent by default. Duplicate journal trajectories are rejected.

A semantic scope is not the whole universe of systems. The runner exposes observed and unclassified operations, missing ranked/native options and unsolved objectives. Further discovery requires controlled modulation, other scenarios, and human play. Compare source anchors against demonstrated behavioral requirements before marking anything complete. No implementation or navigation qualification is inferred from a file's existence. Subsequent work: compare event timing, build a question/operation/dependency graph, use SC29J1 counterfactuals, reconcile exact source contracts, calibrate competing workspaces and playback pacing, then conduct human and mathematical play. Keep explicit player authority over workspace switching and preserve every underlying transition.

## Run

Requires the installed SC29J1 patch and matching SC29I native source. From repository root:

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_calibrate --source "$env:USERPROFILE\Downloads\SC29I-action-audit.zip"
```

Fresh campaigns plus historical control:

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_calibrate --source "$env:USERPROFILE\Downloads\SC29I-action-audit.zip" --seeds 62028418 62028419 --clocks 64
```

Report root: `runtime/reports/space-captain/SC29J2-calibration/`. The default clock count applies only to fresh runs. A source mismatch or invalid receipt fails the run; completed run directories remain for diagnosis. Reports use explicit status; no production, full L27, or intelligence admission. The local tests use protocol fixtures; actual SC29I source is not present in the supplied snapshot, so native capture and fresh-generation integration require local qualification. Archive inspection confirmed 16 recorded institutional non-wait action kinds; 9 were outside the initial question vocabulary, illustrating why the runner must retain unclassified operations.
