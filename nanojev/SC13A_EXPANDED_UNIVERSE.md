# SC13A — Expanded-universe exploratory probe

## Purpose

Increase the complexity of the experimental environment before changing the intelligence. SC12A/B used a universe with one farm, one mine, one fabricator and one shipyard. The farm monopoly dominated the strategic trajectory. Preserve those recordings as critical-dependency evidence, not the default environment for general intelligence research.

## Experimental scope

- Three civilizations, six institutions each (18 institutions total).
- Eighteen systems: exactly three capitals, farms, reactors, mines, fabricators and shipyards; one of each starts under each civilization. The native laboratory creates the systems and their stocks. No special resources are granted.
- Each civilization has domestic capital-centred lanes and a secondary outer-node chain; each pair of civilizations has a capital lane and an additional border lane. All lanes have capacity eight, as in the historical small-world adapter. Starting positions and border-node choice are topology design choices, not learned intelligence.
- Current law initially, seed 62027017, 12 turns, width four, 75/25 composition, original V3 nomination, Wide neural influence five, SC11B wait-relative scoring. Total: 216 decisions and 228 committed checkpoints. The same runner can backfill the mathematical control with influence zero. Restructured law is available as an option but is not part of the initial campaign.
- Three resource nodes universe-wide do not guarantee domestic redundancy; loss of a producer may still impose a domestic dependency. The third civilization and multiple production sites provide potential alternative partners rather than guaranteed rescue or cooperation.

## Implementation

`tools/sc13a_expanded_game.js` adapts the native initial topology, schedule and observation-only hypothesis size. It calls the existing laboratory for legal orders, transitions, invariants, and the existing Current/Restructured tick implementation. The native laboratory is not edited.

`tools/sc13a_expanded_trade.js` is the historical V3 planner with exactly one dependency-binding line replaced: expanded topology and hypothesis adapter instead of the small-world adapter. The parity test enforces this source relationship. This isolated forward derivative preserves old source-hash-bound recordings; it is not a new strategic planner. The original two response hypotheses (cooperation and foreign nonacceptance) are retained. They do not independently enumerate every combination of third-party intent. The seven-faculty neural input and existing fixed calibration are unchanged; the probe is a test of transfer to the larger environment, not a claim of multipolar neural competence.

`tools/nanojev_sc13a_experiment.py` reuses the SC08 dominance and 75/25 composition functions, SC11B neural receipt and final scoring, existing frozen model and session, and sealed checkpoint writer. Its topology-aware reader verifies the 19-checkpoint turn cadence, identities, plan and initial bindings, source hashes, scoring receipts and checkpoint chains. Historical files are not modified. This is a headless experimental forward path; the existing replay renderer can be invoked with `--replay`, but its expanded presentation has not been qualified here.

## Admission and execution

Before loading the frozen model, the runner performs a disposable all-wait round: validates three native polities and all six resource classes; verifies both observation-based hypotheses for all 18 institutions (36 checks), preservation of public topology and lanes, inclusion of legal root orders, actual authority receipts and one economic tick. The preflight is not a campaign and does not feed its state into the experiment. The starting state hash must match the freshly constructed initial state, and the preflight digest is bound into the plan. Fail closed if the native source or hypothesis construction is incompatible; do not silently truncate an expanded state to the old small world or disable neural inference.

From NanoJev, run:

```powershell
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$base = "$env:USERPROFILE\main_computer\runtime\reports\space-captain-sc08b\SC13A-$stamp"
if (-not $py) { $py = (Get-Command python).Source }
& $py -u -m tools.nanojev_sc13a_experiment --version current --seed 62027017 --turns 12 --width 4 --neural-influence 5 --root "$base\expanded-hybrid"
```

The run writes `topology-preflight.json`, sealed `plan.json`, complete checkpoint recordings, and `summary.json` on success. A refusal is written to `failure.json`. Archive the entire `$base` on either success or failure. Same-root resume requires unchanged plan, initial state, preflight and source bindings.

## Qualification boundary

Offline: nine focused tests passed with both SC12 archives, including exact decision-score receipt parity across 288 historical decision positions (forced decisions counted, nonforced receipts recomposed), third-polity capital binding, resource distribution checks, 228-step schedule, and synthetic sealed third-polity receipt roundtrip/corruption refusal. Both JavaScript files passed Node syntax validation. Synthetic receipt tests are not laboratory transition tests.

Live: the supplied NanoJev snapshot lacks the external `game_projects` laboratory and frozen model artifacts. No expanded-universe game, native hypothesis or native transition was executed here. Live preflight and actual autonomous campaign remain the acceptance gate. No result or new confidence rating is claimed in advance. Future qualification should distinguish absolute competence, complementary neural judgment and competitive superiority; an eventual mathematical control should use exactly the same seed and topology.
