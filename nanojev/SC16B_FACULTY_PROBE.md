# SC16B — Reuse the previously examined economic faculty

## Evidence and scope

The current SC15K Wide interface asks for an arithmetic mean of eight geometrically compressed values. The archived 122 applied decisions (including 36 nested commerce decisions) contain 780 unequal-mean eligible pairs, of which the Wide readout orders 278 correctly. Inversion orders 502 correctly, which does not establish correct numerical recovery or strategic usefulness. No sign or weight is changed.

Use prior research rather than inventing more prompts. `SC08_GS03_INTELLIGENCE_RESEARCH_FINDINGS.md` records 0/6 arithmetic and 0/6 weighted aggregation witnesses and 7/9 probability witnesses, but those are different specialist head configurations and not evidence that the deployed Wide itself has 78% probability accuracy. `SC08_GS04B_FOCUSED_INTELLIGENCE_FINDINGS.md` records the actual Wide economic probability arm's conditional domain regret of 0.450 versus 1.5375 for Wide scalar, across four examined historical positions. Its exact probability control was 0.2625. The fit-selected economic scalar advisor also improved strategic regret when combined with AB in that small retrospective study. Neither establishes independent live admission. Military specialist results did not justify using Wide instead of mathematics.

This patch reuses `nanojev_sc08b_gs04b1.make_prompts` exactly, with the economic score (vector index 3) from actual responsive trace ticks 1 and 4 and the existing wait reference. It evaluates the existing economic scalar and hypothesis-win-fraction modes, only on industry and commerce frontiers. The fraction is a count across two equally weighted conditional hypotheses, not a calibrated probability of actual future events. For eight-tick decisions the first four ticks are reused, matching the SC15K neural window. Original atomic and virtual candidate identities and the original dominance eligibility set are retained. No game orders are executed.

Preparation audits the immutable archive checkpoint hashes and calculates exact target and random controls. Select the earliest informative applied case for each of industry and commerce in each consecutive two-turn block, without using model scores or selected outcomes. This yields 12 cases (54 candidate occurrences), at most 112 unique new prompt evaluations including a recorded scalar parity witness. Score all finalists, but compare only eligible ones. Single fixed original-order tie break for candidate regret; the exact scalar arm is an in-sample conditional target optimum by construction. A four-tick conditional economic score is not total strategic utility or actual downstream truth. Use no automatic authority change, no retraining, no extra planner, no full game. Compare original recorded hybrid choices, math, raw readout, exact scalar and probability, and random expected regret. The original numerical agreement is separately reported. The live run uses the existing frozen model loader and checks historical readout and token hashes before new captures. Fail closed on parity failure.

## Execution

Apply repo-relative ZIP from main_computer with new_patch.py. From nanojev use the same Python interpreter as SC15K:

```powershell
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$base = "$env:USERPROFILE\main_computer\runtime\reports\space-captain-sc08b\SC16B-$stamp"
& $py -u -m tools.nanojev_sc16b_faculty_probe --archive "$env:USERPROFILE\Downloads\SC15K-20261210-121152.zip" --root "$base"
```

`--prepare-only` reproduces the backend audit without model loading (use a separate empty output root). Full inference requires the existing SC15K frozen model and original source reports. All output remains in the specified report directory. The report is diagnostic; neither exact-target agreement nor reduced conditional regret suffices to establish strategic benefit. The existing default mathematical intelligence remains unchanged. No prefunk selection or Gamer V1 family-specific deployment is asserted because the completed AI15/AI16 per-family native result shards and model weights are not in the supplied exports. Source documentation contains the family formulas but not a verified current-head performance matrix for all those families.

## Backend verification

The complete supplied SC15K checkpoint archive was parsed and its payload hashes verified. The 12-position deck and exact conditional controls were generated using the real existing prompt constructor. Four focused tests passed; the mocked capture test is not a live model result. Fresh model inference is the only unresolved execution step in this probe.
