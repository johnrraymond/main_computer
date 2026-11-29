# NanoJEV Gamer V1 — Rewrite Evidence and Retained Assets, 0124–0133

2026-11-28 | Research only | Companion to `GAMER_V1_FULL_DIMENSIONAL_REWRITE_RESEARCH_0124_0133.md`

## Evidence provenance

The research record synthesizes supplied console traces, the 0128 result JSON, the complete 0131 report archive, the 0133 result JSON, and the prior experimental discussion. Earlier 0124–0127 traces include incomplete or truncated terminal JSON; their historical interpretation is retained, not promoted to an independent rerun. The supplied 0129 and 0132 live traces were incomplete; the 0130 live terminal output was supplied in conversation. The 0133 result and console are consistent on identity-level recovery counts. No independent GPU rerun has been performed to create this documentation. Hashes below identify the received evidence bytes, not a cryptographic attestation of the experiments themselves. Do not substitute the received text-file hash for a runtime report hash unless the files are byte-identical.

| Received evidence | Experiment | SHA-256 |
|---|---|---|
| `Pasted text(20261126-192310).txt` | 0124 | `db906ac4e8f87845f8ea20fe63addcef9ae736ac5a1925c64503f56eddfbe0e0` |
| `Pasted text(20261127-034331).txt` | 0125 | `89ab011b157926bb65fe4cd81e66a12788421d068ad0925cf1126b504375bd95` |
| `Pasted text(20261127-192034).txt` | 0126 | `9d15fd55d1b447aa5d5de016d89293acd46c936d5c48cf8ad16368a0fb787a71` |
| `Pasted text(20261128-032246).txt` | 0127 | `5fee56204f3bbea482a38aa2f32a67af5c72636c16f8cf23758f8874632d355a` |
| `Pasted text(20261128-033942).txt` | 0128 | `e98c7fe89da9b1f2a6e909f6a0e14cdd177dad6cb0a9cd48b70a6f366bf68f91` |
| `Pasted text(20261128-182404).txt` | 0131 console | `81c45e5758fac0b62c39f075bd6a096121bae1118b95f00d46f80a2190a92758` |
| `g1-g2-trust-region-rewrite-0131.zip` | 0131 archive | `ca2dd1723c4f8c3d2ab2ec149f6e46140722760628a703295331fb07533204c6` |
| `Pasted text(20261128-191138).txt` | 0132 acquisition (partial) | `a3dfd1f3dc13b5be644b253993d4ed47addb86cc3bd12abbdea1deef3811821d` |
| `Pasted text(20261128-232652).txt` | 0133 console | `dba8be9949e1ada41307287c1a86a6eed0c167950d8cf4743d92015006ad9f93` |
| `Pasted text (2)(20261128-232659).txt` | 0133 result | `1f3e1293cb3e8a3e35ef18a80eb4514239bb11adc6ee0b1db9bc21404a457aa7` |

## Source patch inventory

These are the received patch archives; retain them with their exact source modules. The original 0124 patch is referenced historically but not available as an archive in this documentation session.

| Archive | SHA-256 |
|---|---|
| `G1-G2-0125-Logarithmic-Rewrite-Radius-Bakeoff.zip` | `91a0fd331414b393a023bc740845ad08dd9c22d889fb337148c41b0a1af921ed` |
| `G1-G2-0126-Preservation-Constrained-Correction-Atlas.zip` | `afe31e9119095b9dd899da3189bf19c29b682d80974beec7bb51bcd7647bc9cc` |
| `G1-G2-0127-Correction-Quality-Forensics-Laboratory.zip` | `cdd10f438234744fec3443c5dad1f4b19578cd39b2598faeb1f569f81607b66c` |
| `G1-G2-0128-Full-Dimensional-Inverse-Rewrite-Pretest.zip` | `f8bd5ab7575bd19bd913334d1864680a58c5327d65dbf98cd306300888c1cc4d` |
| `G1-G2-0129-CUDA-Live-Full-Dimensional-Inverse-Rewrite.zip` | `b37be48ae01a8b8b3a0a22126df888772a2cb1a1e1725b637963af833973c1e6` |
| `G1-G2-0130-Inverse-Solver-Quality-Laboratory.zip` | `6c0a256e2916c5d95803892c5fc947d8dbfca3d6d5d193ef2c5798377d446102` |
| `G1-G2-0131-Trust-Region-Optimal-Inverse-Reconstruction.zip` | `5bd1ce2fe589f01b3d9b7107da61d99f418d61b0e3e434f5b45e842756f5a143` |
| `G1-G2-0132-Controlled-Functional-Rewrite-Proof.zip` | `1da3d53f95e245899f3d5a3c07d15cb66880a9991c4375aab8ff723b1cf61630` |
| `G1-G2-0133-Controlled-Perturbation-and-Functional-Recovery.zip` | `5c7699e8f02bbe06920edceebdaf83f545f13b7fdc26e413b14171b3c75bff49` |

## Runtime assets to preserve in place

All paths below are relative to repository root. Preserve whole experiment directories (including rejected candidates, receipts, identities, configurations, locks and logs), not only result summaries. This documentation ZIP does not contain or replace these runtime files or any model tensors. Keep the original repository and local model cache available.

