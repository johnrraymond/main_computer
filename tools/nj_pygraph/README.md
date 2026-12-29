# NJ_PYGRAPH04 – Python-controlled detector research

All files are additive research tools. No Worker App, Ollama installation, DLL,
model, backend registration code, or production scoring code is replaced by
this patch. It invokes the installed PythonModel and ggml DLLs in isolated
diagnostic processes. No compiler is invoked.

## Use

From the repository root, in the existing virtual environment:

```powershell
python -m unittest discover -s tests -p test_nj_pygraph04.py -v
python -u -m tools.nj_pygraph_smoke --block --count 2
Write-Host "EXIT CODE: $LASTEXITCODE"
```

The block case first captures sequential reference outputs from the installed
GPU1 profile. It uses a bounded single-token prompt plus greedy tokens,
replays the same input IDs from a cleared recurrent memory, and compares the
Python-built layer-zero axis-2 graph with the actual model's boundaries.

The candidate obtains quantized weights from a read-only GGUF mapping,
including only the embedding rows actually needed, uses the pinned layer-zero
operation profile, constructs hyperconnection input directly from those token
IDs, and starts from zero state/history. The reference's residual, initial
state, expert choices and logits are not inputs to the candidate. This is
still a component experiment; the diagnostic and candidate run in the same
child process. It compares all retained outputs, final convolution history,
final recurrent state, mutation locality, restoration and repeated fast-path
outputs. The pre-existing direct norm-transfer observation gate is preserved;
a block arithmetic pass can coexist with formal qualification BLOCKED.
The prior captured-boundary case remains runnable:
`python -u -m tools.nj_pygraph_smoke --captured-control --count 2`.

The reusable graph classes support explicit recurrent-layer weight selection,
with an explicitly supplied arithmetic/placement profile. The pinned profile
is qualified evidence only for layer zero; later layers are not certified.

## Full-model control

```powershell
python -u -m tools.nj_pygraph_smoke --full-model --count 32 --gpu-layers 0
Write-Host "EXIT CODE: $LASTEXITCODE"
```

This is a **real model benchmark of the installed sequential and ordinary
batched Python paths**, not a completed Python axis-2 full graph. It uses the
same pinned Qwen4 model SHA-256 and generation settings as the earlier
qualification, and authoritative prompt IDs from the requester (the exact
earlier logged prompt; optional `--prompt-ids` JSON file). Each worker,
serial oracle, and ordinary-batch candidate is a different process, loaded
one at a time. The worker exits before the verifier runs. Only prompt and
completion IDs enter requesters. The controller retains private logit hashes,
commits the completion before mutations, and compares all diagnostic and
score verdicts on honest and three corruptions. SCORE reads synchronized
logit arrays in place, rather than copying whole rows or constructing
softmax distributions. The serial arm also reports honest verification cost
without pretending serial work is parallel verification.

The full-model status is PASS only if every diagnostic row is bit-exact
versus the independent sequential oracle, both scoring paths agree with
oracle predictions, all mutations are rejected at the first corrupt token,
warm honest results repeat, the batched path actually decodes more than one
token per call, and warm verification is faster than generation. Ordinary
batching is expected to be BLOCKED on the previously tested profile; a fast
but incorrect arm does not qualify. There is **no fallback to tolerances**.

Timing is warm request wall time, including reset, prefill, synchronized
scoring and IPC. Model SHA check and process startup are separately recorded;
cold and sustained system economics (Bastion/market/network) are not inferred.
Peak process working set is not GPU VRAM. Full-model stderr is capped and
drained. A bounded request watchdog kills an unresponsive peer. No tensor
snapshots are written. Report directory:
`runtime/reports/ring3-verification/NJ_PYGRAPH04/`.

Use count 32 first. The full-model harness caps count at 512 and loads the
model three times serially. A full file hash is deliberately performed once
for model identity. The component case checks the GGUF/runtime weight
contract but does not hash the entire model again.

## Remaining engineering

The connected whole-model Python axis-2 path is not implemented by this
patch: PLE, QSA/indexer pooling/selection, causal attention/KV cache,
connecting the recurrent and non-recurrent blocks across the full trunk,
and the final head/vocabulary projection still need implementation and
qualification. The earlier native mode-1 CPU0 result remains separate
evidence (512-token ratio 0.6447); neither the old component result nor
ordinary-batch timing can be relabeled as the optimized Python detector
economics.

