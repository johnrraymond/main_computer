# SC08 — Two strategic transformation versions

## Scope

Additive experimental launcher `tools/space_captain_transform.ps1`. Both variants use the existing small-world starting configuration, legal action generator, institutional schedule, smoke presentation, pause/resume/step and sealed replay. The prior launcher and historical sources are unchanged. The installed SC08 small-world smoke patch and its historical GS04 dependencies are prerequisites. No training or production policy admission.

## Architecture shared by both versions

1. Construct two hypothetical worlds from the current actor's observation and public schedule, not secret live stocks. Every legal root order is evaluated across four economic ticks without further discretionary orders. Root screening combines immediate and path potential, then mean and minimum across two hypotheses.
2. Default width four selects the two strongest roots, then activity diversity and remaining score order; wait is included even if outside that budget. Every root has a recorded numerical screening score. Only finalists receive the expensive coordinated trajectory examination, so this is bounded search rather than exhaustive multi-order optimization.
3. For each finalist and hypothesis, simulate the remaining institutions and following turns over four ticks. Friendly continuation uses one-step mathematical potential over all legal orders from a reconstructed observation of each simulated institution. Enemy continuation uses distinct existing institutional and mobilization policies. These are conditional estimates, not exact predictions of the live AI's future behavior.
4. Shared potential incorporates population and capital retention, local resource sufficiency and bottlenecks, defensive positioning, effective production capacity, technology, legitimacy, unrest, treasury, fleets, verified information, territory, institutional loyalty and growth. It mixes weighted arithmetic and shifted geometric capability measures, with ten percent role-local progress. These weights are experimental choices, not fitted or universally qualified. The deep mathematical score uses equal terminal/path contributions and equal mean/worst-scenario contributions. This is a two-scenario robust approximation, not exhaustive minimax.
5. The optional frozen Wide readout uses the existing D1 geometric panel prompt over finalists only, preserving the existing capture and source identity verification. The existing discrimination gate suppresses uninformative decks; otherwise a centered relative rank provides at most 0.0125 absolute score correction per candidate, with a maximum 0.025 pairwise differential. No absolute neural calibration is assumed. Default width four plus wait yields at most five prompt evaluations per decision, often fewer due to the gate/cache. This is an experimental complementary role, not proof of neural improvement. Math-only controls use identical search and objectives without loading a model.
6. Execute only the current institution's legal order via the existing transition authority. Discard prospective commitments and replan at the next decision from its actual observation. Record complete legal sets, initial and deep assessments, both conditional order sequences, scores, neural status and actual receipts. No central plan issues future orders. Separate roots prevent old campaigns from being overwritten. Resume verifies the sealed plan and state chain.

## Version A: Current

No changes to legal actions, economic ticks, military law, topology or population dynamics. The original economic tick is called directly. Exact equality of one complete round with the previous smoke authority was tested.

## Version B: Restructured

Same planner, same starting state and existing legal orders. Two experimental additions surround the original tick:

- Before the existing tick, a bounded domestic delivery service can move up to two units at a time along an existing direct friendly lane, at most four deliveries per polity per tick. Donors retain two ticks of nominal local demand, including transport energy; recipients have a two-tick demand target. Each shipment consumes one energy and one commerce credit, recorded in the conservation ledger, and uses the shared lane capacity. No foreign movement, free resources, unlimited capacity or blockade bypass. Automatic deliveries can compete with explicit routes for capacity and draw commerce funds without a discretionary order; this is a deliberate experimental game-law change, not a feature of Version A. No new trade income is created.
- After the existing economic tick, eligible unblocked inhabited systems may gain one population when below capacity-linked population limits (30 per effective capital capacity, 10 per effective noncapital capacity) and food and energy cover two ticks of nominal demand plus growth costs. Growth costs two food and two energy; no growth after local population loss during that tick. Record population births and conservation sinks. The original starvation and combat rules remain active. The topology remains fixed.

