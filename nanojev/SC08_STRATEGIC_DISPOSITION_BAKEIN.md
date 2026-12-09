# SC08 — Strategic Disposition and Bake-In Architecture Bakeoff

## Purpose and scope

The game experience is the objective. Test whether frozen numeric intelligence is more useful modulating strategic dispositions than evaluating each legal order. Do not add a scripted strategy, alter the game law, remove legal actions, retrain a head, introduce affixes, or modify the running simulation policy. The experimental activity partition is the existing first component of each legal order key. Wait is the reference. All legal orders are retained for tactical resolution. A second-level mathematical resolver is part of this experiment, not an established universal intelligence law.

The first qualification is the sealed six-turn small-world replay (`SC08-smoke-sim-01`, seed 62027015). Reconstruct all transitions using the original law, verify the legal lists, reproduce the existing mathematical input panels, and execute every single-order alternative through the recorded subsequent orders. A later illegal recorded order terminates that counterfactual; report its missing outcome instead of penalizing or rewarding it. Do not conflate this with independent adaptive gameplay. The counterfactual metrics are the same as the preceding decision architecture bakeoff.

## Joint design

The fixed structural grid has 864 cells: 3 priors (.25/.5/.75), 3 activity arbitration schemes (shared intervention, normalized relative odds, independent Bernoulli gates), 2 memory rules (reset, exponential smoothing), 2 modulation rules (log-odds, clipped linear), 2 gains (.5, 1), 4 tactical selectors (one-tick utility, four-turn utility, balanced, sampled-hypothesis worst checkpoint utility), and 3 selection methods (family mode, aggregate action-versus-wait gate mode, sampled distribution). Deterministic ties use retained legal order. Sampling is assessed by integrating probability mass exactly, not by a random choice. All metrics are per decision and the probabilistic results are expectations over single-order substitutions. No assumption of independently calibrated neural probabilities is made.

For each activity, a signed modulation z is either derived from an exact mathematical comparison, taken from a frozen neural output relative to its wait reference, or computed from a combination. Log-odds: sigmoid(logit(prior)+4*gain*z). Linear: clamp(prior+0.5*gain*z,.001,.999). Exponential memory: old disposition decays by .5 per actor decision, then add .5 times current evidence for currently available activities; absent activities decay. Subtract the wait disposition. Memory is reconstructed chronologically from recorded observations, not realized outcomes. This is teacher-forced, not counterfactual persistence.

Shared arbitration modulates total intervention probability using maximum non-wait evidence, then distributes that mass by family odds. Normalized arbitration uses neutral prior mass distributed equally among available non-wait families, adjusted by relative odds. Independent gates integrate the exact probability of each number of other open gates and arbitrate uniformly among open activities. In particular, independent neutral 50% gates do not imply 50% aggregate intervention. Family mode selects the most probable family and its highest scoring implementation. Gate mode compares total intervention mass with .5 before choosing the most probable non-wait family. Sample uses all legal implementations with conditional weights exp(4*midrank(tactical score)).

Immediate and terminal use the existing authored one-tick and four-turn forecast utility, respectively. Minimax is the minimum weighted utility across the two supplied hypotheses and two checkpoints, not exhaustive worst-case planning. Balanced uses half terminal utility rank and half geometry rank. Commerce uses the existing seven-faculty, four-checkpoint shifted geometric mean (shift .05); other roles use the minimum of the existing five objective components across their forecast checkpoints and hypotheses. Those are distinct domain representations; the latter is not a new resource-coverage forecast.

### Evidence arms (14)

Five CPU controls: neutral fixed; exact component-win probability of the uniform mean family forecast against wait; half-strength version of that exact modulation; ordinal mean terminal utility relative to wait; ordinal mean geometry relative to wait. The exact component-win probability uses the same rounded panels as the numerical question, with equal checkpoints, scenario weights .65/.35, normalized existing objective weights and half-credit ties. Averaging vectors before comparing them is deliberate: it is a representation of a uniformly chosen activity implementation, not the specific implementation that is later selected.

Nine GPU-backed arms: direct state Wide, direct state LoRA, aggregated probability Wide, aggregated probability LoRA, clipped absolute direct Wide, complementary, shuffled complementary, shuffled direct Wide and shuffled panel LoRA. Direct prompts are compact actor-visible state and an activity name, asking for numerical desirability from 0 to 100 with 50 neutral; no candidate forecasts or destinations are included. Probability prompts ask a well-defined numerical question about the mean activity panels, not individual actions. Both prompts are issued once per available activity (including wait), except forced wait. Frozen Wide native readout and the existing LoRA component-probability ridge share the same capture. The direct LoRA score is a transfer diagnostic, not an appropriately calibrated probability model. The main ordinal arms use midrank difference from wait, with one separately examined clipped absolute Wide modulation. Complementary is half exact math plus half the equal average of the direct Wide and panel LoRA ordinal signals. The half-math control matches the mathematical contribution with neural contribution set to zero. Shuffles permute non-wait neural evidence while preserving wait, mathematical evidence, gain and other architecture choices; one deterministic shuffle per position is a relevance control, not a significance test. Single non-wait families cannot be meaningfully shuffled.

