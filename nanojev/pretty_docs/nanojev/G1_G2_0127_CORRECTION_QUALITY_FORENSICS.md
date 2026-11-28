# G1/G2-0127 — Correction Quality Forensics Laboratory

Research-only continuation of the completed negative 0126 correction-atlas campaign. This patch adds one tool and this research record; it does not modify any historical experiment, reader, production weight, acceptance threshold, or sealed confirmation deck.

## Retained evidence and reason for this experiment

0126 finished `NO_SAFE_BEHAVIORAL_GAIN` with 264 recorded alternatives, 12 committed corrections, 41 uncorrected steps, and 19 rollbacks. All seven arms failed final acceptance; there was no winner, certification, or independent confirmation. The operator's console receipt showed:

- A joint control: two correct development generations, development KL 0.08033344658724673, one lost preservation decision and one lost G1 object.
- B adaptive weight: one correct development generation, development KL 0.03735656918063167, one lost preservation decision, no lost G1 objects. Two explicit corrections committed, at steps 7 and 9.
- C/E/F stalled at development KL 0.1194235220682458 with zero correct generations. D/G continued small projected moves but still failed development KL (approximately 0.11927), with zero correct generations.
- Within-parent-group Pearson correlation: predicted versus actual acquisition loss delta +0.8236597595314772; predicted versus actual preservation KL delta -0.6291410334139004; actual correction L2 versus development loss change +0.8804952002238449; actual correction L2 versus recovery -0.579479211743099.
- Targeted G1 arm F had pooled predicted-versus-actual fit KL correlation +0.9722102817888092, unlike the other five corrective arms. This does not establish a causal reason or a successful repair.
- Only eight old rows (two B parent groups) had defined newly acquired development free-answer retention. No old rows had defined newly acquired development choice retention. The old atlas is too sparse in direct behavioral-retention labels to fit a credible retention predictor. Do not interpret null as 100%.

These are exposed research observations, not independent semantic or mathematical competence certification. The old console result was truncated; the new tool reads the full on-disk result, atlas, and attempt journals rather than using the pasted summary as executable evidence. Source hashes of the inspected 0126 and 0125 files were respectively `531154c2c10b5adb0cba6b8b623f923a8e946e6c244105a5e423726caca8813a` and `8c391f0c5fb1eb209b2679115eefcf4c95f1e89064f0d63d7a29f71dd7fe1835`, matching the operator audit.

## Protocol

1. Validate the complete 0126 negative run, its identity and locked trial receipts, every step receipt and individual attempt journal used by the atlas. Verify old signed endpoint differences and predictions against the reported atlas, including error magnitudes and signs. This checks telemetry arithmetic, not the historical gradient itself: `retain_deltas=false` means old intermediate exact tensor states cannot be reloaded. Do not reverse a sign just because its correlation is negative.
2. Reload A and B exact final checkpoints, checking file SHA-256 and actual parameter fingerprint against their 0126 receipts. Reload the immutable original through the verified 0125/0124 loader, check its parameter fingerprint, and capture its G1 raw-logit reference. Freeze the reader; keep all backbone tensors eligible. Use the two retained final states and one fixed additional joint acquisition update of radius 0.000125 from each, without choosing that update using development outcomes. The four parents are related in two lineages, not four independent models. Report actual acquired answer identities on each parent; no claim that the additional update necessarily retains every answer.
3. At each parent, measure acquisition and preservation gradients using the existing fit objectives. Compare six direction families from precisely the same parent: KL descent; original-reference G1 raw-score/margin distillation descent; worst individual fit preservation margin descent; KL descent with the first-order acquisition normal removed; movement toward the original weights; fixed-seed dense random direction. Omit genuinely zero/unavailable directions, do not invent gradients. All vectors operate in the full parameter tensors, not a low-rank adapter.
4. For each direction, probe both signs at 0.00005 and 0.000025. Measure actual FP32 displacement, directional coordinate and gradient dot products. Report autograd versus centered derivative, sign agreement, magnitude error, raw curvature, curvature estimated after subtracting realized linear terms, and an independent empirical two-sided model fit to the realized coordinates. Very small differences can be unresolved; do not treat noise as sign proof. A wrong gradient can contaminate the adjusted curvature estimate. Both stencils are retained; the larger is predeclared for candidate prediction rather than chosen retrospectively.
5. Nominate a pool of positive displacements 0.000125, 0.0005, 0.001 and one negative displacement -0.0005 per direction, up to 24 per parent and 96 total. These are not the stencil measurements. Record linear, quadratic, empirical linear and empirical quadratic predictions before evaluating candidate outcomes. Use the realized FP32 displacement in linear terms and the realized signed coordinate in curvature terms. Record off-axis rounding displacement. Preserve direction tensors temporarily on disk for exact replay; verify candidate fingerprints at evaluation.
6. Fit a ridge predictor on historical 0126 correction rows only. Hold out the A/B arms, exclude exact matching historical before or after weight states (including collisions with the new candidate pool), deduplicate identical historical observations, and give equal total weight to each historical parent fingerprint. Features: actual L2, acquisition/preservation gradient cosine, signed predicted acquisition/KL changes, initial development KL. Targets: historical development recovery and acquisition-loss delta. Retention remains an observed outcome, not an inadequately trained target. Evaluate regression MAE, bias, sign agreement and correlation against the historical weighted-mean baseline. Related historical states and exposed tasks are still present, so this is a state-held-out exploratory transfer test, not fresh-task generalization.
7. Lock four candidate rankings before any full candidate outcome evaluation: seeded blind random, analytical linear, analytical quadratic, and atlas-informed (fixed equal blend of quadratic score and predicted historical-style development correction quality). Each ranks the same pool and nominates three by default. The objective normalizes signed KL change by parent KL and penalizes positive acquisition loss by twice its normalized amount. Parent development baseline and historical development targets are exposed; candidate development outcomes cannot enter the rankings. This is a code/data-flow separation, not an OS security sandbox. After the lock, evaluate all candidates for forensics. Choose among each selector's nominees using only fit eligibility and fit rank, with the already-exposed G1 graph guard. Compare fit-selected full-gate results, and distinguish them from retrospective numbers of full-gate candidates in the nominations. Calculate exact random-subset baseline probabilities, not just one seeded random draw. Candidate evaluation count is matched; gradient/probe costs differ and are reported, not claimed equal wall-clock. The fit-only selection requires unchanged acquired fit answer identities, original fit preservation, G1 guard, <=0.03 fit acquisition-loss increase, and improved correction priority.
8. Measure original preservation and parent acquisition separately. Use the inherited original KL threshold 0.1 and original choice/free/G1 preservation gate, plus retention of the parent's exact correct choice/free identities on fit and development. Preserve all candidate state evidence, including rejected repairs, with per-case before/after identities, loss, KL, graph review, raw G1 proxy, layer energy, displacement and gradient alignment. Report matched targeted-G1 versus KL interventions at the same parent and signed radius. Retention denominator is the actual set of newly acquired correct identities; undefined if empty. Report correlations pooled and within new parent, including generated and choice retention. Full-gate success is research-only on exposed tasks and requires an observed behavioral gain versus original. This experiment tests immediate correction quality; repeated subsequent acquisition durability is not certified.

