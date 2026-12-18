# WEC06C — One-command token detection smoke

Run from the repository:

```powershell
python -u -m tools.wec06c_smoke
```

This is the supported experiment entry point for this research pass. It supersedes the source-compiling WEC06B3 launcher and the standalone PowerShell workaround. Existing WEC06A/B model resolution, Boolean mutation oracle, native Python model control, batch/serial probe and experiment battery are reused without modifications. No Ollama service is contacted. The default local manifest is read to find the already installed GGUF; `--gguf` can bypass the store. No model is downloaded.

The harness first looks for its retained runtime image, keyed by the pinned binary installation recipe rather than the experiment source. If missing, it reuses the original CUDA Python image or a minimal WEC06C base, preparing the base only if necessary. No native compilation is performed.

On first provisioning, the harness inventories package metadata in the base image without importing its native library. Only missing or mismatched Python dependencies and the hash-pinned native replacement wheel are downloaded into a temporary directory. The networked download container has no repository or model mounts. The retained C3 image tag is unchanged; this provisioning optimization does not force reconstruction. Docker inspection errors other than a missing image stop the run rather than triggering provisioning. An offline installer verifies the native wheel SHA-256, installs dependencies, checks package consistency and initializes the CPU/CUDA backends. Only a successful installation and GPU qualification is committed to the retained runtime image; the installer and downloaded wheels are removed. Other dependency versions are pinned and downloaded hashes recorded, but are not independently hash-pinned. Model weights are never copied into the image. Subsequent runs reuse the image directly, with no wheel download, installation or build. Each new experiment process still performs lightweight backend initialization/preflight. Use `--rebuild-runtime` to explicitly replace the cached runtime; a failed installer leaves the previous image intact. A deleted image is automatically provisioned again.

Current experiment source and model weights are read-only bind mounts; the report directory and disposable container layer are writable. The retained image is not modified by experiments. No host Python packages are changed. Use `--trust-model-manifest` to skip full hashing of local manifest models (digest explicitly unverified); explicit GGUF overrides are still hashed.

The default performs actual generation in both thinking modes, controlled mutation, and token-level teacher-forced scoring, including the existing live logits probe. Four GPU layers are a conservative initial allocation; adjust `--gpu-layers` if needed. `--semantic` adds the existing semantic verdict battery. `--check-runtime` only qualifies the binding and `--probe-only` additionally loads the model and tests logits, neither claims a completed experiment. Runtime, download and experiment failures are recorded under `runtime/reports/ring3-verification/WEC06C/`. The printed Docker container name can be removed from a second terminal with `docker rm -f <name>`; no other container is touched.

The earlier binary import and GPU preflight passed on the target machine; live persistent-image provisioning and full model inference remain to be qualified. A completed experiment requires the actual guest report, live evidence and a successful exit, not simply successful setup. No claims about corruption detection follow from setup or simulated regression tests.
