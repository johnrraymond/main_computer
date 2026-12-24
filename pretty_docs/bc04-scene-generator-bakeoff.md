# BC04 — Scene-generation architecture bake-off

Status: survey and capability matrix (BC04A). Executable bake-off is BC04B,
only after this matrix is agreed. No generator is adopted by this document;
the objective is discovering which architectural capabilities make other
generators effective and incorporating equivalents into our own scheme.

## Why

BC03E confirmation square (2026-12-23): authoring reliability 4/4 cells,
framing/legibility generalize 8/8 frames, but semantic fidelity unresolved.
Craft reads as abstract object study, not vessel interior; surface is sparse.
Incrementally expanding the DSL per-render deficiency is the wrong loop.
Compare scene-generation architectures, identify missing capabilities, then
decide what to add.

Principle: the AI should not specify every primitive. It expresses
higher-level intent; qualified procedural components expand it into detailed
geometry. That reduces author reasoning/token burden and raises scene
complexity. A beautiful render that cannot be inspected, manipulated, or
revised is less useful than a simpler scene with explicit addressable
semantic structure.

## Candidate approaches

| Approach | Representative | Capability to investigate | Executable here? |
|---|---|---|---|
| Procedural geometry | Blender Geometry Nodes | Repetition, variation, spatial distribution | Yes, inside existing Blender SDK container |
| Procedural environments | Infinigen | Terrain, natural structures, composition | Yes, BC04A factory images already qualified (coral/rock/stair, canonical-exact replay) |
| Architectural generation | BlenderProc | Indoor arrangements, object placement | Candidate; needs image build + asset policy |
| Constraint-based | Wave Function Collapse | Adjacency, connectivity, structural coherence | Yes, pure Python, deterministic seeds |
| Grammar-based | Shape grammars, L-systems | Hierarchical construction, reusable structures | Yes, pure Python |
| Programmatic modelling | Blender Python (bpy) | Expressiveness ceiling of renderer | Yes, existing guest path |
| Declarative generation | Our BC03E DSL | Existing capabilities and deficiencies | Baseline, proven closed loop |

Candidate approaches, not a verified shortlist of compatible implementations.
Licence and asset provenance must be recorded per system before any
integration (Infinigen GPL submodule obligation already noted in BC04A1).

## Capability matrix: what our scheme lacks

Evidence column is the confirmation square, not speculation.

| Capability | Purpose | BC03E today | Evidence |
|---|---|---|---|
| Spatial hierarchy | Regions > structures > assemblies > objects | Flat object list, radial expansion only | Craft has no compartment structure |
| Semantic relationships | Inside / attached / supported / connected | Roles are free text, unenforced | Nothing is inside anything |
| Relative placement | Position w.r.t. other objects | Absolute coordinates only | Author guesses coordinates, camera gates compensate |
| Spatial constraints | No unintended intersection/floating/inaccessible | None | Objects interpenetrate freely |
| Reusable assemblies | Sophisticated objects from components | Six primitive families only | Gold crystal + sphere is the vocabulary ceiling |
| Procedural repetition | Ribs, panels, vegetation, rocks | Radial count only | No structural detail density |
| Negative space | Inhabitable, traversable volumes | Not representable | Interior brief produces exterior study |
| Scale semantics | Meaningful proportions | Scale is raw numbers | No human/door/corridor reference |
| Environmental dressing | Secondary detail population | Author must list everything | Surface sparsity |
| Material composition | Materials by structural/semantic role | 1-3 materials, texture prompts | Role-material mapping unenforced |
| Localized revision | Modify assembly, spare the rest | Whole-scene regeneration, form-change gate | Revision barely visible or arbitrary |

## Experimental design (BC04B)

Same briefs to every generator, complexity progressive. Evaluate the scene
representation as well as the render.

| Level | Craft | Surface |
|---|---|---|
| 1 | Individual mechanical assembly | Individual geological formation |
| 2 | Vessel compartment | Rocky clearing |
| 3 | Connected vessel compartments | Traversable terrain with landmarks |
| 4 | Complete vessel interior | Coherent environmental region |

Criteria: semantic fidelity to brief; geometric/spatial coherence;
environmental complexity; declaration size and authoring token cost;
generation and rendering time; deterministic reproducibility; localized
revision capability; structural inspectability; ease of integration into
our DSL and compiler.

Controls carried from BC03E: frozen briefs per level, fixed seeds, per-cell
reporting, contact sheet of every render, framing/legibility/semantic/
revision assessed separately, no corrective adjustments mid-experiment.

## Intended architecture

Scene intent (semantic description, environmental requirements)
-> Scene DSL (hierarchy, relationships, constraints, assemblies)
-> procedural geometry / spatial layout / environmental generation /
   reusable assemblies
-> scene compilation (deterministic Blender realization)
-> render, inspect, revise (visual and structural qualification)

## Sequence

1. BC04A: this survey and capability matrix. Agree shortlist.
2. BC04B: controlled executable bake-off, levels 1-2 first (cheapest
   decisive evidence), same briefs, contact sheet, per-cell ledger.
3. Only then decide which capabilities enter the scene DSL, as qualified
   procedural components with deterministic expansion and receipts.

## BC04B closure (2026-12-23)

Frozen as baseline evidence. Contact sheet verdict: arrangements of
primitives, not semantically coherent environments. DSL baseline: geometry
and textures, no composition. Procedural repetition: distribution/symmetry,
no meaningful components. WFC: enclosure/layout (craft WFC closest to a
compartment), no functional connectivity. Shape grammar: repeated connected
assemblies, near-identical across briefs, no meaningful hierarchy.
Model intent authoring: 219-287 tokens/cell vs ~1288 whole-scene, first-try
acceptance 8/8, layouts show negative space the DSL author never produced.

## BC04C external candidates: compatibility, resources, licensing

Verified 2026-12-23 from project sources; re-verify at pinned commits
before building images.

| Candidate | Licence | Runtime | Resources | Fit |
|---|---|---|---|---|
| Infinigen | BSD-3 (GPL submodule obligation noted BC04A1) | Linux container, already qualified factories | ~1.5GB image, CPU render, CUDA scene gen optional | Natural environments, procedural assets |
| Infinigen Indoors | BSD-3, part of Infinigen 1.4+ | Linux/macOS; Windows experimental minimal only, so Docker Linux container required | GPU-accelerated CUDA scene generation; house interiors only currently, no commercial environments | Composition, spatial constraints, interiors — closest to craft brief |
| Geometry Nodes | Blender GPL; our graphs are our code | Existing Blender SDK container | No new image | Reusable parameterized geometry |
| BlenderProc | GPL-3.0 | pip install, downloads own Blender, runs in Blender Python | Own Blender env, asset datasets separate licences | Placement, spatial relationships |
| Blender Python | Blender GPL | Existing guest | None | Expressiveness ceiling reference |

Cautions: GPL candidates (BlenderProc, Blender itself) must stay behind
container/process boundaries with generated assets as output, as BC03/BC04A
already do; do not link into Main Computer. Infinigen Indoors house-only
scope means craft compartment is an adaptation test, not a native brief.
Asset/dataset licences (BlenderProc examples) are separate from code licence
and must be recorded per asset source. Determinism/replay must be re-proven
per candidate, as BC04A2 did for factories.

BC04C sequence: pin commits, build/archive images, level 1-2 briefs,
contact sheet, per-cell ledger, mechanism inspection alongside renders.
