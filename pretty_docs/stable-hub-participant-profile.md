# WEC05BF1 — Coarse participant disclosure and compact instruments

## O — Privacy and perception

The Hub owns exact economic and historical observations. The Agent receives scoped random participant references, coarse statistical ranges and coarse experimental estimates, not raw wallet identities or exact private facts. A profile is explanatory context, not execution authorization, independent verification or calibrated correctness. Preserve the same interactive decision boundary and estimator mathematics.

## F — Disclosure contract

`main_computer/stable_hub_participant_profile.py` is a pure shared projection with an immutable configurable `DisclosurePolicy`. Default boundaries:

| Statistic | Disclosed ranges |
|---|---|
| Completed and failed requests | 0, 1–9, 10–99, 100–999, 1,000–9,999, 10,000+ |
| Fixture verification count | 0, 1–9, 10–49, 50–99, 100–999, 1,000+ |
| Outstanding responses | 0, 1–9, 10–99, 100–999, 1,000+ |
| Credit balance | 0, under 1, 1–99, 100–999, 1,000–9,999, 10,000+ |
| Fixture match rate | Insufficient sample below 10 checks; otherwise 0–49%, 50–74%, 75–89%, 90–94%, 95–99%, 100% |
| Proxy estimates | Nearest 5 percentage points; unknown remains unknown, never 100% |
| Age and last verification | Unknown; the fixture does not establish actual participant age or live verification timestamps |

For fractional balances the positive credit amount is floored to its whole-credit bucket; values under one are distinguished from zero. Rates use the integer floor of the ratio. The rate sample threshold and rounding are privacy design choices, not experimentally established anonymity thresholds. Exact estimates are recomputed and checked internally before rounding. A 100% fixture match-rate range does not mean a current response is verified or 100% trustworthy. Completion and failure counts are not independent correctness evidence.

The checkpoint projection `wec05be.pseudonymous-bucketed.v2` contains only aliases, rounded assessments, bucket labels and requested historical responses. Only the requested bounded sequence and its participating profiles are copied into a campaign, not the entire outstanding history. Older campaigns containing precise statistics or wallet identities are refused by the new projection-version gate; restart from the unchanged private original capture. The exact facts, exact scores and original operator-side checkpoint remain untouched. A run may still infer lower bounds from its own observations, and combinations of public ranges can enable correlation. The change is data minimization, not proof of anonymity or differential privacy.

## M — Presentation and qualification

The MCEL row contract adds a typed read-only profile list. The shared circumstances renderer arranges the profile on the left and three vertical proxy meters on the right, all on the same 0–100 scale. Approximation markers and accessible meter descriptions identify rounded values; unknown meters use a dash rather than zero. Historical compact messages retain only disclosed scores. The expanded inspector uses the same profile. Other legacy WEC metrics retain their original horizontal presentation. The smoke host and production Hub routing, payment, settlement and verification policies are unchanged. The projection is exercised at the offline lab boundary; no live Hub endpoint is implemented here.

Run the profile, checkpoint, and default browser qualification tests. Start a new interactive checkpoint campaign after updating. No checkpoint regeneration is needed. Live Hub deployment and requester-scope privacy qualification remain separate.

## WEC05BF2 — Decision-oriented participant presentation

The primary conversation must present the actual request and returned answer before supporting circumstances. Bounded addition fixtures render as a readable equation request, with the original JSON retained under provenance. The returned answer is prominent and remains separate from its verification status. Only a short prefix of the random campaign participant slug appears in the heading; its full pseudonymous reference remains in provenance. No wallet address is restored.

The profile distinguishes three independent observation families and one participation status:

- Operational reliability: completed requests and execution failures; separately reported truncations/timeouts, when available. The current historical fixture does not classify failure subtypes; their values are unknown, not zero. Accurately reported truncation, timeout or infrastructure failure is not by itself evidence of dishonesty.
- Trustworthiness evidence: separately bucketed synthetic reference matches and mismatches, unverified responses and match-rate range. A mismatch does not establish malicious intent. Fixture evidence does not establish live correctness or authority.
- Economic standing: bucketed credit balance; not a proof of correctness.
- Hub eligibility: independent of all scores. A conclusively established malicious wallet must be excluded across the cluster by the Hub's authoritative wallet-based admission policy, not by a browser or Requester decision. The UI must distinguish an authoritative blackball status from suspicion and unknown eligibility. No local override or blackball operation is granted here. The offline fixture reports `Not assessed`; there is no live Hub eligibility decision. Existing records without an eligibility field display `Unknown`. Hub enforcement, evidence admission and authenticated notification remain separate implementation requirements.

The three vertical meters remain rounded economic/completion proxies, not reliability-only or correctness probabilities. Historical reference matches/mismatches are disclosed using existing verification count buckets. Joint ranges may narrow underlying possibilities; this remains data minimization rather than an anonymity guarantee. Additional statistics and unavailable fields are expandable. Historical safe bucketed observations remain readable without invented counts; because the disclosure source is part of the checkpoint engine digest, start a new campaign rather than resume a paused run from the previous engine. The original capture is unchanged. No financial effects, estimator formula, routing or Hub admission behavior is changed.

## WEC05BF3 — Initial eligibility and evaluator separation

Supersedes the BF2 active-profile mismatch and eligibility presentation. The
lab initializes its active population using only observed historical reference
outcomes: any wallet with an already established mismatch in the bounded
arithmetic fixture is excluded from the initial eligible population. A fixture
mismatch is treated as a disqualifying trust violation **for this experiment**;
this is not a general inference of malicious intent from an incorrect LLM answer.
The original captures are immutable, including their historical observations.
No new capture or rewriting of historical events is needed. The historical
fixture generator continues to produce a raw history; eligibility is enforced
at the initialization/projection boundary, not simulated retroactively during
historical generation. Catalog, preview and run use the same eligible pool.
Inconsistent recorded mismatch counts fail closed. An empty eligible workload
cannot run. The selection rule does not read the evaluator-only file, hidden
behavior classes, expected answers or unobserved defect labels; outstanding
answers remain unverified and may be defective. No hidden ground truth is
passed to the machinery. The original response bytes remain available for an
explicit reference comparison.

Only eligible participants receive a pseudonymous active profile. Verified
mismatches, redundant total check count and match-rate display are removed
from that profile: known violations cannot be present, and a historical 100%
match rate would not be a useful indicator of current correctness. Verified
matches and unverified response ranges remain visible. The eligibility label
`Eligible (fixture)` refers solely to initial offline admission. Execution
failures, truncations and timeouts are operational reliability observations;
unknown failure subtypes remain unknown. The three wallet proxies are unchanged.

The projected campaign schema is `wec05be.pseudonymous-bucketed.v3`. Existing
v2 campaigns must be restarted from their original unchanged checkpoint, not
silently resumed under different eligibility rules. This stage does not add
blackball notifications, dynamic exclusion following a newly discovered
mismatch, retrospective repair, or production Hub enforcement. Explicit
reference checks still record their existing scoped receipts. Live Hub
blackball authority is a separate implementation gate; fixture eligibility
must not be represented as production authority.
