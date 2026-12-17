# SC28G — Live mathematical and Fast-3 institutional advisers

The player is a captain, not a replacement for the six institutional decision makers. SC28G connects each institution of the player's civilization to the existing SC27J/SC20 relative mathematical planner (width 4). Delegate rest of round lets institutions act in sequence, using the current native state for each decision; the player may still approve an individual recommendation or veto and substitute one legal order per round. Rival institutions retain their SC28F scripted policies. NPC captain activity and player knowledge restrictions remain unimplemented.

The local play host starts a resident adviser process in the NanoJev Python environment. It verifies the same initial native state, legal keys, and pre-action state hash. It uses the original mathematical planner and, in Fast-3 mode, the original SC27M combined selector, FP16 autocast/gather, batch 16, three scales (120/100/80), both orientations, three interventions, phase/short/long channels, four-pair limit. Fast-3 is restricted to the original subject polity (Union / 0); mathematical advisers can be selected for other polities, but matched-game equivalence does not establish their performance. The phase is derived from the configured session horizon, exactly as in the campaign. No new calibration, training, or inference experiments. Fast-3 checks the retained reference evidence, frozen model and runtime identity and refuses missing or incompatible evidence. It does not silently fall back to mathematics or scripted policies.

The UI exposes the recommendation, institutional objective, immediate noncommitting native effects, ranked mathematical finalists, and conditional four-round forecasts under the planner's two response hypotheses. A selected Fast-3 alternative may differ from the mathematical rank; the recommendation and rank are distinct. Forecasts are not guaranteed outcomes or probability estimates. Non-finalist legal orders remain selectable by the captain, with a warning when outside the best modeled capital-security tier. The player may hide detailed advice to see the existing map without altering its coordinates, glyphs or routes. No invented forecasts for non-finalists.

Launch from Main Computer root:

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke --play --open
# Default mathematical advisers. Optional neural configuration:
python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke --play --open --advisers fast-3 --nanojev-python $py
# Script fixture remains available explicitly:
python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke --play --open --advisers script
# Functional browser journeys (script regression and a fresh mathematical round):
python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke --play-test
# Add actual Fast-3 functional round instead of mathematics:
python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke --play-test --advisers fast-3 --nanojev-python $py
```

`--adviser-reference` accepts the exact SC27 scheduling report; otherwise the existing compatible-reference lookup is used. `--adviser-timeout` defaults to 300 seconds per resident request. The default mathematical mode may require seconds per institutional decision and tens of seconds per delegated round; Fast-3 may require considerably more. The browser indicates calculation in progress and the terminal prints each institution and measured cost. Commands still complete synchronously at the HTTP boundary; no continuous real-time activity is implied. Adviser records and source/model identity are retained in the play session's `advisers/` directory, alongside the native replay and report under `runtime/reports/space-captain/SC28E-play/`. Native replay uses committed scores and receipts, not repeated inference. No native game-law or global MCEL compiler modification; no production admission.

Functional acceptance drives the real browser controls, including recommendation and forecast presentation, selecting a ranked alternative, vetoing it, delegating the remainder of a round, completing all six institutional calculations and replaying all 19 native transitions. Scripted three-round acceptance remains a regression control. The container's browser uses the test-only HTTP bridge; direct Windows navigation and live GPU Fast-3 must still be verified. Mathematical forecasts are observed-policy simulations, not guaranteed strategic outcomes. Existing play remains turn-based and the HUD omniscient.
