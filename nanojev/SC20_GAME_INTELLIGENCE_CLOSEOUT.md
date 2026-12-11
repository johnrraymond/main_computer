# SC20 — Game intelligence closeout sequence

## SC20A — Reference cleanup

Requires SC18. Cumulative with SC19E/E1/E2. Keeps native laws, SC18 planner and historical runtime files unchanged. SC19E's research runner defaults to mathematics only; explicit older logit arms remain historical experiments. Its new optional scorer accepts numeric scores, records calls and detail, refuses alteration outside the eligible set and replays native transitions. Prior SC19E source-bound evidence must be interpreted with its original archived source. No automatic admission.

`space_captain_preferences.py` is the narrow adapter from the existing seven-faculty extractor to the exact SC19E2 oracle (2 hypotheses x 4 ticks x 7 faculties, nearest integer 0..1000). The raw weighted difference D remains intact. The proposed game insertion is a separate centered term (D_b - mean(b)*D_ones)/42000, referenced to wait, multiplied by 1/160. The fixed denominator bounds the term without discarding absolute bias strength. Uniform weights make no change, including zero. It removes the common preference component and never changes a prohibited score. This new bounded term is not implied by the earlier mathematics qualification and is not the default policy. Each individual has an independently generated, serialized affix and 0..6 seven-weight shard.

Qualification: native adapter, exact formula, strength, identity, exchange and zero behavior, deterministic individual generation, score bounds and eligibility; no live neural calls. Historical SC19E2 mathematics remains the exact reference, not a second competing oracle.

## SC20B — Use the common mathematical contract in competitive play

Run `python -u -m tools.nanojev_sc20_campaign --root ../runtime/reports/space-captain/SC20B --turns 8 --seeds 62027160 62027170`. All arms share SC18, the same starting worlds, opponents, native law and fixed per-institution affixes. The neutral arm must be exactly equivalent to mathematics. The individual and swapped arms exercise the centered fixed-scale mathematical preference term. Report every exact reference and offset; recompute from the independent integer contrast, and verify all native transitions. This is a test of the insertion's gameplay utility, not a proof of strategic correctness or neural competence.

Optional `--ai16-plan <existing-plan>` loads the existing frozen Wide head for shadow-only binary threshold probes on native forecast pairs, with a fixed question and thresholds -800, 0, +800 in units of 8D. Captures raw output and activations without using them to select actions. Explicit input weights condition the model; this is not an inferred or trained shard. No hidden bias, fitted readout or substitution is claimed. Subsequent learning must separate discovery and holdout individuals, recover strength and test generalization before any decision authority is considered. Model availability is mandatory for shadow mode; no silent fallback.

## SC20C — Isolate the offensive regression and close the release boundary

SC18 preserved security but its directed-hostility campaign underperformed the full SC17L synthesis. Do not conflate security recognition with an ability to exploit opportunities. The two archived campaign streams agree on their first 38 transitions. Replaying that prefix through native game law reproduces the first differing decision (turn index 2, military actor 2). On that same state, the SC18 score selects recruitment at system 5; adding the retained SC17L relative-power term alone selects recruitment at system 0, exactly as full synthesis does. Adding the omitted attack nominee alone does not change the winner. Reconnaissance alone does not change it. The existing 0.4 relative coefficient is retained for the challenger, not re-fitted. Same-state forecasts and security envelopes are checked for exact equality. Every new nominee is evaluated in the best attainable security tier before ordinary dominance. This isolates the first divergence, not all later effects.

Run from NanoJev root:

```powershell
python -m pytest -q --confcutdir=tests tests/test_space_captain_preferences.py tests/test_sc20_campaign.py tests/test_sc20_closeout.py tests/test_sc18_space_captain.py
python -u -m tools.nanojev_sc20_closeout --root ../runtime/reports/space-captain/SC20C --turns 8 --seeds 62027160 62027170 --arms math relative
```

For full isolation, omit `--arms` to include offense, relative, recon and combined. Relative-only is the first priority because it explains the first actual divergence. The default design is two seed sets and three scenarios, width 4 (the historical synthesis width). The matched campaign path retains native legality and replay. Separate counts distinguish the experimental planner's changes from an individual preference scorer's changes. `closeout.json` withholds incomplete, regressive or mixed-tradeoff arms. It requires replicated directed territory gains, continuous capital control, complete native replay and no observed foundation regression; it never changes production policy automatically. Its conservative review policy is a declared engineering decision, not an optimal strategic objective. A successful result still requires review of economic sufficiency, threat coverage and adverse tradeoffs. No model substitution, UI certification or production promotion is implied.

To reproduce the first-divergence audit from the two archived evidence ZIPs, pass `--audit-only --sc18-evidence <archive> --sc17l-evidence <archive>` and a fresh root. The patch also includes the exact replayed position as an offline regression fixture, so the targeted test does not require those archives. No old law, historical SC18 planner, or SC17L runtime file is changed. Historical SC20B receipts remain tied to the SC20B archive's exact source version; this patch extends the common campaign verifier to record planner experiment changes separately.

### Remaining boundaries

* Native prototype smoke coverage and mathematical reference: tested; this is not full playable game acceptance.
* Offensive strategic regression: targeted same-state attribution demonstrated; use the relative-only arm to establish complete competitive recovery and independent-seed non-regression.
* Economic sustainability: historical SC15K/SC16A shortages and attrition, absence of autonomous multistage commitments, and SC18 unresolved joint-loss witnesses remain limitations. No extra solver has been introduced or promoted. Review actual campaign resource metrics and capital security, do not force bundles to demonstrate use.
* Neural substitution: explicit individual bias mathematics and native shadow capture are ready. Learned shards, magnitude recovery from actual backbone activations and improved competitive behavior remain unqualified because the required local model is absent from the supplied source snapshot.
* Full application: only the gameplay prototype was supplied, not the complete game export and user-facing runtime. A whole-game release claim is not justified by this patch.

### Executed SC20 closeout evidence

SC20A: 18 targeted tests passed. SC20B: 12 targeted tests passed; four directed-hostility opening-turn campaigns completed and replayed 76 transitions. All 88 recorded preference rows recomputed exactly by the independent contrast path. Neutral and math native receipts are identical; own and swapped shards each had eight nonzero offsets, but no choice changes. No inference. SC20C: 29 regression tests passed before adding the retained-state fixture; 10 final focused tests passed including the actual native first-divergence regression. Nine existing native JavaScript prototype smoke entrypoints passed (base, crisis, decision, dynamics, narrative, galaxy, laboratory, planning, Set 1 authority).

The full new eight-turn relative-only directed-hostility campaign (seed 62027160) matched **all 144 action keys, all eight tick summaries and the final native state** of the archived full SC17L synthesis; 152 transitions independently replayed, no invalid actions and zero neural calls. Relative-power valuation changed exactly one same-state selection compared with SC18, on turn index 2. Its downstream effects reproduce the archived improvement: territory 6 vs 5, population 78 vs 67, effective capacity 8 vs 7, credits 127 vs 110, inventory 414 vs 382, fleet 10 vs 10. Continuous capital control preserved. The historical directed-hostility regression is recovered for this seed; broader admission remains withheld for lack of independent-seed and scenario coverage. The game has no new default policy. Evidence bundle: `SC20_game_intelligence_evidence.zip`.
