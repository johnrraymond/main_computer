# SC08A — Open component invention and generalization discovery

## Objective

Use random conceptual buckets as entropy for model-authored executable game components. Do not enumerate a fixed list of allowable mechanic families or supply an inventor's reference solver. Discover actual legal solutions through competition and measure whether structural reasoning avoids ordinary search. A failed invention or unsolved component is a research result, not an infrastructure failure.

This is an additive laboratory, not a production galactic integration. The accepted SC07AB lab.js SHA-256 must match the retained baseline. SC07CD files are not changed.

## Run

From the main_computer root apply the ZIP using `python new_patch.py "$env:USERPROFILE\Downloads\SC08A-generative-component-discovery-bakeoff-patch.zip"`.

From `nanojev`, use the existing NanoJev virtual environment:

```powershell
$py = "..\..\NanoJev\.venv\Scripts\python.exe"
& $py -u -m tools.nanojev_sc08a_discovery_bakeoff
```

The default model is `gemma4:26b-a4b-it-q4_K_M`, and the default Ollama endpoint is `http://127.0.0.1:11434`. Set `--model`, `--examiner-model`, and/or `--ollama` to override. The same model may be used for all roles, but sessions are separate; a separate examiner model is preferable for independent review. Model digests are checked at the start/end and on resume. No retraining or AI17 checkpoint is required. No external API is required. If the requested model is unavailable, the runner fails explicitly instead of silently substituting a model.

The default live smoke: 4 independent buckets (3, 6, 12, 24 words), one invention per bucket, two discovery instances per component, six held-out instances (two per size 8/16/24). Up to 296 trial rows, excluding VM audits. Each accepted invention requires six model requests: invention, review, initial solver, repair, transfer and code-only solver. Requests may retry on malformed responses. Increase with `--buckets 8 --inventions 2` for a broader pilot. `--full` schedules 32 buckets x 3 inventions, 16 held-out instances per accepted invention (four per size 6/12/18/24), and up to 15,744 trial rows. Do not launch full until the pilot shows enough viable components and useful gaps. Runtime is not established for live inference.

`--dictionary <path>` accepts an alphabetic word list, one word per line. The bundled word list is extracted from CMUdict (license beside dictionary.txt). It includes names, inflected words and uncommon vocabulary; it is not a semantic ontology. The generator receives no fixture code or predetermined mechanic templates. `--seed` controls bucket and instance generation, `--budget` controls oracle calls (default 768), and `--seconds` controls per-instance planning time (default 15). Expanded beam gets 4x oracle calls and 2x planning time. Model synthesis time and token counts are recorded separately from online execution and independent replay. These are different compute resources; do not interpret a raw oracle-call comparison as an equal total compute comparison.

Use `--resume <report-directory>` with identical flags and source/model digests to reuse completed per-instance files and model responses. Failed model responses are retained, not silently retried on resume. Start a new run to regenerate inventions. Interrupted individual trials may be repeated. Reports are under `runtime/reports/space-captain-sc08a/`. Terminal status COMPLETE means the experiment completed, not that generalization or game readiness passed. `researchOutcome` distinguishes candidate search gaps, viable components without a gap and no viable component discovered. No-solution outcomes remain visible.

## Executable greenfield contract

A model invents source in a bounded interpreted Python subset with `initial(seed,n)`, `actions(state)`, `step(state,action)`, `goal(state)`, and `score(state)`. It defines a novel technology or mechanism, its causal rules and strategic utility. There is no fixed mechanic enumeration, no AI17 projection or planner requirement, and no inventor solver. The contract is currently a fully observed deterministic transition problem, not an adversarial partial-observation world. The model is encouraged to invent meaningful feedback, not to plant arbitrary secrets or deliberately handicap search. Source, spec and accepted/rejected responses are retained.

