# NJ_VERI10B — local model verification and direct checkpoint replay

## Purpose and boundary

This is a new **standalone research smoke**, not a new Worker/Monitor policy.
It runs the local pinned Qwen4 GGUF, in the existing Windows in-process
PythonModel runtime, and independently evaluates a known greedy completion.
No Ollama HTTP endpoint, downloads, production workers, model edits, or
settlement actions are involved. A sampled completion is not governed by
this greedy contract. A correct token sequence does not prove a worker
historically performed particular computations.

NJ_VERI10 measured 128/128 sequential agreement, 123/128 ordinary batched
agreement, and exact native restoration at five boundaries. Its optional
optimized backend was absent. NJ_VERI10B installs an actual parallel
checkpoint-replay control instead of another empty backend interface.
It also tests the suspicious Python serialization cost: the previous
PythonModel.save_state_ram converts a ctypes array slice to a Python list
and then to bytes. NJ_VERI10B keeps the ctypes buffer itself alive from
native get to native set; it measures legacy and direct capture separately.
Whether this reduces latency on the target runtime is an empirical question.

**Not implemented:** connected arithmetic-preserving batched full-model
preparation (axis2 ordinary projections, grouped expert projections, recurrent
and convolution replay, residual recombination, attention, vocabulary output).
The supplied project exports contain the Python model wrapper but not the
pinned native model graph implementation. The earlier component experiments
qualify representative operations, not their full composition. No speculative
ctypes graph ABI or unqualified replacement native DLL is shipped. This smoke
does not assert that the native rs_replay path is exposed, nor invoke a guessed
replay interface. It does test the binding-exposed memory sequence removal API
on an interior position after batch preparation; acceptance alone is not proof
of a restored recurrent state. The native optimized graph gate remains false.

## Run

From main_computer root, active Python environment:

    python -m unittest discover -s tests -p test_nj_veri10_smoke.py -v

Fixture tests validate the harness, not the model. Explicit live run:

    python -u -m tools.nj_veri10_smoke --live

Default: pinned GGUF in Ollama store (OLLAMA_MODELS or home), SHA256 verified,
one model load, one GPU layer, 512 context, 128 completion tokens, two native
heads, eight tokens per chunk, two repeats, 256 MiB retained checkpoint
capacity limit, 1800-second child deadline. No external dependencies beyond the
existing native runtime and NumPy. For a shorter first live run:

    python -u -m tools.nj_veri10_smoke --live --tokens 16

For four heads, increase the checkpoint budget if necessary:

    python -u -m tools.nj_veri10_smoke --live --heads 4 --checkpoint-mib 320

The head contexts borrow the same loaded model using the binding's public
context factory, resident parameter structure, and per-context memory handle.
If this ABI isn't exposed, the smoke is BLOCKED; no ABI guessing or silent
fallback. Context allocation and native CPU/GPU placement still require live
qualification. A crash or timeout in the native child produces a partial report.
The parent does not download or provision anything.

## Acceptance and measurements

1. Pin model SHA256, architecture and runtime identity; generate greedy token
   sequence. Repeat warm greedy generation and forced sequential replay; require
   exact float32 words and same token IDs.
2. Test ordinary known-completion batching at all requested packet lengths.
   Compare all vocabulary rows including the final unused next-token row.
   Expected mismatch is a negative control, not the optimized detector verdict.
3. Compare legacy serialization with direct native-buffer capture; verify
   same-context resume. Byte identity is reported separately (native serialization
   may have metadata differences).
4. Allocate independent native contexts borrowing model weights. Restore
   direct checkpoints in independent contexts at four boundaries, including
   an alternate token branch. Check every vocabulary word against a fresh
   sequential reference. No worker-provided state is used.
5. Replay each packet using fixed-size chunks. Preparation is **serial
   single-token inference**, capturing a locally computed start checkpoint per
   chunk. Each wave restores and evaluates chunks concurrently in distinct
   contexts, then checks adjacent prepared boundaries. It covers all claimed
   positions and the final prediction. It is not cheap batched preparation.
   Report preparation, snapshot, restore/decode wave time, wall time,
   overlapping host decode intervals and retained checkpoint capacity.
6. Compare one head and multiple heads, repeat warm timings; include all
   preparation and replay time. Allocation and initial model loading are
   reported separately. Host timing overlap is not a GPU kernel overlap proof.
7. Substitute a distinct locally chosen token at first, central and last
   position. Independently replay each altered sequence, compare its entire
   logits trajectory with a *separate altered-prefix oracle*, and require the
   changed position to be rejected.
8. Probe native memory rollback after full batched preparation, if the binding
   exposes llama_memory_seq_rm. Test alternate-token continuation against both
   a fresh batched-prefix and sequential-prefix oracle. Unsupported removal,
   wrong position, or divergent logits are reported as unqualified. The probe
   does not change the optimized graph gate.
9. Report warm greedy and forced-serial cost ratios, one-head/multi-head
   speedup and process peak resident/working-set bytes. GPU peak allocation
   is explicitly unmeasured. The checkpoint budget does not cap model or
   context workspace allocations. Overall optimized native graph remains
   UNQUALIFIED, even if serial preparation happens to be fast.

Output: runtime/reports/ring3-verification/NJ_VERI10B/run-*/report.json.
Progress on stderr and final compact JSON on stdout. Exit 1 = measured control
failure; exit 2 = unavailable/incomplete optimization or runtime blocker.
The implemented controls can all pass while the full detector is BLOCKED.
There is intentionally no overall PASS for this version. No report is a
production trust or historical execution certification.

## Remaining work / Muse handoff

Native source revision previously identified: 22089e2be17c78565b3a63f3d3a2285ff008f83e.
NJ_VERI07B proved native CPU recurrence snapshots match the captured reference;
CUDA did not match that CPU reference. NJ_VERI08A and 09A3C qualified axis2
projection and connected layer-zero HC mixer respectively. NJ_VERI09B1 mapped
the 63-node recurrent attention subgraph, not its connected execution.
NJ_VERI10 verified conventional full-state restoration, not efficient creation
of all intermediate states. The current patch tests a concrete lower-overhead
state capture and independent parallel head baseline; it is not the missing
native arithmetic-preserving full graph.

Next native work: qualify connected recurrent/convolution attention with
locally produced operands, then residual/attention/output graph composition
with actual model backend placement and exact per-token vocabulary rows.
Establish supported intermediate replay and state lifetime, then replace
serial preparation with that graph and benchmark the same complete acceptance
controls (plus peak GPU memory and multiple prompt/model/hardware profiles).
Do not accept partial component parity, ordinary batch approximations, or
sequential prep without its cost as optimized detector proof.

Local verification of this patch: 13 isolated unittest fixture tests passed
(test_nj_veri10_smoke.py), including the full synthetic harness and rollback
negative controls. Real NativeHead context allocation, native state buffers,
backend placement and economic measurements remain untested on target hardware.
