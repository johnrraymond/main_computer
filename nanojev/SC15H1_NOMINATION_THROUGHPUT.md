# SC15H1 — nomination repair and throughput diagnosis

Applies after SC15H. The original SC14B planner, scoring weights, game laws and four-tick default remain unchanged. This replaces two SC15H implementation files and extends its regression tests. Old SC15H recordings retain their original source-hash binding; verify them with the prior SC15H source, not the new revision.

- Remove the one-realization termination. Preserve the entire baseline atomic frontier using the original width, and admit up to min(3,width-1) additional distinct forecasts. Explicit active lifecycle alternatives get priority. Record candidates deferred by the bound. This is a bounded qualification frontier, not yet a certified fixed-cost production frontier.
- A new one-order realization uses its existing legal index. If the index is already a finalist, reuse the existing forecast; otherwise promote it exactly once. Active lifecycle alternatives remain distinct because they change intention state. Only virtual alternatives project to an underlying legal key.
- The integrated path uses the same SC14B planner within the review process and asserts root and baseline parity in the historical smoke. No diagnostic authorization is introduced. The shadow transient remains unchanged.
- Offline native-law gross throughput probe: observe output events in an instrumented copy and require exact equality to the unmodified tick and global production counter. Passive comparisons at 4/6/8 ticks and frozen recorded wait-policy comparisons at 4 ticks. Frozen replay uses legal wait fallbacks and is not an adaptive forecast. No score or weight changes. The original source archive and native law were used, but complete responsive policy and hypothesis modules were not available.

Backend results: 43 tests passed, 4 skipped; 260 instrumented tick parity checks passed. Full responsive forecasts of omitted candidates and live integration remain unqualified. No model loaded. The new frontier can perform additional forecasts, so no net runtime saving is claimed.

Existing `tools.nanojev_sc15h_acceptance --historical-smoke` accepts the same arguments as before. Use a fresh report root; do not resume SC15H campaign records with this revision. No need to launch a campaign for this change.