## Execution

Extract at the repository root. Run from the `nanojev` directory using the same Python executable and CUDA environment as 0126:

```powershell
& $py -u -m tools.nanojev_gamer_v1_correction_forensics_0127 audit
& $py -u -m tools.nanojev_gamer_v1_correction_forensics_0127 selftest
& $py -u -m tools.nanojev_gamer_v1_correction_forensics_0127 run --device cuda
```

For a single parent (optional), replace `run` by `parent --parent A_final`, `B_final`, `A_next`, or `B_next`, then use `run` or `finish` after all four exist. Completed parent reports are hash-validated and reused. Completed candidate outcomes are cached under the locked plan; an interrupted parent recomputes the plan and must exactly match its existing lock before using cached results. If a GPU/driver change produces a different immutable plan, fail closed; use a distinct output folder named `g1-g2-correction-forensics-0127-...` via `--output` rather than overwriting previous evidence.

Default report root from `nanojev`:

```
../runtime/reports/gamer-v1/g1-g2-correction-forensics-0127/
    identity.json
    historical-audit.json
    A_final/, B_final/, A_next/, B_next/
        plan.json
        candidate-outcomes/*.json
        outcomes.json
        result.json
    result.json
```

Allow roughly 15 GB free scratch disk for six full FP32 direction tensors at a time, plus report overhead; normal completion deletes temporary direction files. Abrupt process termination may leave `directions-*` scratch folders inside the parent output; after confirming no 0127 process is running, those scratch folders may be removed. The retained original and 0126 checkpoints are read-only. No new full model checkpoint is saved by default: this is a forensics experiment, not a promotion. It uses several full CPU snapshots/gradient vectors as well as model/gradient GPU memory, similar to or heavier than 0126. Live GPU wall time and memory have not been measured here. Report paths are automatic; no separate JSON artifact download is needed.

## Local verification and limitations

The actual 0125/0126 source interfaces were inspected. CPU tests execute real FP32 perturbations, restoration, rounding-aware finite differences on a quadratic fixture, held-out second-order prediction, ridge fit and exact-state exclusion/deduplication, equal-budget preselection, fit-only selection, null/sign handling, and an actual tiny checkpoint-to-ranking-to-replay lifecycle including derived parent, per-answer retention, resume and result tamper rejection. The locally available files do not include the complete installed 0124 implementation, 0126 runtime journals/checkpoints or the pinned Qwen/CUDA environment. The live audit checks the real journals on the operator machine; local fixtures are not a claim of live Qwen integration or correction success.

No confirmation prompt or answer is scored or predicted; the unused 0125 confirmation remains reserved for a later properly locked successful candidate. No production modification, G2/G3 promotion or certification.
