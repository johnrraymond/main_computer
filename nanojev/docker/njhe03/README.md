# NJHE03A Docker acceptance

From repository root on Windows with Docker Desktop Linux containers:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\nanojev\docker\njhe03\run.ps1
```

The image uses Ubuntu 24.04, Python 3.12 and OpenFHE 1.5.1.0.24.4. It uses CPU PyTorch as the native comparator and CPU OpenFHE as the encrypted executor. It does not need a CUDA installation in the container. Docker must have sufficient RAM and disk; it does not change Docker Desktop settings, install packages in the Windows venv, or remove existing containers or images. The script reuses the original pinned Hugging Face cache when readable, otherwise caches the public checkpoint in the dedicated named Docker volume; `-NoDownload` prohibits checkpoint downloads. `-HubCache` overrides the host HF hub cache path. `-NoBuild` reuses the image. No Hugging Face credential is passed to Docker. The actual smoke runs offline with read-only source and model cache mounts. Reports persist under `runtime/reports/nanojev-he/NJHE03/docker-*/`.

The preflight uses genuine ciphertext, encrypted multiplication, rotation, polynomial evaluation and serialization across a separate process. It is not full-model acceptance and does not test bootstrapping. Full acceptance requires original checkpoint, all 28 decoder layers and all 1024 hidden dimensions, encrypted contextual output with no intermediate decryption, native differential, and confirmation at the largest successful batch within the configured budgets. Client embedding lookup remains outside encryption. The native and worker computations share the container but use separate processes; this is not a security sandbox or production deployment. Worker gets no private key or plaintext request in the protocol, but filesystem isolation against a malicious worker is not certified.

Polynomial lowering is specialized by public calibration position/head; degrees are chosen per site using sampled error, not a global analytical guarantee. The plaintext polynomial oracle fails closed on the first out-of-range value. If it fails, the default stops before expensive invalid encrypted evaluation and reports `FRONTIER_POLYNOMIAL_ACCURACY_FAIL`; use `-AttemptFailedOracle` to force actual encrypted execution for diagnosis without relaxing acceptance. If the Docker preflight fails, inspect `openfhe-preflight.json` and `docker-launch.json`. A timeout or memory guard is a budget frontier, not a proof of an intrinsic cryptographic limit. The benchmark still uses a serial reference CKKS worker within each batch; the experiment is not an optimized capacity claim.

Example extended attempt: `powershell -NoProfile -ExecutionPolicy Bypass -File .\nanojev\docker\njhe03\run.ps1 -AttemptSeconds 7200 -BatchMax 8 -Threads 4 -AttemptFailedOracle`. Large key generation and reference dense operations can be expensive. Check available host/Docker disk and RAM before raising budgets. No production code is modified.
