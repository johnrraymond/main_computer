# SC29J3 — Mine semantic relationships

Space Captain must be the calibration laboratory for self-organizing MCEL surfaces. The task is to discover what questions emerge, which systems and instruments could serve them, what information is available, and what code and mathematics remain unqualified. This additive offline miner uses the completed SC29J2 capture, not a second game engine. It does not set navigation scores, automatically switch workspaces, or change native rules. A human must ultimately qualify playability and enjoyment.

## Usage

From the repository root, select the latest completed calibration directory explicitly (the command below chooses the latest directory, then the miner verifies its completion):

```powershell
$run = Get-ChildItem runtime\reports\space-captain\SC29J2-calibration -Directory | Sort-Object Name -Descending | Select-Object -First 1
python -u -m game_projects.space_captain.tools.mcel_space_captain_semantic_mine --source $run.FullName
```

For cross-campaign evidence pass multiple completed run directories after `--source`. One run can already contain multiple seeds. Duplicate journal digests are rejected. Additional calibration campaigns should use independent seeds and controlled variation rather than treating adjacent frames as independent observations. The supplied summary covers only seed 62028417. No full SC29J2 trajectory files were supplied to the patch environment, so actual mining of that campaign remains to be run locally. No engine or browser needed by the miner.

## Reports

* `semantic-graph.json`: typed nodes (circumstance, question, information field, capability, operation, consequence observation, workspace candidate, unresolved question), directed relations, support counts, distinct seed support and bounded frame references. Provisional mappings, native legality evidence, context co-occurrence, observed temporal associations, recorded gaps and design hypotheses are separately labeled. An edge is not necessarily a causal dependency.
* `campaign-*.json`: consolidated captain action-kind availability episodes with full initial/last alternatives, operand changes, first/last frames/clocks, selected frames and censoring; institutional decision episodes (not continuous capability windows); raw unresolved records grouped into recurrence series; immediate next-receipt visible changes for committed non-wait actions; event timing; descriptive information measurements and ranking/forecast coverage. Closing an availability window does not establish question resolution. Recurrence series are not asserted to have continuous persistence. An idle captain record is clock-level evidence only.
* `presentation-candidates.json`: changes in candidate questions and exact alternatives for the same participant and frame. Institutional entries appear only at their actual decision boundary. This is an offline calibration record, not a live player payload. No priority or automatic switching is assigned. Workspace labels come from provisional SC29J2 question families, including unclassified kinds. Information availability is not evidence of necessity.
* `scope-comparison.json`: per-campaign support for operations, with separate counts of captain availability episodes, institutional decision episodes and selections. Multiple campaigns with the same seed are not independent seeds.
* `surface-requirements.json`: candidate requirements connected to graph evidence and explicit repository anchor candidates. A present source anchor is not qualification; an unranked action is not proof of missing native code. No implementation gap is admitted without behavioral reconciliation.
* `summary.md`, `report.json`: human-readable timing and machine-readable status and counts.

## Evidence discipline

Participant frames and institutional opportunities are checked against capture counts and state identity. Full observer state is not read. The source is a completed capture, not a new native replay; native receipt verification belongs to SC29J2. Information measures are empirical plug-in mutual information between observed legal action-kind context and committed selected kind, separated by campaign and role. Idle captain episodes are excluded because they lack exact predecision frames. Lagged associations use the first participant observation at the previous distinct clock, with zero/positive/negative bins, excluding unknown numeric values. Counts and joint support, singleton cells and degenerate distributions are reported. These are not estimates of human interestingness, causal transfer entropy, or information gain about hidden world truth. Opportunity coverage counts each institutional decision per kind; candidate coverage counts individual action keys. Do not confuse those denominators. Immediate visible changes may omit effects outside participant knowledge or subsequent receipts. No unobserved effects are manufactured.

SC29J1 paired conditional forks remain the appropriate evidence for isolated action modulation; this stage does not combine their observer-side metrics with the participant-facing candidate graph or claim causal identification. The next stage should link matched intervention results to semantic episode changes and validate specific hypotheses, then reconcile source contracts, implement the smallest missing semantic systems and calibrate navigation competition/pacing with human play. Preserve user authority and all native transitions.

Local qualification: six focused tests including end-to-end report generation on a synthetic SC29J2-format fixture. No live native or actual campaign mining qualification performed here. No existing repository files overwritten.
