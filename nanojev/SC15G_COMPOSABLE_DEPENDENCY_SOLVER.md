# SC15G — Composable production dependency solver

## Scope

Experimental diagnostic, not an autonomous policy or production cutover. The
persistent objective is full productive output at system 15. Derive inputs
from the native recipe and demand authority each commerce opportunity. Reuse
SC15E energy proposals, SC14B joint flow, SC15B receipt admission and SC15F
wait-block batching. Existing source and native laws remain byte-identical.

## Candidate and execution rules

* Parameterized recipe dependencies, generic domestic path proposals for the
  other inputs and energy paths to their sources and relays. This is a small
  additional bounded search layer; it does not pretend SC15E itself supports
  non-energy resources. All candidate overlays are evaluated jointly by the
  existing SC14B flow, which charges shared lanes and energy forwarding fees.
* Maximum five new routes per review, four hops per path, 256 candidate flow
  evaluations including SC15E seeds, 16 retained candidates per depth, 128
  templates, and native credit and route-slot limits. Search is incomplete;
  a missing witness is not an impossibility proof. Base flow calls are not
  included in the candidate count.
* A partial joint improvement is explicitly diagnostic, not full admission
  of an economically sustainable undertaking. No nominal coverage loss at
  other domestic demand rows is admitted by the nominal candidate selector.
  This applies to the whole proposed realization, not necessarily every
  intermediate state. Compare actual outcomes against a matched control.
* Recompute at each commerce slot. Replace only unfinished stages, retaining
  completed receipts, cursor and scope. Revision changes invalidate stale
  tokens. Every selected route passes the actual legal view and SC15B accept.
  The objective remains active when no improvement is found. No cancellations,
  foreign trade, new institutional authority or strategic overrides.
* In each case at most once, when no nominal candidate is selected and relevant
  path templates exist, preview up to two paths and one wait-only baseline for
  six native ticks. This is a read-only false-negative diagnostic, never an
  authorization. It records legal calls, installed orders, observed output,
  stock deficits and metrics. It deliberately avoids committing a path on the
  basis of a short-term output improvement alone.
* Reuse SC15F wait blocks before/after the scheduled commerce actor. Fresh
  legality and apply receipts for each action remain required. Seal game state
  and executor state at block boundaries and all reviews, active orders and
  ticks. Replay repeats the exact decisions and checks checkpoint and receipt
  parity. Model calls: zero.

## Physical acceptance

Test pre-expansion and post-expansion SC15E states independently, with matched
passive controls, eight ticks by default. Full output requires three consecutive
native ticks with stable productive capacity and input recipe, no incoming
output routes confounding stock deltas, no target ownership/blockade/fleet/
population regression, and no net drawdown of target input stocks, aggregate
polity input stocks or exporting producer input-good stocks over that window.
Just-in-time inputs may have zero post-tick inventory. Nominal coverage is
reported separately and is not a substitute for actual production. Require no
worse paired domestic demand-row stock deficits or nominal coverage, and no
worse aggregate shortages, losses, attrition or invalid orders, for the bounded
no-displacement proxy. This is deliberately conservative and is not exact
node-level shortage or shipment accounting, nor indefinite sustainability.

## Usage

From main_computer apply the repo-relative patch with new_patch.py. From nanojev:

```
python -m pytest -q --confcutdir=tests tests/test_sc15g_dependency.py tests/test_sc15f_dependency.py tests/test_sc15b_executor.py tests/test_sc15a_bundles.py
python -u -m tools.nanojev_sc15g_dependency_smoke --sc15e <SC15E archive> --root <empty report directory>
```

The exact SC15E archive is required. SC15F's existing archive and source pins
are reused. Summaries, full per-case review/preview evidence and sealed
execution/control checkpoints are written to the specified report directory.
No model or new full campaign. If no qualifying witness is found, the report
says so rather than certifying production. This patch was checked with the
actual SC14B flow in fixtures and with a local archived-native-lab adapter;
the complete live competitive bridge must be qualified in the user's repo.
