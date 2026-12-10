# SC15F — Dynamic dependency diagnosis

SC15E found an inexpensive nominal energy realization at the later committed root, but the required energy rose from three to four units before installation completed. All three orders were installed; the objective remained active. The target accumulated energy without increasing net parts stock. These observations do not prove the cause of the production stall.

## Scope

No existing files or authorities are replaced. No neural calls, new campaign, new solver, strategic authorization, or change to the seven bundle applications. The diagnostic admits the specific reported SC15E run (145 sealed frames, final hash `6b89c9b5cbb018aebc1f3dcd3b6864a2e81865f7151a778a52641bd34722dcec`), verifies recorded provenance and replays each recorded action and tick using the existing game bridge. This does not independently reexecute the SC15E executor; its stored snapshots and chain are verified. The prior SC15E executor replay is preserved, not replaced.

* Demand diagnosis: record capacity, effective capacity, damage, project, fleet, recipe input and output, stock, and incident routes before and after every native tick. Decompose nominal energy demand into production, fleet and project terms under the existing demand formula. Include native lab source and aggregate ledger changes for audit. Aggregate ledgers are not per-node accounting.
* Production diagnosis: examine the last two ticks with non-increasing target parts stock. Where conserved domestic stock permits, run isolated ore, energy, and combined top-ups on copied pre-tick states. Require native invariants; report refused or unchanged tests explicitly. These are diagnostic interventions, **not legal game actions** or gameplay forecasts. Changes can affect transport allocation; no exact local gross production or route delivery is inferred solely from net stock. Never publish these states into the campaign.
* Dynamic recheck: call the unchanged SC15E energy solver on each recorded commerce decision and once at the next commerce opportunity after the last recorded tick (legal passive waits only). Compare the remaining installed-route proposal's nominal coverage with the fresh bounded search. The remaining sequence is not altered or executed differently. No-witness within bounds is not impossibility. No ore solver is introduced.
* IPC bakeoff: six or fewer contiguous recorded waits; three alternating paired timing runs. Baseline uses separate legal and apply processes for every action; batch uses one process with the same legal and apply calls per action. Require exact state and receipt parity with the sealed record. No cached legality or authority bypass; no production cutover.

## Run

Archive the exact SC15E results (contents of its report directory, including `summary.json`, `later-root.json`, `execution/step-*.json`). Then apply this repo-relative patch with `new_patch.py` from main_computer. From nanojev:

```powershell
python -m pytest -q --confcutdir=tests tests/test_sc15f_dependency.py
python -u -m tools.nanojev_sc15f_dependency_diagnostic --sc15e "$sc15e" --root "$freshRoot"
```

The output directory must be new or empty. `summary.json` contains the condensed diagnosis, `dependency-evidence.json` contains all replayed tick evidence and counterfactual observations, `native-lab.js` is the pinned native source, and `failure.json` is emitted on an admitted run failure. Native replay and causal probes require the local game laboratory and the full SC15E result archive; neither was available for offline qualification. `PASS_DIAGNOSTIC` means the diagnostic and IPC parity ran, not that production was restored or that a new bundle was qualified.

Offline qualification: 17 passed across SC15A, SC15B and SC15F focused tests. The SC15F fixture tests nominal demand decomposition, stock-conserving interventions, bounded wait batching with fresh legality, stale remaining action rejection, and refusal of unrelated archives. Native timing, feasibility adaptation, and the production cause remain live investigations.
