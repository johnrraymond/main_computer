# SC07CD — Strategic plan discovery and institutional intelligence

## Scope and acceptance law

Additive mock laboratory. The accepted SC07AB `lab.js`, `exams.js`, and `policy.js` remain byte-identical. They are SHA-256 locked to the accepted source set. No production promotion. A policy receives an actor observation, the legal order list and a declared task briefing (if applicable). It does not receive the authoritative world, reference action sequence, opponent's private treasury, or true hidden fleet. The harness alone evaluates the retained examination predicates against authoritative state. Planning hypotheses are generated from public geometry, observed own state, intelligence records and fixed foreign priors; blockade expiration and unobserved finances are approximations. Each hypothetical order executes using the retained lab authority and resource ledger. Real orders execute only after legal-order checking. Deliberate hypothesis mismatches are counted; never permit an illegal real order. The lab's existing observations intentionally include some public political and economic facts; SC07CD adds no new live access.

## Methods

- 15 profile controls: institutional baseline, mobilization, one-turn exact, one-turn learned, dependency, forward, beam, evolutionary, adversarial, robust, persistent, coordinated, hybrid, negotiated and reactive.
- Candidate generator: rank the complete legal list, then retain a bounded shortlist; dependency adds shortage, production, threat and task relevance; hierarchical additionally accounts for accepted mandates. This is not exhaustive projection of every legal action.
- Forward: simulate ranked continuations for each shortlisted first action. Beam: retain two competing branches per first action at subsequent steps. Evolutionary: three rank-sequence mutations per first action. Search depths 1/4/8/16/32. Default root width 3, optionally includes retained plan continuation. Count transitions, candidates and wall-clock latency; equal depths do not imply equal computation.
- Exact/learned/hybrid compare the same five-axis outcome projections. Exact computes weighted outcome utility, learned uses retained AI17 logits, hybrid adds a bounded rank bonus to exact utility. New projection axes are design proxies; learned weights were not trained on this environment. Check Python/JS raw, utility, logits and choices using the actual qualified checkpoint by default. Fixture/pilot explicitly unqualified.
- Opponent hypotheses: passive/cooperative, reactive, recent observed force increase, hostile-intent response. Minimax uses two sampled branches, robust penalizes their disagreement. Neither is complete game-tree minimax or a full Bayesian intent model. In negotiated/delegated rollout, allied actors are modeled with goal sharing; negotiated adoption depends on loyalty, not free-form negotiation. Actual lab treaties, trade offers, consent, mandates and refusals continue to govern execution.
- Persistent plans retain predicted action sequences, revalidate legal actions, compare expected value with alternatives and either continue, revise or invalidate. Completed sequence is not necessarily completed strategic objective. Campaigns retain per-role utilities/objectives, rather than imposing a single universal civilization victory score.

## Experiment stages

| Stage | Full trials | Method |
|---|---:|---|
| Discovery | 1440 | 15 profiles × 12 exams × 8 matched seeds |
| Components | 1248 | 26 single-axis configurations × 12 exams × 4 seeds |
| Contested components | 112 | 7 opponent/risk configurations × 4 exams × 4 seeds |
| Confirmation | 576 | Four advanced finalists plus two controls × 12 exams × 8 unseen seeds |
| Contested | 288 | Six configurations × 12 exams × 4 seeds, extended duration, active opponents |
| Stress | 288 | Same as contested with supply, technology/mobilization or coalition shock |
| Campaign | 24 | Six competing configurations, four independent seeds, six seat rotations, 32 turns |
| Total | 3976 | All stages |

Select on discovery success, transition count, stable name tie-break; retain adversarial as SC06 control even if short-exam selection excludes it. Confirm seeds are not used for selection. Original exams include fixed challenge responses and receptive counterpart policies in discovery; goals identify desired outcomes, not witness orders. Extended contested/stress examinations activate opponent institutions with retained policies, and may not be solvable for every seed. They are not certified minimax-feasible. Record original deadline and final success separately. In exam stage decisions count focal participating actors; campaign decisions count all actors. Record actual legal order families, trade, raids, deception, succession, supply, attrition, population loss, plan continuation and failure cases, not merely score.

## Run

From main_computer/nanojev, use the same Python virtual environment as SC06:

    & $py -u -m tools.nanojev_sc07cd_planning_bakeoff

Reduced smoke pilot: add `--pilot`; fixture wiring: add `--fixture-only`. Both are explicitly unqualified. Resume with `--resume <report directory>` and the identical flags/checkpoint. Sources and model hash are locked to the journal signature. A truncated final JSONL entry can be discarded; prior completed jobs are reused. `runtime/reports/space-captain-sc07cd/<run>/report.json` is consolidated, with `jobs.jsonl` containing per-trial traces, smoke/parity logs, verification and failure evidence. Unexpected exceptions stop the run and write actor/turn/order/state/trace where available. Failed strategic objectives are experimental results, not harness failures. No retraining or writes to the AI17 checkpoint.

The new plans use the existing prototype authority; SC07AB browser remains unchanged. No new rendering or human-play qualification. The original short exams remain useful diagnostics, not proof of general strategy. Stronger independent scenario generation, more complete partial-observation planning, inter-institutional negotiation, and player experience require subsequent work.
