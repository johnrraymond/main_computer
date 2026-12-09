# SC03 — Matched campaign decision-provider bakeoff

## Purpose and authority

Exercise SC02 as a complete 120-turn mock campaign, changing only autonomous captains' legal action selection. Do not retrain AI17 or modify production game authority. The original SC02 page and default `step(state, order)` remain the control. The optional third argument to `step` is a synchronous decision provider. It receives a copied actor-local observation, legal candidates and local/adjacent station data; it returns a legal candidate index. An invalid index aborts the turn without mutating the input state. The same SC02 command effects and crisis processing run in every arm.

The three arms are:

* Legacy: original SC02 candidate ordering and selection.
* Exact: AI17's explicit weighted expected/worst-case utility formula (JavaScript implementation, checked against the original Python function).
* Learned: actual `structured_expanded.pt`, a shared 19→96→48→1 Tanh candidate scorer exported from the qualified AI17 run. The local exporter checks the qualification, selection, evidence digests, source runner hash, and checkpoint hash against both metadata and report. Before campaign execution it verifies the original raw input encoding, exact utilities, learned logits, all 400 retained holdout choices, and 120 SC02-derived projections in Python/PyTorch and JavaScript. Near-tied differences on new game cases are reported; retained holdout choice mismatches block execution. There is no automatic fallback or retraining. `--fixture-only` is an explicit random-weight wiring check, not a learned performance result.

## Projection contract (experimental, fixed across providers)

The five axes follow AI17: mission progress, ship survival, crew survival, resource reserve, future cooperation. Role-specific weights are bounded between 1 and 9 and varied by captain disposition. Legal move/hold/buy/sell/raid/repair alternatives are constructed by SC02, not by the model. Immediate action effects use existing mock station and cargo rules. Mission, resource and cooperation values are declared normalized design proxies, not independently validated outcome forecasts. NPC hull is constant in SC02; crew score is neutral because NPC crew state does not exist. Both possible-world rows are identical because the NPC effects are deterministic in this mock. There is no manufactured probabilistic uncertainty. AI17's trained head can score any legal candidate count using its shared scalar scorer; original training used three. This change of distribution requires empirical evaluation. Exact maximization is correctness under this declared utility model, not global campaign optimality. No player orders, scripted operation response logic or deadline handling is replaced in this patch. Local operation support is still the preexisting SC02 role/location rule.

## Execution and evidence

Run from `main_computer/nanojev` using the existing NanoJev Python environment:

```powershell
& $py -u -m tools.nanojev_sc03_campaign_bakeoff
```

Default source: `runtime/reports/nanojev_ai17_strategic/9eac8a33c1dea377`. An alternate *completed, qualified* 400-case AI17 run may be supplied via `--ai17-run`. Missing/incompatible evidence is a hard failure. Default seeds: 1,2,7,19,37,71,137,503. Each is evaluated with both a passive observer and the original greedy SC02 automated captain; each policy is held fixed across three NPC providers. Greedy decisions can diverge when the world changes. Up to 48 campaigns / 207,360 NPC decisions (early ship loss can shorten campaigns), plus replay. `--seeds 1 7` is a smaller live smoke. All reports and the automatically exported local `model.json` are under `runtime/reports/space-captain-sc03/<run>/`. Each campaign report contains decisions by turn, state hashes, full final operation records, metrics, and sampled disagreements with projections and utility values. A summary reports matched-seed differences, actual lives protected/lost, operation success, player survival, station damage/stock, actor movements, per-role actions and objective regret. Conditional operations change the population exposed; compare denominators and operation records, not raw loss totals alone. Timing includes decision projection and scoring, excludes context preparation, tracing, and other simulation work. No campaign result is a human playtest or production qualification.

`decision-index.html` is a separate playable UI. Exact is available immediately; the learned choice is unlocked by selecting the locally generated `model.json` from the runner's report directory. The browser validates format, not original checkpoint provenance; the runner performs the qualification checks. Provider changes reset the campaign. Replay is provider/checkpoint-bound. Original `index.html` remains unchanged.

## Local wiring acceptance

* Original SC02: `node .../campaign/smoke.js` (13 cases / 820 checks).
* SC03: `node .../campaign/decision_smoke.js` (legal choices, input immutability, exact maxima, permutation equivariance, invalid provider refusal).
* Explicit fixture-only two-seed comparison: 12 complete campaigns, 51,840 NPC decisions, deterministic state hashes at every replayed turn. Fixture output cannot be used to claim performance of the retained AI17 head.
* `python .../campaign/decision_browser_smoke.py` tests actual HTML/JS embedded in Chromium, exact/control switch, replay, and missing/fixture model refusal. Direct local-file navigation and qualified browser loading remain target-machine checks.

## Next admission decision

Do not choose a provider merely because it has the lowest regret. Inspect role-specific behavior, shared operation outcomes, differences in local objectives versus regional consequences, and whether strategic variety survives. Use the selected provider for further playable mock development only after reviewing live campaign evidence. Expanding NPC combat, beliefs, commitments and longer-horizon predictions is separate gameplay work, not covered by this gate.
