# MCEL Navigation Roadmap — MCA12H3 and completion

**Status as of December 2, 2026:** Architecture research and executable reference-model bakeoff complete. Production navigation integration, migration and retirement remain open. This document is an additive navigation-specific roadmap, not a replacement for [MCEL status and roadmap](mcel-status-and-roadmap.md).

**Start here:** [Navigation Law v1](mcel/navigation-law-v1.md) defines the architectural target and N1–N16. [Navigation acceptance contract](mcel/navigation-acceptance-v1.md) defines what must be proven at each scope.

## 1. Objective and non-goals

Corral navigation concepts revealed by independently developed applications into an interoperable semantic contract. The delayed unification was deliberate: real application interactions informed the design. Include legacy application behavior in the evidence and compatibility boundary rather than deleting it as an inconvenience.

Preserve the working canonical shell, existing navigation contract, standalone entry points, all resource-opening and cross-application capabilities, native new-tab/window gestures, application-owned state and domain authorization. Preserve the existing shared mount/presentation/lifecycle contracts, including the TNG mouse-buffer sparkle regression gate. Do not change the scheduler rollout, Gofer engine, wallet/worker settlement, OnlyOffice editor engine, visual design or unrelated domain functionality as part of navigation convergence. Do not require a multi-resident application shell or implement new recursive UI merely because the model permits it.

## 2. Evidence and status ledger

| Stage | Status | Evidence and limits |
|---|---|---|
| MCA12A–F | Scoped infrastructure and Task Manager gates passed | Local MCA12E: 58/58; dedicated pilot: 3/3. Pointer performance not established by these tests. |
| MCA12G | Discovery confirmed | All 12 semantic applications initially mounted with presentation ownership; 8 isolated lifecycle deviations found. 10 nonsemantic registry entries not runtime-tested. |
| MCA12H1/H2 | Scoped lifecycle convergence passed locally | Guarded edits applied to seven files; shared-exit tests 3/3; all 12 semantic hosts pass isolated mount/exit probes. Real browser cache restoration and live domain resource disposal not certified. |
| MCA12H3-R | Comparative research, initial pass complete | Design precedents from OS, workbench and browser architectures; not comparative production execution tests. |
| MCA12H3A | Source discovery complete on reconstructed export | 22 identities, 3,916 files, 3,809 candidates, 20 complete source-anchor chains. Counts include tests/docs; not a count of active routes or defects. |
| MCA12H3B/C | Ontology and target law experimentally refined | 76 original reference tests. |
| MCA12H3BC-N | Nested extension experimentally validated | 82 additional tests; combined 158/158. No production navigation changes. |
| MCA12H3D | Production integration design/bakeoff and foundation | NEXT. |
| MCA12H3E | Application migrations and representative pilots | Pending. |
| MCA12H3F | Functional navigation acceptance and redundant navigation retirement | Pending. |
| MCA12I | Remaining infrastructure retirement | Pending; exclude navigation mechanisms until their replacement is proven. |
| MCA12J | Final comparative/cross-application acceptance | Pending. |

Evidence archives (research artifacts, not production patches): `MCA12H3BC-navigation-law-lab-evidence.zip` and `MCA12H3BC-N-nested-navigation-lab-evidence.zip`. The nested archive preserves the base model/tests and adds the containment-aware extension. The documents in this patch were checked against those artifacts; the combined 158 tests and policy comparison were rerun for this documentation revision. Source export: `main_computer_test-20261202-123246.zip` plus intervening MCA12 patches. Some source hashes differed from the live installation, so a fresh source check is required before production edits.

## 3. Production phases and exit gates

### MCA12H3D1 — Reconcile actual authority and freeze compatibility inputs

- Reconstruct from the latest export and applied patches; fingerprint relevant source, registry and generated declarations. Identify changes since the December 2 export. Use guarded edits rather than full-file replacement where newer domain code may be present.
- Map navigation entry points to canonical active call paths, standalone paths, legacy paths and dead/historical code. For each, record actor, intention, destination, resource, placement, history semantics, mount effects, continuity, failure and authorization. Review dynamic and indirect routing; lexical matches alone are insufficient.
- Identify the existing canonical route registry, aliases, native opening modes, route parameters, child-shell bridge, resource handoff readers/writers, direct history writes, local selectors, and existing deep-link behavior. Establish actual browser witnesses where available. Inventory all 22 identities, not just the 12 canonical semantic hosts.
- Freeze the reference evidence and compile the current compatibility matrix before production edits. Resolve or explicitly track unrelated baseline failures; do not mask or reclassify regressions.

