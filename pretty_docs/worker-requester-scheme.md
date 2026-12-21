# Worker/Requester Scheme — Updated Requirements

Date: 2026-12-20. Status: synthesized design, simulation-proven, not yet
implemented Hub-side. Supersedes lease/preservation-time framing.

## Problem

Workers disconnect as chat context grows because attention over history
dominates cost. Measured on qwen3:0.6b (2026-12-20): decode time per
token t(C) = t0 + alpha*C, alpha ~4.25us/context-token; speed falls
~117 tok/s at 607 context to ~6.2 tok/s at 36k. Prefill (rehydration)
p(C) = a*C + b*C^2, ~13.8s at 36k. Attention is ~98% of session
GPU-seconds at large context.

## Calibration

- Worker calibrates itself against its model/hardware: warmup inference
  first (warm-time compute), unique-nonce prompts (defeat prefix-cache
  reuse), context sweep, median reps, diagnostics to stdout.
- Fits t0, alpha, prefill a/b; derives margined QoS advertisement:
  max context, speed floor, rent beta. Honest workers auto-populate QoS
  they can keep. Reference: tools/worker_calibration_smoke.py.

## Advertisement and slots (unified leasing)

- Each worker has 50 advertisement slots. Held caches occupy at most 49;
  one slot is always open for new work.
- An open slot is an advertisement at 0 cached tokens. It is claimable
  only by presenting actual work; it cannot be reserved or squatted.
- Advertisement per slot: session, cached tokens, tier
  (GPU/RAM/disk), context-switch (restore) time.
- No preservation-time guarantee, no lease timers, no breach punishment
  for eviction. Holding a session is a slot allocation priced by
  opportunity cost. Market closure and slot squatting are impossible
  by construction.
- Advertisement cap (50) is anti-spam: workers spend slots on active
  caches only.

## Matching

- Requester states session and context token count. Hub ranks workers
  by suffix = context - cached, pricing suffix prefill + switch time.
- New work and continuation are the same operation at different cached
  values. Worker chooses whether to accept.
- Simulated: 81% cache hit rate, ~80% prefill cost saved vs no affinity
  (8 workers, 24 requesters). Saturation (~128 requesters) is capacity,
  not policy: more workers or slots.

## Cache management

- Tiers GPU/RAM/disk with advertised switch times; pressure demotes
  before evicting.
- Eviction smallest-cache-first. Large caches are expensive inventory
  (quadratic rebuild); evicting them under pressure destroys value
  (bake-off: saturated prefill saved 33% smallest-first vs 3%
  largest-first).
- Scheduler admission control: caching a new chat spends a held slot;
  decline when incumbent sessions perform better.

## Pricing

- Per generated token: k0 + beta*C, beta derived from measured alpha.
- Beta proportional to alpha makes worker revenue/GPU-second
  flat-to-rising in context; holding sessions is the worker's most
  profitable move. Requester jumping saves no rent (history pushes
  with the request) and adds rehydration latency. Clamping context is
  the requester's priced lever.
- Frontier: worker earnings vs requester benefit cross twice; lens
  where both stay spans beta margin ~0.75x-2x fair price (participation
  thresholds assumed until live data).

## Enforcement

- Requester sends only the suffix (backfill withholding). A worker
  lying about cached prefix cannot produce a correct continuation;
  result is fraudulent on its face, settlement fails. Wrong-prefix
  cache is equivalent to empty cache. No detection apparatus needed;
  blackball is consequence for repetition, recorded as a scoped
  Byzantine-ledger finding.

## Simulation

tools/pricing_simulation.py, bare run integrates: session economics
(stay/clamp/jump), cache-affinity market (unified slots, tiers, switch
time), scheduling bake-off (eviction x load), worker/requester
frontier. Writes self-contained HTML, prints fully qualified path and
file URI.

## Open

- Hub-side advertisement/matching implementation.
- Calibration against production-size model.
- Idle-time pricing if RAM-tier holding proves costly.
- Live participation thresholds for frontier lens.
- Production chat/inference; HCE01 x WEC06C convergence at C/D/G.

## Price calibration (2026-12-20)

Ring 1 price is the market numeraire. Ring 0 is reserved for entitled
requesters/workers and is not a market signal. Assume 10x across rings:
ring1 = 10, ring2 = 1, ring3 = 0.1 credits per GPU-second at reference.
Beta = alpha * ring_price; k0 = t0 * ring_price. Implemented in
main_computer/worker_market.py (RING_PRICE_CREDITS_PER_GPU_S,
beta_for_ring, k0_for_ring). Earlier simulation assumed 100 cr/GPU-s,
i.e. 10x the Ring 1 reference; absolute credit amounts scale down 10x,
ratios and frontier shape unchanged.

## Gestalt (2026-12-20, end of day)

What was built, in one place. Simulation first, then Hub, then lab proof
at each step; numbers below are simulation-bounded defaults, not constants
of nature, and real Hub stable metrics should re-bound them.

### The market
- Worker makes a standing offer (market profile: rings, models, price,
  capacity, slot advertisement, calibration). Hub finds a free worker
  meeting requester requirements; worker does not bid per-request.
- Slots unify leasing, cache inventory, and new-work admission: 50
  advertisement slots, at most 49 held, one always open; open slot is an
  advertisement of 0 cached tokens, claimable only with actual work. No
  preservation promises, timers, or breach punishment. Market closure and
  slot squatting impossible by construction.
- Matching by suffix = context - cached prefix; requester sends only the
  suffix, so cache lies are self-defeating (wrong prefix = empty cache).
  Tiers GPU/RAM/disk with advertised context-switch time; smallest-first
  eviction; advertised caches capped at 50.
- Cache-affinity market simulation: 81% hit rate, ~80% prefill saved.

