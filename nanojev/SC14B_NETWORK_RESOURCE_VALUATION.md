# SC14B — Installed-route network resource valuation

Status: experimental challenger; offline-qualified; live diagnostic pending.

## Scope

SC14A fixed-order experiments demonstrate that physical supply networks can reduce shortages and attrition. The former flow proxy only credits a donor's own production surplus, and caps incoming supply at local unmet demand. It cannot represent forwarding. SC14B corrects the nominal representation, not the tick law, model, weights, nomination, dominance, neural gate, frozen Wide readout, or wait-relative composition. It is Current-only; the Restructured automatic delivery service is not qualified under this representation.

The new proxy considers installed domestic routes. It uses effective capacity times nominal recipe output, reserves local recipe/fleet/project demand, searches simple paths from recurring surplus to unmet demand, and charges one nominal energy unit per active route. Each route carries at most four units; both directions and all resources share physical lane capacity. Energy can pay the fees of downstream routes, including routes for other goods. Fee provisioning is transactional; an infeasible path leaves no residual flow or fee. No stock, foreign promise, uninstalled edge, or cycle creates recurring supply. Blockaded or foreign endpoints are excluded. The method is deterministic and greedy, not a global optimum: energy first, then other resources, stable local-node order and installed-route path order. It is a nominal coverage proxy, not actual physical throughput, production scheduling, trade, cash flow or a prediction of future route additions. Local availability is production plus incoming minus outgoing and fees, and the original six dimensionless coverage/runway metrics and .15 flow weight are retained. The two civilization-wide production coverage metrics remain nominal gross production/demand, as before.

The updated planner can value complementary routes once they coexist in a forecast. It does not guarantee that an incomplete network can be discovered via successive individually unattractive orders. Multi-action search is a separate question; do not infer its solution from this patch.

## Authorities

- `tools/sc14b_network_flow.js`: new reusable proxy.
- `tools/sc14b_network_trade.js`: forward version of SC13A planner; exact source parity outside the flow binding, Current-only admission and diagnostic trace export.
- `tools/nanojev_sc14b_experiment.py`: forward version of SC13A runner; binds new source hashes and a new recording schema. Prior runners are immutable for sealed historical replay.
- `tools/sc14b_network_probe.js` and `tools/nanojev_sc14b_network_diagnostic.py`: fixed-state comparisons using all four SC14A positions, physical fixed-policy reexecution, original finalists plus individually admitted route/shipment, and new unforced nominations. No inference. Old deep traces must match recorded receipts, and old physical frames must match SC14A. Reexecuted physical metrics must match across the two proxy measurements.
- `tests/test_sc14b_network.py`: synthetic conservation, constraints and exact source-difference checks.

## Offline evidence

16 focused tests plus 5 SC14A tests passed. The SC14A archive-dependent tests were run using both supplied SC13 archives. An energy-only projection of all 144 physical frames (4 positions x 4 interventions x 9 frames), using recorded energy demand/production and historical links, shows increased nominal industrial incoming energy in 21 frames (13 network, 8 single-route); no decreases. At the final network frame, old/new industrial incoming energy was 0/1 (hybrid 60), 0/0 (hybrid 90), 0/0 (math 78), and 0/2 (math 90). This projection omits competing goods and their fees and is not independent physical execution. It establishes that the new proxy can credit relays in recorded circumstances, not that all physical benefits are represented. A restrictive route cap/local consumption can still prevent recurring supply. The external laboratory was not available for new live execution.

## Live gate

Run the four-position diagnostic first. Compare changes in the original six measures under identical physical trajectories; evaluate fixed finalist scores with the existing 75/25 composition, and then examine nominations under the corrected planner. No model calls or autonomous campaigns are necessary. Preserve evidence even if the revised representation still fails to value useful actions. In that case distinguish nominal proxy limitations from the need for complementary multi-order forecasts. Do not silently increase weights or nominate energy routes specially.

From `nanojev/`:

```powershell
python -m pytest -q --confcutdir=tests tests/test_sc14b_network.py
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$base = "$env:USERPROFILE\main_computer\runtime\reports\space-captain-sc08b\SC14B-$stamp"
python -u -m tools.nanojev_sc14b_network_diagnostic `
    --hybrid "$env:USERPROFILE\Downloads\SC13A-20261209-163148.zip" `
    --math "$env:USERPROFILE\Downloads\SC13B-20261209-170148.zip" `
    --sc14a "$env:USERPROFILE\Downloads\SC14A-20261209-173934.zip" `
    --root "$base"
```

After reviewing the diagnostic, one optional exploratory Current campaign can use `tools.nanojev_sc14b_experiment --version current --seed 62027017 --turns 12 --width 4 --neural-influence 5 --root <fresh-path>`. The previous SC13A/SC13B remain controls. Do not treat this challenger as adopted intelligence before closed-loop evidence.
