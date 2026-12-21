# Worker Market Operations (distilled)

One operational doc. Detail: worker-requester-scheme.md,
worker-endpoint-contract.md, worker-backend-ui-shape-audit.md,
worker-ring3-ui-proposal.md.

## Market
Standing worker offer; Hub matches, no bidding. Rings 1/2/3 priced
10/1/0.1 cr/GPU-s, Ring 0 reserved entitled. Price/generated token
k0+beta*C, beta from calibrated alpha. Slots: 50 max, 49 held + 1
open, cache tiers GPU/RAM/disk, smallest-first eviction, suffix =
context-cached, cache lies self-defeating. No preservation promise.

## Reliability
Hub-kept, context-bucketed, effective = 0.4 recent + 0.6 history,
evidence-shrunk to prior 0.50 (anti-Sybil, newcomers below
established). Fail 0.15, success 0.16. Discount dial default 0.75:
effective price = base*(1-dial*(1-reliability)). Below lowest
requester floor = excluded, market working. Bootstrap needs
exploration. Wallet categories low<100, medium<10k, high>=10k
bridged credits; requesters may exclude; category only, no balance.

## Endpoints
Proven: reliability self-query, pong slot advertisement, work
request constraints (min_reliability, exclude_wallet_categories),
409 closest matches. Designed not built: profile update
(dial/base), closest accept/counter, stable metrics.

## UI rule
Design backend shape from UI view first: owner, source label,
unavailable shape per value. Audit shape, implement backend with
unit+functional tests, then audit MCEL presentation (oracle,
fixture, frob, PNG, twiddle). Screenshot outranks backend claims.
Ring 3 view only for now.

## Proof status
Lab stress PASS incl slot pong + wallet exclusion. Slot smoke PASS
with graphs/tuning. UI panel backend-wired unavailable only;
functional/PNG proof pending. Baseline test failures pre-existing
recorded in proposal doc.
