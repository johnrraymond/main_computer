# BC03A — Local material-model bakeoff

This additive laboratory patch does not modify Blender, game runtime, model routers or the production dependency set. It is not a qualification result. Real model execution is required. The existing BC01H Blender fixture is the subsequent relighting integration point.

## Model order

- AuroraIMG2-100M (~173M reported including decoder): 256 px, custom pipeline, Apache-2.0. <https://huggingface.co/AuroraAI-Research/AuroraIMG2-100M>
- Chitra Tiny (~405M complete reported pipeline): 256 px, custom upstream code, Apache-2.0; helper models downloaded separately. <https://github.com/UdgamLabs/chitra-tiny>
- MatFuse (~400M checkpoint as listed on HF; full component count not established; repository 9.81 GB including checkpoints): PBR output, custom code, MIT. <https://huggingface.co/gvecchio/MatFuse>
- BK-SDM Tiny-2M (0.50B full), Segmind Tiny-SD, BK-SDM Small-2M (0.66B full), Dream Textures: native Diffusers candidates. <https://huggingface.co/nota-ai/bk-sdm-tiny-2m> <https://huggingface.co/segmind/tiny-sd> <https://huggingface.co/nota-ai/bk-sdm-small-2m> <https://huggingface.co/dream-textures/texture-diffusion>
- Janus-Pro-1B: native Transformers bidirectional comparator, autoregressive image generation, not diffusion. <https://huggingface.co/docs/transformers/model_doc/janus>
- Florence-2-base-ft: independent image-captioning comparator (230M reported); run after unloading each generator. <https://huggingface.co/florence-community/Florence-2-base-ft>
- JanusFlow and Show-o are next-stage adapters, not implemented here. JanusFlow has a 1.3B language backbone; the HF checkpoint listing reports 2B parameters before the separate VAE. <https://huggingface.co/deepseek-ai/JanusFlow-1.3B> <https://github.com/showlab/Show-o>

## Setup

Run from repository root. Use a dedicated Python environment (Python 3.11+), with a CUDA-compatible PyTorch installation selected for the local driver, not a blanket upgrade to the production environment. Install the laboratory libraries with `python -m pip install "diffusers>=0.35,<1" "transformers>=4.57,<6" accelerate huggingface_hub safetensors pillow numpy sentencepiece protobuf`. Actual dependency interoperability must be qualified; package versions are not claimed tested with GPU models. If Janus or Florence native classes are missing, update Transformers in the lab environment only. MatFuse may additionally require sentence-transformers and other upstream dependencies. Record `python -m pip freeze` in the run report directory for environment reproduction. Model licenses require review before deployment.

BC03A1 automatically acquires the chosen model when the runner reaches it. Standard Diffusers/Transformers models and Florence use their normal Hugging Face cache and pinned hub revisions. Aurora, Chitra and MatFuse download their selected snapshot into the same cache automatically; samples and MatFuse's duplicate legacy checkpoints are skipped. No manual `hf download` or custom directory is required. The selected models are processed in command-line order, with no eager downloading of unselected models. `--plan` remains a no-download preview. To execute downloaded upstream Python, explicitly opt in with `--allow-custom-code` in an isolated research environment with no credentials or unrelated project access. Without this flag, the custom snapshot is acquired but execution is blocked; the report identifies the cached path and revision. Alternatively inspect the snapshot and pass `--reviewed-snapshot MODEL_KEY=DIRECTORY`. Neither option is a sandbox or a code audit. Chitra and MatFuse may acquire upstream helper models during loading. `--offline` requests cached assets only for qualified native loading paths and custom snapshot acquisition; Chitra offline execution remains blocked. The actual adapters remain unqualified against real weights. Set `HF_HOME` before launching Python if a different cache disk is desired. Existing cached model files are reused by Hugging Face; no separate weight copies are made by this patch. Online runs resolve the current revision, so new upstream revisions can cause new downloads.

## Commands

```powershell
python -m tools.bc03_diffusion_bakeoff --plan --models aurora chitra matfuse bk-tiny seg-tiny janus-pro
python -u -m tools.bc03_diffusion_bakeoff --models aurora --allow-custom-code --caption
python -u -m tools.bc03_diffusion_bakeoff --models aurora chitra matfuse bk-tiny seg-tiny janus-pro --allow-custom-code --caption
python -u -m tools.bc03_diffusion_bakeoff --models bk-tiny seg-tiny --caption
python -u -m tools.bc03_diffusion_bakeoff --models janus-pro --caption
python -u -m tools.bc03_diffusion_bakeoff --models bk-tiny --full --seeds 42 31415 62028417 --caption
```

Default smoke: 10 prompts: one anchor, five single-affix changes and four domain swatches. Full: 50 labeled cases: one anchor, 20 single-affix contrasts, four domain swatches and an unconstrained 25-row strength-two OA over five five-valued axes. The array exactly covers each pair of levels once; repetitions relative to the anchor set are retained deliberately. Some combinations may be physically incoherent and need review. The four domain labels are metadata, not instructions to generate full scenes. The same prompts and seeds are used across candidates. Native resolution and upstream-style sampling settings differ intentionally; measure them and only compare equal-resolution results after a separate controlled run. No physical compatibility, texture seam correction, automatic PBR synthesis or Blender relighting is claimed.

Reports: `runtime/reports/bc03-diffusion/BC03A/run-*/report.json`, per-model PNG sheets, channel PNGs and `review.csv`. Report includes revision/snapshot hashes, parameter counts for discoverable registered modules (not necessarily all parameters), native resolution, PNG hashes, generation times, CUDA memory, pixel seam and contrast metrics, same-seed color/contrast contrasts, and independent captions if requested. Janus also attempts its own image-to-text description. Self-caption does not validate its own output. Review CSV is deliberately not blinded; for blinded review hide model IDs and randomize order externally. Fill affix columns with 1/0 for visibly satisfied properties, leave unknown blank, assess tileable/flat_material/overall_accept. Do not infer substance or optical properties from pixels alone. Compare accepted yield, semantic cross-talk and memory/latency, then run Blender relighting on finalists. There is no automatic winner and no fake acceptance. The status GENERATED_REVIEW_REQUIRED means images were generated, not qualified. INCOMPLETE includes blocked or failed candidates. Failed runs retain partial evidence. CUDA required by default; CPU fallback only explicitly requested. Chitra selects its own device upstream; verify it agrees with requested device before timing comparisons.

Unit tests: `python -m unittest discover -s tests -p test_bc03_diffusion_bakeoff.py -v`. They test prompt interventions, pair coverage, and pixel seam measurement, not actual model inference.

BC03A1 acquisition tests mock the Hub to verify pinned downloads, cache-only requests, execution opt-in and no extra acquisition for native or reviewed models. These are not live network or inference tests.

## BC03A2 — Generation diagnostics

Every failed generation prints its exception type, repr and complete traceback and records them in report.json. `--fail-fast` stops the current candidate on its first generation failure, without labeling it qualified. Independent captioning is skipped when no images were generated. Existing cached models and prompt definitions are unchanged.

MatFuse lazily loads OpenAI CLIP and sentence-transformers on first generation, even for text-only conditioning. Its own condition_encoders and vae_matfuse modules are not arbitrary PyPI packages. Use the official OpenAI CLIP package and a torchvision build matched to the installed PyTorch/CUDA build; do not blindly upgrade PyTorch. MatFuse GPU inference remains unqualified.
