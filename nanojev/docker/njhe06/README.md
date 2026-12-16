# NJHE06 — SC26A is the homomorphic inference target

Operator selection: use the real head reached by `tools.nanojev_sc26a_execution_smoke` rather than an invented or trained substitute. This is a research target change, not a strategic faculty admission or a production cutover. Preserve the NJHE05E11C1/C2 attention work and deferred E11A/E11B KV-cache and stage-major scheduling designs.

## Exact target

SC26A `select` uses SC25B `Sampler`, which invokes the SC25A `load_reader` and SC24 `Native` implementation. The model is Qwen/Qwen3-0.6B, revision c1899de289a04d12100db370d81485cdf75e47ca, frozen FP32, tokenizer signature c25e44064ae1657c3bcc2e4b0b4b0b2205dfb8b5af8160ad77ce2cfc34d9d462. It uses the original chat template with thinking disabled and the literal `Choice:` prefix. The A/B token IDs are derived using the actual tokenizer and checked for the single-token boundary. There is no new head checkpoint. The output is the native last-token vocabulary projection, and its diagnostic choice probability mass is `exp(logsumexp(A,B)-logsumexp(all vocabulary logits))`, not a two-label softmax. `prepare()` derives the original donor residual direction; the signed 0/1/-1 intervention is at the last token after decoder block 13 (zero-based), strength 0.10, not an output-logit bias. The rest of the backbone, final RMSNorm and vocabulary weights are unchanged. Record whether the output and input embeddings are tied at runtime rather than assuming it.

SC26A's phase/short/long prompt channels, five W values, two orderings and three signed arms form a 90-call battery per pair. Gains/calibration and legal decision selection are downstream of the model. A same-prompt prefix through the intervention boundary is a potential future cache target, not a demonstrated encrypted cache. Do not replace these semantics with a learned two-logit classifier or claim the original diagnostic mass from only the selected logits.

## First bounded experiment

1. Generate a mathematical-only one-round scout using the existing planner and native game, with the SC26A family/conditional frontier, top supported challenger, context projection and prompt builder. Collect one strategic and one execution context on the mathematical path. No simulated neural override, no change to game law or outcome claim. Alternatively provide exactly one saved SC26A `contexts/*.json` receipt per stage; regenerate all prompt channels and scales to verify the receipt. Use the phase channel at W=100 and both orders. This is a narrow smoke, not the complete 90-call battery.
2. Run the exact native SC26A reader on full, untruncated prompts. Invoke the original two donor forwards. For each of the two contexts, capture the actual last-token `lm_head` input after final RMSNorm for each signed arm and ordering. Select the two actual vocabulary weight rows per prompt; verify the independent FP64 dot product against native A/B logits within .001. Preserve full-vocabulary diagnostic mass, intervention provenance, prompt/token identity, selected context, sequence length, and fixture digest. Time the matched native selected-row projection separately from full-forward timing. Native capture is a separate subprocess so the GPU is released before Cerium starts.
3. Pack six distinct readouts into six of the eight existing SIMD lanes; duplicate the first two in lanes 6/7. Repeat the 1024-feature period four times. For A and B, multiply the ciphertext by the corresponding lane-specific public vocabulary rows at the dropped prime's scale. Reduce over 1024 features using ten high-scale rotations and additions, then rescale once. This uses the existing E05D lifted rotation contract, and predicts no bootstraps. The two logits emerge as separate ciphertexts; decrypt only after both are complete. The fixture represents six readouts of two option orders/three interventions, not six independent end-user requests.
4. Both contexts must pass twice in fresh isolated Docker work volumes using fresh keys. Check every real/complex slot within .001 of the original native reference, A/B margin error <=.002 and sign agreement for margins outside the .002 near-tie band. Report near ties, not automatic decision equivalence. Reject any bootstrap, incomplete graph, intermediate decryption, identity mismatch, or missing final telemetry. Preserve logs and original fixture inputs. Match timing only to the native six-readout selected-row operation. No full-model percentage claims.

## Run

From `nanojev` using the existing NanoJev environment (the same Python used for SC26A):

```powershell
docker\njhe06\run.ps1 -Python $py
```

If Python is already the active correct environment, omit `-Python $py`. To establish the native contract without Docker, add `-NativeOnly`. To use two actual SC26A context receipts instead of a native mathematical scout, supply `-Contexts @('path-to-strategic-context.json','path-to-execution-context.json')`. Missing native law, checkpoint, tokenizer, source identity or supported comparison is a blocker; no fallback or synthetic replacement. The source manifest binds the inspected SC26A/SC25/SC24 and existing Cerium integration files (LF-normalized source bytes to tolerate CRLF). Apply the supplied SC26A patch first if not already installed. No external model download. GPU configuration and qualified Cerium image/volume discovery reuse NJHE05. No Docker rebuild, no new dependency, no production changes.

`PASS_NATIVE_SC26A_HEAD` verifies native capture only. `PASS_SC26A_ENCRYPTED_SELECTED_LOGITS` verifies isolated vocabulary-row evaluation only. Reports under `runtime/reports/nanojev-he/NJHE06/head-*/report.json`. Native fixtures and the research worker share a local process boundary and accessible plaintext fixture mount, as in earlier HE tests; this is not a deployed privacy/security proof. Security audit remains outstanding.

## Remaining continuous path

Actual prompt length is captured rather than truncating to the NJHE05 four-token test. The 28-layer encrypted backbone must support this length (including attention, masks and RoPE), exact mid-block signed intervention, final RMSNorm and native vocabulary projection. The donor vector is frozen per original native preparation, not fit by this project. The signed add must be tested on a carried encrypted residual at the correct last-token site. The native full-vocabulary mass is retained in the manifest but has no encrypted counterpart in the two-row experiment: qualify the full vocabulary partition/logsumexp or an explicitly authorized equivalent diagnostic before claiming SC26A reader parity. Then compare paired five-scale and three-channel batteries, downstream calibration and near-tie action agreement against original SC26A. Do not restart game policy qualification from a head-only smoke. Do not replace the E11 attention optimization or declare full-backbone completion.

## Local verification

32 focused tests passed in the supplied snapshot over the new slot/receipt/identity gates and original SC26A/SC25 regressions. These use the existing archived test fixture and mock gameplay/reader where the original tests do so. No pinned live model or Cerium GPU execution was performed here.

## NJHE06A continuation

Use [NJHE06A](../njhe06a/README.md) for the full paired selected-logit battery and actual downstream fixed-gain SC25B decision replay. [NJHE07A](../njhe07a/README.md) profiles bootstrap execution separately. No change to the pinned SC26A reader or previous research scope.
