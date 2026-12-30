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

## NJ_PYGRAPH05G ple_embd derivation

Live 05F falsified ple_embd = token_embd row (FIRST DIVERGENCE
ple_embd token0, PLE otherwise wired). `--ple-capture` now traces the
ple_embd producer chain backward through ordered records until every
leaf is a GGUF weight or the token-ID input, prints PLE_EMBD OP lines
plus GGUF embd/ple weight names, and embeds the derivation contract
in ple-contract.json. A leaf that is neither fails closed named
(captured intermediates are not candidate inputs). `--layers02`
requires the derivation, replays it per token from token IDs + GGUF
only (GET_ROWS embedding weights row-gathered: only the token's row
packed, ids input [0]), verifies ple_embd exact against the oracle
boundary before the chain, and feeds derived rows (including mutated
token) into PLE. Rerun --ple-capture first, then --layers02.

NJ_PYGRAPH05H: BOUNDARY lines carry divergence diagnostics
(different_words, first_different_index, expected_value, actual_value,
maximum_absolute_error as max_abs_error, relative_error); shape
mismatch is reported in the same payload instead of raising bare.

NJ_PYGRAPH05I: live ple-capture derivation BLOCKED on leaf 'leaf_1'
producer none, with per_layer_token_embd.weight in GGUF. Graph input
leaves are never computed, so cb_eval records no producer for them;
ggml auto-names unnamed leaves leaf_N. Capture now records source
header metadata (type/shape/strides/view_offs, no data) and each
record's view_offs (backend TensorHeader extended with view_src/
view_offs). Trace classifies a no-producer leaf consumed as GET_ROWS
source 1 with integer type (or unnamed leaf_N) as the token-ID input;
float leaves and other consumers stay BLOCKED as captured
intermediates. VIEW replay uses the captured view offset (per-layer
slice into the gathered per_layer_token_embd row) instead of 0, and
the derivation annotates layer_slice_views from shapes/offsets.
Arithmetic still decided by ple_embd boundary comparison in layers02.

NJ_PYGRAPH05J: GET_ROWS row-gather packs the full captured row
(per_layer_token_embd [128,16] for one token, 16 consecutive weight
rows), preserving captured output shape; validator derives dim1
from packed weight dims x id count. Under-packed rows fail named.

NJ_PYGRAPH05K: live 05J ple_embd derivation divergent 2046/2048 words
(consecutive rows token*16 falsified). `--ple-capture` prints GGUF
dims/type/strides of derivation weights, captures oracle ple_embd,
and discriminates candidate row layouts (consecutive, layer-major
strided i*vocab+token, repeated, token+i*16, reversed, single
2048-wide row when dims say so; each with/without transposed-block
interpretation) through actual GGML derivation replay. Exact layout
recorded in contract row_layout; none exact fails closed named with
per-candidate diagnostics. `--layers02` requires the recorded exact
layout and uses it; it never guesses. Rerun --ple-capture, then
--layers02 (separate command blocks; output needed from both).

NJ_PYGRAPH05L: ple-capture records bounded GET_ROWS index-leaf ids (oracle evidence), prints ids vs tokens, discriminates affine/hash index formulas, records exact formula or fails closed with ids printed.

NJ_PYGRAPH05M: PLE index capture targeted to GET_ROWS src1 where src0 is per_layer_token_embd.weight; unrelated integer tensors ignored; exactly 16 indices; empty vs oversized distinct.

NJ_PYGRAPH05N: live PLE ids are bucketed i*10000224+offset, offsets
pseudo-random per (token,i); no affine/hash formula from 05L fits.
`--ple-capture` now requires count>=8 (default 8), prints bucket
offsets and same-token context-dependence, and discriminates a
broadened hash search (splitmix/murmur/wang/fnv/xxhash-avalanche/
xxh64 seed=i and seed=const*i; seed modes token, token^i, token^const*i,
token+const*i, token*const+i, token^const+i plus prior modes; moduli
10000224, 10000000, total rows; reductions mod, hi32/hi64 scaling,
lo32/hi32 mod; bucket offset_per_i). Exact formula only, recorded
only if it matches every captured token and replays exact vs oracle.
Run capture --count 8, then --layers02 (separate blocks).

NJ_PYGRAPH05O: live 05N token 271 pos2 vs pos5 different PLE ids:
index is context-dependent (ngram hash into 16 buckets of 10000224).
`--ple-capture` now also teacher-forces forced probe sequences
(single/pairs/triples/repeats/varied predecessors, reset between
sequences, targeted index capture only, records unpolluted), prints
ids per position, discriminates window length by suffix consistency
and hash formula over token tuples (polynomial rolling, FNV over ids,
splitmix/murmur combine, xxh64 over id bytes; padding variants;
bucket modulus/offset). Exact formula only: must match every probe
and greedy position, then replay exact vs oracle ple_embd before
recording as row_layout index_formula. Probe observations persist in
contract derivation ple_ngram_probe even when blocked. layers02
derivation replay is history-aware (token_history incl. current);
also fixes layers02 count guard (2/8/16). Run capture --count 8,
then --layers02 --count 2 (separate blocks).

NJ_PYGRAPH05P: probe data splits ids0-7 bigram (prev,curr) and ids8-15 trigram (prev2,prev,curr); discrimination per group with correct window, per-head seed i or i-8, broadened multiplicative/weighted families plus splitmix/murmur/xxh/FNV; split spec recorded only if both groups exact over all probe+greedy positions, then oracle replay decides layout.

