# SC29J4 — Question competition, temporal calibration and surface reconciliation

## Governing objective

Space Captain must be the laboratory for discovering and qualifying the self-organizing semantic mechanisms of MCEL. The smoke test must evolve into the real playable surface, rather than be replaced by a separately designed UI. Humans and mathematical intelligence must operate against the same native authority. The aim is to present interesting questions as they occur, with the right instruments, actions and pacing, while preserving user authority. This stage collects evidence for that transformation. No production navigation policy or new game rule is admitted.

## Source and scope

Read a completed SC29J3 mining run and the SC29J2 capture paths it references. Reuse SC29J3's identity/count checks; reconstruct the complete per-polity candidate stream from participant frames and turn-scoped institutional opportunities and require exact agreement with SC29J3's recorded presentation changes. Hash the source artifacts. No observer states are read; no replay or new simulation run is required. Historical selected actions are retained solely for evaluation, never for scoring. Future availability durations, future observations and future actions are excluded from prospective scores. This is offline presentation simulation on fixed native trajectories, not closed-loop human or AI play. Workspaces remain provisional families from SC29J2/3, including unclassified operations.

## Experimental arms

Seven candidate competition policies, each with 0, 1 or 2 simulation clocks minimum workspace dwell (21 arms per campaign):

- Stable: retain the previous available family on ties; stable lexical choice otherwise.
- Novelty: negative log of a smoothed empirical frequency of earlier openings of a role/actor/kind question. This is a novelty proxy, not expected information gain or world-state entropy.
- Agency: log2(1 + number of distinct alternatives). This is option breadth, not expected influence over outcomes.
- Persistence: elapsed clocks since the question became available; no future expiration used.
- Observed change: count current gained/lost/changed-operand labels associated with the operation kind. Association, not causality.
- Forecast survival: highest recorded four-clock (or supplied horizon) conditional survival-score delta versus wait among mathematically feasible alternatives. Retain all available per-alternative raw survival/food/energy/fleet/capacity/security deltas and forecast assumptions, including ranked-infeasible alternatives, for analysis. Missing forecasts remain unknown. A forecast-only policy privileges supported candidates and has explicit stable fallback if none have forecasts; it is a diagnostic comparison, not a recommendation.
- Rank fusion: mean of normalized distinct-value ranks on novelty, agency, persistence and observed change. Equal weights are an experimental control, not learned priorities.

A family competes through the maximum question score, rather than the sum, to avoid artificial strength from duplicated operations. All candidate questions, alternative operands, raw features, family strengths, focus choices and choice reasons are retained. Dwell can suppress a switch only while the prior family is still available; losing availability always allows immediate change. No actual workarea is automatically switched. No fabricated command is offered.

Unresolved questions are retained independently, including clock-only captain abstentions with no exact frame and institutional feasibility diagnostics. They are not treated as legal actions or fed into the online priority calculation as if their observation time or resolution were known. A later advisory-question arm must bind participant-visible circumstances and legitimate investigative/rescue capabilities. This is an explicit gap, not a reason to discard these questions. Related operations are provisionally grouped by family; cross-family causal question aggregation is not established. No actual opportunity deadline is inferred from historical disappearance. Information gain/value of information, strategic consequence, urgency and human interest require further controlled modulation, relevant operands and human observations. Do not identify historical AI agreement with fun.

## Temporal measurements

For each arm retain coverage of new questions, exact recorded non-wait choice representation, workarea and focused-question coverage, workarea transitions and switches (including same-clock and while prior still available), closed workspace durations, right-censored durations, episode first service delay, closed and censored never-served episodes. Observed opportunity disappearance is not necessarily resolution or a deadline. Compare three presentation stop proposals: every receipt; semantic change (notable, question or operand changes, workspace transition); workspace focus (focus/family change or relevant question/operand change). Retain stop counts, recorded non-wait decisions and new questions occurring at stops, and simulation-clock intervals between them. All underlying receipt data remains intact; these are candidate presentation schedules, not actual human reading times or skipped engine clocks. Compare missed opportunities against interruption frequency; do not optimize a scalar before human qualification.

## Reconciliation

Carry the 43 (or actual discovered count) candidate requirements and supporting graph edges into a reconciliation report. Read the actual repository anchors named by the capture; distinguish absence, hash match and drift; inspect bounded exact token occurrences with source line references. Retain the literal MCEL declarations and parsed application/instrument contracts. Link capability candidates to observed native/ranked/forecast coverage for each campaign. No textual match is accepted as proof of semantic binding or executable qualification; an absent token is not proof of missing code. The anchor list is not a comprehensive repository inventory. This establishes the inspection backlog and qualification targets, not completed reconciliation or new UI implementation.

## Run

Requires installed SC29J2 and SC29J3, with complete local capture and mining directories retained. From the repository root:

```powershell
$run = Get-ChildItem runtime\reports\space-captain\SC29J3-semantic-mining -Directory | Sort-Object Name -Descending | Select-Object -First 1
python -u -m game_projects.space_captain.tools.mcel_space_captain_question_calibrate --source $run.FullName
```

Default 21 arms. Use `--policies stable novelty rank-fusion --dwells 0 1 2` for a narrower experiment. `--output` permits a fresh explicit destination. Results under `runtime/reports/space-captain/SC29J4-question-calibration`. Top-level `summary.md`, `report.json`, `comparison.json` and `repository-reconciliation.json` are the compact analytical outputs. Each campaign directory contains `question-evidence.json`, `unresolved-evidence.json`, `operation-coverage.json`, `policy-comparison.json`, and the full per-arm frame traces. No persistent game state is mutated. Use separate campaigns and independent seeds; the existing SC29J3 report has one seed, so this first run cannot establish generalization. Tests use the actual prior miner and capture fixture schema; full local campaign execution remains outstanding.

## Next

Compare the actual arms, identify candidate semantic grouping and priority mechanisms, expand calibrated circumstances to missing capabilities and unresolved questions, then exercise the promising policies through controlled human play on the same smoke test. Reconcile the demonstrated surface requirements to real MCEL bindings before claiming the game surface is complete. Preserve all existing authority constraints and do not admit full L27 or production intelligence based on this experiment.
