# BC04A — upstream world construction bakeoff

Research candidates: Infinigen, InfiniDream, SceneCraft (Hu et al., ICML 2024), LL3M, Code2Worlds, WorldStream. Scope is deliberately staged: no production imports, no changes to BC03, no hosted API calls or credentials, no model downloads beyond dependencies of local procedural generators. All six are recorded; four currently have native execution blockers. This is not a claim to have integrated or run all six. The first two executable comparisons are factory-level (not full scene planning). No visual quality or physical simulation qualification is inferred from renders.

## Run

From repository root, with Docker Desktop Linux containers, Git, Python 3.12 and Pillow:

```powershell
python -u -m tools.bc04_world_bakeoff --acquire
```

The first run downloads Python/Blender dependencies in a dedicated Docker image. Builds can require significant disk space; no pruning or deletion of existing images is performed. Subsequent runs without `--acquire` reuse local images and do not acquire anything. For a short first probe use `--acquire --factories coral`. `--inventory` lists candidates without builds; `--inventory --acquire` resolves publicly accessible Git refs only. `--candidates infinigen` runs only that native factory branch. Use `--timeout` and `--build-timeout` for resource constraints.

For each selected factory, generate seed 42 twice and seed 43 once in separate offline, bounded CPU containers. Native Infinigen uses its v1.19.0 Python 3.11 / bpy 4.2 dependency environment, not the incumbent Blender 4.3. InfiniDream's public patch targets v1.19.0; it is applied to a separate derived image. Its complete LLM/reference-image editing system is *not* installed or tested. Compare the coral (biological geometry), boulder (geological geometry), and spiral staircase (engineered geometry) factories. These are asset probes, not the four complete Space Captain environments.

Each run stores logs, native frames, saved editable Blender scenes, evaluated mesh counts and fingerprints, image hashes, duration, and cleanup result. The exact pixel and mesh fingerprints must agree for the repeated seed, while the other seed must change mesh shape. Raw mesh order is included, so this is strict and may reject equivalent reorderings. Mesh evidence does not prove connectivity, collision, gameplay usability, materials fidelity, or full simulation. Compare `review.png` visually. Image/file digests and source revisions are recorded; dependency lockfiles are not yet generated, so only same-image replay is claimed.

Reports: `runtime/reports/bc04-world-bakeoff/<run>/report.json`. Build logs are in candidate folders, samples under `<candidate>/<factory>/<seed42|repeat42|seed43>/native/`. `review.png` appears when any render succeeds. `COMPONENT_PASS` qualifies only the local factory experiment. `PARTIAL` (exit 2) means candidates remain blocked; `FAIL` (exit 1) indicates a tested candidate failed setup or component checks. `INVENTORY_ONLY` is not execution. Neither status admits production integration. The first live Docker execution is unverified in the patch environment.

## Research evidence and blockers

- Infinigen: https://github.com/princeton-vl/infinigen ; official v1.19.0 factory CLI https://raw.githubusercontent.com/princeton-vl/infinigen/v1.19.0/infinigen_examples/generate_individual_assets.py ; dependency declaration https://raw.githubusercontent.com/princeton-vl/infinigen/v1.19.0/pyproject.toml . BSD-3-Clause; verify licenses of dependencies and generated content before distribution.
- InfiniDream: https://github.com/yichuanH/InfiniDream ; documented patch on v1.19.0. The full system has experimental local OpenAI-compatible vision and coding-agent adapters, and can use a large local reference image model. Evaluate this later against existing Qwen/Janus rather than downloading a second large stack by default.
- SceneCraft: https://proceedings.mlr.press/v235/hu24g.html ; no runnable release verified for this exact paper. Do not silently substitute the different NeurIPS 2024 layout-guided project.
- LL3M: https://github.com/threedle/ll3m ; client and add-on require login and hosted inference. No autonomous local backend verified. No signup or remote execution performed.
- Code2Worlds: https://github.com/AIGeeksGroup/Code2Worlds ; object agents in `agent/obj_stream/obj_select_agent.py` and `objreflection.py` override provider credentials/URL and use fixed models. The released pipeline requires a local backend adapter, model capability review, dependency reconciliation, and a license check. No native pipeline run attempted.
- WorldStream: https://github.com/krennic999/WorldStream ; README says code coming soon. No executable release verified.

Blockers are based on reviewed published documentation/source, not dynamically reclassified when a Git ref changes. Before running a blocked candidate, inspect its current pinned release and implement a real native adapter. The four blocked entries are not scored as zero or as failures of the underlying algorithms. Future full-pipeline tests must share the same brief/relationships, persistent identity requirements, material and spatial validation, resource reporting, and deterministic replay of saved construction. A successful installation, paper demo, upstream test suite, or asset render alone is not proof of a full-pipeline result.

## BC04A1 — required submodule installation

Live BC04A failed at the final import smoke check, not at Git checkout or pip installation. The pinned v1.19.0 setup.py skips submodule initialization under `INFINIGEN_MINIMAL_INSTALL=True`. The pinned `.gitmodules` declares both `infinigen/infinigen_gpl` and `infinigen/OcMesher`. The same missing surfaces module is documented upstream at https://github.com/princeton-vl/infinigen/issues/463 .

The corrected Dockerfile keeps the original layers through `pip check`, then initializes only these two required submodules at the superproject's recorded commits. It checks both commit identities and the presence of `surfaces/snow.py` before repeating the actual import smoke check. No floating submodule branch, clock adjustment, TLS workaround, or fake module is used. A new image contract label prevents reuse of older images lacking this acquisition step. A shared base failure is attempted once per run, with the original log retained and the same failure referenced by dependent candidates. A new invocation may retry normally.

For a minimal live test: `python -u -m tools.bc04_world_bakeoff --acquire --candidates infinigen --factories coral`. Existing Docker cache should be reusable if still present. The local regression suite covers the Dockerfile ordering, image contract, and single-attempt shared failure; live Docker setup and native generation still require qualification. The GPL submodule is GPL-3.0; evaluate license obligations before distributing an integrated implementation.
