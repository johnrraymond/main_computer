# NJLV03 — committed sparse full-LLM watermark audit

**Research only; no production admission.** This is a transport and verification
experiment for the NJLV02A native Qwen path, not a new faculty/readout, training,
strategic integration or repeal of AI18 dispositions. No runtime defaults change.
The prior NJLV02A producer source is pinned by SHA-256, and the native loader
retains the exact Qwen3-0.6B snapshot and full 28-layer, 1024-wide backbone,
151936-class head, tokenizer/template and local weight identities. A missing
native dependency/snapshot blocks native execution; there is no fixture fallback.

## Objective

Measure compact actual response evidence, transport, input encoding/reconstruction,
worker commitment and verifier computation. NJLV02 compared two sequential
full-logit replays and transmitted every logit. NJLV03 preserves full native
generation but changes the evidence protocol and reference evaluation:

1. Requester uses the exact NJLV02A signed perturbation (random +/- embedding
   element changes scaled to prompt RMS), either transmitting dense fp32/fp16
   embedding tensors or the token IDs, 32-byte seed and 8-byte amplitude.
   The latter is a deterministic reconstruction, **not confidentiality**.
2. Worker runs normal autoregressive generation with the full vocabulary head.
   Worker partitions every full logit vector into fixed-width fp32 blocks and
   creates a domain-separated SHA-256 binary Merkle tree. Returns all completion
   token IDs, root, dimensions, request ID and request digest. Padding leaves are
   separately domain-separated.
3. Requester first checks/fixes that commitment, then obtains a fresh 32-byte
   OS-random nonce and sends a challenge bound to the complete commitment. The
   public nonce deterministically selects distinct token steps and distinct
   vocabulary blocks for each step. No challenge-dependent computation is
   allowed to revise the committed transcript.
4. Worker returns exact sampled fp32 blocks plus sibling hashes. Requester
   validates expected positions, lengths, bindings, finite values and proofs.
5. Requester independently reconstructs marked and clean inputs. For native
   Qwen, each reference is **one causal teacher-forced backbone call** up to
   the latest sampled token step, followed by the actual complete model output
   head at all selected positions. Earlier emitted IDs are the exact claimed
   history, not a separately generated continuation. The requester checks
   each opened coordinate against the marked reference and the greedy token
   against the complete marked head at each sampled step.
6. Requester extracts the transformed watermark: subtract matched clean logits
   on the opened coordinates, then apply private signed projections. The report
   retains actual and expected fingerprints, null-signature match, raw error,
   and delta RMS. Signatures are diagnostic and are not the security predicate:
   acceptance requires the raw sampled logits and greedy tokens to match,
   along with valid commitment openings and termination. A sparse signature
   is not the NJLV02 full-vocabulary signature. The clean reference is needed
   for differential extraction, not for the raw marked-value comparison.

The CPU fixture is a causal recurrent model with a full 256-class head; its
reference still uses sequential teacher forcing. It tests transport and control
logic, not transformer performance. Only explicit native execution uses the
batched transformer path. GPU/CPU cached-generation and teacher-forced
floating-point accumulation can differ. Report honest numerical mismatches;
do not loosen tolerances based solely on a failed arm. A measured result is
not equivalence on other devices, precisions or model revisions.

## Costs and limitations

Four in-process serialized frames are counted: request, commitment, challenge,
openings. Full-logit comparison is the existing actual full-response frame with
the same request; ordinary token-only comparison includes the ordinary request
and baseline completion. No TCP/TLS, transport authentication or RTT is
implemented. The seed is disclosed in seeded transport, not a secret that
forces the worker to execute the model. The benchmark watermark seeds are
reproducible per prompt and repeat; challenge nonces are fresh after commitment,
including after all diagnostic alternative roots are fixed.

Report per-stage encoding, reconstruction, generation, Merkle construction,
opening and verification, marked/clean reference and extraction timings.
End-to-end compute is a sum of those in-process stages; it excludes model load,
baseline free generation, attack controls, optional full-reference comparison
and network delay. Compare-full measures two independently aligned sequential
replays against the two sampled teacher-forced references. Sampling only reduces
head evaluation positions; causal backbone evaluation still reaches the latest
audited step. Two reference passes may cost more than ordinary generation;
measure rather than assume speedup.

A root binds data, not correct execution. For a single fixed corrupted block,
conditional on the corruption exceeding numerical tolerance, with k of n steps
and b of B vocabulary blocks sampled, its direct detection probability is
(k/n)*(b/B). For Qwen with block size 64, B=2374. Sampling 3 of 12 steps and
2 of 2374 blocks detects a single targeted block with probability about 0.021%.
The same schedule can detect global wrong-input effects with much higher
observed frequency, but this is empirical, not a universal soundness bound.
Changing a claimed token may cause later deviations but still evade a sparse
audit. A worker can perform arbitrary other computation, use the correct model
only to produce a committed matching transcript, or design changes that fit
tolerances. A successful audit is evidence about sampled outputs, not proof
of every operation or actual chain of execution. No authentication, private
prompt protection, hardware attestation, or cryptographic proof is claimed.

Controls: amplitude zero (null); clean input and wrong-seed input teacher-forced
on the same claimed completion; one altered logit at a fixed block committed
before challenge; one altered emitted token, checked on its own claimed history;
altered opening after commitment. All attack variants use the same randomly
sampled positions for paired comparison with honest output. Report accepted
attacks as data, not as a reason to discard a trial. Full step/block coverage
is tested on the fixture but capped at 32 blocks per step by this runner.

## Reproduce

From `nanojev/` in the activated environment:

```powershell
python -m unittest discover -s tests -p test_nanojev_sparse_latent_audit.py -v
python -u -m tools.nanojev_sparse_latent_audit --modes token32_seed dense_fp32 --relative 0 .001 .02 --audit-steps 1 3 12 --attacks --compare-full --repeats 2
```

Use the prior `njlv02-prompts.jsonl` with the installed pinned model:

```powershell
python -u -m tools.nanojev_sparse_latent_audit --engine native --device cpu --prompts-jsonl .\njlv02-prompts.jsonl --max-prompts 1 --max-new-tokens 12 --modes token32_seed --relative 0 .001 --audit-steps 1 3 12 --audit-blocks 2 --attacks --compare-full --include-text
```

For dense transport use `--modes token32_seed dense_fp32 dense_fp16` on the same
prompt; for stronger statistical evidence increase prompts and repeats.
The native run will take longer with attack and full-reference controls.
Report is written incrementally under `runtime/reports/nanojev-latent/NJLV03`.
The final footer names the report; any blocked, failed or honest-reference
mismatch run returns nonzero. No production qualification is implied.
