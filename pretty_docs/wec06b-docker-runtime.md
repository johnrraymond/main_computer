# WEC06B Docker runtime — in-process token detection

The Windows DLL chain is not part of the detection hypothesis. Use the Linux
CUDA carrier for all new WEC06B experiments. The existing Python model API and
benchmark remain unchanged. Python owns the model and native context inside the
container; there is no Ollama API, llama-server, or inference HTTP endpoint.

## Operator commands (PowerShell, repository root)

```powershell
python -u -m tools.wec06b_docker --check-runtime
python -u -m tools.wec06b_docker --probe-only
python -u -m tools.wec06b_docker --tokens-only
python -u -m tools.wec06b_docker
```

The first run builds a dedicated Linux CUDA runtime image. Later invocations
reuse Docker's build cache. The image uses NVIDIA CUDA 13.0.2 runtime on Ubuntu
24.04 and a source-built llama-cpp-python 0.3.37 binding. WEC06B3 replaces the
prebuilt wheel after a native SIGILL (exit 132) on the operator’s i7-12700H.
The reported Linux CPU flags support AVX2/FMA but not AVX-512; the exact
faulting instruction has not been proven. The build explicitly enables AVX2,
FMA, F16C and BMI2, disables native/AVX-512/AMX and CPU variants, and targets
CUDA SM 86. A separate build stage keeps the compiler out of the runtime.
Compilation concurrency is capped at two jobs. It does
not contain model weights or install any host-side Python native packages.
A compatible NVIDIA driver and GPU-enabled Linux Docker Desktop backend are
prerequisites. The binding's GPU API check does not alone prove the
model architecture or GPU placement; run the live model probe and inspect its
native logs. The launcher does not fall back to CPU unless `--gpu-layers 0` is
explicitly requested. The CUDA-linked library still requires GPU driver
visibility even with zero offloaded layers, so the launcher always passes
`--gpus all`. This is not a GPU-free image. Partial GPU placement remains possible depending on
model size and available memory. Stop competing inference workloads before
measuring. Do not compare timings across unlike CPU/GPU placement.

The normal default model is still resolved by the existing WEC06A model-store
manifest and GGUF digest gate inside the guest. The default host directory is
`OLLAMA_MODELS` or `~/.ollama/models`; override with `--model-store` if needed.
An explicit `--gguf` file is mounted read-only and is not considered a qualified
default-model identity. No weights are copied. Docker builds use a dedicated
small build context. Only seven necessary Python source files are copied into a
temporary staging directory and mounted read-only for execution. The model
store is mounted read-only; the container has no external network, published
port, Docker socket, or access to the full repository. The report mount is
writable and persists after the disposable container exits. This is a
reproducible experiment carrier, not an adversarial bastion qualification.

Reports: `runtime/reports/ring3-verification/WEC06B-docker/run-*/` contains
`launcher.json`, `build.log`, `guest.log`, and the existing guest `run-*/report.json`.
The launcher records actual source hashes and image ID. Runtime checks do not
load the model. Native crash exit codes and signal names are printed and
recorded; Python faulthandler is enabled. Model probe success requires a genuine live guest report;
benchmark `COMPLETE` means the requested matrix ran, not that all detections
were correct. No successful timing or model result can be inferred from a
missing guest report. See the WEC06B documentation for token scoring, thinking
controls, thresholds, oracle restrictions, and limitations. No experimental
algorithm changes were made. The earlier Windows setup script and standalone-server runner are retired.
The reusable model resolver, oracle, timing summary and Python model API remain.

The image tag and Python source/dependencies are version-pinned; the CUDA base
tag and apt packages are not a fully immutable supply-chain lock. The actual
built image ID is recorded per run. Live Docker build, GPU access, and model
probe require operator qualification.
