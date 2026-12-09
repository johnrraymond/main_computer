# NJHE05 — Native versus encrypted full-backbone comparison

This experiment attempts the exact pinned Qwen3-0.6B contextual backbone (28 original decoder blocks and final norm, four tokens, 365 IR nodes). Token embeddings remain requester-side. No language-model vocabulary head or generation is measured. The objective is quantitative comparison, not a production cryptography integration.

## Run

From the activated NanoJev environment with CUDA-capable PyTorch and Transformers:

```powershell
docker\njhe05\run.ps1
```

The runner finds the accepted NJHE03 polynomial plan and the NJHE04I qualified Cerium image/volume. It checks the pinned source commit, model revision, topology and weight hashes. It reuses the local Hugging Face checkpoint or the existing NJHE03 cache, with no download. Optional `-Qualification`, `-Plan`, `-Checkpoint` select exact paths; `-Checkpoint` must be a pinned snapshot directory. `-BatchMax 8 -NativeMax 32 -StageSeconds 1800 -TrialSeconds 7200 -ReserveGiB 12 -Memory 18g -BuildThreads 2` are defaults. Guards are limits, not inferred hardware saturation.

1. Native: FP32 on the RTX 3060, both actual public prompt fixtures, synchronized repeated inference, batch sweep; original checkpoint dtype is additionally benchmarked if supported and numerically acceptable. Native CUDA-event node timings are separate from end-to-end measurements.
2. Live ciphertext handoff diagnostic: two compiled Cerium circuits, with a called upstream bootstrap, ciphertext-only transition and a final numerical comparison. This is not model acceptance.
3. Full encrypted attempt: reuse the entire accepted mathematical IR and its public calibration, compile each logical node into Cerium DSL/CUDA, encode actual pretrained public weights, use an eight-lane independent-request packing, and carry opaque ciphertext outputs across every stage. There is no intermediate decrypt/re-encrypt or plaintext numerical execution fallback. The final contextual output alone is decoded and checked against the matched native fixture.
4. Increase batch sizes one at a time and stop at the first failure or explicit packing/configuration/native ceiling. Confirm the last successful batch twice with alternate fixture ordering. Do not describe a time limit or eight-lane ceiling as memory saturation.

The full comparison is emitted only for a 365-node run passing the worst-token relative-L2 <= 0.05 and cosine >= 0.995 gates and confirmation. Failed or timed-out runs preserve partial execution evidence, including comparable single-node timings when available; these are NOT full-model extrapolations. Storage distinguishes cumulative generated libraries/metadata, encoded plaintexts and keys, versus peak stage-resident runtime bytes; the staged runner does not construct a single persistent compiled model. GPU device-used measurements are sampled and may include other processes. RAM readings are reported separately, not conflated with native Torch allocator measurements. Compilation, public encoding/key generation, worker loading, requester encryption, worker evaluation and final decryption are individually timed. Cold wall time includes preflight; steady evaluation excludes setup. There is no response wire-size estimate without a real serialization measurement.

The live adapter is experimental. It uses Cerium's upstream callable bootstrap via its DSL argument/output interface and attempts to transfer actual runtime ciphertext objects between independently compiled node programs. The handoff diagnostic must pass before the real model starts. The bootstrap scaling divisor (64, public fixed constant, configurable with `-RefreshDivisor`) and nominal/actual CKKS scale corrections are research choices, not security or numerical certification. The requester and worker roles are co-located in a local fixture process; a separated worker that cannot access the secret key is not yet established. Cerium remains a research prototype. No private data should be used in this harness.

Outputs: `runtime/reports/nanojev-he/NJHE05/compare-*/report.json`, `native.json`, `trial-*/trial.json`, `trial-*/handoff.json` and logs. Only newly allocated, named NJHE05 scratch and disposable Docker volumes are cleaned; the previously qualified image and volume, existing models and production files remain untouched. Docker Desktop's backing VHD may not physically shrink after volume removal.