The complete design contains 12,096 configuration/evidence cells (4,320 CPU controls and 7,776 neural-backed cells). Only 526 distinct new prompts are required on the actual replay. Deduplicate prompts across positions, persist sealed readouts by decision, verify token identities, and reuse them on resume. Preflight context lengths without truncation before the first inference. Use the established smoke frozen CUDA model loader and verify its historical source report identities against the replay. Do not substitute a model, use CPU fallback, or infer a result for unavailable scores. The report counts committed unique captures, not failed/uncommitted attempts. Existing source locks are respected. No mandatory call-budget pauses. Run in one invocation; resume with the same command if interrupted. Four GiB disk reserve.

## Evaluation and experimental status

Use turns 1–3 for development selection only. For a next-tick candidate, require full comparable mass, positive mean utility delta, no mean regression in capital population, food, energy, capital count or territory, and no increase in shortages. Report the first three distinct distributions per evidence arm by early utility, late performance without refitting, best early utility ignoring safety (clearly identified as such), safety-first comparable results, and same-configuration controls. Report final-suffix comparability and all realized deltas. These are mean criteria, not guarantees at every position. A mode-selected or sampled policy's modal action detail is not its expected outcome. Late turns share the same historical campaign and cannot establish independent replication. Do not admit a policy automatically. A future small-world qualification must freeze the candidate configuration, compare against existing and math-only controls across fresh seeds, record full trajectories and visual replays, and test different opponent behaviors after establishing basic sustainability. No live qualification is implemented by this tranche; the development screen determines which candidates, if any, warrant it.

## Executed CPU findings (actual uploaded replay)

Plan hash `3679580bb4792b1e03d5a7b4f658a442f93b58efe7b1418f2e81fb6ffef403b2`.

72 positions, 1,476 legal alternatives, 265 activity positions, 526 unique prompts; 4,320 CPU configurations, 1,745 distinct rounded decision distributions; zero new model evaluations. Full replay reconstructed under matching `lab.js`, `planning.js`, `policy.js`, and `decision.js` hashes. Earlier competitive wrapper export differs from recorded wrapper; this examination uses the matching transition law and previously recorded forecasts, not historical wrapper re-inference. All GPU arms remain unmeasured.

| Evidence | Distinct early-qualified | Distinct also passing late criteria |
|---|---:|---:|
| Fixed | 0 | 0 |
| Exact panel probability | 0 | 0 |
| Half-strength panel probability | 0 | 0 |
| Mean utility rank | 0 | 0 |
| Mean geometry rank | 4 | 1 |

The geometry arm `math-geometry/0.75/shared/ema/logodds/1.0/balanced/gate-mode` was in the early-only top three and passed the next-tick mean criteria in both halves. Across all 72 positions, mean next-tick deltas versus recorded decisions: utility +0.0601903, capital population 0, capital food 0, capital energy +0.2361111, shortages -0.0138889, fleet -0.0972222, legitimacy -0.875, credits +1.5138889. Next-tick comparability 100%. Final suffix only 61/72 comparable (84.72%); conditional final utility -0.1563427, capital food -0.0983607, capital population 0. This does not establish a sustained improvement. Several unconstrained utility-leading policies have stronger next-tick results but incomplete comparability or safety regressions. Do not promote them on utility alone. The new CPU findings establish a baseline for evaluating *direct* neural modulation, not a finding that it works.

## Reproduction

Apply the repository-relative archive using the established `new_patch.py` from Main Computer root. This package includes the two byte-identical preceding decision-architecture source dependencies so the prior bakeoff need not be installed separately. The existing smoke and frozen-head research source artifacts remain prerequisites. Stop any active smoke/GS04 research process that holds historical source locks; do not delete locks.

From `nanojev`:

```powershell
& $py -m pytest -q --confcutdir=tests --rootdir=. tests/test_sc08b_disposition.py
& $py -u -m tools.nanojev_sc08b_disposition
```

Default stage runs the entire joint examination. Optional `--stage cpu` reproduces the CPU-only result, and `--replay`, `--root`, `--lab`, `--source-base` override paths. CPU reproduction is not necessary before the joint run. Results reside under `runtime/reports/space-captain-sc08b/SC08-disposition-bakein-01/`: sealed plan, deck, counterfactuals, captures, complete summary-report.json and compact overview.json. No raw activation archive or additional model checkpoint is written. Do not reuse a report root for changed plan/source. Local verification includes all CPU configurations on the real replay and focused regression tests using substitute neural scores. The actual local CUDA model and new prompts' context admission still need to be exercised by the user.
