# NJHE04: external FHE compiler bakeoff

This is an additive experiment. No NJHE03 or production source is replaced. The target is the pinned Qwen/Qwen3-0.6B contextual decoder (revision c1899de289a04d12100db370d81485cdf75e47ca, 28 layers, width 1024). The input is the original token embeddings; tokenization/embedding lookup are client-side, and causal mask and positions are public. No LM output head or autoregressive generation is included. All comparisons use two distinct public four-token samples by default.

## HEIR

From main_computer:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\nanojev\docker\njhe04\run-heir.ps1
```

The launcher tries the host Hugging Face cache, then the existing NJHE03 Docker cache volume. `-NoDownload` prevents downloading the pinned public checkpoint. `-NoBuild` reuses the image. `-ControlOnly` tests just a tiny nonlinear PyTorch model. Both control and full model run by default even if the control fails. HEIR 2026.12.1 and torch-mlir 20261101 are pinned; their actual interoperability must be tested, not assumed. The latter resolves its matching torch dependency. HEIR uses the documented `--torch-linalg-to-ckks` pipeline, with one secret argument and ordinary PyTorch nonlinear operators, not NJHE03's manually written polynomial lowering. The reference backend defaults to Lattigo (Go), a separate runtime from OpenFHE. The generated Go code is compiled and a test calls its generated configure, encrypt, evaluate and decrypt APIs. Every output element is checked, with relative L2 <= .05 and cosine >= .995 per token. The generated ABI is checked and fails closed if it is unsupported. `-Backend openfhe` exercises the alternative C++ emitter only, and deliberately never returns an execution pass. The Lattigo test runs in one process (not yet a remote-key isolation/security certification). It records setup, encryption, evaluation, decryption separately. Full encrypted reference success does not certify max batch throughput, which remains a subsequent test; no hardware failure is inferred from an arbitrary per-stage budget. Generated compiler parameters still need independent security validation.

Defaults: 18 GiB Docker memory cap without extra swap, 1800 seconds per stage, four tokens. `-Memory` and `-StageSeconds` can change those explicit bounds. The full model is not split or reduced to pass the test. The original model is exported as MLIR with weights, so the IR and generated sources can be several GiB. The full arm requires 12 GiB free in the report filesystem before export (not a hard file size cap). Build images, compiler artifacts and public weights also occupy disk. Inspect report directories rather than repeatedly running full exports blindly. Reports are written to runtime/reports/nanojev-he/NJHE04/heir-*/control and qwen. Failures preserve logs and artifacts. A Docker exit 137 or interrupted RUNNING record is not an accuracy pass.

## Cerium

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\nanojev\docker\njhe04\run-cerium.ps1
```

Requires a normal WSL Linux distro with git, bash, timeout, and Docker Desktop integration; optionally `-Distro Ubuntu` (choose the installed distro name). Requires NVIDIA Docker GPU visibility and a driver compatible with upstream CUDA 13.3. Uses the official Cerium Git repository, caches its first resolved commit under `$HOME/.cache/nanojev-njhe04/cerium` in WSL, records the commit, initializes submodules and builds upstream Docker image for compute capability 86 (RTX 3060). Subsequent runs retain the source commit, with `-Revision` able to insist on a specific cached commit; `-NoBuild` reuses already built environment. Builds can be sizable; default two build threads. It uses upstream DSL programs and numerical runners (addition, rotation, relinearization, rescale) on one GPU and demands explicit numerical output in addition to success. Stage logs and times are in runtime/reports/nanojev-he/NJHE04/cerium-*/. The upstream runners use fixed demo keys, not production security. No host driver or Docker configuration changes. Only the disposable container created by this run is cleaned up.

Cerium is a DSL/compiler/runtime rather than a documented arbitrary Torch importer. After genuine upstream GPU controls pass, it exits 2 with `BLOCKED_NO_QWEN_IMPORTER`. It records source search candidates for an importer, not a claim to have implemented one. No synthetic result, BERT benchmark or generic GPU availability is counted as a Qwen pass. An actual full Qwen-to-DSL bridge and numerical differential are required before considering it an alternative for automatic translation.

## References

- https://heir.dev/docs/pipelines/
- https://heir.dev/docs/getting_started/
- https://heir.dev/docs/design/ml_with_heir/
- https://github.com/CMU-CAOS/Cerium
- https://github.com/CMU-CAOS/Cerium/tree/main/examples

## Local validation

`python -m pytest -q nanojev/tests/test_nanojev_he04_external_compilers.py` exercises report and ABI-name handling, not cryptographic execution. The generated Go harness was also exercised with a fake ABI to validate shape and comparison logic. Neither Docker image nor full Qwen encrypted execution was verified in the packaging environment.
