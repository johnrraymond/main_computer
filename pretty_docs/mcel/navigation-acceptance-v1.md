# MCEL Navigation Law v1 — acceptance and evidence contract

**Status:** Proposed production acceptance plan, grounded in the executable reference laboratory. No production navigation certification is granted by this document.

[Navigation Law](navigation-law-v1.md) · [Implementation roadmap](../mcel-navigation-roadmap.md)

## 1. Evidence hierarchy

Maintain separate evidence levels. A result at a lower level cannot substitute for a higher one.

| Level | Meaning |
|---|---|
| Source discovery | Canonical paths, declarations, source anchors and dependency evidence. Does not establish runtime reachability or conflict. |
| Reference model | Executable ontology, invariants and simulated outcomes. Does not perform real browser transitions or domain effects. |
| Isolated integration | Actual application code and shell/adapter behavior, with controlled fixtures and declared mocked services. |
| Browser | Actual browser address/history, iframe/slot ownership, focus and mount continuity; real Back/Forward/refresh and restoration. |
| Live product | Installed Windows/gateway/browser/Docker and authenticated service interaction, including authorization and real domain effects where required. |

The proposed status vocabulary is `PASS_MODEL`, `PASS_ISOLATED`, `PASS_BROWSER`, `PASS_LIVE`, `FAIL`, `BLOCKED`, `NOT_TESTED`, with narrower scope labels when necessary. An incomplete run with no summary is not a pass. Preserve pre-existing failures separately, without suppressing regressions. Record applicable scope, actual source versions/fingerprints, fixture type, test names, counts (pass/fail/error/skip), refusal/outcome codes, limitations and report paths.

## 2. Current evidence (December 2, 2026)

Reference archives: `MCA12H3BC-navigation-law-lab-evidence.zip` and `MCA12H3BC-N-nested-navigation-lab-evidence.zip`. Evidence paths within the nested archive are under `tools/mcel_navigation_law_lab/`: `navigation_model.py`, `nested_model.py`, `test_navigation_model.py`, `test_nested_model.py`, `policy_bakeoff.py`, `report.json`, `base-report.json`, `source-audit-summary.json`, `nested-source-evidence.json` and actual witness/test logs. These archives are research artifacts; do not install them as a production patch. This docs-only patch does not include executable lab code.

To reproduce in an isolated extraction of the nested evidence archive (Python 3.10+), run from its `tools/mcel_navigation_law_lab` directory:

```powershell
python -m unittest test_navigation_model test_nested_model -v
python policy_bakeoff.py
```

The documentation revision reran both commands successfully.

| Evidence | Result and boundary |
|---|---|
| Base reference model | 76 PASS (initial 60, then refined to 76) |
| Nested extension | 82 additional PASS (combined runs progressed through 126, 146 and 158) |
| Combined | 158 PASS, 0 failures/errors/skips; rerun for documentation confirmed 158 |
| Policy bakeoff | Single: 4 simulated mounts / 1 resident peak; retained: 3 mounts / 3 resident peak; one handoff delivery in each; both pass |
| Source discovery | 22 identities, 3,916 files, 3,809 candidates, 20 complete source-anchor chains; not 20 runtime certificates |
| Base existing source witnesses | 14 PASS, 1 existing launcher count failure (expected 20 markers, found 21), 1 browser witness blocked by `ERR_BLOCKED_BY_ADMINISTRATOR` before startup |
| Nested existing source witnesses | 20 PASS (10 mount freshness, 1 mocked embedded-chat, 9 nonbrowser), 1 failure due to missing `deploy/onlyoffice-workbook-capabilities.js` in export, 1 deselected. Earlier combined browser run timed out without summary. |
| Local shared lifecycle baseline | 3/3 shared exit contract; all 12 semantic hosts pass isolated mount/exit audit after MCA12H1/H2; 10 nonsemantic entries excluded from runtime gate |
| Production changes by navigation labs | None |

Do not add the separate witness totals as a unique product test count; they measure different scopes and may overlap other suites. The source witness results above are historical logs, not reruns in the documentation revision. The pure synchronous Python model assumes trusted actor/host entry points and simulated grants and adapter outcomes. Ledgers are in-memory, restoration stages an active address tree and focus, and resource identities are fixture values. No actual recursive DOM mounting, cross-process atomic commitment, live authorization, real writes, durable receipt recovery, browser cache restoration, browser-history reconciliation or performance is established by 158 passing model tests.

## 3. Required scenario matrix

