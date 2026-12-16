# NJHE11C — Residual information recovery

## Baseline and scope

NJHE11B evaluated 118 same-basis residual corrections. On four fresh seeds the original affine scored 75.00% paired domain accuracy; the selected activation-guided correction scored 75.39% but reduced paired teacher agreement (77.34% to 75.39%). No candidate qualified. This motivates testing information absent from the original basis, not replacing the chosen architecture. The source is the exact NJHE10I rank-128, 16-bin, grouped-prefix rollout, stride four, layer-26 artifact. Its coefficients remain frozen for expanded-feature candidates. Intermediate repairs and domain models are separate experimental artifacts. NJHE11C does not update directional shims, service configuration, or production artifacts.

## Candidate families

| Family | Trials | Contract |
| --- | ---: | --- |
| R00 | 1 | Original affine control |
| R11 | 40 | Four declared domain routes, ten options per route (no-op plus nine residual fits). Screen selects separately per route. |
| R12 | 24 | Add discarded spectral directions (16, 32, 64, 128) using the original donor's frozen weight SVD complement. |
| R13 | 24 | Recover fixed within-bin token-position moments from the original projected embeddings. |
| R14 | 18 | Combine spectral and positional recovery (32, 64, 128 directions of each). |
| R15 | 18 | Reconstruct original grouped operators; repair last or all intermediate stages with ridge-weighted affine deltas; hold original readout tail fixed and fuse only the change into the exact source scorer. |

Total: 125 trials if original chain replay succeeds. The R15 replay guard can block that family explicitly; other families remain evaluable. All candidates have zero secret multiplicative depth and zero ciphertext-ciphertext multiplication according to the existing schedule. Expansion increases coefficient count and may increase rotations/additions and reduce packing density. No live HE claim is made.

## Data and isolation

One native donor capture collects original 16-bin embedding features, 128 complementary spectral directions, within-bin first moments, original weighted layer-26 activation, and projected intermediate stages for development rows only. The original teacher probe is reconstructed from its original probe seeds. Original screen/confirmation statistics must replay before any fitting. The original fit cohort plus NJHE11B's already examined fresh cohort form the new development fit set. A new screen seed (62028820) selects each family winner and overall winner. Four untouched confirmation seeds (62028821–62028824) are not used for fitting, feature selection or candidate selection. Prior historical confirmation is diagnostic only. Candidate selection prioritizes swap-corrected domain accuracy, paired teacher agreement, MAE, and schedule cost. The status requires improved fresh domain accuracy with no loss in paired teacher agreement or MAE; this is a research gate, not production admission or a statistical significance claim.

## Running

Requires the applied NJHE11B patch, the local NJHE10I report, its source artifact and deck, and the same donor checkpoint. From `main_computer/nanojev`:

```powershell
python -u .\docker\njhe10i\residual_recovery.py --source-report $source.FullName
```

Optional `--prior-report <NJHE11B report.json>` verifies the previous fresh baseline. `--cache <NJHE11C information-data.npz>` reuses the new capture if all binding metadata and hashes match. NJHE11B's cache lacks the extra spectral, positional and intermediate projected states; it is not sufficient for NJHE11C.

Reports are saved under `runtime/reports/nanojev-he/NJHE11C/` at repository root. Outputs include deck, hash-bound capture and sidecar, screen trials, frozen selection, per-seed and per-domain evaluations, family winner artifacts, predictions, and packed-clear arithmetic checks. `encode_public` documents the experimental feature order using frozen token embeddings only. Domain routing requires an explicit public task-family contract; it must not be inferred from secret inputs or enabled in production without separate design. Expanded features are experimental requester-side changes. No service integration, gameplay, actual encrypted timing, or live HE validation is performed by this experiment.

## Verification

Run `python -m pytest -q docker/njhe10i/test_residual_recovery.py` from `nanojev`. Synthetic tests cover expansion, exact preservation of original feature prefix, positional signal, chain replay and fusion, route validation, and confirmation isolation. The full-width synthetic bake-off also exercised 125 trials without blocked families. Actual donor and independent gameplay qualification require the local runtime.
