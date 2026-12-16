# SC27I — Historical throughput recovery and competence retention

SC27H established 6.948 requests/s for FP32 shared-prefix branching on the retained 270 requests, compared with 4.965 for the original sequential SC27 implementation. TF32, FP16 and BF16 full precision-conversion arms were faster but failed the SC27H research gate. The historical September attention-head service used a different request, output head and precision contract; its roughly 55 ms historical observation is not an identical-workload reference. This experiment does not reopen deprecated trained heads for operational use.

## Run

From the main_computer repository root apply the repository-relative patch using `python new_patch.py`. From `nanojev`, use the existing NanoJev Python environment:

```powershell
& $py -u -m tools.nanojev_sc27i_recovery_bakeoff --run
```

The latest source-compatible completed SC27G1 and SC27H reports are selected automatically. Use `--reference <schedule-report.json> --prior <SC27H/report.json>` to select exact receipts. The existing 3 GiB CUDA preflight remains mandatory; avoid concurrent GPU work. Results are written to `runtime/reports/space-captain/SC27I-recovery/run-*/report.json` and checkpointed by exact group. Resume using `--run --resume <run-directory>` with the same options. No game campaign, donor regeneration, calibration, training or production change. A fresh native shadow deck is constructed only for confirmation. The current model, pinned revision, original donor tensor and mathematical reference are unchanged.

## Controlled ablations

- FP32 shared-prefix control, remeasured to control timing variation.
- FP32 weight storage with BF16 and FP16 autocast, unlike SC27H's whole-model reduced-precision storage.
- BF16, FP16 and TF32 prefix-only versus suffix-only execution. Nonselected layers and final vocabulary head remain FP32; activation dtypes are recorded at the intervention site. The two suffix branches use the original signed intervention. Layer-local autocast has its own overhead and is measured, not assumed faster.
- Forced PyTorch SDPA math, Flash and efficient attention backends where the model is actually using SDPA; BF16 autocast + Flash/efficient combinations also tested. Unsupported configurations are explicit BLOCKED cells, never silent fallback. These are not claimed to reproduce September's native Triton implementation. Optional `fp16-flash` and `fp16-efficient` can be selected explicitly.
- Concise prose and compact option records preserve every supplied observation, forecast checkpoint, objective, action law, action meaning and both choice orders. Changed token identities are expected, not passed off as exact numerical equivalents. No truncation or dropped state variables.
- Offline sampling ablations: W=100 only, W=110/100/90, phase-only, phase+short, phase+long. The original paired order is never removed. Report request counts and aggregate errors from the retained evidence. These are diagnostic only, not permission to reduce the five-point sampling method or temporal channels.
- Reuse SC27H readout, batching, padding, FP16/BF16 weight storage and full TF32 results as existing receipts; do not repeat their grid.

Default: 16 cells, each at most 270 scored requests (90 branch groups), with warmup excluded. `--cells fp32-control bf16-autocast fp16-autocast` limits the experiment to selected arms; `--retained-only` omits new-state confirmation. Full measured candidates that beat the matched FP32 branch and preserve behavior receive independent shadow confirmation; the FP32 branch control is also confirmed. Three different seeds, native ordered legal wait prefixes and bounded planner calls generate three independent pre-action states; phase labels are explicit experimental routes, not claims about world maturity. Full five scales, all three temporal channels, both choice orders and all three intervention arms are preserved on these states. The independent control uses original single-request FP32 forwards. No neural decision is committed. This measures preservation relative to the existing intelligence, not absolute strategic competence or closed-loop outcome superiority. Live campaign admission is a subsequent distinct gate.

## Competence and timing

Retain raw outputs; measure input identity, finite outputs, choice mass, logits, composed probabilities, per-scale probability errors, isolated channel probability errors, material channel intervention sign changes, final pair winners, and opposition preservation. Existing SC27H research limits (0.1 percentage points, 0.001 choice mass, 0.05 logits) are retained. Per-scale and per-channel probability gates are stricter supplemental preservation checks; their failures are distinct from the original aggregate gate. Compact prompts are judged separately because token identity and logits may legitimately change; choice mass and behavior still must be preserved. A passing result is a research candidate only. Report measured request/s, tokenization-inclusive request/s, average tokens, effective seconds per 90-request pair and peak allocated bytes. The separate historical service latency is not treated as current per-request throughput.

## Historical service reproduction

The original trained attention head and executable scripts are not in the supplied main_computer snapshots. The matched decision-head/old Triton comparison is explicitly BLOCKED until the original source, weights and common signed intervention contract can be established. The historical endpoint can be replayed separately **only if the original service is already running** on localhost port 9765:

```powershell
& $py -u -m tools.nanojev_sc27i_recovery_bakeoff --run --historical-only
```

This reads `~/archive/unit_ai_test.json` (override with `--historical-request`), inventories the original scripts under `~/NanoJev/scripts` or `~/NanoJev/source/scripts` (override `--historical-root`), records available exact script copies, and makes a warmup plus 10 requests to the historical local endpoint. It requires `openjev-toy-inference-v1`; any other service is blocked. This does not start or deploy services, use remote endpoints, substitute another trained head, or claim matched competence. Run it separately from GPU bakeoffs. The report records full responses for identity inspection; a schema match alone is not proof of checkpoint or kernel identity.
