# Space Captain development (GCR03)

Run from the repository root:

```powershell
python -u -m game_projects.space_captain.tools.mcel_space_captain_game_surface --open --clocks 64
python -u -m game_projects.space_captain.tools.mcel_space_captain_game_surface --selftest --seeds (62028417..62028418) --clocks 16
python -m pytest -q --confcutdir=game_projects/space_captain/tests game_projects/space_captain/tests mcel_apps/space-captain/tests/test_source_contract.py
.\export-main-computer-test.ps1 -GameOnly -Follow
```

The GCR02 exporter owns game_project paths exclusively. Native game mechanics in NanoJev and the MCEL application package retain their physical locations and GCR02 ownership rules. Historical source-identity reports are not rewritten; regenerate evidence if source identities no longer match.

## Game design

- [Arrival encounters and the Holodeck problem space](../webgl-demo/docs/space-captain/arrival-encounter-problem-space.md): prospective scenario generation, competing captains and civilizations, diplomacy, causal encounters and qualification.
- [SC29J5 preparation implementation and smoke](../webgl-demo/docs/space-captain/sc29j5-preparation.md): current navigation rehearsal capabilities and limitations.