The following is the production acceptance target. Existing model cases support the design but do not mark these production scenarios passed. Add executable cases at the appropriate level and collect witnesses from the actual affected adapters. Law IDs refer to [N1–N16](navigation-law-v1.md#4-normative-target-invariants).

| ID | Scenario / applicable law | Required observable outcome |
|---|---|---|
| NAV-01 | Launch canonical app (N1–N3,N10) | Correct registered app, URL, active context and one presentation owner; native opening modes preserved. |
| NAV-02 | Alias and direct deep link (N2,N10) | Canonical/alias admission is deterministic; valid direct resource addresses restored; invalid address fails closed. |
| NAV-03 | Task Manager Monitoring/Operations/Hardware (N3,N4,N6) | Same instance, mount generation, presentation owner and monitoring resources; expected history delta; no child history bypass. |
| NAV-04 | Private setting/selection (N4) | Worker hub, Wallet network, Calculator mode, camera motion etc. remain domain operations unless explicitly declared addressable; no spurious history or remount. |
| NAV-05 | Resource Open With resolution (N1,N5,N9) | Explicit compatible handler or authorized default; unknown/ambiguous target prompts or refuses as policy specifies; no hidden fallback. |
| NAV-06 | File Explorer → OnlyOffice (N5–N8) | Correct workbook and existing opening semantics, explicit admission and receipt, no full shell reload absent declared placement, temporary parameters handled by authority. |
| NAV-07 | Chat thread / code / session location (N2,N6,N8) | Correct stable thread/file/session, validated location and appropriate existing instance reuse; no unintended domain operation. |
| NAV-08 | Push/replace/private/traverse (N3,N4,N8) | Exact expected history delta and destination agreement; Back/Forward never push new entries; local changes remain local. |
| NAV-09 | Browser Back/Forward (N3,N8,N10) | Actual browser traversal and shell/application state reconcile; cancelled or rejected destination is handled deterministically without a loop or fake success. |
| NAV-10 | Reload, direct link, cache restore (N8,N10,N16) | Reconstruct stable location with fresh permissions as applicable; report genuine persisted restoration separately from reload; no transient handoff replay. |
| NAV-11 | Failed/unavailable destination (N2,N6,N7) | Explicit known failure/refusal; original context remains recoverable; no URL falsely advertising a completed destination. |
| NAV-12 | Dirty active/inactive editor (N6,N14) | Save/discard/cancel decision protected; unsafe reuse/eviction refused; verified nondestructive move preserves edits. |
| NAV-13 | Concurrent requests and stale plans (N6,N9,N12) | Old plan cannot commit after destination/context/binding changes; no old acknowledgement overrides newer state. |
| NAV-14 | Authorization revoked after prepare (N9,N13) | Recheck before commitment/effect as applicable; deny access, record outcome; no unauthorized restoration. |
| NAV-15 | Duplicate handoff (N7,N8) | Same identity and matching fingerprint returns prior receipt without redelivery; conflicting payload/origin/scope refuses. |
| NAV-16 | Lost acknowledgement / receiver partial completion (N7,N12) | Outcome remains uncertain until trusted reconciliation; no blind replay, even after parent destruction or restart; durable evidence where required. |
| NAV-17 | Native new tab/window (N3,N10,N11) | Placement and user gesture supported; independent history/lifecycle; source unchanged; popup failure distinguished from domain effect failure. |
| NAV-18 | Preview vs activation (N4,N10,N11) | Preview does not replace source navigation or accidentally perform domain operations. |
| NAV-19 | External website navigation (N3,N10) | Correct Browser boundary; external browsing does not become arbitrary MCEL route mutation; invalid destinations refused. |
| NAV-20 | Standalone application (N3,N10) | Valid self-owned navigation without shell dependence or duplicate embedded authority. |
| NAV-21 | OnlyOffice embeds Chat Console (N11–N13) | Correct slot, workbook/editor binding and linked thread; existing editor iframe retained during chat/tool interaction. |
| NAV-22 | Embedded chat export → separate spreadsheet (N7,N10,N11) | Existing backend export and new-tab behavior preserved; distinct identity/context; no automatic replay if opening fails. |
| NAV-23 | Explicit recursive composition fixture (N11,N15) | OnlyOffice A → Chat B → OnlyOffice C allowed only in compatible declared slot and budget; independent mount and resource identities; no automatic recursion. Fixture proof does not require new production UI. |
| NAV-24 | Child requests ancestor / sibling / root (N11,N13) | Explicit target context and scope checked; unauthorized cross-level mutation refused; no accidental replacement of ancestor or source. |
| NAV-25 | Parent rebind, including same resource/new editor (N12,N14) | Epoch advances; old descendants, bindings, grants, approvals and callbacks invalidated; parent mount need not change. |
| NAV-26 | Dirty descendant + parent close/rebind (N14) | Destructive transition blocked until safe; descendants disposed in controlled order; unrelated context unaffected. |
| NAV-27 | Parent exits with independent child window (N10,N14) | Only containment descendants disposed; independent exported workbook remains usable under its own authority. |
| NAV-28 | Slot incompatibility/occupied slot/budget/automatic cycle (N15) | Refuse explicitly without partial mount or changed focus/history; repeated app type is not itself a forbidden cycle. |
| NAV-29 | Nested focus and address restoration (N8,N16) | Restore authorized active tree and focus coherently; reject malformed/unauthorized snapshot; no old grants, approvals, IDs or transient effects restored. |
| NAV-30 | Delegated workbook access (N9,N12,N13) | Navigation grant cannot read/write; read cannot write; write requires current scoped grant and exact-payload approval; stale/mismatched/replayed approval refuses. Verify actual effects separately. |
| NAV-31 | Unauthorized AI or forged cross-context request (N1,N9,N13) | Trusted provenance and scope required; typed refusal; no reliance on caller-declared identity or same-origin status alone. |
| NAV-32 | Legacy address and local domain controls (N2,N4,N10) | Site/project/scene/deep links, aliases and existing external/preview behavior retained; simulation/configuration/actions not mistaken for routing. |
| NAV-33 | Mount/presentation/lifecycle regression (N4,N6,N14) | Existing Form/Theme/Chrome, mouse buffer and sparkle signal preserved; no duplicate owners/timers/listeners; disposal correct. |
| NAV-34 | Receipt recovery and permissions after restart (N7–N9,N16) | Real durable receipt reconciliation and renewed authorization, no recreated effects; missing evidence reports uncertainty. |

## 4. Observable witnesses and diagnostics

For every transition record, as appropriate: semantic request type; correlation/handoff ID (redacted if sensitive); trusted origin; resolved destination and placement; source/target context, instance and generations; old/new active address and focus; history operation and entry-count change; admission/commit/outcome; mount and presentation owner changes; dirty-state decision; descendant disposal; receipt state and receiver acknowledgement. Never record bearer credentials, raw private handoff payloads, workbook contents or write-approval secrets in general logs.

The browser test must instrument both the shell and the child/standalone contexts and observe actual `pushState`/`replaceState`/navigation effects and browser traversal rather than infer them from a displayed label. Check mount identity directly. Resource tests must inspect destination admission and relevant domain witness rather than use URL changes as proof of effects. For uncertain operations test acknowledgement loss and later trusted reconciliation, including origin destruction. Security tests must exercise real boundary provenance and revocation, not only fixture grants. Dirty-state and descendant tests must verify actual preservation of work.

## 5. Regression and final acceptance gate

Existing commands to retain when the relevant test modules are present in the current tree:

```powershell
python -m tools.mcel_mount_acceptance
python -m pytest -q -o addopts= tests/test_mcel_shared_exit_contract.py
python -m tools.mcel_application_conformity
python -m tools.mcel_navigation_audit --witnesses
```

The unified infrastructure gate target became 64 tests after MCA12G (18 navigation, 24 composition, 16 presentation, 3 Task Manager, 3 sparkle); the original post-MCA12F local gate passed 58 and the separate pilot passed 3. Rerun the current gate and record actual discovery/results. Include the affected native/embedded application domain regression suites; especially OnlyOffice workbook freshness, editor iframe continuity, code execution/approval, File Explorer handoff, Chat Console thread state, Terminal session continuity and applicable legacy routes. These commands are not the new production Navigation Law tests; those remain to be implemented and linked to the scenario IDs.

A final navigation acceptance result requires current source fingerprints, scoped successful scenarios, explicit accounting of exclusions and no unresolved in-scope defect. Actual browser-history blockage must be resolved or clearly retained as an uncertified scope. If live effects, native windows, browser restoration, authorization or durable reconciliation are required by the claimed scope, their respective real witnesses are mandatory. A separate performance witness is required before claiming improvement to pointer responsiveness or mount speed.

No retirement is authorized by this document. Retirement requires a proven replacement, active dependency audit and post-retirement acceptance; preserve legitimate standalone, external-content and intentionally compatibility-hosted paths.
