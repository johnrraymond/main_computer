# NJAD01 — Qwen4 compression research closeout

Date: 2026-12-16

**Disposition: FAILED_OBJECTIVE — SUSPENDED.** No further NJAD experiment is authorized by this record. Preserve the experimental code and evidence; do not admit any NJAD candidate to production or represent this branch as a successful distillation. The independent NJHE 0.6B gameplay / homomorphic-inference research is outside this disposition and remains unchanged.

## Objective and experimental scope

Produce an independently executable 4–7 decimal GB text-model candidate retaining at least 99% of the donor's measured engineering intelligence, while reducing storage and inference cost. The donor was the installed `qwen4:35b-a3b-q4_K_M`, with a 36,078,191,648-byte primary GGUF and a 902,822,112-byte auxiliary blob (36,981,013,760 bytes total). This campaign was plaintext, with no donor weight downloads or production cutover. Auxiliary multimodal functionality was not evaluated by the executable text-only baseline.

The primary model has 41 blocks, hidden width 2,048, 256 routed experts per layer and eight active experts per token. The two major storage targets were routed expert weights (20,025,704,448 bytes) and the per-layer embedding (PLE) table (14,080,315,392 bytes). Their size alone did not establish that their information was redundant.

## Measured results by phase

| Phase | Measured outcome | Disposition |
| --- | --- | --- |
| NJAD01A | Restricted affine pilot: 64,568,296-byte NPZ; 0% held-out top-1 agreement; 97.06% relative logit RMSE. | Failed fidelity; not full-model inference. |
| NJAD01B | Full-width restricted affine: 124/128 matches, projected 4.086 GB. Rank 1508: 34/128 matches, projected 3.006 GB. | Severe loss under rank reduction; projected restricted bytes only. |
| NJAD01B2 | 19 candidates; native 512/512, identity 498/512, best factorized affine 499/512. Zero qualifying non-control candidates. | Proxy did not establish useful intelligence retention. |
| NJAD01C | 768 sampled expert evaluations; 7,315 combined budget configurations; 104 fit the projected 7 GB budget; zero passed the component gate. | No high-fidelity compressed candidate identified. |
| NJAD01D/D1 | Real 6,902,149,024-byte GGUF; reasoning 0/8, structured 0/8; repetitive incoherent output. | Storage met, intelligence failed. |
| NJAD01D2 | Donor 6/6; PLE removed 4/6; experts pruned 2/6; combined 0/6 strict coherence probes. | Both changes degraded behavior; combined baseline failed. |

A `PASS_*_MEASURED` or similar completion status in the earlier runners indicates completion of an experiment, not passage of the governing intelligence objective.

### NJAD01C: sampled mathematical frontier

| Budget (GB) | Projected fitting configurations | Best projected bytes | Best worst-sampled relative RMSE |
| ---: | ---: | ---: | ---: |
| 7 | 104 | 6,766,764,288 | 99.41% |
| 6.5 | 60 | 6,478,838,016 | 99.88% |
| 6 | 18 | 5,788,705,024 | 100.60% |
| 5.5 | 4 | 5,401,780,480 | 100.65% |
| 5 | 0 | — | — |
| 4.5 | 0 | — | — |
| 4 | 0 | — | — |

The component gate was relative RMSE <=1%; no configuration satisfied it within any target budget. The best 7 GB candidate used independent spectral expert rank 32, INT4, and spectral PLE rank 4, FP16. Projected accounting includes retained auxiliary bytes; the D/D1 executable baseline instead excludes the auxiliary blob. These are not interchangeable size definitions. Neither the B/B2 nor C sweep exported full compressed model weights. RMSE is not a percentage of intelligence lost or retained.

### NJAD01D/D1: independently executable negative baseline

The actual text-only GGUF retained 64 routed experts per layer, eight active experts, and removed the PLE table and six associated tensors. It was a native pruning/ablation control, not an affine-distilled model. Its primary-weight footprint was reduced by 80.87% (5.227x compression). The initial export was interrupted during SHA-256 hashing after writing the file. The resumed direct inference verified expected header and length, not a full-file payload checksum. It used the locally installed `llama-server.exe` with the GGUF path, no new Ollama registration and no extra weight copy.

The short candidate-only run used a 4,096-token context, 256 generated tokens per case, seed 301 and a GPU-layer request of 99 (actual placement not established by that report). Load time was 10.921 s; generation rates were 9.409 and 5.907 tokens/s for reasoning and structured cases respectively. Both terminated at the generation limit, with no final answer and nonsensical repetitive reasoning content. Both scored zero, totaling 0/16 scored fields. A preceding 8,192-token run also exhausted its reasoning allowance with 0/8. A matched donor engineering battery was not completed by D1; the 0/16 candidate result is not an estimate of a general intelligence-retention percentage or a donor-relative speedup. D2 independently verified the donor's basic coherence through the same direct runtime.

