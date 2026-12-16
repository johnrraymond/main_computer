# SC28A — Captain extension port and observable smoke game

## Purpose and boundaries

The civilization remains the existing institutional decision-maker. A captain is a separately employed individual with an optional institutional review port. One accepted substitution per civilization per strategic turn is the provisional authority contract. The substitution replaces one scheduled institutional action; it does not add an action or bypass the native action, resource, schedule, or conservation authority. For the Fast-3 subject, the replacement is restricted to the existing eligible/security finalists. For scripted institutions the native legal set is the boundary. A future captain might need broader separately authorized command rights; this smoke does not grant them.

`tools/sc28a_captain_surface.py` exposes `Surface` and the `review(context) -> replacement key | None` provider contract. The context has the captain record, current institution's lawful observation, proposed key and eligible replacement keys; it contains neither omniscient world state nor planner scores. The provider is called only while the polity has an employed captain and has not consumed its turn quota. A veto is committed only after native execution succeeds. Invalid substitutions fail the smoke. `Abstain` is the inert port; `Fixture` is a deterministic structural test double, not an AI or a substitute for the future captain module. `Surface(..., provider=...)` accepts a provider explicitly. There is no remote service, fallback model, or new intelligence training.

Each fixture captain starts at its civilization's capital with a separate two-turn fixture activity. Activity completion is tracked at a native tick independently of institutional veto authority. These are simulated registry entries, not local ship simulation, communication, movement, or real-time orders. Their presence does not mean that the captain can be encountered in the playable system yet. Future captain module integration must add persistent local orders, actual location/occupancy and communications through the existing game authorities; institutional veto and local real-time execution must remain distinct.

## Astrometric and HUD

The existing native system IDs, XYZ and links are retained unchanged. `sc28a_astrometric_adapter.js` uses the existing WebGL project's space-universe and space-astrometrics runtimes to build a normalized Poincare-ball catalog and capital-origin observations. The normalization is a provisional visual coordinate projection, **not** an established physical-distance, hyperbolic travel-time, star-type, or sensor-visibility law. Each marker represents an existing native system, not a discovered new physical star. The raw native XYZ and lane graph accompany the catalog. Source hashes and mapping status are retained. No change is made to native movement or geography.

Each native action (including wait) and each tick yields a journal frame: actual structured order, proposed key, committed receipt, captain substitution and activity events, native state and state changes. The initial state is an additional frame. The journal is observational and does not enter planner inputs. The HUD is optional, read-only and omniscient for research; it is not the existing player-facing fog-of-war HUD. When `--hud` is selected, it serves a loopback-only live observer during the run and generates a self-contained `hud.html` replay afterward. Select either matched world, map plane, star or transition. All committed actions and tick deltas are inspectable even if an action has no spatial glyph. Map highlighting identifies affected native targets, not actual ship motion. This is an instrumentation baseline, not action-specific animation or a completed playable encounter renderer.

## Run

From the repository root apply the SC28A patch after SC27M1. From `nanojev`:

- `python -m tools.nanojev_sc28a_captain_smoke --run --hud` — default three-turn scripted structural matched smoke, zero model calls.
- `python -m tools.nanojev_sc28a_captain_smoke --run --engine fast-3 --hud` — existing Fast-3 subject versus the same Fast-3 subject with fixture captain authority; other two civilizations retain the established scripted opponent policies. Requires the same frozen SC27G1 reference evidence and CUDA runtime as SC27M. No new precision or sampling sweep. Both worlds have identical starting state and run serially to avoid GPU contention. `--turns 1` bounds the GPU test. Omit `--hud` for headless execution.

Reports are under `runtime/reports/space-captain/SC28A-captain-surface/`. Files include initial and astrometric catalogs, per-world native trajectories, surface JSONL, captain registry and veto records, matched comparison and report, plus optional replay HUD. The old SC27J/M runners remain usable without the extension port. Native replay must match every transition, and every committed state must be represented on the surface. Zero observed divergence in a no-captain observer is a regression requirement. No production admission, whitelist modification, new training or recalibration.

## Local qualification

Three-turn scripted matched smoke: 57 native replay transitions per arm; 58 journal frames per arm including initial; control zero captains/zero vetoes; fixture three captains/nine vetoes (one per civilization per turn). This demonstrates the port, quota, native execution and observation plumbing, not captain intelligence. The Fast-3 GPU path is supplied but not locally executed. Tests preserve existing SC27J and SC27M contracts.

Regression verification: 11 focused tests passed (SC28A plus SC27J/M). The generated replay was rendered in Chromium using its HTML content; the map rendered 18 stars, world selector, 58 frames, veto receipt, map-plane change and selected-system details were verified. Browser navigation to file and loopback URLs was blocked by the container policy; opening the live URL on the target Windows host remains unverified.
