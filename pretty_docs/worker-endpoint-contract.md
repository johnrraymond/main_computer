# Worker Endpoint Contract (Ring 3 first)

Status: step 2 of integration plan, 2026-12-20. UI builds against
this contract; Stable Hub integration follows. Ring 3 views only for
now; Ring 1/2 later, Ring 0 reserved entitled with no market view.

## Existing endpoints (proven)

### Reliability self-query
`GET /api/hub/v1/workers/<worker_id>/reliability`
Returns bucketed reliability: per context bucket
(small<=2k, medium<=8k, large<=32k, huge>32k) effective score,
recent EMA, historical rate, samples; overall sample-weighted with
worst bucket named. Seeded compute: failure 0.15, success 0.16,
history blend 0.6, prior weight 20, bootstrap prior 0.50.

### Slot advertisement publish
Worker live-session WebSocket `worker.pong` carries
`market_advertisement` {slots: [{session_id, cached_tokens, tier,
switch_time_s}], open_slots}. Hub normalizes (max 49 held + 1 open)
and persists on market record. Proven in lab stress.

### Work request with market constraints
`POST /api/hub/v1/work/requests` work fields: ring, model,
capabilities, max_price, session_id, context_tokens,
min_reliability, exclude_wallet_categories
(low <100, medium 100-<10,000, high >=10,000 bridged credits;
unknown wallet = low; exact balance never exposed).
No exact match: 409 worker_not_live with closest_matches
(hard vs negotiable requirements, misses named/quantified).

## New endpoints to implement (step 4, documented now)

### Worker profile update
`POST /api/hub/v1/workers/<worker_id>/profile`
Auth: worker MSK. Body: {discount_dial: 0.0-2.0 (default 0.75),
base_price: {amount, unit: "credit"}}.
Effective price = base * (1 - dial * (1 - effective_reliability)).
Profile is durable in the shared Hub store (`worker_profiles` section,
account-keyed) so every Hub sees it; the Worker page publishes dial/base
in its live-session market profile and readback shows the Hub-acknowledged
values (`profileSource: hub-published-profile`). Selection applies the
dial to the advertised price by context-bucket reliability; the candidate
price is that effective price, so hold/settlement charge it directly.
Response: stored profile + computed effective price per bucket.
Errors: 400 dial out of range, 403 not owner.

### Closest-match accept / counter
`POST /api/hub/v1/work/requests/<request_id>/closest/accept`
Body: {worker_id} from a prior 409 closest_matches offer.
Resubmits work bound to that worker if still live/fresh; otherwise
409 with fresh closest_matches.
Counter: resubmit original request with relaxed negotiable
requirements (max_price, min_reliability, exclude_wallet_categories
subset); hard requirements (ring, model) cannot be countered away
silently, only explicitly changed by requester.

### Stable metrics read
`GET /api/hub/v1/market/metrics`
Aggregates for tuning re-bind and UI: workers live by ring,
reliability distribution by bucket, wallet category counts,
selection outcomes (exact/closest/none), completed work tokens,
global earnings, price efficiency. No per-wallet balances.

### Wallet category visibility
Search/selection responses carry `wallet_category` per candidate
(low|medium|high). Requester UI offers exclusion checkboxes;
excluded categories sent as exclude_wallet_categories.

## UI contract (Ring 3 worker view)
Reads: reliability self-query, slot advertisement (local scheduler
snapshot), profile (dial/base/effective), credits earned.
Writes: profile update only. Everything else read-only.
Values shown must label source: Hub-kept reliability, local slot
inventory, calibrated parameters. No assumed/fallback values
presented as live.

## Worker diagnosis (why no jobs)
`GET /api/hub/v1/workers/<id>/diagnosis` — Hub collects market aggregates
(live workers, reliability distribution, samples); worker asks why they may
not be receiving jobs. Ranked reasons with evidence and worker lever:
not_live, reliability_below_prior, reliability_below_market_mean,
base_price_high, slots_full, wallet_category_low,
no_market_demand_evidence, no_blocker_found. Aggregates only, no per-wallet data.
