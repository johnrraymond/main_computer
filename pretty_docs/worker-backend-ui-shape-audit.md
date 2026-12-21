# Worker Backend API — UI-View Shape Audit

Initiated 2026-12-20. Method: design backend from UI view, audit
shape before implementation. Each UI-presented value: owner/source,
shape, unavailable semantics, MCEL semantic mapping, claim.

## Ring 3 worker view values
| Value | Owner | Shape needed | Unavailable | MCEL |
|---|---|---|---|---|
| ring | Hub entitlement | "3" + entitled rings | NO_MSK named | destination state |
| reliability buckets | Hub-kept | per bucket effective/recent/hist/samples | source=unavailable, no numbers | derived record |
| overall/worst | Hub-kept | score+samples+worst bucket | unavailable | derived |
| discount dial | worker profile | 0.0-2.0 default 0.75 | default labeled | profile state |
| base/effective price | worker/Hub compute | amount+unit+formula inputs | unavailable | derived |
| slots held/open | local scheduler | counts + session list tier/tokens | local always available | derived |
| wallet category | Hub payout acct | low/medium/high only | unknown=low labeled | derived |
| credits earned | Hub payout | amount+period | unavailable | derived |

## Audit claims (PASS/FAIL/SMOKE, evidence required)
1. Every UI value has exactly one owner; no value computed in UI.
2. Unavailable is a shape, not missing fields or assumed numbers.
3. Source label travels with value (hub-kept/local/default).
4. Dial edit round-trips profile endpoint; effective price
   recomputed backend, UI displays only.
5. Reliability shape matches seeded compute report exactly.
6. Slot shape matches scheduler advertisement exactly.
7. Wallet category exposes category only, never balance.
8. Closest-match shape names misses; accept binds worker or 409s
   with fresh matches.
9. Stable metrics aggregates only, no per-wallet data.
10. MCEL states/intents/regions map 1:1 to API shapes; no UI-only
    invented state.

## Current audit result (2026-12-20, initiation)
- PASS: reliability report shape, slot advertisement shape, wallet
  category constraint/candidate, closest matches in 409.
- FAIL: market-values host hardcoded unavailable (shape present,
  owner wiring absent); profile/dial endpoint absent; closest
  accept/counter absent; stable metrics absent; credits earned
  shape absent; activation refresh absent.
- SMOKE: UI presentation (no oracle/fixture/frob/PNG/twiddle yet).

## Sequence
Design shapes (this doc) -> user review -> backend implement +
unit/functional tests -> UI audit vs semantic answer
(oracle/fixture/frob/PNG/twiddle) -> mistakes to skill.

## Cumulative implementation (snapshot 20261220-201109)
Backend shapes implemented in main_computer/worker_market_backend.py:
profile dial/base + backend effective price, stable metrics
aggregates, closest accept/reject, market-values shape builder wired
into host observation, supervisor WorkerProcessBoundary killable
subprocess with receipts. Tests 9 passed backend (backend + values).
Fixture tools/fixtures/mcel/worker/design.yaml added.
Still SMOKE/FAIL: oracle scoring vs DOM, frob/PNG, dev-loop scenario,
twiddle both ends, Hub endpoint wiring for profile/metrics/accept,
page control intents, lab Sybil/settlement integration, screenshot.

## Rectification: open slot semantics
openSlots split into openAdvertisementSlot (L2, 0/1) and
freeSlotCapacity (L1, 0-49) in backend shape, DSL, ports default.
Test added test_open_slot_semantics_split. Audit continues:
endpoints live exercise, worker dev-loop, oracle/frob/PNG, twiddle,
lab, page controls, baseline, apply/screenshot still open.