NJ_PYGRAPH05Q: both ngram groups still no formula (05P). WeightMap now
parses GGUF metadata KV (bounded: scalars whole, strings truncated,
large arrays summarized); --ple-capture dumps all keys/values, prints
ple/ngram/hash/seed/prime/table/bucket/engram/per_layer highlights,
persists gguf_metadata/highlights/constants in contract, and feeds
highlighted numeric constants (cap 8) into discrimination as extra
primes/poly bases/consts/moduli. Candidate search adds token+1 ids
and vocab_plus1 padding (vocab_minus1/one in window discrimination).
Bounds: metadata-constant specs keep default offset/padding/mod
reduction; single-window fallback skipped for rows16 (split windows
proven). Exact only, oracle replay still decides layout.

NJ_PYGRAPH05R: fix NameError extra_consts in run_ple_capture (05Q
metadata dump had landed in run_layers02). Dump extracted to
_dump_gguf_metadata(wm) returning (highlights, extra_consts), called
in run_ple_capture before discrimination; regression test exercises
run_ple_capture end to end with fakes.

NJ_PYGRAPH05S: exact PLE metadata hash. GGUF qwen4exp.ple.* gives
head_offsets/head_vocab_sizes (prime vocab per head, cumulative
offsets), layer_multipliers[3], ngram_size=3, heads_per_ngram=8.
Solved offline against live probe data and discriminated exact in
capture before generic families: pad token = ple.eos_token_id
248044; hash = XOR over window of token * layer_multipliers[distance
from current] (current x mult[0], prev x mult[1], prev2 x mult[2]);
heads 0-7 window2 (bigram), heads 8-15 window3 (trigram);
id_i = head_offsets[i] + hash % head_vocab_sizes[i]. Recorded as
ple_metadata formula only if exact over every probe+greedy position;
oracle ple_embd replay still decides layout. Probe terminal output
is summary only (full ids persist in contract); metadata terminal
dump is highlights only.

NJ_PYGRAPH05W: conventional layer 3 serial graph (conventional.py),
twiddle-proven count2 bit-exact before patching. HC prefix, indexer
pooling, Q/K/V RoPE with Q/gate interleaved per head (head stride 512
elements), indexer-q RoPE, lightning indexer, manual CUSTOM
selection (completed pooled blocks identity in first half, current
tail reversed at 256+, else mask=-inf/row=-1; CUSTOM userdata is
libllama .rdata, not callable), compact 256-row KV cache with
ggml_flash_attn_ext_rows (kv_rows = CUSTOM rows; 05X, twiddle-proven
count8 attn_output bit-exact steps 0-7 incl. pooled+tail 4-6 where
gathered-512 flash was inexact), captured op_params override
(scale bits at [0], 10 at [3]), gated output, BlockTail FFN.
`--layers03 --count 2|16`: layers0-2 candidate chain + PLE pre-block
+ serial layer3 vs worker boundaries l_last-0..3, serial and
axis2(layers0-2)+serial3 modes, mutation/restoration, setup vs warm
medians. No axis-2 claim for layer 3. Formal qualification remains
BLOCKED on norm transfer; exit 2.

NJ_PYGRAPH05Y: generalized chain `--layers N --count 16` (N=2..40
trunk blocks; nextn block 40 excluded). Recurrent except every
fourth block conventional (3,7,...,39, serial only, no axis-2
claim), PLE pre-block at layer 1 only, worker boundary l_last-<layer>
compared bit-exact at every layer in serial and axis2-recurrent +
serial-conventional modes, mutation/restoration on the final layer,
setup vs warm medians, report
`runtime/reports/ring3-verification/NJ_PYGRAPH05B/layers<N>.json`.
`--layers02`/`--layers03` are preserved as N=3/N=4 with their
original report names. Layers beyond 3 are unproven until the live
count16 run: recurrent layers reuse the layer-zero profile and
conventional layers reuse the layer-3 graph, with per-layer boundary
comparison as the qualification. Formal qualification remains
BLOCKED on norm transfer; exit 2.

NJ_PYGRAPH05Z: final head on layers40 chain
(`--layers 40 --count 16 --final-head`, head.py). No output_norm:
final HC mixer output_hc_norm/down/up collapses 4x2048 residual
to result_norm (unfused il=-1 form: grouped RMSNorm*gamma, down,
scale 1/4, silu, up gate, sigmoid-gated streams, stream mean;
CUDA), then output.weight (tied token_embd fallback) on CUDA
produces logits. Compared bit-exact per token in both modes vs
captured result_norm/result_output and decode logits;
mutation/restoration on logits; head_median reported separately,
trunk speedup unchanged. Report layers40-head.json.
NJ_PYGRAPH05AA: mixer backend CPU->CUDA only. Twiddle-proven
2026-12-29: exact form on CUDA bit-exact vs result_norm token0
(different_words 0, captured result_norm SCALE on CUDA0); CPU
form inexact (2048 words, max_abs 0.166). Whole-head live
count16 remains qualification; HEAD CAPTURE lines print captured
op/shape/placement/sources for first divergence diagnosis.
Formal qualification remains BLOCKED on norm transfer; exit 2.

NJ_PYGRAPH05AB: chain count 2..256 (was 2/8/16) for --layers /
--layers02 / --layers03, oracle context sized max(256, count+128)
instead of fixed 256, context recorded in result JSON. Upper bound
is the conventional block's manual-CUSTOM/KV range (steps 0..255);
indexer top-k selection beyond the proven small-scale identity
pattern is unproven and the per-layer boundary comparison at the
requested count is the qualification -- first divergence names the
layer/token. Formal qualification remains BLOCKED on norm
transfer; exit 2.
