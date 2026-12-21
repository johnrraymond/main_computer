# NJLV11A — Exact optimized Qwen verification (research only)

This is a separate experiment command. NJLV10A and native Qwen loading remain unchanged. The required NJLV10A verifier source hash is `435665f1ed0fbfb6f3e96c3d9ddda6f22970047517035e44d9079bd45ee9d9d5`, as reported in the successful native run. A differing implementation blocks rather than silently substituting. No runtime defaults, deployment, or production security claims change.

## Windows: no compilation required

From the installed NanoJev directory:

    python -u -m tools.nanojev_qwen_optimized_verification --engine native --device cpu --mode direct-attention --kernel fp64 --compare-baseline --max-new-tokens 12 --include-text

This uses the already installed Qwen3-0.6B pinned snapshot, not Ollama, and does not download weights. The default `--kernel fp64` is the original bounded dense worker arithmetic, with the optimized verifier and reduced trace. `--kernel split` is an exact binary32 two-limb portable experiment; it was not consistently faster. Both need only NumPy beyond existing NJLV10A dependencies and are distinct from the optional compiled kernel. Use the same `--threads` and prompt file for repeat measurements; set BLAS thread controls before Python startup where needed.

For actual compression measurements, add `--codec shuffle-zstd` if the `zstandard` Python package is installed; install it in the existing venv if needed. Without that flag no compression is assumed, and the wire report remains actual for that selected in-process encoding. Compression must be lossless and the decoded canonical trace must pass commitment verification before any independent private projection is generated.

The command prints an immediate report path and progress then writes status and all phase timing fields under `runtime/reports/nanojev-latent/NJLV11A/`. `--compare-baseline` reruns the original quantized worker and verifier for an apples-to-apples comparison; omit it to save time if using an existing baseline. Native float32 quality comparison is separate, enabled by default. `--mode projected direct-attention direct-attention-head` compares all three trace schemas, with token equality required across modes; it is slower than a single mode. Full head is evaluated in every mode: usually checked by private projections, optionally recomputed exactly on the requester. It is never replaced by a reduced vocabulary or an affine surrogate.

## Optional compiler-free worker cache

If the host has several GB of additional available RAM, use `--kernel cached-fp64 --cache-mib 5000` (the number is an explicit MiB budget, not preallocated memory). This holds one exact binary64 copy of each canonical W8 weight, so repeated worker products no longer convert them. The full Qwen geometry requires approximately 4.44 GiB additional RAM for the cache; the quantized model, embedding and trace allocations are separate. The cache stage time is reported separately as one-time worker setup. Insufficient budget blocks before allocation; it is not an operating-system free-memory check. The cache is local worker state and not transmitted; direct-head mode is deliberately excluded with this worker-only cache. Use the no-cache command if available RAM is uncertain.

## Optional compiled backend (not necessary for the first Windows run)

The C source has scalar and AVX2 paths. The Linux AVX2/OpenMP build was exercised on the backend. Windows source portability is intended, but no Windows build is claimed. If a working Visual Studio C compiler Developer PowerShell is already present, a scalar build can be attempted from NanoJev with:

    cl /O2 /LD /openmp /TC tools\nanojev_qwen_exact_w8a16.c /link /OUT:njlv11a-exact.dll

On a known AVX2 CPU and an appropriate compiler, add `/arch:AVX2` for the optimized variant. Do not use an AVX2 binary on incompatible hardware. If MSVC is absent, **do not install a toolchain just to run this experiment**; use the portable command above. Explicitly use a locally built, trusted DLL (never download an arbitrary DLL or point this at a worker-supplied path):

    python -u -m tools.nanojev_qwen_optimized_verification --engine native --device cpu --mode direct-attention --kernel native --native-library .\njlv11a-exact.dll --codec shuffle-zstd --max-new-tokens 12 --include-text

Linux reproducibility (AVX2 host with GCC and OpenMP):

    gcc -O3 -mavx2 -fopenmp -shared -fPIC tools/nanojev_qwen_exact_w8a16.c -o /tmp/njlv11a-exact.so
    NJLV11A_NATIVE_TEST_LIBRARY=/tmp/njlv11a-exact.so python -m unittest discover -s tests -p test_nanojev_qwen_optimized_verification.py

