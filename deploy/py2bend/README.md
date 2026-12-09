# Py2Bend Docker toolchain

Run from the Main Computer repository root with Docker Engine in Linux-container mode:

```powershell
python -m tools.python3_to_bend2 docker run seh
python -m tools.python3_to_bend2 docker run stable-hub
python -m tools.python3_to_bend2 docker run compile
```

Every run checks the Linux Docker engine and the certified image receipt. If the image is missing or the receipt is absent or invalid, the runner builds the reviewed toolchain context, runs its offline smoke checks, publishes the receipt, and then starts the requested campaign. A valid image is reused; a failed build never launches a campaign. No manual build step is required. Explicit `docker build` remains available for a deliberate rebuild. Docker Engine must already be running; the runner does not start or reconfigure Docker Desktop or WSL. Build requires network access. The image is enrolled only after offline smoke checks of the BendTT positive and negative controls, native execution, and Lean theorem. Run uses the exact enrolled image ID. Runtime containers have no network, no Docker socket, and a read-only source mount; only runtime/reports is writable on the host. Defaults are 8 GiB for proofs, 20 GiB for native compilation, 4 CPUs, no additional swap. Override limits before the run subcommand, e.g. `docker --memory 16g --cpus 4 run compile`. Run one campaign at a time. The image ID and direct dependencies are pinned; base image and indirect package resolution are not bit-reproducible across rebuilds.

Resume SEH from a report created by this same enrolled Docker image: `docker run seh --resume <report-directory>` (preceded by `python -m tools.python3_to_bend2`). Previous WSL reports cannot establish Docker-specific provenance. Reports for orchestration and resource monitoring are in runtime/reports/py2bend_docker; existing proof and compile report directories remain unchanged. A lost attach does not authorize removal of a still-running container; inspect the reported container ID before starting another run.

No direct WSL execution or host toolchain installation is supported. Docker Desktop may itself use the WSL2 backend; the patch does not replace or reconfigure Docker Desktop's engine. Existing service deployment and CBMC orchestration are separate from this toolchain, and are not certified by these campaigns. Local bind mounts require a Docker engine with access to the local repository.

The direct live commands `python -m tools.python3_to_bend2.proof_current_seh`, `python -m tools.python3_to_bend2.b03_acceptance --proof-only --without-temporal`, `python -m tools.python3_to_bend2.b03d_compile --native --without-temporal`, and `python -m tools.python3_to_bend2.b03_native_diagnostic --run <repo-relative-report>` also delegate to the same self-provisioning runner. Omit `--wsl` and toolchain overrides. Explicit source-only analysis remains available locally and cannot certify kernel or native execution.

### Native C compiler isolation

Bend uses Ubuntu clang-19 (`CC=/usr/bin/clang-19`, also the first `clang` on PATH). Lean retains its own bundled compiler for `leanc`. The image checks the resource headers, compiles and runs a C dependency probe before BendTT, and repeats the full native and kernel smoke offline. Images lacking the clang-19 label are not enrolled.
