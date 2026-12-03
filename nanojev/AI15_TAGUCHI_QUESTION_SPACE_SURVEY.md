# AI15 — Taguchi question-space augmentation survey

Approved configuration: 8 questions per mathematical family, 2 per executable game objective, 8 per semantic family, two independent L8 replicates. This campaign is a frozen-weight research survey, not training, certification, deployment or a production promotion.

## Start

From the Main Computer `nanojev` directory, use the NanoJev Python environment (the same environment that ran AI14). Apply repository-relative ZIP patches with `python new_patch.py "$env:USERPROFILE\Downloads\<patch-filename>.zip"` from the Main Computer root, then return to `nanojev`. The AI15 repair replaces only AI15 files and adds a survey-local sampler; it does not edit any existing trainer, native game generator or checkpoint. Run the tests, then build the sealed plan:

```powershell
$py = "..\..\NanoJev\.venv\Scripts\python.exe"
& $py -m pytest -q tests/test_nanojev_ai15.py
& $py -u -m tools.nanojev_ai15 --plan-only --device cuda
```

The printed report directory contains `report.json` and `plan.json`. Resume the plan with:

```powershell
& $py -u -m tools.nanojev_ai15 --resume <report-directory> --device cuda
```

Replace the placeholder with the actual report directory. `--device cpu --threads 2` is the default and avoids using the GPU during other training. Do not run on the GPU while another training run is using its memory; the CUDA bridge refuses admission with less than 3 GiB free, but this is not a guarantee that every subsequent allocation will fit. No model downloads are permitted. The same command resumes an interrupted run; do not change the device, AI14 report, seed, or implementation within an admitted campaign. A device change requires a new plan. A missing checkpoint may be supplied on resume, but an already-admitted head's checkpoint identity cannot change. Optional flags: `--gamer-run`, `--dual-checkpoint`, `--stage1-checkpoint`, `--text-checkpoint`, `--semantic-root`, `--baseline`, `--backbone`, `--activation`, `--format`, `--ai14-report`. If automatic discovery finds more than one dual checkpoint, specify its `best.pt` and, if needed, its parent paths. The Gamer bridge selects the largest finalized covered game registry, then latest finalized report, rather than best accuracy; explicitly supplying a path overrides this default. The default AI14 source is the completed report from the supplied AI14 console log.

## Document-derived population and coverage

| Population | Families/objectives | Survey cases | Separate confirmation deck |
|---|---:|---:|---:|
| Math competency | 10 | 80 | 80 |
| Game mathematics | 146 executable | 292 | 292 |
| G1/G2 semantic reconstruction | 4 | 32 | 32 |
| Total | | 404 | 404 |

The mathematical frontier generator and numerical completion research define the 10 families; signed sums and graph reachability have constructive extensions. Each math/semantic family contains four low and four high cases. Each game objective has one low and one high case, selected by a deterministic representation/magnitude proxy from certified source-native generators. Complexity is a design stratum, not an empirical difficulty score. In the semantic counterfactual family, each high/low stratum contains two original/altered pairs with unchanged binding graphs and shifted character offsets. The scorer measures the pair's joint reconstruction success. The remaining 83 catalog-only game entries are recorded as lacking an executable oracle, not presented as negative results. The Gamer census includes 33 source-native, 58 bounded catalog, and 55 bounded transition objectives, not 146 complete game solvers. Source receipts fingerprint the research documents and core generator implementations.

The 404 question deck and 404 separately seeded confirmation deck have no repeated exact prompt hashes. Available historical certified game prompts are excluded during plan construction; the admitted Gamer dataset is checked again at runtime. Exact prompt disjointness is not a proof of template or latent-problem independence.

### Historical population exhaustion

The native `core_allocation` generator has only 21 possible original prompts (seven singleton values and three signed margins). Historical datasets can exhaust it completely. AI15 first draws 24 native candidates, then up to 24 additional candidates if fewer than two are available. If the native candidate pool is still insufficient, the survey-only `nanojev_ai15_game_sampling.py` expands numerical operands using deterministic positive dilation, preserving the original prompt template and mathematical objective. Probability-only objectives instead receive distinct rational probability values. The original native anchor is regenerated and certified, the expanded domain is checked using the native validators, the answer is independently recomputed by the original oracle and compared with the factor reconstruction, and the complete expanded record is regenerated for integrity. Matrix payoff dilation preserves the original preference and tie structure. These cases have separate AI15 expansion provenance, including the native anchor hash and scale; they do not masquerade as historical native training samples. This is an explicit out-of-support numerical generalization stratum, not an in-distribution claim. The low/high proxy is still applied within each selected candidate pool. No historical prompt exclusions are relaxed, no question family is dropped, and the confirmation deck excludes the survey deck. `report.json` records the count of expanded cases per split. Planning failures are written as `PLANNING_BLOCKED` with a concrete diagnostic; a failed unsealed plan requires a new run.

