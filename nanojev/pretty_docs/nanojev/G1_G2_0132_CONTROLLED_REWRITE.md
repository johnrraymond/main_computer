# G1/G2-0132 — Controlled Functional Rewrite

Research only. Uses the pinned 596,049,920-parameter FP32 Qwen backbone and actual 0124 stage-2 fit/development cards; validates 0131 receipts. No production cutover or G3 unlock. The 0125 confirmation battery remains untouched.

## Causal question

0131 achieved 11.39% fitting residual reduction but no fresh exact answers. Is the target insufficiently precise, the optimization budget insufficient, or the selected measurements insufficient to reproduce a known attainable capability? A teacher trained directly against greedy token margins supplies an attainable target. It must gain actual strict answers and preserve measured existing capabilities before inverse reconstruction proceeds. A failed qualification is a blocked reference, not proof of inverse failure.

For a gold token a at a teacher-forced prefix, measure `m = logit(a) - max(logit(other))` and `logp = logit(a) - logsumexp(logits)`. Strict positivity of every gold token margin, including termination where available, supplies a sufficient local greedy-path criterion (assuming identical generation configuration and no other logit processors). Exact free generation is the behavioral gate; teacher-forced scores are not acquisition. The same answer prompt and tokens are checked against 0129. Record 20-token strict generation, 128-token strict generation, explicitly marked final-answer diagnostics, and the first failed gold token position. Marked-answer diagnostics do not count as strict passes.

## Protocol

1. Record original fit/development/fresh behavior, G1 and preservation guards. Fresh is a deterministic 12-card signed-integer diagnostic set; collision check against loaded fit/dev/preservation prompts. It is not a sealed independent author confirmation. Historical development has already been exposed in prior research.
2. Acquisition reference: ordinary full-weight gradient descent toward positive choice/answer margins (targets 1 and 2 respectively), fitting preservation coordinates, guarded line search. Stop on two new fit exact answers (one if only one was wrong initially) or budget. Qualify only if at least one new fit exact answer and no measured baseline losses (including historical dev/G1). Fit-only reference is explicitly distinguished from transfer.
3. Capture actual reference coordinate values, not its weight update. Restore original. The solver receives current model, target values, and current-parent rollback snapshot. Reference weights are never saved or supplied to the acquisition inverse. This is logical dataflow separation within a single process, not a security boundary. No teacher checkpoint is written.
4. Three independent reconstruction arms start at the identical source: coarse (signed choice + log probability + preservation), precise (signed choice + gold-vs-best competitor margin + preservation), calibrated (precise + moment/Gram poles). All targets are observed reference values; compare residuals using the same family scales except calibrated poles. Pole multipliers normalize source-to-target family displacement with floor .001 and cap 1000. They are soft weights, not hard pole constraints; influence depends on actual Jacobian geometry. This experiment is about attainable target sufficiency, not certifying a pole tolerance. Each arm uses its own Krylov basis, so this is an end-to-end comparison, not a pure coordinate ablation with identical subspaces.
5. Matrix-free exact CUDA JVP/VJP, K=JJ^T; 0131 weight-space Gram whitening and reduced trust solve, followed by independent Jd verification and nonlinear line search. Every parameter eligible; accepted steps must reduce objective and satisfy measured guard and actual radius. Preserve acquired fit answers between steps. No fresh/development feedback in student optimization. Four steps/arm and four products/step by default (48 kernel products plus independent JVP/VJP and teacher work). Actual teacher and student budgets may be insufficient; failure does not prove impossibility. All student endpoints and hashes locked before scoring them. Student checkpoint total about 7.15 GB, no teacher checkpoint. Original restored exactly.
6. Score reference gains by exact identity, all teacher-witnessed fit gains recovered, all witnessed diagnostic gains recovered and no measured original loss. A pass on newly authored fresh prompts is distinguished from historical diagnostic-only pass. No generalization claim if reference had no held-out gain. Any newly correct response already present as a marked answer in baseline long generation may be format/termination acquisition rather than mathematical reasoning acquisition.

## Controlled recovery alternative

`--task recovery`: deliberately reverse positive signed choice coordinates while preserving other measured capabilities, stop when at least one existing fitting choice is lost. Use original measurements (not original parameter delta) to reconstruct from the disturbed source. Recovery pass requires restored fitting and held-out lost identities plus preservation. This proves only restoration of measured behaviors, not acquisition of new mathematical abilities. Controller keeps original CPU snapshot only for experiment cleanup; solver receives disturbed parent, target coordinates, and guarded current-parent snapshots. No claim of process-level isolation.

## Commands (nanojev working directory)

```powershell
& $py -u -m tools.nanojev_gamer_v1_controlled_rewrite_0132 audit
& $py -u -m tools.nanojev_gamer_v1_controlled_rewrite_0132 selftest --device cuda
& $py -u -m tools.nanojev_gamer_v1_controlled_rewrite_0132 run --device cuda
& $py -u -m tools.nanojev_gamer_v1_controlled_rewrite_0132 run --device cuda --task recovery
```

Reports and checkpoints under `../runtime/reports/gamer-v1/g1-g2-controlled-rewrite-0132-acquisition` or `-recovery`. Use a new `--output` under the same report root for changed budgets or repeat runs. Completed result is reusable; interrupted run may need a new output folder (no per-step resume). CUDA memory oversubscription inherited; `--batch 1` with new output if OOM. No large dense Jacobian. CPU selftest checks exact scoring, marked-answer diagnostic, token margins including actual forward/reverse AD, known-attainable nonlinear inverse reconstruction and exact restoration. Actual live teacher qualification and Qwen integration not verified here.

## Interpretation

- BLOCKED_NO_QUALIFIED_REFERENCE: no acceptable witness within budget; inspect baseline/teacher traces before inverse tuning.
- FIT_ONLY_REFERENCE_NO_TRANSFER_PROOF: cannot claim general acquisition from this witness.
- RECONSTRUCTION_NOT_ESTABLISHED: inspect final target residuals, individual token margins and behavioral gains; distinguish numerical reachability in tested subspace/radius from coordinate insufficiency. Not a proof of impossibility.
- PASS_HISTORICAL_DIAGNOSTIC_RECONSTRUCTION: observed reproduction with historical held-out diagnostics, no fresh proof.
- PASS_CONTROLLED_FUNCTIONAL_RECONSTRUCTION: observed reproduction of acquired strict behavior on fit and fresh diagnostics with measured preservation. Not arbitrary acquisition, semantic G2 certification, universal preservation or cumulative acquisition.
- PASS_CONTROLLED_RECOVERY: restoration of lost measured choices/answers on fitting and diagnostic prompts; not novel acquisition.
