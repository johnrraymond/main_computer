# REVCTRL-UI05 — Presentation density

Baseline: reconstructed December 6 checkout plus MAIN01–MAIN02E and UI01A,
UI03, UI03A and UI04. Windows UI04 focused acceptance: 2 passed.

## Source decisions

- Repository context does not repeat its heading inside the state projection.
- Repository row captions are disabled by an explicit collection presentation
  preference; row semantics and full paths are retained.
- Shared typed-record rendering accepts state-keyed presentation preferences,
  suppresses empty fields, discloses secondary fields, and displays long hex
  identifiers as twelve characters plus ellipsis. Full values remain available
  in the exact-details disclosure and underlying typed record; approval still
  uses the full immutable digest.
- Workspace action flow is opt-in by region identity. It groups adjacent
  zero-input capability controls in authored/causal order without changing
  invocation, confirmation, enabled/visible conditions or state bindings.
- No backend or scanner modification. No changes to canonical routes or
  intent/effect inventories. Shared rendering defaults remain unchanged except
  that entirely hidden action flows consume no space.

## Acceptance

Run tests/test_revision_control_ui05.py; verify the real MCEL compiler and
planner, existing port and rendered browser fixture with actual presentation
options. Check title captions, horizontal actions, locked-state remediation,
compact fields, exact evidence, submission and separate destination outcomes,
retained evidence disclosure state, and narrow action flow. No production push
is needed for visual acceptance. UI06 remains responsible for comprehensive
cross-theme/chrome lifecycle and responsive workflow certification.

Local combined regression: 36 passed; 3 pre-existing failures in
`test_mcel_adaptive_group_layout_quality.py` (two retired Calculator host
checks and one obsolete planner source assertion). The unchanged shared
runtime and stylesheet reproduce those same three failures (2 passed, 3
failed). The focused UI05 tests and core operational-presentation campaign
passed. Windows live visual acceptance is pending.