Regression validation includes complete exclusion of the 21 native core-allocation prompts, deliberate exclusion of all 48 initial native draws for each of the 146 executable game objectives, tamper detection, and a full survey/confirmation plan with historical core-allocation exhaustion. No claim of universal historical training exclusion is made for the legacy math or semantic readers.

## Intervention and readouts

The L8 matrix uses length (32/128), order (ordered/shuffled), donor distance (same/other research group), and placement (before/after the native question). Two independently seeded donor replicates share the nested prefix within each length comparison. Donor generation receives abstract procedure requests only; neither the target questions nor their labels are passed in. Identical donor bodies are refused. Historical verified AI14 bodies, when the report is available and identity matches, form a separately labeled transfer control outside the L8 estimators. They are inserted before the native question. That tests transfer, not an exact reproduction of AI14's in-thinking-block arrangement.

Baseline: unaugmented native prompt. The vocabulary comparator uses the original AI14 pinned Qwen model with empty thinking. The native numerical and semantic readouts retain their checkpoint/backbone contracts. The splice preserves original token IDs and, for semantic readers, original span coordinates; no labels, intermediate oracle tables, or generated math formulations are passed to the head. Native readout parity is checked before evaluation, and a context overflow blocks a condition rather than truncating it.

| Readout | Admitted input scope | Target |
|---|---|---|
| Qwen vocabulary comparator | 80 math + 292 game questions | Root integer/rational, exact representation, or game scalar |
| Legacy dual numerical: direct and complex | 16 literal/signed-arithmetic questions | Native literal or next reduction (not arbitrary root answer) |
| C0 Wide frozen Gamer LoRA | 292 game questions | Certified scalar answer |
| G1 0115 + G2 0116 integrated | 32 semantic questions | Object, binding, or full graph exactness, with F1 diagnostics |

Other historical readout architectures, including independent alternating-register precision heads, are not bridged by this implementation. Unsupported question/head combinations are counted explicitly. A suffix on the causal G1/G2 reader is a negative control at the original token coordinates. The survey has 6,868 unique question-condition configurations, not 6,868 total model calls; multiple eligible readouts, historical transfer controls, donor generation, parity checks and independent confirmation add work. A legacy next-step label and a root-answer label are never conflated. The initial 2-game-case-per-objective design estimates exploratory effects, not reliable objective-level confidence intervals.

## Evidence and selection

Outputs are under `runtime/reports/nanojev_ai15/<id>/`:

- `plan.json`: deterministic deck, factors, source receipts, ground truth for the scoring process. Predictor API receives only public question fields. This is logical isolation, not an adversarial process sandbox.
- `donors.json`: separately seeded token inventory, provenance, checksums and capture failures.
- `predictions/<head>/<split>/`: atomic, individually hashed prediction shards; saved successful shards reused on resume. Failed conditions can be retried without changing the admitted question/donor assignment.
- `<head>-<split>-scores.json`: exact correctness, normalized and absolute error where applicable, sign/rounded/within-5%-error diagnostics, semantic F1, counterfactual joint exactness, elapsed seconds, and paired activation displacement for native readers. Semantic displacement uses mean original-question final-layer activations; dual/Wide use their captured native readout vectors. No vocabulary activation-vector logging or separate mantissa/exponent decomposition.
- `<head>-<split>-atlas.json`: per-family and high/low paired effect estimates, correction/regression counts and rates, error changes, L8 main effects only from complete squares, smaller-is-better diagnostic, and separate historical transfer results.
- `report.json`: admission identity, supported and unsupported counts, selected survey configurations, final campaign status.

Selection is made solely on complete survey squares by net paired accuracy improvement, then lower regression count, then row index. Only selected configurations receive independent confirmation augmentation; all eligible confirmation questions also receive a native baseline. Confirmation results do not reselect a winner. The Resolution IV array aliases pairs of two-factor interactions; resolving those requires a separate full factorial or foldover experiment, not an interpretation of the L8 as independent interaction estimates. The campaign does not automatically promote anything, fit a head, or perform a follow-up factorial.

## Local validation and limitations

The source-only archive permits the census, oracle/generator checks, exact label and token-splice tests, deterministic donor selection and mocked paired/resumable execution. No live checkpoint weights or installed model cache were supplied. The native readout bridges therefore require their real checkpoint admission and parity checks on the target installation before any result is considered evidence. A blocked head or condition is not interpreted as incorrect mathematical reasoning. `COMPLETE` means the executable survey and applicable confirmation runs completed, not that the hypothesis was confirmed. Historical transfer failures are recorded separately from the required L8 completion gate.