### Pricing
- Attention rent is ~98% of large-context session cost. Price per
  generated token k0 + beta*C, beta = alpha * ring_price, k0 = t0 *
  ring_price, t(C) = t0 + alpha*C from worker calibration smoke.
- Ring 1 price is the market numeraire (Ring 0 reserved for entitled
  requesters/workers, not a market signal). 10x across rings:
  ring1 = 10, ring2 = 1, ring3 = 0.1 credits/GPU-second.
- Frontier lens: beta margin 0.75x-2x fair is where both sides stay
  (participation thresholds assumed, unmeasured live).

### Reliability (Hub-kept)
- Hub keeps metrics across the stable; reliability is Hub-observed, not
  self-reported. Bucketed by workload context (small<=2k, medium<=8k,
  large<=32k, huge>32k) plus overall (sample-weighted, worst bucket
  named, sample counts travel with scores). A worker fragile only at
  large context shows 1.0/1.0/0.22/0.24; one global score would hide it.
- Asymmetric update: failure drops score faster (0.35) than success
  raises it (0.08). Symmetric window let a 30%-bad worker look 77%
  reliable in simulation.
- Keyed by durable wallet identity, never connection id (conn-id keying
  reset scores every reconnect; fixed and lab-proven).
- Worker self-query: GET /api/hub/v1/workers/<id>/reliability.
  Requesters/matcher see the bucket score for their workload.
- min_reliability is a request requirement alongside ring/model/price.
  New workers start at prior 0.8; floors above that mean proven-only.
- Reliability discounting dial (worker-side): price = base *
  (1 - dial*(1-reliability)). Suggested default dial 0.75, bounded by
  20-seed simulation sweep (best damaged-but-fixed recovery/revenue;
  higher gives away price, lower starves rehabilitation, still-broken
  workers never recover at any dial). Floors protect demanding
  requesters; discounting rehabilitates through the undemanding segment.

### Closest match
- When no worker meets requirements, Hub offers closest matches with
  misses named and quantified. Requester supplies hard vs negotiable
  requirements; defaults ring/model hard, price/reliability/suffix
  negotiable. Distance weights price 1.0, reliability 2.0, suffix 0.5
  (defaults, unmeasured).
- Beam search width 512: 10k workers ~5 ms/request, top-3 exact on
  sample; dimension-by-dimension pruning destroys accuracy (0/20 at
  100k), combined partial distance before pruning required. Beam bounds
  scoring, not the hard-filter scan: 100k needs maintained ring/model
  partitions, beam inside the partition. The index is a kept metric.
- Hub 409 worker_not_live carries closest_matches. Lab-proven.
- Stale live records expire from selection/closest after 10 minutes
  without pong; pong refreshes freshness.

### Lab state
- Real Stable Hub lab PASS 15/15 proofs (--verify-stress --auto-cluster,
  auto-start added): advertisement persisted, suffix selection, cross-Hub
  handoff, reconnect, earnings/claim, settlement batch bridge-gated,
  ledger private, reliability recording/query, closest-match offer.
- Lab had drifted from five Hub contract hardenings; each failure was
  real drift. Run the lab or it rots.

### Open
- Live worker advertising real cache inventory; beta pricing in Stable
  Hub settlement; slow-result partial reliability outcome; early-
  termination-on-disconnect recording; selection ranking by effective
  cost (price/reliability); maintained partitions for 100k; idle-time
  pricing; live participation thresholds; production chat/inference.

## Reliability compute (seeded 2026-12-20)

Hub-kept, bucketed by context (small<=2k, medium<=8k, large<=32k,
huge>32k), overall sample-weighted with worst bucket named.
Seeded by tuning loop in `tools/worker_slot_scheduler_smoke.py`
(243 combinations, 3 seeds). Objectives completed work tokens and
global earnings agree rather than trade off; price efficiency
disagrees (harsh scoring manufactures discounts for requesters at
network expense). Marginal effects: failure rate dominant lever,
success rate second, history blend helps, exploration is bootstrap
insurance, prior weight near-flat.

Seeded values in `main_computer/worker_reliability.py`:

- Bootstrap: raw score 1.0, zero samples; effective selection score
  shrinks toward prior. **Prior = 0.50** (user decision 2026-12-20).
  Newcomers are not rewarded as much as older established souls;
  50% sits below established workers, above undemanding requester
  floors, and makes identity reset unprofitable for anyone
  recovering above it (anti-Sybil). Design range considered
  45%-80%: higher favors onboarding/growth with reset incentive,
  lower favors veteran premium/identity integrity with slower entry.
  Prior may become a Hub-published parameter moving with network
  maturity.
- Failure rate 0.15, success rate 0.16: gentle failure, fast
  recovery. Discounted recovery works above requester floors;
  below the lowest floor exclusion is the market working.
- History blend 0.6: effective = 0.4*recent EMA + 0.6*long-run
  historical rate, then evidence shrinkage (prior weight 20).
  Veteran bad luck does not erase history; deterioration still sinks.
- Discount dial default 0.75 (earlier sweep): price =
  base*(1 - dial*(1 - effective reliability)).

Caveats: simulation failures are noise, not malice; harshness buys
deterrence not modeled. Exploration looked costly with few
newcomers. Re-bind all values from real Hub stable metrics when
they exist.

## Wallet categories (2026-12-20)

Requesters can see and exclude worker categories by bridged-credits
wallet: low <100, medium 100-<10,000, high >=10,000 bridged credits
(user-approved thresholds). Request constraint
`exclude_wallet_categories: ["low"|"medium"|"high", ...]` filters
selection; selected candidate carries `wallet_category` for
visibility. Unknown wallet counts as low. Exact balance is not
exposed, only the category.