Exit: reviewed source map and active interaction coverage, documented baseline exceptions, no speculative deletion or new production router. Reuse the discovery tool `python -m tools.mcel_navigation_audit --witnesses` on the reconstructed tree when available. User need not run intermediate research audits unless local-only evidence is indispensable.

### MCA12H3D2 — Extend shared contracts and choose minimal implementation

- Reuse `main_computer/mcel_navigation_contract.py` for canonical destinations and opening modes. Add compatible semantic request/address representation, handler/capability declarations, versioning and validation; compare alternatives before locking wire schema. A URL is a projection of a stable address, not the handoff itself.
- Generalize the shell's existing view bridge (`mcel-applications-shell.js`) and operational runtime navigation hooks (`mcel-semantic-operational-runtime.js`). Keep standalone authority explicit. Do not introduce another competing router or duplicate registry.
- Specify adapter admission and acknowledgement, generation/binding witnesses, dirty-state veto, stale plan handling, context-local history, browser reconciliation and refusal diagnostics. Preserve current primary mount policy. Keep app-specific resource validation within adapters.
- Use the existing semantic intent/effect and mount/lifecycle infrastructure to expose typed operations to users, applications and eventually authorized AI. No ambient privilege or DOM-based authority.
- Select storage/transport for handoff receipts, authenticated actor provenance, and immutable payload references. Design for loss, duplicate and uncertain completion. Do not commit to distributed exactly-once claims.

Exit: executable versioned contracts, adapter fixtures, adversarial tests mapped to N1–N16, documented decisions and compatibility behavior, no regression to current route admission or native opening. Model-level tests alone are not sufficient to admit a production candidate.

### MCA12H3D3 — Containment, binding and restoration foundation

- Extend existing composition/lifecycle mechanisms with host-declared slot admission and context/instance handles. Reuse OnlyOffice editor-token concepts where appropriate, without forcing all apps to share workbook-specific state.
- Separate mount generation from resource binding epoch; reject stale origin/parent handles and late callbacks. Plan descendant disposal and dirty-state preflight. Define authority scope and focus return, independent-window lifetime and explicit recursive admission budgets.
- Distinguish stable nested address snapshots from workspace backups and handoff journals. Stage restore with fresh permission checks and no replay; select browser-history integration policy deliberately.
- Prove contracts with nested fixtures and actual host integration where existing composition exists. Do not build speculative nested spreadsheet UI during foundation work.

Exit: resource rebinding, descendant disposal and permission separation proven in integration fixtures; independent context preservation verified; actual existing embedded Chat Console contract retained.

### MCA12H3E1 — Primary pilot: Task Manager + File Explorer + OnlyOffice + Chat Console

Implement together to test cross-application semantics, not four independent adapters with competing history paths.

| Flow | Required behavior |
|---|---|
| Task Manager view switch | One shell-authoritative route transition; same mount/presentation generation; monitoring controls and timers continue. |
| File Explorer → OnlyOffice | Resolve compatible application and resource, deliver opening intent, preserve existing Open With semantics, no unintended full shell reload. |
| OnlyOffice temporary file/import parameters | Consume handoff only after confirmed admission/effect as appropriate, distinguish stable address from transient payload, reconcile failed or uncertain receipt without replay. |
| Chat Console thread change | One address policy; retain thread/editor state and existing embedded/standalone behavior; eliminate confirmed competing writes only. |
| OnlyOffice → embedded Chat Console | Bind to exact current workbook/editor and linked thread; maintain editor iframe while chatting and using tools; rebind invalidates stale grants and approvals. |
| Chat Console → spreadsheet export | Preserve actual backend export and native new-tab behavior. Correlate export result with navigation; a failed open must not silently repeat export. |
| Nested child → ancestor / independent context | Use declared placement and authorization; do not remount or overwrite parent by accident; independent context survives parent disposal. |

Exit: actual isolated shell/adapter integration passes the scenario matrix; route/instance/history/receipt evidence captured, no production regressions to spreadsheet, chat, file explorer or monitoring features. Complete integration work and focused tests in the reconstructed repository before distributing a production patch.

### MCA12H3E2 — Converge remaining registered application surfaces

Work from measured active authority deviations. Already conforming code should remain unchanged. All 22 identities must be accounted for; nonsemantic legacy apps may remain on compatibility adapters with documented authority boundaries instead of undergoing DSL migration in this campaign.

