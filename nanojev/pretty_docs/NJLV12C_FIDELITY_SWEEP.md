# NJLV12C — fidelity boundary and recovery screen

Research only, continuing NJLV12B. No runtime or admission changes.

Run from NanoJev with the existing NJLV12A checkpoint:

```powershell
python -u -m tools.nanojev_fidelity_sweep --checkpoint "$env:USERPROFILE\Downloads\NJLV12A_qwen06b_four_class_pilot.safetensors"
```

The frozen pinned Qwen model tests caps from zero to 40% relative per-token
RMS. All four labels are evaluated on four calibration prompts. Batched
teacher-forced clean continuation checks require every greedy token to
match the clean autoregressive reference. A zero cap checks for numerical
drift between execution paths. The largest tested cap passing all 16
calibration trials is selected; this is a grid maximum, not a continuous
or universal guarantee. Fidelity need not vary monotonically.

Warm-start training at the chosen cap uses the original tiny training corpus,
32 optimization steps, balanced labels and a clean distribution penalty.
Retain the trained channel only if it preserves all calibration completions
and improves pooled recovery. Lock the choice before measuring eight
separate validation prompts. These have distinct text, not necessarily
distinct topics. Run actual sequential greedy inference for the locked
candidate on all four labels. Also measure a zero-mark control using
teacher forcing. Only local compute and FP32 payload are timed; no
network or serialization. The 25% class guessing baseline is balanced.
The data is small and correlated within prompts. No conclusion of
cryptographic security or completion binding is justified.

## Fine grid

```powershell
python -u -m tools.nanojev_fidelity_refinement --checkpoint "$env:USERPROFILE\Downloads\NJLV12A_qwen06b_four_class_pilot.safetensors" --output .\njlv12c-refinement.json
```

This separate follow-up screens 1%, 1.25%, 1.5%, 1.75%, and 2% with the
original channel, then checks the refinement candidate on the same eight
validation prompts as the coarse sweep. This is a reused evaluation set,
not a new independent holdout or cached autoregressive confirmation.
