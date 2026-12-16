# NJHE11D - Cached information retention frontier

Run from nanojev:

```powershell
$recovery = Get-ChildItem ..\runtime\reports\nanojev-he\NJHE11C -Recurse -Filter report.json | Where-Object { Test-Path (Join-Path $_.DirectoryName 'information-data.npz') } | Sort-Object LastWriteTime -Descending | Select-Object -First 1
python -u .\docker\njhe10i\retention_frontier.py --recovery-report $recovery.FullName
```

The original NJHE11C run directory must include deck.json, information-data.npz and its sidecar, predictions.npz, R00-winner.npz and R14-winner.npz. No Qwen inference or live encryption runs. Artifact and capture hashes, baseline metrics and predictions are replay-checked.

Group removal removes a spectral or positional component across all bins. Orders: native prefix, centered variance, teacher contrast correlation, frozen output contribution and three seeded random controls. Each nested size compares frozen coefficients (omitted feature means absorbed into bias) with a fixed-penalty affine residual refit on the original NJHE11C fit rows only. Reports include raw and paired domain accuracy, teacher agreement, error, variance, component counts and estimated active coefficient counts. The zero-component point is a constant scorer (paired ties, not a random guess).

Output: runtime/reports/nanojev-he/NJHE11D/run-*/report.json and curve.csv. NJHE11C confirmation is now exploratory data; new independent data will be needed to qualify any selected minimum. Retained centered variance is not Shannon information or percentage of donor parameters. This sweep does not vary bin count or test uncaptured directions, and does not claim actual HE speedups. No production or directional changes.
