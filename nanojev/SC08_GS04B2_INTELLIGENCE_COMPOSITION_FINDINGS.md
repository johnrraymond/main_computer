# GS04B2 — Intelligence composition: replication, relevance and learned synthesis

## Research requirement

Preserve the user's governing objective: develop focused intelligence which informs decision-level AI. Advisors supply independently examinable knowledge, not orders. Keep the existing game, legal action space, numerical heads and checkpoints intact. Do not introduce a larger hierarchy, affixes, authored decision rules, or new backbone training merely because an earlier experiment failed. The next step is consolidation of demonstrated capabilities.

This document extends `SC08_GS04B_FOCUSED_INTELLIGENCE_FINDINGS.md` with the completed GS04B2A and GS04B2B evidence. It does not overwrite the historical findings.

## Evidence identities

| Experiment | Plan hash | New model evaluations | Qualification |
|---|---|---:|---|
| GS04B2A | `22ab99a9ae5c255f0ccd45f070178969c941078d87158064929f1511c04772cf` | 326 | Fresh seed conditional replication; NOT_REPLICATED |
| GS04B2B | `cf077193ef32ddf3b16d705e901b8b40451b76f3f9a9e291f24b3db7176520b4` | 273 | Retrospective GPU relevance screen; COMPLETE |

Source: user's uploaded summary reports `Pasted text(20261208-235002).txt` (SHA-256 `2baf37b668921ccb9a089ac0a5919f9ef78eec51ccfc01d8901447dc2d2a0af0`) and `Pasted text(20261209-000849).txt` (SHA-256 `726bf03a3273ba0b1ee86560299d596af7693b90b9c1031c54bfde0184de643f`). These hashes identify the uploaded text bytes, not the original on-disk reports. All results concern the same eight decision positions on seeds 62027007–62027010, with one industry and one military position per seed. Conditional replay uses the established four-tick continuation. Neither report establishes survival qualification (zero informative capital or territory-loss opportunities).

## GS04B2A: failed replication is a useful result

The previous GS04B1 historical policy (AB + fixed 0.5 Wide-scalar economic advice) was exactly reproduced at mean regret 0.09583333333333677, compared with historical AB 1.517628205128208. On the new eight positions, however, it failed three of the five predeclared gate checks: lower mean regret, improvement on at least three seeds, and no worse seed. It matched two seeds and worsened two; none improved. It beat shuffled advice and introduced no new avoidable losses, but no loss opportunity was present. The policy remains unadmitted.

| Economic information source | Mean informative pair accuracy | Mean economic domain regret |
|---|---:|---:|
| AB | 0.575878 | 1.368750 |
| Wide scalar | 0.497546 | 1.437500 |
| Observation-only forecast scalar | 0.789384 | 0.406250 |
| Constant | 0.500000 | 2.375000 |

The mathematical forecast is the strongest of these economic estimators, yet its fixed addition to AB produces strategic regret 1.821474, worse than AB 0.928526. Specialized correctness and decision relevance are distinct. Do not infer a failure of the economic forecast merely from this fixed-combination failure.

## GS04B2B: isolate the method of combining advice

| Decision arm | Mean regret | Optimal / 8 |
|---|---:|---:|
| AB | 0.928526 | 0 |
| AB4 | 0.932212 | 3 |
| AB + economic fixed | 1.100080 | 0 |
| Fixed neural both | 1.152083 | 1 |
| Fixed forecast both | 0.742949 | 2 |
| Fixed exact both (privileged) | 0.856410 | 2 |
| Learned AB only | 0.928526 | 0 |
| Learned neural | 1.223237 | 2 |
| Learned forecast | **0.027083** | **7** |
| Learned exact (privileged) | 0.038462 | 7 |
| AB + Wide no advice | 0.718910 | 3 |
| AB + Wide neural advice | 0.801282 | 2 |
| AB + Wide forecast advice | 0.853285 | 3 |
| AB + Wide shuffled neural | 1.716747 | 1 |
| AB + Wide shuffled forecast | 1.501282 | 2 |
| Random | 2.174963 | — |

The correctly associated GPU advice arms beat their shuffled controls and AB but not the matched no-advice GPU arm. The added comparison question itself helped; the incremental benefit of neural interpretation of advice was not established. The learned forecast arm instead combines arithmetic forecast components with the existing AB neural judgments through a fitted linear decision layer. Its 97.08% regret reduction is a result on these eight already examined positions, not evidence of an independently qualified policy. The new GPU probes did not produce the winning arm. No claim of improved neural specialist competence follows from this experiment.

| Seed | AB mean regret | Learned forecast mean regret | Optimal / 2 |
|---|---:|---:|---:|
| 62027007 | 0.703846 | 0 | 2 |
| 62027008 | 1.996795 | 0.108333 | 1 |
| 62027009 | 0.504487 | 0 | 2 |
| 62027010 | 0.508974 | 0 | 2 |

Industry: 0.691667 -> 0.054167 (3/4 optimal). Military: 1.165385 -> 0 (4/4 optimal). The one unchanged suboptimal selection was industry expansion at seed 62027008. The learned forecast improved seven positions and worsened none. Particularly important: seed 62027008 military changed raid:0:11:: (regret 3.776923) to recruit:2:-1:: (regret 0). This is an actual conditional decision comparison, not an assertion that recruitment is always superior.

## Exact winning representation

Let centered rank mean the tie-aware midrank fraction minus 0.5 using the retained GS04A1 EPS rule. For each legal candidate let x = [centered rank(AB), centered rank(military forecast), centered rank(economic forecast)]. Each domain forecast is the mean of the two observation-only hypotheses at checkpoint four, using the existing GS04B1 projection and domain vectors. These are not exact future outcomes. The decision feature vector is [x, indicator(industry)*x, indicator(military)*x].

The ridge solution used eight development positions on seeds 62027003–62027006, regularization 0.1, equal total weight per decision, and centered conditional utility ranks as targets. The coefficients, in feature order, are:

```
[0.07557133140317675, 0.09427383111190668, 0.13052176512895744,
 -0.018171893324536503, -0.08043135897174147, 0.19511777175542652,
 0.09374322472771328, 0.17470519008364802, -0.06459600662646911]
```

For industry the effective coefficients are approximately [0.05740, 0.01384, 0.32564]; for military [0.16931, 0.26898, 0.06593]. Thus the fitted model assigns distinct relevance to the same advice depending on the institution. This is role-dependent synthesis, not arbitrary state-dependent attention or learned long-horizon planning. Inference uses the existing stable argmax. Exact-domain controls used hidden replay outcomes and cannot be deployed. Learned forecast uses observable hypothetical trajectories only. It outperformed the learned exact arm in this small sample; this does not imply forecasts are intrinsically more accurate than truth.

## Research implications

1. A good specialist must be independently examined; a good coordinator must be independently examined too. Neither property guarantees the other.
2. Preserve the distinction between neural extraction, arithmetic forecast information, and the learned decision mechanism. The hybrid system is currently the leading candidate. It is not a fully neural advisor hierarchy.
3. Avoid assuming that more heads, more prompts or fixed weights improve intelligence. Existing mathematical capabilities and representations must earn their place by incremental decision value.
4. Existing development results justify a controlled actual-game pilot, not production admission. Reuse the frozen coordinator without fitting on gameplay. Scope its use to industry and military because those are the only roles examined. Other institutions use AB unchanged. This is an experimental policy definition, not fallback on an error.
5. Continue independently qualified crisis tests in a subsequent tranche. Two ordinary games cannot establish survival competence or optimal long-horizon play. Compare actual game trajectories rather than conditional regret alone.
