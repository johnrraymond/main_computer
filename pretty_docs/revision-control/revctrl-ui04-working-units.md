# REVCTRL-UI04 — remaining operational working units

Base: UI01A, UI03 and UI03A applied. App, native port and bootstrap only.

- All 36 reviewed intent surfaces retain their authored workflow ownership;
  operation-specific approval wording and pending-operation gating apply to
  the remaining workspaces. No new renderer or execution authority.
- All 23 direct result producers project a typed result to their own semantic
  region. The right rail retains repository-level lock/unlock, active-operation
  observation and the activity receipt. Direct action results represent accepted
  requests, not a claim that a queued operation has succeeded.
- Preserve exact authorization and idempotency; no changes to Git hooks,
  Secrets Filter, publication or server policy. Do not add a scanner.
- Named change-set plans use the selected-work backend contract and must bind
  the exact observed change-set identity and version. Their current review and
  results stay in Change Sets; shared journal kinds need not encode UI origin.
- On restoration, unambiguous operation kinds use the matching domain;
  shared shelf/archive/restore kinds without a known originating unit remain
  visible through Operations. Selected-work receipts are commit observations,
  not a claim about the originating UI; no new persistence is introduced.
- Direct results are the latest transient observation (normal MCEL freshness
  applies); durable queued operations continue to use the existing journal.

Acceptance: `python -m pytest -q --confcutdir=tests tests/test_revision_control_ui04.py`.
The contract test checks every scoped producer and preserves 111 effects and
125 intents. The rendered fixture exercises direct action scoping, change-set
review, repository-level lock result, and selection reset using the actual
compiler, renderer and port with controlled API responses. Backend and hook
regression tests exercise existing executors. Live presentation and shared
collection/record density refinements belong to UI05/UI06.
