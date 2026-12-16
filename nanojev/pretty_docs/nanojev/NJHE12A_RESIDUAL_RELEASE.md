# NJHE12A — Frozen gameplay residual research release

By John R. Raymond

The exact evaluated residual pack is released separately from NJHE10J2 and CLEF. Do not retrain, change directional responses, promote production defaults, or publish raw gameplay evidence. The publish driver verifies the original release and exact residual artifacts, reconstructs the 102-label ridge fit from the four training shards, checks the original experiment report and independently rechecks saved CKKS responses. The original pack's `used_seeds` includes reserved evaluation seeds for future exclusion; the four actual training shards are checked independently. The publication contains both the residual and consolidated model, the immutable parent weights and encoder, and unchanged inference/HE source files. It uses a separate public research repository with an immutable tag and downloads the committed files to verify them. Conflicting existing contents or tags are refused.

From `nanojev`:

```powershell
python -u .\docker\njhe10i\publish_gameplay_residual.py --publish
```

Omit `--publish` for a local export only. The expected run is `runtime/reports/nanojev-he/NJHE12A/run-20261216T042239Z-b63ca00e`; keep its worker and HE receipt directories intact. The existing local NJHE10J2 release is required. Publication uses the local Hugging Face authentication and requires write access to `johnrraymond/NanoJev-HE-Affine-Residual`. The pinned tag is `njhe12a-gameplay-residual-20261216` (UTC date). The verified local payload and publication receipt are stored under `runtime/reports/nanojev-he/releases/njhe12a-gameplay-residual-20261216/`.

Observed matched-seed inference timing: original HE 106.17 ms per scoring readout; trained HE 117.39 ms; native unencrypted Qwen 75.19 ms. The trained model's declared strategic utility exceeded both baselines on two held-out six-round campaigns. One campaign was tested live encrypted: 4,644 trained readouts, no clear fallback, no action or trajectory differences versus clear trained scoring. The circuit retains 6,147 scoring coefficients and zero secret multiplicative depth. This is a research release, not production admission or proof of broad strategic superiority.
