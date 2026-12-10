# SC08 — Existing intelligence candidate screening qualification

## Decision and scope

Retain V3 screening with the previously examined 75/25 composition as the reference. No alternative screening method has qualified for adoption. This experiment is additive and opt-in; it changes neither game law, model weights, neural policy, nor existing source/replay contracts. The unchanged preceding composition qualification files are included for dependency completeness.

The known failure is exclusion of population-preserving alternatives before deep evaluation. The proposed correction was to nominate candidates using existing D1/D2 geometric, bottleneck, trajectory and minimax measures on the original seven faculties. The V3 root forecasts, including its conditional trade branches, remain unchanged. Root snapshots are added to permit the original Python faculty adapter to evaluate those forecasts. The new JS bridge is an isolated derivative of the V3 bridge because historical plans seal the original file by hash; no replacement of the V3 source is performed. The bridge separates preliminary and deep evaluation, with Python reusing the existing numerical functions. The live trial uses the same 75% V3 utility / 25% equal mean of the four original-capability components, same dominance check and same per-position number of deep candidates as V3 would have on the same state. Wait is always retained. No new neural inference.

## Retrospective experiment

Input: complete revision 03 recordings, Current and Restructured, same seed 62027015. 144 decisions, 3,288 legal alternatives, 156 independently reconstructed transitions. Every archived non-forced root forecast score, 22-component tensor, nomination receipt and legal key list matched. All eight screens had 585 deep candidate slots (including wait). An opportunity is a decision position with at least one comparable alternative improving a measured outcome relative to the recorded action. Retention means at least one such alternative is nominated; it is not a claim of deep eligibility or actual selection. Illegal recorded suffixes are omitted, not counted as failures. Next/final macro recall averages recall across informative metrics, giving each metric equal weight. The metrics include capital and total population, food and energy, fleet and capital fleet, capacity, technology, territory and capital retention, legitimacy, credits, production, shortages, attrition and trade. Production, shortages, attrition and trade are campaign-wide. Some metrics have few or no informative positions. Conditional opportunity retention counts positions with an offer, accept, trade or accept-trade legal action where at least one such action is nominated, not successful cooperation or selection of the same conditional order.

| Method | Next recall | Final recall | Final capital population | Conditional |
|---|---:|---:|---:|---:|
| v3 | 66.19% | 66.27% | 4/12 | 23/23 |
| utility-geo-bot-traj | 65.25% | 68.38% | 7/12 | 6/23 |
| utility-geo-bot-minimax | 61.92% | 64.43% | 7/12 | 5/23 |
| utility-geo-traj-minimax | 61.07% | 61.85% | 7/12 | 4/23 |
| utility-bot-traj-minimax | 61.07% | 61.85% | 7/12 | 4/23 |
| utility-geo-bot-conditional | 62.57% | 67.00% | 6/12 | 23/23 |
| utility-geo-minimax-conditional | 64.99% | 66.73% | 5/12 | 23/23 |
| utility-all-four-diverse | 63.23% | 65.73% | 6/12 | 23/23 |

The diagnostic rule maximizes the sum of next/final macro recall, subject to retaining at least V3's conditional-position and final-capital-population opportunity counts. V3 wins. The closest eligible challenger by this rule is utility-geo-minimax-conditional, chosen for live examination despite not winning the retrospective test. The pure geometric configurations recover population opportunities but materially reduce conditional nomination coverage. This is a reason not to replace the previous screening architecture wholesale.

## Independently executed six-turn campaigns

Both challenger runs were completed locally with actual game laws and mathematical intelligence only. The previous corrected 75/25 runs are the matched controls, same seed and turn limit. Every challenger checkpoint passed its sealed reader and every control/challenger transition was independently reconstructed using the matching law (312 total). All recorded control composition vectors and scores were reproduced. The prior control runner file hash differs from the currently delivered runner (it was changed after the control runs); historical source identity for that runner is not certified, but its sealed decisions, composition arithmetic, matching game law and transition reconstruction are verified. No new neural calls. All eight focused tests passed, including same-budget nomination, small/forced decks, V3 root/deep forecast parity in each game variant, replay recovery, and observation-boundary isolation for conditional trade roots.

| Measurement | Current control | Current challenger | Restructured control | Restructured challenger |
|---|---:|---:|---:|---:|
| Population | 120 | 120 | 125 | 123 |
| Population lost | 0 | 0 | 0 | 0 |
| Births | 0 | 0 | 5 | 3 |
| Shortages | 9 | 8 | 1 | 2 |
| Production | 443 | 437 | 450 | 448 |
| Capacity | 14 | 15 | 15 | 14 |
| Fleet | 31 | 29 | 33 | 35 |
| Attrition events | 3 | 3 | 1 | 1 |
| Technology (each) | 3 | 3 | 3 | 3 |
| Agreements | 0 | 0 | 1 | 1 |
| Completed trade | 0 | 0 | 0 | 0 |
| Invalid orders | 0 | 0 | 0 | 0 |
| Legal alternatives | 1610 | 1583 | 1631 | 1661 |
| Deep candidates | 297 | 288 | 297 | 296 |
| Union final capital food | 3 | 6 | 0 | 10 |
| Union final capital energy | 7 | 3 | 4 | 2 |

The Restructured challenger accepted an agreement by turn three (control turn five), and Union's capital had more food at the end in both challengers, but less energy. These are mixed tradeoffs, not general improvements. Deep calls across divergent campaigns differ because legal alternatives and V3's per-state budget vary; the retrospective comparison fixes the count exactly. Measured wall times are not an isolated performance bakeoff because the trajectories and concurrent load differ. Both runs preserved population but neither completed trade. One seed, two variants of the same starting universe, six turns: no independent qualification, long-term sustainability claim or live policy admission.

## Reproduce (optional)

From nanojev, with revision 03 installed:

```
python -m pytest -q --confcutdir=tests --rootdir=. tests/test_sc08b_screening.py
python -m tools.nanojev_sc08b_screening
python -m tools.nanojev_sc08b_screening_trial --version current --method utility-geo-minimax-conditional --headless
python -m tools.nanojev_sc08b_screening_trial --version restructured --method utility-geo-minimax-conditional --headless
```

Omit `--headless` for the existing visual interface. Add `--replay` to read a matching recorded campaign. The diagnostic accepts `--archive` for the supplied revision 03 ZIP instead of the default local report roots. Reports and checkpoints are under runtime/reports/space-captain-sc08b. The screen trial uses a separate sealed recording root; do not reuse an older root. Historical source files remain unchanged.

## Next decision

Retain the existing 75/25 reference and do not switch screening wholesale. The next useful diagnostic is to identify individual missing opportunities and isolate whether V3's preliminary forecast is misleading, a useful existing nomination slot is displaced, or deep dominance eliminates the alternative. Only make a narrowly supported change. Do not launch another broad architectural research program. Completed international trade and long-duration sustainable gameplay remain open.