The local portable tests exercise token alignment, teacher-forced scoring,
mutation and exactness gates, no-serial-fallback gating, GGUF read-only
reshape, graph factory initialization without DLLs, and process protocol.
They do not execute the pinned Windows GGML or the Qwen4 model.

## NJ_PYGRAPH05 layers 0-3

`python -u -m tools.nj_pygraph_smoke --layers03` runs capture-driven
profile discovery: recurrent layers 0-2 parameterized by index with GGUF
weight resolution and independent state, layer-3 conventional attention
contract enumerated from blk.3 weights. Missing RoPE/head/indexer/KV/
placement contract fields fail closed as BLOCKED naming each field; no
guessed defaults, no serial fallback, norm-transfer gate preserved.
Supply a capture-derived contract JSON via NJ_LAYER3_CONTRACT to proceed
to connected arithmetic qualification.

## NJ_PYGRAPH05A audit corrections
RoPE aliasing fixed with copies + nonzero independent regression. Discovery,
contract validation, arithmetic, economics, formal qualification are separate
statuses; discovery/contract presence never yields arithmetic PASS or exit 0.
Layers 0-2 live GGML wiring and layer-3 capture remain BLOCKED naming exact
missing wiring (reusable cb_eval capture-context API; per-layer worker
boundaries); `--layer3-capture` fails closed before loading any model.

## NJ_PYGRAPH05B capture API

`tools/nj_pygraph/capture_api.py` extracts block_smoke's script-local
cb_eval patching: diagnostic context creation injects the callback by
temporarily wrapping llama_cpp context constructors, removed immediately
after construction; PythonModel configuration is unchanged. Ask
callbacks read header metadata only; tensor data is copied only at
producer time for named boundaries. Captured intermediates are oracle
boundaries, never candidate inputs.

- `--layer3-capture`: live layer-3 metadata capture (discovery only,
  exit 2; arithmetic/formal BLOCKED).
- `--layers02 --count 2`: live layers 0-2 candidate graphs, serial and
  axis-2, bit-exact vs captured `l_last-{0,1,2}` boundaries, mutation
  locality, setup separated from warm economics; formal BLOCKED on
  norm-transfer gate.

## NJ_PYGRAPH05C layer-1 PLE

Live 05B result: layer0 exact, first divergence layer1 (six extra
`blk.1.ple_*` weights). `--ple-capture --count 2` records ordered
full-graph metadata (ask = header only), copies F32 data at producer
time only for PLE-tainted tensors plus `l_last-0/1` boundaries, and
emits `runtime/reports/ring3-verification/NJ_PYGRAPH05C/ple-contract.json`:
ordered ops/params/shapes/strides/types/placement, weight identities,
region inputs, outputs and their consumers, and undecidable fields
(insertion point, combine, input/state semantics, axis-2 layout).
Discovery only, exit 2. After audit validation of those fields, supply
the contract via `NJ_PLE_CONTRACT` and rerun `--layers02 --count 2`:
`PleGraph` replays the contract with installed GGML ops per token at
the validated insertion point; captured intermediates are never inputs;
mutation/restoration and setup-vs-warm separation preserved; formal
BLOCKED on norm transfer.

## NJ_PYGRAPH05D PLE validation

Live PLE capture (ops 0-32) validated: post-block residual ADD,
query = RMS_NORM(layer-1 block output) with epsilon from captured
producer params, conv state = 9 previous history rows + current
(10-window), ple_embd = token_embd row verified against oracle
boundary in layers02, per-token replay (axis-2 PLE not claimed).
CONV_2D_DW and SQRT replay added. Rerun --ple-capture first (05D
records producer params), then --layers02 auto-loads the contract.

## NJ_PYGRAPH05F replay shape pre-validation

Live 05E crash `GGML_ASSERT(ggml_can_repeat)` during PLE graph
construction: template `ggml_reshape` asserts repeat-compatibility
in the installed fork, aborting on captured `[8192,1] -> [2048,4]`.
Replay now uses explicit `ggml_reshape_4d`/`ggml_repeat_4d` dims
(REPEAT value `[2048,1] -> [2048,4]`), validates every op's shapes
in Python before any native call (repeat/mul_mat/elementwise/
reshape/concat/permute incompatibilities fail closed named), and
reshapes `ple_norm_*` weight views `[8192,1] -> [2048,4]` for the
elementwise multiplies that consume them.
