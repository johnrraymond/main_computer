# NJ_VERI12 — independent native packet verification

## Objective and limits

Check every claimed greedy token of a real Qwen4Exp worker completion economically. The worker and requester are independent OS processes, never share a model context, and are run successively to avoid two resident 35B models. The requester receives only requester-known prompt text and a list of claimed token IDs. The trusted test coordinator retains reference digests solely to audit the candidate. No worker-supplied experts, activations, logits, cache or checkpoints enter the requester.

This verifies deterministic greedy output correctness for the tested model/configuration, not that the worker historically executed a model. A valid script produced by some other method is indistinguishable under this contract. It is not a sampled-output or semantic quality verifier.

NJ_VERI10B achieved exact full replay but was slower because serial preparation was included. NJ_VERI11B measured only a layer-zero region. Neither demonstrated an economical full detector.

## Source provenance

* Ollama v0.40.25: https://github.com/ollama/ollama/blob/v0.40.25/LLAMA_CPP_VERSION contains b13494.
* b13494 resolves to https://github.com/ggml-org/llama.cpp/commit/22089e2be17c78565b3a63f3d3a2285ff008f83e (same observed GGML commit).
* https://github.com/ollama/ollama/blob/v0.40.25/llama/server/CMakeLists.txt establishes FetchContent pin and compatibility overlay.
* https://github.com/ollama/ollama/tree/v0.40.25/llama/compat supplies the loader hooks, sources and their MIT license. They are included unmodified with hashes.
* https://github.com/ggml-org/llama.cpp/blob/22089e2be17c78565b3a63f3d3a2285ff008f83e/src/models/qwen4exp.cpp supplies the complete existing model graph. No rewrite of the model architecture.
* https://github.com/ggml-org/llama.cpp/blob/22089e2be17c78565b3a63f3d3a2285ff008f83e/src/llama-graph.cpp supplies the common projection/expert graph builders.
* In the CPU indexed backend, expert rows are grouped; tiled execution can be selected for groups of 8 or more. This is another shape-dependent arithmetic risk, not proof of numerical error for all groups.

The source archive and changed files are SHA-256 pinned. The native build adds the actual Ollama compatibility overlay, not the full Ollama runner or exact distribution build flags. CPU variant, CUDA toolkit/compiler, scheduler placement, cache settings, flash attention, and kernel dispatch remain subject to exact comparison against the installed sequential oracle. No Ollama DLL is replaced or loaded by the candidate.

## Candidate implementation

The patch changes two upstream files: src/llama-graph.cpp and src/llama-context.cpp. The opt-in graph is limited to Qwen4Exp, single sequence, all-output batches of 2–16 tokens. Normal prompt prefill, token-at-a-time generation, and other model types retain original graph logic.

Both modes reshape eligible ordinary projections from (width,N,1,1) to (width,1,N,1), run native MUL_MAT with original precision policy, then reshape its result back. Mode 1 uses native one-token-shaped MUL_MAT_ID nodes with native router IDs, joined by a balanced concatenation tree. Mode 2 keeps ordinary native grouped MUL_MAT_ID for performance and tests it independently. Unhandled projections use the original native path. The recurrent history, attention/KV cache, residuals, routers, gating and output are still built by llama.cpp. No external hidden state capture, forced routing or checkpoint serial preparation.

This is an experimental implementation, not an already-qualified optimization. The shape-sensitive attention kernels and other ops may still disagree; splitting indexed calls may also be uneconomic. Native graph counters count graph construction (including reserve graphs), not GPU concurrency or every executed operator. Exact full-model correctness and timing are acceptance gates, not assumptions.

## Run from repository root

Windows prerequisites: Git, Python in the existing venv, CMake, Ninja, compatible MSVC developer environment and CUDA Toolkit (driver alone is insufficient). The native build directory is explicitly selected; no binaries are shipped. The build checks for 12 GiB free for a CUDA build (4 GiB CPU), not a hard maximum. No model download, tensor capture dumps, extra GGUF, or Ollama installation modifications. OS paging and compiler temporary writes are not controlled.

    python -m tools.nj_native.build --work-dir "$env:USERPROFILE\nj-native-veri12" --fetch

