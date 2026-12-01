# NanoJEV Gamer V1 — Evidence continuation 0134–0137

2026-11-30. Preserve all older evidence; new record is additive. No certified promotion.

## Retained 0136 L2 evidence

Report directory: `runtime/reports/gamer-v1/g1-g2-objective-factorial-0136-116dc70d78b1/`.

- Identity: `116dc70d78b1d1c5e9905ea804e25ceafb8cf9b0f3dccf70125aff71409794db`
- Fit lock file SHA256: `a74d78ced6756eab86e5cb71430fddee7f7cf79dd7604efc6ea0a06b2735b7f5`
- Canonical JSON SHA256 of supplied parsed result: `1502394f1c4e707263dc3f81614f83e3efb3c6352b9dd3617656018311dab8ae` (sorted keys, compact separators; not a claim about the original file's byte hash)
- 0136 source SHA256: `604ef75fd5e9eeb726f640ec779a95e083b340d65cd923e5aa743c8ce093826d`
- 0135 corrected solver source SHA256: `f1e9e3a8a484460cfb1ad9e97784af82d31f815a7c0dab51c225149339217bdf`
- Aggregate arm key `0.01-precise/r000-s1362026`; evaluation SHA256 `4c0f2e2765e81eb6f50eb4c5ec266d0dddeabea428a9a52600b301f8a80fcb1b`.
- Targeted arm key `0.01-precise/r001-s1362026`; evaluation SHA256 `060ddfc768237723067d452451e8c6185c25a9d9921460018ef3139ae7e9b211`.
- Retain the actual per-arm `student.pt`, `fit.json`, `receipt.json`, evaluation and root fit lock. The checkpoint hash and weight-state hash were not included in the pasted result; 0137 reads and verifies them against the original fit lock, not an invented hash. This patch does not back up physical weights.
- Pasted terminal log SHA256 (supplied copy) and exact trajectory below; source reports remain authoritative for further inspection.

### Identity-level additional recoveries (relative to 0133 parent)

Fit preservation: `e9c34af5a41f52eef7ef78b8`. Dev choice and preservation: `c6c048c70c59c3141794c7fa`, `d7cc134fe678292dbcca5a7f`. Two unique dev cases, not four. Fit marked `b923051d89a4ff5eadcb4635` remains missing. Fresh historical marked `52c4c747ea4974bd59b8841d` remains missing. No new fresh primary recovery; 0/0 originally damaged primary cases is undefined. Both-order fresh adverse result must be retained, along with historical `g1_regression`.

### Measured aggregate trajectory

Supplied terminal log SHA256: `0c7a7b206c354cc847c7418cfe4eed8879daec242b07921d58b0bcf4630414d8`.

| Step | Common residual | Fitting retention | Fitting KL | Commit seconds |
|---:|---:|---:|---:|---:|
| 0 | 0.8626146088077987 | 0.8755555555555555 | 0.006932908606608215 | 0.000 |
| 1 | 0.7815244122852428 | 0.8755555555555555 | 0.007219088407190646 | 1210.313 |
| 2 | 0.7282145869975983 | 0.8755555555555555 | 0.006428765411228072 | 2119.344 |
| 3 | 0.6790470408865401 | 0.8755555555555555 | 0.005658526197495261 | 3266.188 |
| 4 | 0.6332000479992165 | 0.8755555555555555 | 0.005098919856449741 | 3622.532 |
| 5 | 0.5906021264569603 | 0.8755555555555555 | 0.004540539655177047 | 3984.328 |
| 6 | 0.5511814872600861 | 0.8755555555555555 | 0.004095943751639635 | 4336.578 |
| 7 | 0.515064092454296 | 0.8755555555555555 | 0.003622338269941303 | 4655.313 |
| 8 | 0.4823400754337292 | 0.8888888888888888 | 0.003289391086456616 | 4979.953 |
| 9 | 0.4540057854669073 | 0.8888888888888888 | 0.002828059247281527 | 5301.391 |
| 10 | 0.4276829374940629 | 0.8888888888888888 | 0.002676657928225049 | 5620.985 |
| 11 | 0.4024815987843962 | 0.8888888888888888 | 0.002376479933758446 | 5949.516 |
| 12 | 0.3856951512239021 | 0.8888888888888888 | 0.002273086338303843 | 6287.063 |
| 13 | 0.3697208933693766 | 0.8888888888888888 | 0.002186692464383974 | 6604.141 |
| 14 | 0.3573788520379685 | 0.8888888888888888 | 0.002026371075170247 | 6911.469 |
| 15 | 0.3476770611406469 | 0.8888888888888888 | 0.001868448879376453 | 7220.219 |
| 16 | 0.3389781170039331 | 0.8888888888888888 | 0.001843495190793025 | 7530.047 |
| 17 | 0.3313572039510265 | 0.8888888888888888 | 0.001722904510222962 | 7836.032 |
| 18 | 0.3254988118826129 | 0.8888888888888888 | 0.001707917947336695 | 8140.828 |
| 19 | 0.3181776539050356 | 0.8888888888888888 | 0.001604747827603986 | 8460.750 |
| 20 | 0.3133813559705953 | 0.8888888888888888 | 0.001585978442069091 | 8783.532 |
| 21 | 0.3064905550929941 | 0.8888888888888888 | 0.001498427934298919 | 9103.985 |
| 22 | 0.3008095938673638 | 0.8888888888888888 | 0.001494638250643076 | 9423.125 |
| 23 | 0.295293740430419 | 0.8888888888888888 | 0.001380013051258489 | 9777.828 |
| 24 | 0.2899399993297838 | 0.8888888888888888 | 0.00136925058698158 | 10108.219 |
| 25 | 0.2848169510231485 | 0.8888888888888888 | 0.001306640100433644 | 10414.485 |
| 26 | 0.2793029198057362 | 0.8888888888888888 | 0.001341449468894004 | 10731.297 |
| 27 | 0.274603468391945 | 0.8888888888888888 | 0.001167747432748893 | 11036.547 |
| 28 | 0.2702235819946619 | 0.8888888888888888 | 0.001220219809812744 | 11346.594 |
| 29 | 0.2663580688683092 | 0.8888888888888888 | 0.001110043635253423 | 11658.250 |
| 30 | 0.2613568574561665 | 0.8888888888888888 | 0.001145705318447855 | 11973.610 |

Aggregate locked after 12077.657 seconds including final receipt work; optimizer loop 11974.469 seconds. Targeted locked after 11270.813 seconds; optimizer loop 10866.516 seconds. Total report 26738.375 seconds. No equal-wall-time gradient comparison in this L2 experiment.

## 0137 prospective evidence

Retain identity, fresh-deck commitment, all block receipts/checkpoints/fit histories, final fit lock, merged trajectory, per-state evaluations and final result. The CPU fixture proves segmented solver equivalence only, not real-model convergence. No 0137 live results yet.
