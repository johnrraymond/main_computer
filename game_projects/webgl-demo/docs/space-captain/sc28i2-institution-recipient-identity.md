# SC28I2 — Institution recipient identity correction

The SC28I isolated probe of SC28H's failed direct-browser Fast-3 game verified 12 committed transitions, then reproduced the failure for actor 12 (Directorate ruler, polity 2, turn 0) at state hash `894a968ef711b0658573b03aee3f9cfffcc35341e23212f6cf00d233e1f774b6`. The failure occurred before inference for that adviser, in SC24C `describe`, when constructing a grant action's observed institution descriptor. The native order's `j` is a global actor ID, while the actor observation is a polity-local list of six institutions. Union's IDs 0–5 happened to be positional indices. League uses IDs 6–11 and Directorate IDs 12–17. A grant recipient 13–17 cannot be used as an index into a six-element list. This is a projection/addressing defect, not a GPU or model failure.

The shared SC24C observed-actor resolver now matches the native `id` field, requires exactly one observed recipient, and rejects invalid, absent or ambiguous IDs. SC24C description, SC24D scale projection and SC25A extended projection all use that resolver. It does not read omniscient state, invent missing credits, pad the actor array, skip grant actions or substitute policies. For valid recipient observations, the projected fields, prompts, mathematical scores, forecast and sampling contracts remain unchanged. Fast-3 still uses FP16 autocast, batch width 16, three scales, three temporal channels, two orientations, and three intervention arms. The retained reference evidence and SC28I probe identity checks are not edited or relaxed.

## Acceptance

From the NanoJev subdirectory, run the focused regression:

```powershell
python -m pytest -q --confcutdir=tests tests/test_sc28i2_institution_projection.py tests/test_sc24c_probability_modulation.py tests/test_sc24d_scaled_pair_sampling.py tests/test_sc25a_single_round.py tests/test_sc27m_matched_games.py
```

35 tests passed on the supplied source snapshot. The new test exercises real native legal-order sets and polity-local observations across all three rulers, all 15 legal grant recipients, reordered observations, invalid/missing/duplicate IDs, and grant comparisons with research, offers and other grants through the existing live projector and Fast-3 prompt builder. Its forecasts are fixtures; it is not a live GPU or strategic qualification. The actual failed game remains untouched.

From the repository root, rerun only the existing SC28I probe:

```powershell
$world = 'runtime/reports/space-captain/SC28E-play/run-20261214T081443Z-731007100/intelligent-functional/world'
python -u -m game_projects.space_captain.tools.mcel_space_captain_adviser_probe --world $world --turns 1 --nanojev-python ..\NanoJev\.venv\Scripts\python.exe
```

Require `DECISION_COMPLETE` on the same state hash and actor with 12 replay-verified transitions and zero committed orders. Only then repeat direct-browser Fast-3 functional acceptance. No production admission or training. The real failed-state probe and all-civilization neural acceptance remain pending.