| App / group | Required audit and migration scope |
|---|---|
| Desktop | Launcher activation, task/context links, native opening gestures, canonical routes. |
| Calculator | Internal modes and private state; avoid unnecessary routing and remount. |
| Code Editor | File/resource address, editor workspace continuity and dirty-state protection. |
| Document | Document activation, unsaved-change veto, existing editor behavior. |
| Terminal | Stable session resolution; selecting a session must not create or terminate a shell unintentionally. |
| Email | Account/folder/message hierarchy, polling continuity, private state vs address, managed-server activation if declared. Preserve Gofer behavior. |
| Worker, Wallet, SLH | Hub/network/target selections, configuration and authorization distinct from navigation; preserve resource management flows. |
| Browser | External URL authority, native browser placement and safe internal/external handoff boundary. |
| Website Builder | Site/page context and external preview navigation; preserve current editing/mutation behavior. |
| Game Editor | Project/scene addresses and domain state; retain layout-builder alias behavior. |
| Git Tools | Project context, files and handoffs; do not confuse Git actions with navigation. |
| AI Control | Prompt/surface selection; AI domain operations remain separately authorized. |
| Conductor | Script selection vs execution. |
| Astrometric | Camera/simulation movement remains domain state. |
| WebGL | Simulation continuity across application activation. |
| MCEL Lab | Preview vs real activation; retain web-test-bed alias behavior. |

Exit: each identity classified as migrated, already conforming, or explicitly compatibility-hosted; no unclassified active bypass of the relevant navigation authority. Validate all app-specific functionality independently of navigation where affected. Do not label legacy applications runtime-certified based on inventory alone.

### MCA12H3F — Real navigation acceptance and retirement

- Run the acceptance contract at unit, isolated integration, actual browser and live installed-product scopes as applicable. Prove browser Back/Forward, refresh, direct link, native gestures, new tab/window, embedded focus/restore, failed destination reconciliation, and no repeated consequential import/write/export.
- Run the current unified infrastructure gate (`python -m tools.mcel_mount_acceptance`; 64-test target after MCA12G added Task Manager and sparkle protection), the shared exit contract, app conformity audit and affected domain tests. Record current test discovery and counts rather than hard-code a stale number as proof.
- Certify secure authenticated cross-context delivery and revocation in real gateway/application sessions. Test real browser cache restoration when available; explicitly report cache miss vs restored context. Verify performance separately from correctness.
- Only after replacements have passed, identify redundant code by reachable call/dependency evidence. Preserve legitimate standalone and external browser routing, intentional legacy compatibility, old supported deep links and diagnostic fixtures. No deletion on the basis of lexical match counts. Use guarded retirement with precise rollback and acceptance evidence.

Exit: all in-scope navigation acceptance evidence current and reproducible, no competing active authority, explicit documented exclusions or blockers, no unjustified product-wide certification. Proceed to MCA12I/J only after the navigation retirement gate is satisfied.

## 4. Outstanding design decisions

These are deliberately not settled by the reference model.

| Decision | Selection criterion |
|---|---|
| Wire schema and address codec | Versioned stable resource identity, existing deep-link compatibility, no credentials/transient effect data in URLs. |
| Registry declaration mechanism | One existing authority; minimal authoring, explicit application/resource/slot compatibility. |
| Cross-frame/IPC transport | Authenticated provenance, correlation, revocation, source and target binding checks; no trust based on frame identity alone. |
| History policy for embedded address changes | One browser writer per governed context; logical child history, focus and Back semantics tested rather than assumed. |
| Resource/handoff storage | Durable recovery and deduplication, bounded retention, access control, uncertainty reconciliation and privacy. |
| Dirty-state UX | Preserve edits, explicit save/discard/cancel, recheck at transition; no hidden destructive fallback. |
| Resource budgets and retention | Measure actual mount/resource costs; choose supported placements and admission limits; keep single primary mount initially. |
| Native new-window delivery | Preserve user gestures and opening semantics; handle blocked popup and delivery uncertainty independently. |
| Restoration scope | Define address tree vs session/workspace persistence, permissions renewal, durable handoff journal and fallback on partial failure. |
| AI exposure | Existing capability/effect authorization, typed outcome, no execution privilege from navigation. |

## 5. Delivery discipline

Perform research, reference-model work, source integration and reproducible isolated tests on the reconstructed repository. Provide production-ready repo-relative ZIP patches only at meaningful implementation/acceptance boundaries. Ask for local execution only for installation, changed-source verification or live Windows/Docker/browser/authenticated service evidence that cannot be obtained in the isolated environment. Never treat a blocked test, missing fixture, timed-out run or untested application as a pass. Write generated reports under `runtime/reports/` with source fingerprints and actual scope.

No production implementation or test code is installed by this documentation patch.
