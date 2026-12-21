# BC03E — AI Scene Architect

Status: experimental; live qualification required. Requires BC03D, BC03C1, and their preceding patches. No changes to the qualified registry, Blender guest or existing Janus adapter.

## Run

From the repository root in the existing Windows Python environment, with Ollama available on loopback port 11434 and Docker Desktop running:

```powershell
python -u -m tools.bc03_scene_architect --offline
```

Default: one surface environment, Qwen `qwen4:35b-a3b-q4_K_M`, the previously qualified Janus checkpoint `1655280bb75959cc1cb85529a2a8b26e7016072e`, seed 42, CUDA Janus, CPU Cycles, 384 square pixels, 32 samples, two threads. The scene author uses the installed Ollama model with 8192 output tokens, schema-constrained JSON mode, non-thinking mode, and a 16384-token context. It requests model unload after each chat (`keep_alive: 0`) to reduce GPU pressure when loading Janus. The local Ollama model must already be available; the runner does not pull it automatically. `--offline` means cached Janus weights and an existing Blender image; local Ollama still runs via HTTP. Without `--offline`, Janus may acquire its pinned checkpoint. `--pull` permits incumbent Blender SDK rebuild if the image is absent. No new model is required for the default run on the previously qualified machine.

```powershell
python -u -m tools.bc03_scene_architect --offline --domain all
python -u -m tools.bc03_scene_architect --offline --domain craft --brief "A vessel interior for a radial species, with curved circulation structures and a clear central working volume."
```

Use `--model` to select another installed local Ollama model. `--image` selects a specific existing Blender tag when multiple images are present. See `--help` for bounded rendering controls and retry count. The default is one domain to keep initial live qualification inexpensive; `--domain all` executes independent initial/revision loops for all four domains and stops on the first failure.

## Actual closed loop

1. Supply the brief, model/parameter registry (without the fixture example), and declarative scene schema to Ollama.
2. Record exact prompt/response, validate strict JSON and compile using BC03D. Require 3–18 expanded objects, at least two model families, at most three used materials and one or two requested textures. Reject a copy of the corresponding fixture's model/parameter/transform signature. Validation failures get up to three author attempts, no synthetic fallback.
3. Generate requested 384px textures with Janus. Cache exact prompt/seed/checkpoint combinations within this run. Validate image size, spatial variation, and asset hashes. Use only material IDs checked by the compiler. Reuse matching textures in the revised scene instead of invoking Janus again.
4. Construct and render the initial scene through the trusted BC03D Blender guest, running in the existing disposable network-disabled container. Record the actual packed asset and geometry evidence.
5. Janus inspects the actual frame with the incumbent blind prompt; it receives no scene script or texture prompts. Pass its observed description and the initial script to the author in a new request for revision.
6. Require the revision to alter geometry or spatial placement; reject mere names, colors, lighting, camera changes, and tessellation-only edits. This is a structural check, not a proof of semantic novelty or functional correctness.
7. Generate only new required textures, render the revision twice independently, check geometry, camera, lighting, packed assets and decoded pixels for exact replay, and have Janus inspect the revised frame.

## Evidence

`runtime/reports/bc03-blender/BC03E/<run>/report.json` contains model identity, asset hashes and generation timing, scene signatures, render evidence and pixel differences, blind inspections and per-domain checks. Each domain contains `initial/` and `revision/` with `prompt-N.json`, `response-N.json`, `scene.json`, `input/compiled.json`, material PNGs, `stage-evidence.json`, and actual rendered frames and packed Blender projects. `review.png` compares the initial and revised render. The original and corrected scenes remain available for human comparison. The report preserves failures and never silently substitutes fixtures. The returned Ollama model name is recorded; the author weights are not cryptographically pinned by this experiment.

## Acceptance boundary

PASS requires live author output accepted by the existing compiler, a structurally changed revision, actual rendered-frame observations, distinct initial/revised decoded pixel hashes, and exact final replay checks. This demonstrates the authoring pathway, not that the revision is aesthetically better or that the scene is hyperrealistic, physically simulated, navigable, or semantically correct. `production_admitted`, `visual_improvement_qualified`, `physical_simulation_qualified`, `semantic_accuracy_qualified`, and `texture_tileability_qualified` remain false. No AI-generated Python is executed. The local model generates data only; the renderer executes the trusted existing guest. The revision is an experimental candidate, not an automatically accepted improvement in a production world.


### BC03E1 — explicit authoring contract

The author prompt now includes the exact scene schema literal, description and role length limits, named parameter constraints, and the exact radial fragment. Radial repetition is an object-level field with only `count` and `radius`; it always uses the Z axis. Invalid keys are rejected with a JSON field path. The BC03D compiler remains authoritative; no invalid fields are silently removed or repaired. Prior responses remain recorded. The attempt limit and render acceptance checks are unchanged.


### BC03E2 — bounded authoring envelope

The general registry admits up to 128 expanded meshes and radial repetition up to 24; the BC03E experiment admits only 3–18 meshes. E1 exposed both limits in one prompt. E2 replaces the general limits in the author-facing catalog with the actual experimental limits and supplies a JSON Schema to Ollama's `format` field (not plain `json`). The author now selects 3–6 source nodes, each representing either one object or a radial group of 2–3. The resulting expanded count is necessarily 3–18 when the envelope is obeyed. Material identifiers are m1 (required), m2 and m3 (optional); the AI still selects material properties, names object IDs, and authors geometry, placement and textures. This intentionally narrows the first live experiment, not the underlying BC03D registry. Temperature is reduced from 0.5 to 0.2; token budget, model, and rendering acceptance remain unchanged.

Host-side validation independently verifies the envelope, counts expansions before allocating meshes, and reports actual totals and each source node's contribution on count failures. It does not clip repetition counts or drop nodes. Semantic constraints, fixture-copy rejection, real geometric revision, and exact pixel replay remain authoritative. `author-schema.json` records the schema used for each authoring stage; attempt records now contain available Ollama token counts and load/evaluation durations. Ollama's actual schema grammar support and live model output remain to be tested on the target machine. No new dependencies or weights are required.


### BC03E3 — disjoint radial and single-object authoring

E2's schema permitted arbitrary rotation on a radial node, although BC03D rejects nonzero X/Y rotation for radial repetition. E3 supplies disjoint schema branches per primitive: a single node permits arbitrary bounded XYZ rotation but no radial field; a radial node requires radial and omits rotation entirely, using the existing compiler's zero base rotation. This deliberately restricts radial base Z rotation in the experimental author envelope, not in the underlying registry. Individually rotated nodes remain available. No conditional or positional-array JSON Schema features are needed. The author prompt, examples, retry instructions, and host envelope now agree. Invalid model outputs are still rejected and retained unmodified; no automatic geometry repair or fixture fallback. Live Ollama grammar enforcement and rendering remain to be tested.


### BC03E4 — revision retry must change form

First live craft run (2026-12-19, report `20261219T192905Z-18246045`) proved the initial loop: authored scene, Janus textures, Blender render, blind inspection. Revision then failed 3/3 as tessellation-only, with identical `eval_count` on every attempt: generic retry feedback plus a fixed seed at temperature 0.2 regenerated the same form. E4 makes the revision task and the tessellation-rejection feedback name concrete geometric changes (move an object, change scale, add/remove/replace an object, change radial count/radius) and state that density parameters (`segments`, `rings`, `major`, `minor`, `steps`) do not count. Author seeds now vary per attempt and between initial and revision stages, and each attempt record carries its seed. Acceptance checks are unchanged; live revision remains to be qualified.
