# Worker Ring 3 UI Proposal (step 3, before any edit)

## Current worker app map (observed)
- DSL: mcel_apps/worker/application.js, 614 lines, defineApp only;
  no application.html (generated composition is layout authority).
- Views (renderer-local worker-view): hub-choice | worker | requester.
  Nav singular pressed; hub choice radio subchoices in workspace with
  muted navigationSubtitle. Identity collection is separate nav region,
  not a destination, does not authenticate.
- Capabilities: worker-observer (external-read: destinations,
  destination, runtime, policy, slh-target, identities,
  identity-status), worker-hub-choice-control, worker-destination-
  control (select/disconnect/retry), worker-policy-control,
  worker-slh-target-control, worker-enrollment (request/status),
  worker-marketplace-observer (seller/requester/status),
  worker-marketplace-settings (save seller/requester, consequential,
  confirmation), worker-marketplace-actions (register/work-now/
  finish/pause, consequential, confirmation; never synthesize
  signatures).
- Host: main_computer/mcel_worker_application.py;
  ports: main_computer/web/applications/scripts/
  mcel-semantic-worker-ports.js.
- Authority boundaries: observer never probes Hub/enrolls/reads
  credentials; only explicitly requested operations consequential;
  SLH destination != verified identity/session/registration.
- Mess risks: legacy marketplace parity shapes beside destination/
  enrollment shapes; requestedRing only "0"|"3"; seller price fields
  predate beta pricing/dial; no reliability/slots/wallet-category
  state anywhere.

## Proposal: smallest Ring 3 market panel
Add to Worker view only, read-only first:
1. New derived state `market-values` via new observer operation
   `observeWorkerMarketValues` on existing worker-observer capability
   (external-read). Shape: ring, reliability buckets
   (effective/recent/hist/samples per bucket + overall/worst),
   discountDial, basePrice, effectivePrice, slotsHeld, openSlots,
   cachedSessions (session/tokens/tier), walletCategory,
   creditsEarned. Source labels in shape: reliabilitySource
   ("hub-kept"|"unavailable"), slotsSource ("local-scheduler").
   Unavailable renders SMOKE/unavailable, never assumed values.
2. Surface: one region `worker-market-values` role task/supporting,
   when inView("worker"), text/collection surfaces only. No new nav
   destination, no subchoice in nav, no hand-rolled HTML/CSS.
3. Intent: refresh-market-values capabilityRequest, activation +
   manual refresh. No consequential write in this patch; dial/base
   price editing waits for profile endpoint (step 4 contract).
4. Host: mcel_worker_application.py observer returns market values
   from local scheduler snapshot + Hub reliability query when
   connected; explicit unavailable fields otherwise. Ports script
   unchanged unless operation routing requires it (verify first).

## Proof plan (before patch offered)
- Claims written first: region present only in Worker view, nav
  singular, values labeled by source, unavailable != assumed,
  refresh intent disposition, computed style vs canonical surface,
  geometry in workspace zone, persistence across poll.
- Oracle: extend/author worker layout oracle + fixture design.yaml
  before edit; frob sweep scored against oracle; PNG screenshots
  hashed and looked at.
- Dev-loop scenario worker/market-values with fake observer contract;
  claim ledger PASS/FAIL/SMOKE.
- Existing worker tests baseline green before, rerun after:
  test_mcel_worker_canonical_cutover, hub_navigation, wallet_compat,
  mcel_apps/worker/tests.
- Twiddle claim ledger backend first, identical JS for user;
  screenshot outranks backend claims.
- Patch only named FAILs, unique filename, cumulative.

## Explicit non-goals this patch
Ring 1/2 views, dial editing, closest-match UI, requester wallet
exclusion UI (requester view later), settlement/beta pricing,
touching enrollment/hub-choice/policy authority.

## Testing plan (unit + functional, required)
Unit tests (backend, before UI claims):
- Host observer market-values: connected Hub reliability present,
  disconnected -> explicit unavailable (never assumed), local
  scheduler slots snapshot, wallet category derivation, dial/
  effective price computation, malformed Hub response fails closed.
- DSL compile/package: new state/operation/intent declared, surface
  region bound, no new nav destination, requestedRing unchanged.
- Existing worker unit tests rerun: canonical cutover, hub
  navigation, wallet compat, mcel_apps/worker/tests
  (acceptance/browser/operations/package/surface/truth).
Functional tests (dev loop + browser):
- Dev-loop scenario worker/market-values: fake observer contract,
  activation refresh, manual refresh intent, Worker view only
  visibility, hub-choice/requester views absent, source labels,
  unavailable state, poll persistence >2 cycles, parity+hover
  plugins before activation, computed style + geometry, PNG.
- Twiddle claim ledger backend first, identical JS on user tree.
- Lab stress rerun: no regression in slot/wallet proofs.
- FLOG real shell mount check before calling it done.
Failure classification: unit FAIL = host/DSL defect; functional
FAIL = surface/intent/poll defect; screenshot disagreement =
test missing user condition, investigate, do not override.

## Mistake / gap log (step 3)
- 2026-12-20 baseline: canonical cutover test collection ERROR in
  fresh slice (game manifest missing game_projects/webgl-demo/
  game.json) before any edit. Named gap: slice incomplete for that
  test, not a worker defect. Hub navigation test run separately.
- Baseline hub-navigation: 1 failed, 1 passed, 7 skipped before edit
  (pre-existing in slice; do not attribute to step 3).
- Implementation: DSL market-values derived state + observer op +
  refresh intent + Worker-view text surface; ports request entry +
  projection with unavailable defaults; host observation marketValues
  explicit unavailable. Unit tests tests/test_worker_market_values.py.
  Functional/dev-loop/PNG proof NOT yet done: not proven UI.