The additions operate in the authoritative live and projected tick, and are disabled in Current. They do not remove legal orders or implement strategic instructions. Both changes are tested together in this first branch; their independent effects require a later ablation.

## Local verification

9/9 focused pytest tests passed on the final sources. Real exported game laws were used. Checks covered current-law exact round parity, delivery conservation/costs/lane restrictions, blockades and zero credit handling, population growth bounds, root coverage and hidden-state perturbation for both variants, bounded neural rank injection and noninformative gating with substitute capture, full round execution/replay and checkpoint corruption rejection in both variants. Actual CUDA capture and Windows PowerShell execution remain local acceptance requirements; the existing browser renderer is reused, but this branch has not had a separate Chromium end-to-end test.

The same seed 62027015 was played for six full turns in both variants with width four and **mathematical-only** scoring. Each campaign contains 72 committed orders and six economic ticks, 78 verified checkpoints; no invalid orders. The historical original comparison is the uploaded SC08-smoke-replay.zip (same seed and starting topology, original neural composition). Historical results are one campaign, not an independent qualification.

| Measurement | Original | Current | Restructured |
|---|---:|---:|---:|
| Final total population | 117 | 120 | 125 |
| Population lost | 3 | 0 | 1 |
| Population born | 0 | 0 | 6 |
| Shortage events | 20 | 7 | 3 |
| Attrition events | 5 | 3 | 1 |
| Production | 348 | 432 | 439 |
| Technology, each polity | 0 | 3 | 3 |
| Shipments | 20 | 21 | 38 |
| Domestic service shipments | 0 | 0 | 18 |
| Completed projects | 7 | 5 | 5 |
| Diplomacy agreements | 0 | 0 | 0 |
| Foreign trade | 0 | 0 | 0 |
| Invalid orders | 0 | 0 | 0 |

Final Current Union/League population 60/60, capital food 2/9, energy 8/7, capacity 6/7, fleet 11/15. Restructured Union/League population 61/64, capital food 1/9, energy 8/8, capacity 7/6, fleet 15/16. Union's capital still lost one person in Restructured. Current shortage counts were zero through turn four, three through turn five, seven through turn six. Restructured had zero through turn five and three through turn six. Neither fixes all weaknesses: international trade and diplomatic agreements remain absent; longer campaigns, new seeds, changing opponents and actual human gameplay are unqualified. The two branches differ in laws as well as resulting states, so their results cannot isolate individual law effects or prove neural contribution.

## Apply and run

From the Main Computer repository:

```powershell
cd "$env:USERPROFILE\main_computer"
python new_patch.py "$env:USERPROFILE\Downloads\nanojev_SC08_two_transformation_versions.zip"
cd nanojev
& $py -m pytest -q --confcutdir=tests --rootdir=. tests/test_sc08b_transform.py
```

Autonomous visual gameplay (frozen Wide complementary readout where the gate passes):

```powershell
& .\tools\space_captain_transform.ps1 -Version Current -Sim -Python $py
& .\tools\space_captain_transform.ps1 -Version Restructured -Sim -Python $py
```

Run separately to avoid the same frozen source locks and GPU contention. Ctrl+C stops the server at a committed boundary; repeat the same command to resume. Default six turns, seed 62027015, width four. Add `-MathOnly` to either simulation for the CPU-only control (separate recording root). Omit `-Sim` for a manually controlled game with mathematical delegation. Add `-Replay` instead of `-Sim` to replay the corresponding simulation without loading the model; preserve `-MathOnly` if used. For a manual campaign replay specify its `-Root`. New seed, width or turn ceiling requires a fresh `-Root`, since immutable plan settings cannot be altered in an existing recording. Optional `-NoBrowser` suppresses browser launch, but the local HTTP service still runs.

Default simulation roots under `runtime/reports/space-captain-sc08b`: `SC08-transform-current-sim-01` and `SC08-transform-restructured-sim-01`. Math controls append `-math` before `-01`. Each root contains `plan.json` and `worlds/small-world/` for review and replay.
