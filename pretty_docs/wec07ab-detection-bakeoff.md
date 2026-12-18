# WEC07AB2 — Independent Byzantine detection only

```powershell
python -u -m tools.wec06c_smoke --trust-model-manifest --bakeoff
```

Reuse the qualified runtime and AB1 exact-input cache. Add `--semantic` for an
optional independent model verdict. No new downloads, model, or Docker build.
Without `--bakeoff`, WEC06C6 remains unchanged.

The WEC07AB live run established that all returned neural evidence alone could
be forged. AB2 removes receipt creation, full-logit spooling, receipt detectors,
random subset audits and their probability-first hybrids from the bakeoff.
No Worker-provided neural evidence is consumed. Sampling-only checks cannot
establish coverage of unchecked positions, even when the small fixture passes.

The retained methods are the bounded task oracle (task-specific), independent
final-answer replay, independent full-trajectory replay, and optional independent
semantic verdict. The Monitor reconstructs its own prompt; the candidate final
answer must match the independently decoded content. No mutation position is
provided to the detectors. The oracle checks 0..20 and restricted AST syntax;
unsupported syntax is rejected. Neither model replay nor semantic judgment proves
correctness of arbitrary outputs or guarantees resistance to all adversarial
answers. Final-only replay does not validate supplied reasoning.

Each repeat generates two natural answers (thinking/no thinking) and constructs
one controlled corrupted answer for each. The old stale/forged evidence arms had
identical candidate content; they now collapse into a single corrupted case.
The report counts two attacks and two controls per repeat, not four independent
attacks. All retained methods use Monitor-generated computations. The independent
cache retains original measured times and is fresh each repeat. No logits are
spooled or persisted by the bakeoff. No sample-only timing estimates are ranked.

The primary metric remains worst observed detection seconds, with best, median,
full evaluation time, detection count and false positives. Only zero misses and
zero false positives on a complete fixture qualify for `qualified_ranking`;
`ranking` also records unqualified independent methods. Task-specific and generic
winners are separate. No result is a generalized security certification.

Reports: `runtime/reports/ring3-verification/WEC06C/`. Live performance remains
unqualified until the harness runs on the actual model.
