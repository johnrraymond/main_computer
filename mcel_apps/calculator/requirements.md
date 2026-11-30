# Calculator — canonical paired MCEL application

The sole deployed Calculator is authored by `application.html` and `application.js` and mounted by `main_computer/mcel_calculator_expanded_host.py` on `/applications/calculator`. The shared MCEL operational runtime owns rendering, presentation and intent execution. There is no legacy SPA fallback.

Arithmetic and graph sampling use the deterministic Calculator core. Symbolic computation requires explicit Mathics preparation and a bounded evaluation request. The Help view embeds the shared Chat Console, the single AI terminus; completed model output requires explicit user action before handoff to computation. Invalid operations must be refused without losing the last valid result. Graph edits and reset must not retain stale plots. Mode switching preserves working input. No application effect grants filesystem, shell or repository mutation authority.

The paired source compiler verifies the authored contract. Browser acceptance, live service checks and source-bound conformance evidence are separate; compilation alone is not certification. See `tests/test_mcel_calculator_expanded.py`, `tests/test_mcel_calculator_semantic_parity_migration.py` and `tests/test_calculator_deterministic_core.py`.