Native-library load failure or failed startup exact cross-check stops the run; no invisible fallback. The source, selected library hash, base source hash, model identity, and modes are recorded. No compiled binary is included in the patch.

## Exact verification contract

The original deterministic W8A16 quantization and nonlinear semantics remain authoritative. The portable split uses signed high and unsigned low 8-bit limbs and inner blocks of 512, whose worst-case exact integer partial sums fit binary32. It requires conforming CPU binary32 matrix multiplication, not reduced precision. The fused preparation computes both independent fields together only to reuse conversion of the public weights; random banks are still generated independently. Private field matrices remain local. A complete canonical trace is bound to the prompt, quantized model, budget, nonce, mode, codec and uncompressed length; malformed or oversized compressed streams are rejected before use.

Direct attention computes scores and weighted values exactly from checked Q/K/V values instead of sending those frames. The direct-head mode additionally computes the entire head from the verified hidden state. Neither mode skips a model operation. All remaining expensive matrix products are checked with the original independent private projections. The conditional per-fixed-invalid-committed-trace bound remains approximately 144 bits with six banks in at least one nonzero prime field, provided arithmetic, transcript binding, trusted kernels, challenge independence and all other original assumptions hold. This is not a new unconditional security proof, does not prove physical execution, and is not an exact proof of native FP32 inference.

## Metrics

The report separates worker inference, commitment, encoding, decoding, requester preparation and online verification. Requester total includes decode, opening, preparation and verification. Native baseline includes generation time for the pinned native model. Network time is an explicit serialization-bit-rate estimate at 10/100/1000 Mbps, not measured network traffic; no TLS, RPC, or authenticated transport is implemented. Reported bytes include the in-process domain header, commitment and encoded trace. Projection keys never appear in the wire. Native comparison remains an offline quality control, not part of verification.

## Tests and backend full-shape fixture

Run:

    python -m unittest discover -s tests -p test_nanojev_qwen_private_verification.py
    python -m unittest discover -s tests -p test_nanojev_qwen_optimized_verification.py

The original control and new tests, including native kernel when explicitly supplied, compare exact accumulator bytes, generated token sequence, field preparation, direct-operation frames, codec round trip and bounded decoding. The simple `--engine fixture` requires no model snapshot. The explicitly selected `--engine shape-fixture` builds a full 28-layer synthetic model with the Qwen3-0.6B dimensions and entire 151936 x 1024 output head; it needs several GB of RAM and is *not actual Qwen evidence*. Neither fixture can be selected as an automatic native fallback.

Admission gate: actual pinned-model acceptance, exact native greedy quality comparisons across multiple inputs and lengths, measured requester/worker cost including transmission, and separate protocol/security review. A small fixture passing does not admit the implementation to production.

## Backend measurement (full geometry, synthetic weights)

One 24-input-token / 12-output-token run; 28 layers, 1024 hidden width, 16 query heads, 8 KV heads, 151,936 vocabulary. All three optimized variants used direct attention and shuffle/Zstd and returned identical generated tokens and identical canonical reduced trace SHA-256.

| Backend path | Worker incl. encoding | Requester total | Wire |
|---|---:|---:|---:|
| Original NJLV10A | 18.72 s | 8.32 s | 73.18 MB |
| Split portable | 32.40 s | 5.08 s | 46.99 MB |
| Cached FP64 portable | 9.42 s | 4.87 s | 46.99 MB |
| Linux AVX2/OpenMP | 3.90 s | 4.02 s | 46.99 MB |

Cached FP64 required an additional 4,767,875,072 bytes (4.44 GiB), with a one-time 37.09 s preparation measurement on this host; only worth considering across requests if RAM and amortization justify it. Split was slower than the original worker; it is optional, not the default. Native and split measurements preceded the additive cache mode; cache-mode measurement ran on the final Python implementation. Peak RAM and Windows DLL compatibility were not measured. None of these fixture timings is a native Qwen or Windows benchmark result. The full geometry confirms computational scaling, not legibility or security qualification.
