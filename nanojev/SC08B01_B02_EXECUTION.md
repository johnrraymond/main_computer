# SC08B01–B02 — Affix-conditioned numerical execution pilot

**Historical B01–B02 implementation record.** The updated executable is documented in [SC08B03–B04 experiment status](SC08B03_B04_EXPERIMENT_STATUS.md). Its current options, metrics, context and recovery behavior supersede the historical operational instructions below. The original evidence contract remains.

This executable pilot follows `SC08_AFFIX_COMPETITIVE_RESEARCH.md`. It supersedes the old SET1 JSON realization experiment as the route to live competitive research, without modifying its historical evidence or its existing command. It is not a certificate that the governing game or research requirements have been achieved.

## Mechanism

- A new 100-byte random seed is mapped to an ordered 88-word affix by the existing SET1 encoder. One substitution is chosen independently of fitness, restricted to valid 800-bit encodings. Ten independently randomized enemy affixes are generated and recorded by default. Later coverage scheduling must explicitly address the position restrictions imposed by this encoding (especially position one).
- Raw mode inserts the 88 words directly into the established AI15 native numerical readout. Completion mode uses the full frozen FP32 Qwen3-0.6B checkpoint and the existing native generation mechanism with a free-form description prompt. The decoded continuation is retained verbatim; no JSON, keyword extraction, field schema, generated-rule validation, or prose repair is performed. Natural termination and reaching the token cap are both recorded and accepted for this representation experiment. A genuine generation failure is not substituted. Completion mode inserts only the completion, not the source words. The tokenizer and the machine JSON RPC are not linguistic interpretation of model output.
- The actual retained AI15/Gamer Wide numerical head and its original frozen backbone/adapter are loaded through `nanojev_ai15_native.open_wide`. The exact Wide identity recorded by the existing AI16 plan must match; no arbitrary checkpoint, fitted replacement, structured-only AI17 head, teacher, or heuristic fallback is admitted. The original full Qwen description generator and the Wide head's retained adapted backbone are distinct roles. No weights are trained or modified. Hugging Face offline mode is enforced.
- SC07AB `lab.js` remains the authority over observations, legal orders, transitions, and invariants. SC07CD `planning.js` constructs two approximate worlds from the actor's observations, not hidden live truth. Each currently legal order is projected in both worlds; a missing projection blocks the decision rather than quietly restricting legal choices. Projection uses a one-turn horizon with no other projected orders. This is not a claim that the hypotheses accurately forecast the full campaign.
- Each candidate's role, actual observed current values, legal action, objective weights and two projected vectors are supplied to the numerical head as a game-shaped utility question, consistent with the AI17 Wide numerical task. The 65/35 weights on the two hypotheses are fixed pilot assumptions, not calibrated likelihoods. The exact teacher utility is not supplied or used to select a winner. Actual finite Wide output scores determine the argmax; ties are resolved by authority enumeration order and recorded. No heuristic is used for candidate filtering or decision fallback. The game bridge revalidates the complete ordered legal set, score vector, state hash and argmax before executing the selected action. The effect of the affix on the head is a hypothesis, not an assigned word-to-action map.

## Execution order

From `nanojev`:

```powershell
& $py -m pytest -q tests/test_sc08b_competitive.py tests/test_sc08_set1_inference_conformity.py
& $py -u -m tools.nanojev_sc08b_competitive --plan-only --seed 77
& $py -u -m tools.nanojev_sc08b_competitive --seed 77
```

The default is the raw matched-state probe: two affixes, same initial state and military actor, all legal orders scored independently, actual game action applied in each independent branch. `--plan-only` needs Node and the game sources, but no model. The live probe requires the existing local AI16 plan and its Wide checkpoint lineage. If your AI16 plan is elsewhere, pass `--ai16-plan <path-to-plan.json>` explicitly. The default is the same path used by AI17. A missing dependency or changed artifact is an actionable blocker, not permission to silently choose a different model. No GPU checkpoint was distributed with this patch.

Once the raw probe has completed, run the paired representation experiment using the same seed:

```powershell
& $py -u -m tools.nanojev_sc08b_competitive --mode both --seed 77
```

For bounded autonomous competition after the probe is qualified:

```powershell
& $py -u -m tools.nanojev_sc08b_competitive --mode raw --campaign --seed 77 --opponents 10 --turns 4
# Add --mode both in place of --mode raw for paired raw/completion campaigns.
```

The laboratory is a fixed six-polity authority, with 36 actors. Ten enemies therefore means two independent five-enemy cohorts, not ten simultaneous enemies. 10–100 opponents are supported in multiples of five. Each cohort uses a matched seed, seat, enemy affixes and game law across treatments. All actors, including the enemies, use the same head; the enemy conditioning stays raw and identical across both subject modes to isolate the subject transformation. Every actor acts before a round advances. The campaign may be costly because every legal candidate is numerically scored; commerce can have over a hundred legal actions. There is no artificial wall-clock generation cutoff. A game RPC has a separate 120-second infrastructure safety timeout with diagnostics. Campaign runs are optional and are not required for the first causal probe.

## Evidence and gates

Reports are written under `runtime/reports/space-captain-sc08b/<run>/`. The design, dictionary and source lineage, exact conditioning, raw completions, token/input/activation hashes, prompts, scores, authoritative decisions, transition hashes, game events, outcomes, and failures are retained. Every candidate observation and every decision is appended durably. Campaign checkpoints store the most recent authoritative state and completed game records; this pilot does not automatically resume interrupted campaigns or aggregate cross-run estimates. No old SET1 output is treated as a new result.

- **B01 representation:** demonstrate that raw and verbatim completion reach the same numerical readout as alternate conditioning, preserving arbitrary text (including invalid JSON). Report both natural and capped generation as such.
- **B02 authority:** actual numeric score vector drives actual executed order, and state/invariant receipt proves execution. A matched mutation is compared at identical observation and candidate order, including input/activation/score differences, action differences and state differences. A null change is retained. Hash differences alone are not statistically certified semantic effects.
- **Competitive pilot:** fixed-horizon territorial fitness is predeclared (sole winner 1, tied leader 0.5, nonleader 0). Record all polity totals and leaders, rather than force a winner. Paired deltas, means and medians are computed across cohorts, not treating five interacting enemies as five independent observations. The difference in raw/completion mutation effects is descriptive. A single mutation or two cohorts cannot establish dictionary-level power, uncertainty, robustness or generalization.
- **Not certified:** unrestricted game-interface exposure, permanent Borg-like assimilation, human command continuity, full dictionary/position coverage, multi-start persistent morphing, predictive holdout generalization, or linear end-to-end complexity. These remain requirements of the governing document. The current observer-only hypotheses and numerical utility question are a proposed transfer path to be tested, not proof of autonomous strategic intelligence.

## Local validation boundary

Tests use the actual supplied game authority and injected numeric vectors to verify exact order execution, conservation, stale-state and wrong-order rejection and a complete 36-actor round. Mocked native inference verifies that raw and non-JSON completion can select different legal actions, without asserting that the trained model actually does so. The existing SET1 inference-policy tests are retained. The separate game and NanoJev snapshots were exported at 20261205-210357; game hashes match the earlier successful SET1 report. The supplied NanoJev snapshot lacks some imported historical training/game-library modules and live AI16 checkpoint artifacts, so native Wide inference and actual competitive outcomes must be tested on the operator's existing installation.
