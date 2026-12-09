# GS04B2B — Contextual relevance of specialist advice

## Objective

Determine whether the existing numerical intelligence can interpret the relevance of military and economic advice in the context of an actual decision, rather than adding advice with a fixed domain weight. Advisors remain informational; AB retains its independent baseline. This is a bounded diagnostic, not a new architecture or a deployment.

GS04B1 economic advice reduced regret from 1.517628 to 0.095833 on four reused examination positions. GS04B2A reproduced the original policy exactly but did not replicate the improvement on eight new positions: AB 0.928526, AB plus economic 1.100080, AB plus both 1.152083, forecast economic plus AB 1.821474, exact economic plus AB 0.914744. The observation-only mathematical economic forecast achieved domain regret 0.40625 compared with AB 1.36875 and Wide scalar 1.43750. Thus specialist accuracy and integration value must be evaluated independently. The earlier GS04B learned exact-two-domain control attained zero regret on four positions; that does not establish general optimality.

## Frozen GPU experiment

Use all eight GS04B2A cases, seeds 62027007–62027010, two institutional roles per seed, all 56 legal actions. Import sealed AB, AB4, original economic and military scores and forecast scalar economic values. Recompute the observation-only GS04B1 hypothetical forecast and verify economic forecast parity; obtain its military component without replay truth. No source reports are modified.

Every candidate, including AB's reference action, receives the same probability-style comparison prompt, asking whether it is strategically preferable to the reference under the stated continuation. The reference is the stable maximum of original AB. The acting institution's observation is derived by the existing GS04B observation authority. Each arm receives the same observation, order identifiers, general ranks and question. Additional candidate/reference military and economic ranks vary by arm:

- no-advice: no specialist ranks;
- neural-advice: archived Wide scalar economic and formula-Wide military ranks;
- forecast-advice: mathematical observation-only terminal score ranks for both domains;
- shuffled-neural and shuffled-forecast: jointly permuted ranks from the corresponding source, preserving inter-domain associations but breaking candidate association. One deterministic permutation per case/source; not a statistical permutation test.

The frozen Wide head evaluates every prompt through the established native numeric capture path. Its scores are treated as ordinal judgments, not calibrated probabilities. Evaluate both standalone Wide and AB plus 0.5 times the centered Wide rank, with no fit on the examined positions. The latter retains AB and matches the prior fixed residual coefficient; it is a test arm, not a policy admission. Maximum 280 unique new prompts before deduplication (56 × 5), hard ceiling 400 per invocation, complete case admission and resumable sealed captures. CUDA is required; execution identity and token lengths must match prior accepted settings. No hidden replay labels enter any new prompt. No generated text or parsing, new gradient training, model changes, affixes, game-law changes, or candidate pruning.

## CPU comparison controls

Retain the previous GS04B2A arms, and add fixed two-domain controls for archived neural, observation-only forecast and privileged exact ranks. Fit the original GS04B regularized global/role-block coordinator on the eight earlier GS04B/B1 development cases (seeds 62027003–62027006), keeping specialist representations fixed. Compare learned AB-only, learned neural, learned forecast and learned exact-two-domain controls on the eight GS04B2A positions. Exact components are privileged offline diagnostics and are never supplied to the GPU or deployable arms. Because the old specialist choice is already fixed and all earlier cases are now development data, this is not a new specialist-selection or cross-fitting experiment. The learned controls may reverse the AB ranking; compare their performance to unchanged AB and AB4.

## Readout

Record regret, optimal decisions, avoidable capital and territory losses, per-seed/per-role results, and the fitted coordinator coefficients. Verify exact GS04B2A aggregate and gate parity from its sealed results. For each correctly associated GPU advice arm, compare its residual policy against AB, the identical no-advice residual, and the corresponding shuffled residual. Check for newly introduced avoidable losses. Scores are sealed before loading examination replay results. The report is under runtime/reports/space-captain-sc08b/GS04B2B-advice-relevance-01/summary-report.json. A failure or budget pause does not imply an intelligence result.

Interpretation: if correctly associated advice outperforms both no-advice and shuffle, that supports a contribution of contextual advice interpretation on these positions; it does not establish independent reliability. If the learned exact-domain control improves but observation-only advice does not, distinguish forecasting and integration limitations. If even privileged advice does not help, reconsider the integration mechanism or the limited domain representation. Compare learned and fixed controls before proposing additional neural training. Because all examination positions have already been analyzed and contain no survival-loss opportunities, fresh seeds and meaningful survival crises are required before admission. No new architecture is selected or admitted automatically.

## Local acceptance

Five dedicated tests plus 21 prior focused-advisor regression tests passed in the exported laboratory environment (26 total). Local acceptance uses substitute native scores, not real GPU inference. Tests cover full candidate sets, invocation budget, candidate-associated vs shuffled advice, seed-separated fitting, invariance of deployable scores to changed examination truth, and the observation boundary using actual game code. Native GPU execution, tokenizer length admission and integration with the current checkout remain to be verified by running the experiment.