This downloads a pinned ~40 MiB source archive, copies the vendored compatibility overlay, applies the native graph change in the isolated source tree, and builds the candidate. Use --resume after a build interruption, or --archive for the already retrieved exact tarball. Use --generator "Visual Studio 17 2022" instead of Ninja if appropriate. --cpu-only builds a CPU candidate but is not the target CUDA qualification.

    $build = Get-Content "$env:USERPROFILE\nj-native-veri12\build-receipt.json" -Raw | ConvertFrom-Json
    python -u -m tools.nj_native_smoke --live --runner $build.runner --count 32 --chunk 8

After a pass, run the same command at --count 128 --chunk 16, and then --count 512 --chunk 16. The run will hash the full model file once (streaming, no copy); the default path is the known Ollama model blob. Use --model to select an equivalent file with the same hash. --gpu-layers defaults to 1 and threads to 6. Repeated warm timings include prefill, generation/verification, token selection and packet IPC, exclude model load, and exclude diagnostic hash computation from the production score arm. The raw prompt is intentionally fixed and shared, not a claim of chat-template parity with all production tasks.

The installed worker and oracle use tools/wec06b_python_model.py with the installed coherent DLL set. A separate native sequential oracle measures compatibility of the freshly built executable. Ordinary batching and both candidate modes are independent arms. Each runs honest + mutations at first/middle/last token; separate argmax-only SCORE calls measure warm economics. The controller compares SHA-256 of the entire F32 logits row at each position (digest equivalence, not a tolerance) and predicted IDs. The first output row predicts claim[0]; only claim[:-1] is fed to predict the remaining claims. All positions covered. Invalid or absent rows, malformed claims or peer failures do not pass.

A PASS requires the installed sequential oracle accepting the honest packet and rejecting each mutation at its changed position; candidate accepting all honest tokens, rejecting all tested mutations, all logits row digests equal on all four cases; argmax-only production path agreeing; native candidate graph constructed; candidate median wall time lower than worker; and new native sequential oracle equal to installed oracle. Each backend/compiler/configuration is independently qualified. Report location: runtime/reports/ring3-verification/NJ_VERI12/run-*/report.json. --native-worker explicitly tests only the new native binary; NATIVE_ONLY_PASS is not production qualification. Full report includes matched case verdicts, failing positions, timing samples, build identities, peak process working set where observable. Wall time is a proxy for economics on this hardware, not an energy or money measurement.

## Evidence obtained while preparing this patch

* Exact upstream codeload source archive retrieved, hashes established; Ollama tag/version source and compatibility overlay retrieved.
* CPU-only build compiled and linked the candidate with the actual compatibility loader sources using GCC/CMake/Ninja in the preparation environment (Release, static, GGML_NATIVE=OFF).
* Missing model and requested-but-absent CUDA fail closed.
* 11 isolated Python acceptance-logic tests passed.
* Fresh pinned-source patch application passed before the final runner-only change; final native runner compiled and linked. The CUDA build and actual Qwen4Exp full inference test were not executed here: the target GPU, CUDA toolkit, and local 35B model are unavailable. No claim of bit equivalence or full detector speedup is made.
* Existing supplied NJ_VERI10B and NJ_VERI11B evidence remains valid at its stated scope. Do not count component-only timing as detector throughput.

## Production decision

A live failure must identify whether the same-build native candidate disagrees, the installed-vs-built sequential baseline disagrees, the worker script is rejected, or economics fail. Do not enable settlement/rejection based on this experimental backend before these end-to-end gates pass. If a candidate fails full logits parity, localize the first actual divergence in the complete native graph; if exact but too slow, choose a faster qualified native dispatch, not serial checkpoint preparation. Additional prompts, longer contexts, all supported hardware and the production sampling contract remain release coverage.
