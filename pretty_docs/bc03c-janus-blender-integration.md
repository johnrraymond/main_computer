# BC03C — Janus–Blender integration

Status: experimental integration; no production admission or live qualification claimed by the patch itself.

## Scope and dependencies

Requires the applied BC03A2 diagnostics and BC03B Blender reactivation patches. It does not edit either runner or the local Janus postprocessing correction. Reuses the BC03A model repository, cache, revision resolution, image metrics, and reporting helpers; reuses the BC03B incumbent image selection, acquisition and Docker subprocess helpers. The new Janus adapter uses the same tensor-to-PIL postprocessing pathway that produced the BC03A Janus contact sheet. It exposes a separate blind scene inspection operation rather than asking the texture captioner to describe an entire scene.

Use the working Janus Transformers environment (including torchvision) from BC03A. No dependency upgrades are performed. The model is loaded once. Its already-cached revision is preferred, or the repository is resolved and acquired automatically when missing. `--offline` forbids HF model downloads; `--revision` selects an immutable 40-character checkpoint revision. Blender runs in the incumbent Linux Blender 4.3.0 image. `--pull` authorizes reconstruction through the incumbent SDK machinery only if the image is missing. No Docker socket or host directory is mounted into rendering containers; only the two PNGs and their digest manifest are copied in. The local Janus inference process itself is not a Docker isolation boundary.

```powershell
python -u -m tools.bc03_janus_blender --pull
```

Cached-only model run, no Blender acquisition:

```powershell
python -u -m tools.bc03_janus_blender --offline
```

Render settings: Janus native 384-pixel textures, Blender CPU Cycles at 384x384, 32 samples, two threads, seed 42, fixed camera, no adaptive sampling or denoising. Optional `--resolution`, `--samples`, `--threads`, `--memory`, `--timeout`, `--seed`, `--device cpu`, `--image` are available. The seed specifies the first texture; the second uses seed+1. Render sampling seed is always 42. CPU inference may be slow.

## Experiment

Generate two distinct RGB texture candidates: an amber cellular composite and a blue striated metal. Construct a fixed ellipsoidal core with three mathematical toroidal ribs, UV coordinates and ground plane. Baseline uses solid colors; reference links the generated images through UVs to Principled BSDF base-color inputs. Both use explicit mathematical roughness/metallicity, not inferred PBR maps. Images are packed into the reference `.blend` file. Use identical geometry and camera in four independent fresh containers:

1. baseline: solid base colors.
2. reference: Janus RGB material candidates.
3. repeat: same assets, geometry, camera, lighting and configuration.
4. relight: same assets and geometry, light moved.

Read actual PNG pixels on the host; reject black, blank and invalid-size outputs. Check the actual mesh/UV/transform/material-assignment digest emitted by Blender, texture file hashes, verified packed bytes, connected base-color nodes, same camera transform, baseline/reference pixel difference, reference/repeat exact decoded RGB pixel match, relight pixel difference and light movement, same texture bindings, cleanup of each individual container. The generated textures are persistent inputs; repeat does not rerun Janus. Exact pixels are required only on this same image, machine and CPU configuration, not across hardware. Material replacement checks the whole frame; it does not by itself prove semantic adherence or quality.

After successful rendering checks, Janus independently receives each of the baseline, reference and relight image pixels with the same generic inspection question. Neither the texture prompt nor the construction description is provided. Retain each answer, latency and inspected pixel digest. Nonempty descriptions establish completed inference only, not accuracy or independent verification (same model). No AI-driven geometry revision is performed. Human review is required for captions, seamlessness, lighting contamination, physically meaningful appearance and alien aesthetic. RGB outputs are candidate base-color maps, not qualified albedo. No scene-generation scripting or Space Captain integration is claimed.

## Output

`runtime/reports/bc03-blender/BC03C/<run>/`

- `report.json`: model revision, runtime versions, registered parameter footprint, prompts, seeds, texture metrics and digests, render evidence, checks, inspection answers and diagnostics.
- `assets/shell.png`, `assets/rib.png`, `assets/manifest.json`.
- `baseline/frame.png`, `reference/frame.png`, `repeat/frame.png`, `relight/frame.png`.
- `reference/scene.blend`: contains packed input textures.
- Each render directory contains `evidence.json` and `docker.log` if execution reaches those stages.
- `review.png`: two generated assets and four rendered frames.

`PASS` means the defined local integration smoke checks and scene caption execution succeeded; `FAIL` means a completed comparison failed a check; `INCOMPLETE` indicates an execution error. None of these statuses certify production readiness or visual semantics.

## Verification

```powershell
python -m pytest -q tests/test_bc03_janus_blender.py tests/test_bc03_blender_reactivate.py tests/test_bc03_diffusion_bakeoff.py
```

Tests cover rejection of incorrect evidence and blank frames, actual PNG digest verification, container command isolation/cleanup on a simulated timeout, and fixture compilation. The tests use synthetic images and mocked Docker calls; they are not live GPU or Blender tests.

## BC03C1 — Explicit mesh construction and reproducibility diagnosis

The first live BC03C run (20261217T184508Z-fc9cefe8) generated both textures, rendered all four frames and verified packed asset hashes. Its geometry fingerprints differed in all four containers and reference/repeat RGB bytes differed. The cause cannot be established from aggregate hashes alone. The original run remains FAIL.

BC03C1 replaces operator-generated sphere, torus and plane meshes with explicitly indexed parametric geometry and per-corner UVs. The object roles, locations, camera, light and material experiment remain the same; the tessellation and UV layout are explicitly specified and may differ from the earlier fixture. Disable PNG output dithering as an additional controlled variable. Geometry hashes include actual vertex coordinates, face indices, sorted edges, UVs, shading/material indices, transforms and material slots. Per-object field digests identify subsequent divergence. Reference/repeat RGB equality is still exact; there is no tolerance-based pass. Pixel comparison diagnostics count differing pixels and maximum/mean absolute channel differences. Inspection runs even if render checks fail and cannot override them.

Reuse the previous generated assets, validating recorded prompts, seeds, image dimensions, checkpoint revision and source/copy hashes:

```powershell
python -u -m tools.bc03_janus_blender --offline `
    --reuse-assets "runtime\reports\bc03-blender\BC03C\20261217T184508Z-fc9cefe8"
```

This creates a new run and four fresh container renders; no prior render is reused. The original report remains unchanged. `--offline` requires the pinned Janus checkpoint already cached and the Blender image locally available (omit `--offline` or add `--pull` only if acquisition is necessary). The report's `pixel_comparisons` and `geometry_differences` provide independent diagnostic evidence. The prior texture generator identity is retained in `asset_generator` when reusing assets. A failed render gate remains FAIL even if visual inspection subsequently fails. New meshes and pixel metrics have host-side tests; live Blender/CUDA execution is still required.

The original assets had edge-to-interior discontinuity ratios of approximately 5.6–7.8 (shell) and 2.5–10.7 (rib). The fixture does not certify tileability or physically accurate albedo; `EXTEND` remains the texture addressing mode. Texture seam correction is separate from deterministic rendering acceptance.