| Directory under `runtime/reports/gamer-v1/` | Required retention |
|---|---|
| `g1-g2-compensatory-rewrite-0124/` | Stage results, checkpoints, preservation and acquisition cases, identity and receipts |
| `g1-g2-rewrite-radius-0125/` | All probes and trials, sealed unused confirmation deck and lock, original identity |
| `g1-g2-correction-atlas-0126/` | `correction-atlas.json`, `result.json`, all seven endpoints and fit/selection receipts; deltas if previously retained |
| `g1-g2-correction-forensics-0127/` | All four parents, candidate results, derivatives, predictor comparisons and locked selections |
| `g1-g2-inverse-rewrite-pretest-0128/` | `result.json`, selftests, backend configuration |
| `g1-g2-live-inverse-rewrite-0129/` | Preflight, partially or fully completed arms, source state and reusable checkpoints |
| `g1-g2-inverse-solver-quality-0130/` | Candidate rankings, projected spectra, independent verification and reference receipts |
| `g1-g2-trust-region-rewrite-0131/` | Full archived report, 26-product geometry, signed coordinate measurements, raw and scaled residuals, fitting and evaluation receipts |
| `g1-g2-controlled-rewrite-0132-acquisition/` | Interrupted teacher trace and accepted/rejected trials; never mark as completed |
| `g1-g2-controlled-rewrite-0132-recovery/` | Interrupted damage-generation trace, reference measurements, partial results |
| `g1-g2-perturbation-recovery-0133/` | Entire directory, especially both `student.pt` endpoints, target and damage receipts and post-lock evaluations |

If a local directory differs from the listed expected default, use the actual reported output location. Do not overwrite it with an empty directory. Interrupted runs are evidence, not failures to be silently removed. Keep the historical 0122 A reader and C comparator, 0120 bare-backbone native competence receipts and earlier records as upstream dependencies.

## 0131 archive integrity

The following hashes were recomputed from actual archived bytes and match the result's reference and fit-lock fields:

- `reference.json`: `eaf58280dcb8ee7b3bbd8e961eea22ed4de1567f97998dcc117dfb5f45c5bcea`
- `fit-lock.json`: `9638fa3a0685cc2f9ad93312695aba571561d0c767535fca2d28a53c3776a340`
- Result identity: `a65c5c7a14016b16920b7f6cb3e3cff96777d96260fc6c274eef64ddeae7c1c2`

The reported pole correlations were independently recomputed using `fits[arm].selected.metric_report[family].rms` and `scores[arm].fresh_summary.preservation_mean_kl`. They are not correlations of the weighted `family_norms` in the console. Keep this distinction in subsequent analyses.

## 0133 identity and continuation points

| Asset | Recorded SHA-256 / identity |
|---|---|
| Source module (recomputed, matches audit) | `7b2bb26da8117a8eccdf601ddda2cebc6a44a5ceff389a7b73de27c0fe4bb6d5` |
| Result identity | `44ae5c1a90c3361ca06511a3870e749a2cb4aa9c0a99b3682df9e2f07e02edd3` |
| Original model state | `37ce4d954309df4412e5d3a46228ba19c8c4638e8fcf8c68c87101bae12040d2` |
| Fitting lock | `ff0dbe1ebb731477b365d1ece5dde1a82033c1d5c9384219f9a99f904ba6cba2` |
| Fresh deck digest | `e6e7e7e1f7ab35be6f1ac1054525f3041f0e07015267033de93541e50bb90ef8` |
| Perturbation seed commitment | `cf8ea08696e87bc6dc3300551dd2a0e8e490c20c56eb8d6016c8459e3a7fc430` |
| 1% damaged source state | `93158544a1764a82795aecd40ab1538b401ef0bf3d3526cb1f0bdcf2eaba3a6e` |
| 1% reconstructed state | `9ab483fa30232aeb05d236260b20a5ad9c055839ceb8c3070e51a7b79ad24640` |
| 3% reconstructed state | `7b8f98a970851afe80d11df783b342f2bbea472a81e426b0c15a01c9bb1e957b` |

State hashes are not serialized checkpoint file hashes. The latter must be verified against each local `arms/<arm>/receipt.json` before resuming. 0133's local checkpoint bytes were not supplied here; their existence and integrity must be checked on the user's machine. The source code names these paths:

- `arms/0.01-precise/student.pt`, `fit.json`, `receipt.json`, `evaluation.json`
- `arms/0.03-precise/student.pt`, `fit.json`, `receipt.json`, `evaluation.json`
- `identity.json`, `deck.json`, `baseline-fit.json`, `target-measurements.json`, `damage-screen.json`, `selection.json`, `fit-lock.json`, `baseline-eval.json`, `damage-0.01-eval.json`, `damage-0.03-eval.json`, `result.json`

Resume from verified states only. Do not modify existing completed reports or continue in the same directory with changed parameters or source. Recreate the damaged comparator through the original coordinator's deterministic perturbation and verify the state hash; the reconstruction procedure must never use the original weights or known noise as a correction target. Preserve original baseline, damaged and repaired scores separately, including exact-answer and marked-answer distinctions. The 0125 confirmation deck stays sealed.

## Documentation scope

The ZIP supplies two additive Markdown records and identical copies under `nanojev/pretty_docs/nanojev/`. No root-level Markdown, executable source changes, checkpoint copies, or standalone report downloads. It does not overwrite earlier historical documentation. These records are dated research snapshots; a future record should cite this one and report new evidence rather than retrospectively turning negative results into successes.
