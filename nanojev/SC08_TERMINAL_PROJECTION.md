# SC08 terminal fitness projection — retrospective pilot

Objective: calculate the terminal matched affix fitness difference from a prefix state without evaluating every remaining actor's model. This is not decision-level reconstruction. The reference comprises the original B05-pilot-77 and CPU continuation: four transitions, two trajectories, eight matched blocks and 16 one-round worlds, raw affixes only. The source manifests bind the game authority. No source or existing B05 receipts are changed.

Run from nanojev (the two study paths can be original directories or their ZIP exports):

```
python -m tools.nanojev_sc08_terminal_projection --study <GPU study> <CPU study> --root <runtime report dir> --cuts 0 6 9 12 18 27 36 --methods wait
```

The projection reads only the exact state at the specified cutoff. The wait control executes legal wait actions for all remaining actors and applies the real tick law. The optional expected-utility control selects remaining actions with the existing observation-derived arithmetic utility (belief 65, rule expected); it is affix-blind and runs ordinary game mechanics without native model calls. The terminal reference and suffix candidate counts are read only for scoring. The report checks plan/receipt hashes, game source hashes, checkpoint chains, paired enemy identities, and fitness-vector agreement with recorded reference. It is restricted to one-round raw campaigns and the six contiguous actors per polity layout. It is not a complete independent replay or a cryptographic certification of the entire historical model execution.

Result: wait at cut 0/6/9/12/18/27/36 recovered all 47 matched metrics in 3/5/6/8/8/8/8 of eight blocks. Expected utility at 0/9/18/27/36 had the same counts. Neither control recovered complete absolute-and-relative vectors before all 36 actions. Focal-end cuts 6 and 12 recovered all eight blocks, using 6404 of 25620 historical candidate model calls (75.00% avoided). Original cumulative evaluation times 64997.57 s vs retained 16578.81 s; these are historical counterfactual accounting, not a measured live speedup. The new probe itself uses zero model calls.

The subjects occupied the first two seats and all six focal actors had acted by these cutoffs. Three blocks had all-zero fitness deltas. The finding is conditional on this early placement, single round, fixture, raw affixes and limited sample. It does not establish that the model's own choices can be predicted without evaluating them, or that future opponent responses can generally be omitted. CPU/GPU comparisons retain separate device provenance. Before admission, predeclare focal-end and evaluate on fresh independently seeded matched campaigns, with later seats and longer horizons as separate tests. Preserve the original exhaustive reference and report failure, including nonzero metric signs, not just aggregate equality. No additional acceleration experiments or retraining are required to perform that validation.
