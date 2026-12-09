# GS03A1 — Bounded intelligence recovery screening

The original GS03A recovery experiment allocated 8,965 rows and 8,028 distinct prompts to each of two backbone modes. This revision screens the same hypotheses with a much smaller initial budget. It is additive: the original runner, original sealed deck, game laws, existing model, LoRA, historical head and original captured activations are not modified. The original full run remains resumable with its original command and directory. Stop it before starting this screen. No deletion or automatic promotion is performed.

## Budget and selection

Hard row ceilings (train 600, development 180, examination 240, regression 120) total 1,140, so at most 2,280 native forwards across LoRA and base Qwen before reuse. Duplicated prompts reduce that upper bound. These are ceilings, not promises of exact row counts. Selection is deterministic and label-blind on the original sealed deck. All ten synthetic mathematical families are represented in train/dev/exam. AI15 scalar, historical and fresh game groups, and strategic counterfactuals are sampled by source/family; the screen does not cover every original game objective. All matched mathematical groups and all legal actions in a selected strategic position remain intact; existing split boundaries are preserved. Prefer smaller strategic groups for screening economy, prioritize ruler and military GS03 regression groups. Expensive commerce positions may be omitted. Require at least two strategic training groups and at least one in every other split; report exact realized family and world coverage. No strategic label or exam result is used to choose positions. This is a screen, not independent qualification of general competence.

Both frozen representation modes and the original extraction/readout/head arms remain. Fresh and continued Wide, fresh/continued revised objective, separate sign/magnitude, pairwise, joint, outcome and multidimensional consequence heads are trained under the same reduced schedule. Default 300 optimizer steps (evaluation at 0, 50, 100, 200, 300); 12 sampled groups per minibatch, two entries per group. One seed. Further training or a larger examination requires a later experiment informed by this screen; do not alter the sealed plan. The original training routine is preserved in the new module with the revised evaluation schedule and log namespace. All model inputs remain activation-only with empty conditioning; no prose parsing or hidden-state outcome information is used in the prompts. Base mode means adapter disabled, not an alternative model. Report all selected heads and controls, not just an aggregate winner.

## Cache compatibility

The original deck and plan must exist. Match its recorded plan and deck hashes, source hashes, GS01/GS03 lineage, head identity, context, device and dataset. Verify loaded backbone tensor fingerprint, tokenizer signature, adapter/head identity, precision, exact token sequence, chunk key and SHA-256, array shape and finite values. Reuse only prompts in verified committed blocks. Import individual selected rows into a new local cache, preserving scores and extraction values. Missing uncommitted blocks require fresh inference; corruption or identity mismatch fails explicitly. Existing local blocks are reused on resume. Lock both parent and screen to prevent simultaneous writers. Parent chunks and receipts are not rewritten. Parent lock file is acquired/released. `capture-report.json` separates imported parent activations, reused local activations, and newly evaluated prompts per backbone mode and invocation.

## Run

Apply the new ZIP from repository root via `new_patch.py`; then use the existing NanoJev native Python environment. A prepared/interrupted original `GS03A-recovery-01` is required. The new root is separate.

```powershell
cd "$env:USERPROFILE\main_computer"
python new_patch.py "$env:USERPROFILE\Downloads\nanojev_GS03A1_screening_revision.zip"
cd nanojev
& $py -m pytest -q --confcutdir=tests --rootdir=. tests/test_sc08b_gs03a_screen.py
$base = "$env:USERPROFILE\main_computer\runtime\reports\space-captain-sc08b"
& $py -u -m tools.nanojev_sc08b_gs03a_screen --campaigns "$base\GS01-bakeoff-01" --gs03 "$base\GS03-baseline-01" --screen-from "$base\GS03A-recovery-01" --root "$base\GS03A-screen-01" --stage run
```

Use `--stage prepare` for a CPU-only report if desired; `--stage capture` stops after feature capture. Repeat the same run command to resume. Read `prepare-report.json`, `capture-report.json`, `partial-report.json`, and final `report.json` in the new root. Keep the parent directory until the experiment is complete. The actual reuse count depends on which old blocks were committed and which questions are selected. No live GPU capture has been executed in the patch development environment. Tests cover budget/group isolation on a representative synthetic parent deck, receipt checks, mixed import/live extraction with a test model, local resume, source/model drift rejection and short real PyTorch training. The original GS03/GS03A regression suites were run unchanged.
