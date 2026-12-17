# SC28H — All-civilization intelligence and independent captain review

SC28H supersedes SC28G's player-only institutional intelligence. In `math` and `fast-3` play, all 18 institutions use one resident planner, with the acting civilization's initial capitals and the native observation/forecast authority. `script` remains the explicit inexpensive regression control; it does not silently substitute for a failed intelligent adviser. Native scheduling, legal actions, receipts and game law are unchanged. The player can still veto one institutional proposal per round. Rival institutions no longer use the expansion/defense scripts in intelligent modes.

Fast-3 uses the unchanged SC27M configuration (FP16 autocast, gather, original prompts, batch 16, W=120/100/80, both orientations, three intervention arms, phase/short/long, combined strategic/execution, four-pair limit). One model is resident across all civilizations. SC27M's behavioral equivalence evidence was for its original polity-0 campaign only; extending its use to other civilizations is experimental and requires real GPU/browser acceptance. No retraining, recalibration, or new inference bakeoff. The reference/donor/runtime identity checks remain mandatory. There is no fallback on a missing GPU, missing evidence or failed inference.

Each rival employs a persistent captain with a deterministically generated SC20A affix identity and independent seven-faculty preference shard. The captain reviews the institution's eligible finalists using the existing exact centered SC20A preference function on the two observation-based four-round forecast paths. This is mathematical individual intelligence, not a separate neural model. A strictly positive personal preference may justify replacing the actual institutional choice, with at most one substitution per civilization per round. The captain does not have a second institution-score objective; the opportunity cost is recorded but not used as a second veto. Both native legality and the mathematical security frontier constrain NPC authority. An indifferent captain retains the institutional plan. The selected rule is an experimental composition of previously implemented faculties, not a claim of independent strategic superiority.

Captain profiles and review receipts (including bias, forecast tensors, exact preference offsets, chosen/proposed order, actor, state hash and turn) are retained. The map and existing activity journal distinguish NPC review, abstention and committed veto. Native replay checks each committed action and tick and binds NPC review decisions to the original actor, state, turn, identity and veto journal. There is no claim that captain choices simulate separate ships, travel, real-time communications or local occupations; those remain future game mechanics. The omniscient experimental HUD is not player-knowledge enforcement.

## Run from repository root

```powershell
# Mathematical institutions in every civilization, NPC captain reviews.
python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke --play --open

# Direct browser-driven scripted regression and all-civilization math round.
python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke --play-test

# Same functional journey, with actual Fast-3 on all three civilizations.
python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke --play-test --advisers fast-3 --nanojev-python $py

# Launch an interactive Fast-3 game after acceptance.
python -u -m game_projects.space_captain.tools.mcel_space_captain_smoke --play --open --advisers fast-3 --nanojev-python $py
```

`--play-test-transport bridge` is an explicit test-only alternative for an environment whose browser administrator blocks loopback navigation; the default is direct, never automatic fallback. `--polity` may select any of the three civilizations. `--adviser-reference` supplies the retained SC27 scheduling report when automatic reference lookup is insufficient. `--adviser-timeout` remains the per-decision deadline. A full intelligent round now calculates all 18 institutional decisions, not just six; it takes longer than SC28G. Progress includes polity, institution, timing and model requests. The host retains all advice and replay evidence under `runtime/reports/space-captain/SC28E-play/`.

The functional gate requires 6 decisions from each civilization, independent review by both NPC captains, per-polity veto quotas, browser replay visibility, all 19 native transitions verified, and exact request accounting. Fast-3 additionally requires actual positive model-call coverage for each civilization and exact retained configuration. This is a smoke gate, not a production qualification or multi-seed equivalence test. Direct navigation in the build container was denied by Chromium administrator policy, and CUDA was unavailable; live Windows direct navigation and GPU execution remain external acceptance gates.
