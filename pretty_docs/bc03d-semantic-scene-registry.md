# BC03D — Semantic mathematical scene registry

Prerequisites: BC03B and passing BC03C1 implementation. This additive experiment does not modify them or admit a production runtime. It uses the incumbent Blender 4.3.0 image and the BC03C1 indexed sphere/torus functions. It needs no new model downloads for the built-in examples.

## Execute

From the repository root with the existing virtual environment:

```powershell
python -m tools.bc03_scene_lab --catalog
python -u -m tools.bc03_scene_lab --compile-only
python -u -m tools.bc03_scene_lab --reuse-assets "runtime\reports\bc03-blender\BC03C\20261217T185529Z-809bfb5e"
```

The third command uses verified textures from the passing integration. It constructs four scenes, each independently rendered twice. Omit `--reuse-assets` to test geometry with solid base colors. Select a single domain with `--domain space|craft|surface|subsurface` (one value). If the Blender image is missing use `--pull`; if multiple images exist select `--image`. The runner uses bounded CPU rendering (384px, 32 samples, two threads by default), offline isolated disposable containers with no host mount. All artifacts are retained under `runtime/reports/bc03-blender/BC03D/<run>/`. Each domain includes `scene.json`, `input/compiled.json`, `input/assets.json`, `reference/frame.png`, `reference/scene.blend`, corresponding `repeat/` files, and container logs. The report distinguishes compile-only from live rendering.

## Interface for the future scene architect

The `--catalog` JSON lists model identifiers, descriptions, topology, parameter bounds and defaults, composition rules, scene fields and an executable example. `--example surface` (or another domain) exports an editable source script. For example:

```powershell
python -m tools.bc03_scene_lab --example surface | Set-Content -Encoding utf8 scene.json
python -u -m tools.bc03_scene_lab --scene scene.json --compile-only
python -u -m tools.bc03_scene_lab --scene scene.json
```

JSON is a declarative construction language, not Python. AI may author this data; unknown fields and models, nonfinite values, unknown material bindings, duplicate IDs, invalid transforms and oversized meshes are rejected. Role text is available as metadata on the Blender object. Parameters are validated independently of role/description. The same models are usable in any domain. Six families: ellipsoid, torus, box, sinusoidal terrain, curved/tapered open tube, pointed crystal. Radial composition replicates geometry around world Z, and each object can have a position, XYZ Euler rotation in radians, and positive scale. Camera and area light are separate, world color is optional. Materials define linear RGB fallback, metallicity, roughness, optional texture request. The compiler does not invoke arbitrary code or external paths from the scene. Mesh budgets are 128 expanded objects and 180,000 vertices/faces. These are local units, not a physical scale model.

The texture-reuse option intentionally accepts only built-in fixtures and the two exact original prompts from a passing BC03C report, verifies PNG hashes, and records packed asset hashes. Arbitrary user/AI scripts currently retain their texture requests but render fallback colors; automatic Janus generation per authored material is a later integration. There is no AI script author in this phase; examples are deliberately authored deterministic fixtures, not simulated AI output.

## Acceptance and boundaries

All four fixture domains compile to different model/mesh-count signatures. The live runner demands matching expected object and vertex/face counts, hashes of compiled input and packed textures, matching geometry/camera/light fingerprints and exact decoded RGB pixels for separate reference and repeat containers. PNG metadata and `.blend` binary bytes are not required to match. The report preserves the evidence and never substitutes compilation success for a live render. Render failures stop the run. Distinct mesh signatures are minimal structural evidence, not a claim of alien creativity or physical plausibility. Open tubes and terrain are intentionally surfaces, not closed collision volumes; intersection/structural/physical simulation, tileability, Janus visual inspection of these new scenes, AI authorship, and game integration are not qualified in BC03D. No change to the earlier BC03C pass is implied.