### NJAD01D2: controlled ablation

| Arm | Experts per layer | PLE | Primary GGUF size (approx. GB) | Raw | Chat | Strict total |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| Original donor | 256 | Preserved | 36.078 | 3/3 | 3/3 | 6/6 |
| PLE removal only | 256 | Removed | 21.986 | 2/3 | 2/3 | 4/6 |
| Expert pruning only | 64 | Preserved | 20.994 | 2/3 | 0/3 | 2/6 |
| Combined baseline | 64 | Removed | 6.902 | 0/3 | 0/3 | 0/6 |

Runner result: `ABLATION_MEASURED EXPERT_PRUNING_ALONE_FAILS`. The narrow gate required at least two correct completed probes in each channel. PLE removal met that gate but degraded results; expert pruning failed chat, although it still expressed some correct facts (four and Paris) in nonconforming responses. Both modifications together failed all six strict probes. The donor passed all six. The probes covered arithmetic, factual recall and sequence completion, not the full engineering task distribution. Scores are strict behavioral measurements, not general intelligence percentages.

## Interpretation and limitations

The tested mathematical approximations did not retain sufficient sampled component fidelity. Low-rank projection discarded substantial information; affine fitting and the tested residual corrections did not recover enough of it. The gated nonlinear expert computation and the PLE representation are plausible sources of approximation difficulty. The component experiments used non-contextual frozen token embeddings, not actual routed contextual activations; the fixed artificial chain omitted full autoregressive state and routing. The successful 0.6B task-specific closed-loop methodology was therefore not replicated end to end. These observations explain why the evidence is insufficient to establish generalization, not why every conceivable compression method must fail.

The executable ablation establishes that the tested expert selection and PLE omission were not safe substitutes for the donor. It does not isolate every cause of degradation, prove an intrinsic size lower bound, or exclude an exporter/loader defect in the modified files. The donor control rules out a blanket failure of the inference engine on the unmodified model. D2 default payload verification was sampled, not exhaustive. No claim of 99% fidelity, validated model speedup, successful general-purpose distillation, or encrypted Qwen4 inference is supported.

## Evidence locations and retention

Repository-relative runtime evidence paths (as reported in the completed runs):

- `runtime/reports/nanojev-ad/NJAD01A/run-20261216T183928548678Z/report.json`
- `runtime/reports/nanojev-ad/NJAD01B/run-20261216T191827913280Z/report.json`
- `runtime/reports/nanojev-ad/NJAD01B2/run-20261216T200001867663Z/report.json`
- `runtime/reports/nanojev-ad/NJAD01C/run-20261216T214505656047Z/report.json`
- `runtime/reports/nanojev-ad/NJAD01D/run-20261216T223956849220Z/direct_report.json` (earlier report may have been renamed during rerun)
- `runtime/reports/nanojev-ad/NJAD01D2/run-20261216T233322393054Z/report.json`

Also retain associated CSVs, graphs, server logs, code and tests. These locations identify evidence; they do not assert that each file or generated weight artifact still exists after local cleanup. Generated NPZ/GGUF files are disposable experimental artifacts; retaining multi-GB weights is not necessary to preserve the negative result. Original installed donor blobs must not be deleted as part of NJAD cleanup. No deletion is performed by this documentation update.

## Suspension and possible reopening

No additional compression sweep, training, export or inference run is planned. Existing run instructions in the phase documents are retained solely for reproducibility. If the branch is explicitly reopened, a new experimental protocol should capture actual donor contextual activations and routing, verify useful task behavior using an independent held-out engineering battery, use directly executable candidates, and separate reconstruction error, serialized size, runtime memory and throughput. The objective is unchanged, but feasibility is unestablished. Do not treat these possible experiments as scheduled work.

## Phase documentation

- [NJAD01A_DIRECT_WEIGHT_DISTILLATION](NJAD01A_DIRECT_WEIGHT_DISTILLATION.md)
- [NJAD01B_TARGETED_COMPRESSION_FRONTIER](NJAD01B_TARGETED_COMPRESSION_FRONTIER.md)
- [NJAD01B2_HIGH_FIDELITY_COMPRESSION](NJAD01B2_HIGH_FIDELITY_COMPRESSION.md)
- [NJAD01C_MATHEMATICAL_COMPRESSION_BAKEOFF](NJAD01C_MATHEMATICAL_COMPRESSION_BAKEOFF.md)
- [NJAD01D_7GB_EXECUTABLE_BASELINE](NJAD01D_7GB_EXECUTABLE_BASELINE.md)
- [NJAD01D2_CONTROLLED_ABLATION](NJAD01D2_CONTROLLED_ABLATION.md)
