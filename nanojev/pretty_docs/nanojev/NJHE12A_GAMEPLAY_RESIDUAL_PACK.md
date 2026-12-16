# NJHE12A — Gameplay-trained residual pack

## Objective

Train the existing published NJHE10J2 affine game model from strategic consequences rather than imitation of Qwen. Preserve the source model, encoder, existing directional contrasts, game law, planner and selection authority. The deliverable is a loadable residual pack and a consolidated trained affine model, not merely a training report. Research only; no service, champion or production mutation.

NJHE11C/D provide exploratory evidence that numerical error reduction, teacher agreement and domain competence need not move together. Matching aggregate domain accuracy after pruning does not establish identical decisions. The original J2 affine controller differed from native Qwen on one action in one matched game, but the quality of that divergent action was not established. Teacher agreement is diagnostic, not the objective of gameplay training.

## Run

From `nanojev`, with the existing local release payload, cached donor files, compatible SC27 reference, Node native law and CUDA/OpenFHE environment:

```powershell
python -u .\docker\njhe10i\gameplay_residual.py
```

Default: four independent eight-round training campaigns (32 rounds); two independent six-round evaluation seeds. Baseline and trained clear campaigns, native Qwen controls on both seeds, and baseline and trained live HE on the first evaluation seed. One sampled pair per focal decision, two native tick horizons per alternative, existing Fast-3 profile. This is a substantial real gameplay run. Use `--skip-native --skip-he` for clear-only diagnostics; those omissions are recorded and cannot establish native or encrypted performance. No Qwen forwards during training. The native Qwen control requires the existing matching runtime; HE uses the existing local Docker image without pull.

## Training mechanism

The unchanged SC27M selector emits real sampled pairs. The observation surface returns the original proposal without substitution. It selects one pair per sampled decision by a deterministic rotating rule, verifies both keys against the native legal and security-eligible set, then executes each alternative from the identical state in a separate native resident. Each branch completes the current tick and the configured remaining ticks using identical deterministic defensive focal continuation and the existing scenario opponent policy. All actions go through native apply, every tick checks invariants, and root state and transition receipts are recorded. This is real counterfactual simulation under a specified continuation, not an optimal-policy oracle or a teacher score.

Outcome label: minimum retained original capitals takes precedence. Otherwise compare a declared weighted relative log capability objective: territory and population 2 each, fleet, technology and legitimacy 1 each, food and energy 0.5 each; each compares focal polity to mean rival log capability. Equal outcomes yield no target. The utility differential maps into a bounded desired preference, then an approximate correction to the existing effective plus margin (clipped to +/-2). The mean signed phase feature across actual scales/orientations is the design row. The fixed ridge fit is zero-intercept because reverse orientation cancels shared bias. This is an initial heuristic; its strategic value must be measured by unseen games, not fit loss. Privileged simulation outcomes are labels only, never extra inference inputs.

Add the same learned vector to all three arms, leaving biases and signed contrast weights unchanged up to floating point rounding. The consolidated model still has 6,147 active scoring coefficients, 2,048 input features, no quadratic terms, identical block size and no ciphertext-ciphertext multiplication. A residual pack may carry another 2,048 stored coefficients, but they are fused offline. No separate online residual evaluation needed.

## Multiple workers and repeated cycles

A worker may independently collect with `--worker-only --train-seeds 62029100 62029101`; another can use `62029102 62029103`. Copy each `worker-<seed>` folder intact to the coordinator. Use identical release, native law, reference, trainer code and training configuration. To train only from those saved shards, pass `--train-seeds` with no values and repeat `--shard <path-to-worker-folder/shard.json>` for each seed. Shard hashes and source bindings are checked, duplicate seeds and holdout overlap rejected. This simulates distributed collection and centralized fitting; no transport, adversarial worker attestation, or secure aggregation is implemented. Do not treat a hash as proof of honest computation.

Use `--parent-pack <path>` and entirely new train/test seeds to collect experience with a previous trained model; the new pack stores the cumulative residual against the same original release. Prior training and planned holdout seeds are excluded. The parent is also tested on the new held-out seeds. Packs are independent and reversible; do not overwrite the source release.

## Outputs and interpretation

`runtime/reports/nanojev-he/NJHE12A/run-*/` contains the incremental `report.json`, worker native trajectory and outcome receipts, shard NPZ/manifest, `residual-pack/residual.npz`, `residual-pack/model.npz` and `residual-pack/manifest.json`. `load_trained_model(release, pack)` validates the original release and pack and returns a model with trained parameters; the fused `model.npz` is compatible with the existing research HE worker. The pack is not a new official service release. Native and HE comparison timings include amortized per-readout inference/encoding; HE additionally reports cryptographic time and trajectory/numerical differential. The objective score, full game outcome metrics, capital regressions, wins/ties/losses and strategic deltas against baseline/native/parent are reported. These are matched initial-state campaigns against the same scenario opponents, not a direct trained-vs-native tournament. Status `RESIDUAL_PACK_EVALUATED_RESEARCH_ONLY` denotes completion, not improvement. No promotion is automatic.

Local tests exercise synthetic fit, shared arm fusion, packed clear equality, pack reload/tamper rejection, worker merge and holdout separation, branch receipt schedule, capture and repeated residual consolidation. Real gameplay and live HE require the operator environment; the provided repository snapshots omit the galaxy laboratory, so full native execution was not locally verified.