The independent examiner receives the invention and emits its own `verify(initial,final)` predicate and acceptance/rejection rationale. The host audits repeatable initialization, legal actions, deterministic transitions, unchanged inputs, trivial initial goals and consistency of the goal and independent verifier on sampled traces. Every claimed solution is replayed with authoritative legal-action checks and verified. Neither source review nor sampled agreement is a formal proof of correctness or solvability. The discovery bakeoff establishes feasibility through actual successful executions. No witness actions or examiner code are shown to solvers. Inference roles are independent requests, not necessarily independent learned models.

Generated programs are interpreted, never eval'd/exec'd as host Python or JS. No imports, attributes, host APIs, filesystem or network access, external callables beyond explicit oracle bindings. Bounded syntax, depth, values, AST size, fuel, wall deadlines, action counts and oracle calls. This is a restricted application-level interpreter, not a certified OS sandbox; do not replace it with native arbitrary code execution. The model server is a trusted local dependency. State must fit JSON. Guest code may implement any algorithm expressible in this subset, not unrestricted Python. Solver code may examine the supplied source/spec, derive an algorithm and optionally use the metered oracle. Every output is replayed against the authoritative component, never directly accepted as a state mutation.

## Competition

* random: randomized rollouts;
* beam: width 8;
* beam_wide: width 64;
* beam_expanded: width 64 with four times the oracle budget;
* best_first: bounded best-first graph search;
* synth: independently model-authored source-aware algorithm;
* repair: model-authored algorithm after receiving its own discovery outcomes, not hidden answers;
* transfer: model-authored algorithm with reusable abstractions from earlier successful discovery runs (no held-out answers or performance selection);
* code_only: model-authored algorithm without the semantic bucket/spec, but with executable source and sample state.

Broad small search (beam width 2048, still bounded) is an extra discovery control. A rejected or missing solver is counted as a failure for each assigned instance. All solver programs freeze before holdout replay. `candidateSearchGap` requires the same generated solver to succeed on all largest held-out instances while all five ordinary search controls fail without execution errors. It is an initial screening criterion, not evidence of intrinsic intractability, not a proof of model generalization, and not an assertion that search cannot be improved with source-aware heuristics or specialized algorithms. Later comparisons should include those stronger controls, independent component families, greater compute sweeps and genuinely withheld causal structures. The code-only comparison is not a perfectly masked semantics control, because source names and code may reveal semantics. The first component has an empty transfer archive. Transfer should be evaluated on later inventions and contrasted with cold-start synthesis; the pilot does not establish transfer causality.

## Game attachment

The host bridge tests an admitted, replay-verified solution against a same-seed SC07AB counterfactual. The trusted Node adapter applies a legal industrial expansion order versus wait, advances the unchanged shared authority for four turns and checks resource invariants and material consequences. Generated programs never receive live hidden game state or direct mutation privileges. This is a bounded proof of a strategic capability gate: all new inventions currently attach to the same industrial authorization, rather than arbitrary novel world transitions. It does not add an automatically played alien technology into every campaign or qualify new unrestricted game mechanics. Further integration should admit different capability effects and meaningful opportunity costs through shared authority, after experiments demonstrate viable novelty.

## Verification and interpretation

```powershell
& $py -m pytest -q --confcutdir=tests tests/test_sc08a_discovery.py
& $py -u -m tools.nanojev_sc08a_discovery_bakeoff --fixture-only
```

The fixture deliberately uses a hand-authored triangular binary constraint system with a terminal-only score, separate verifier, and structural back-substitution algorithm. Its solver is given to all four model arms in fixture mode. This verifies that the experiment can detect a known gap, not that a model generated an invention or discovered a solver. The fixture is never included in live generation prompts and never qualifies as live evidence. The retained SC07AB smoke is rerun on every invocation. Local testing included a mocked Ollama protocol run; this is not live model validation.

The key live research question: can a model invent a new executable problem and independently synthesize a scalable solver that solves withheld instances when conventional search fails under defined resource bounds? Keep all proposals and outcomes to avoid selecting only favorable examples. Distinguish model generation cost, online computation, simulator calls, final legal replay and actual host consequence. Do not declare beam search universally unusable or compare human intelligence from this pilot.
