# Ring0 Agent nav-bar smoke test — patch plan (not a patch)

Date: 2026-12-30. Status: PLAN ONLY. No patch authorized by this document.
Owner chats: monitor agent (smoke/nav shell) + Ring0 Agent (definition) + detector qualification (screen/confirm evidence). This plan was generated in detector qualification and must be relayed; execution belongs with monitor/Ring0 unless user says otherwise.

## Experiment header

Question: Add Ring0 Agent as a nav-bar configuration/view in the agent smoke test, like Monitor in shell grammar but shaped by its governing semantics (2026-12-30): Ring0's specialization is translating mathematical guarantees into operational protection in userspace, so users are protected and wise without tinkering or needing to know the math. Objective function distinct, capabilities common. It is not primarily a research dashboard, verification monitor, or collection of mathematical instruments; it makes those instruments useful, safe, and intelligible to ordinary users. Other configurations help users accomplish work; Ring0 helps ensure the conditions under which that work is accomplished are trustworthy. User definition (2026-12-30): "the point is to give us this version of the agent as the ring0 one"; it does the same as all the rest, working with the others to create the various configurations of the agent so users have the power of all, even when this view specializes. Specialization is a view/configuration, not a separate species. Ring0 Agent must remain a configuration of the common agent: no separate agent implementation, no duplicated underlying capabilities. No MCEL code changes implied.

Variable: presence of a Ring0 Agent primary-nav entry and its pane in the smoke UI.

Control: same smoke launch (`python -u -m tools.byzantine_agent_smoke --run --scheduler --open`, per monitor topic; not start.bat), same Agent/Monitor/Muse panes and backend state; existing nav behavior unchanged except area switching includes the new area.

Reference: Monitor nav/pane in the same smoke (Agent Live is canonical shell; Bastion RAG accordion is fold pattern; layout oracle governs) on the user's current tree — NOT the backend snapshot. Backend snapshot `tools/byzantine_agent_smoke.py` is dated Dec 19 and stale against user tree v655+ (monitor topic, 2026-12-30). Every file/line reference below is snapshot-scoped and must be re-detected on a fresh tree slice before any patch is built. Patch certainty rule applies: if not 100% sure, twiddle first.

Outcomes → conclusions: render+click PASS establishes nav/view wiring and visual placement only. It does NOT establish detector qualification, forgery sensitivity (beta), parallel GPU throughput, blackball/confiscation authority, or live Ring0 entitlement. Absent backend data must render as named NOT_TESTED/owed, never fallback presented as real. Evidence classes never blended; SMOKE is not a silent fallback (monitor rule).

Scope label: plan only, revised 2026-12-30 per audit (conditional approval, evidence presentation corrected). Detector numbers, if shown in pane, carry scope: exact batched CPU count512 ratio ~0.584; GPU exact vs native serial at placements 1/2/4/6/8 count32, GPU3 final-layer attention divergence (22 pre-gate rows, 6 output rows); NJ_GPU02 exploratory benchmark, not qualification; alpha point observation, beta unmeasured, forgery corpus owed.

Machine/disk cost: plan zero. Patch slice 1 (nav+read-only pane): backend render minutes, no model load, small PNG. Any live run: state model/disk cost first, one shared guest/model, bounded.

Recording plan: this file; on patch, detector topic + monitor topic + Ring0 chat, each read back and cited; pretty_docs only on user authorization; apply state unconfirmed until user pastes apply output.

Header gate: `check_header.py` PASS, all 8 fields, exit 0 (run 2026-12-30 in this session).

## What already exists (snapshot-scoped, re-detect before patching)

In Dec 19 snapshot `tools/byzantine_agent_smoke.py` (~1007 lines):
- Primary nav `#ba-primary-nav` with buttons Agent (`#ba-agent-nav`), Bastion (`#ba-bastion-nav`, hidden), Monitor (`#ba-monitor-nav`), Muse (`#ba-canon-nav`); `aria-pressed` switching.
- `primaryArea(area)` presentation switch: hides/shows root, `#ba-monitor`, `#ba-bastion`, `#ba-canon`; comment in code: "Primary navigation is a presentation switch, never a lifecycle command." Ring0 must obey same law: clicking nav never starts/stops work, never authorizes anything.
- Monitor pane `#ba-monitor` titled "Ring 0 Monitor" with concurrency apply/pause/resume, metrics, active/history verifications, requester intelligence, worker identities, `/api/monitor` POST with token, 750ms poll when ring0 available.
- Therefore Ring0 Agent is NOT a rename of Monitor and NOT the entitlement/pass system (`ring0.md`: entitlements model, MSK dropdown, lowest entitled default — separate axis, do not conflate). It is a new configuration view beside Monitor: Monitor = worker-bank verification operations; Ring0 Agent = oversight configuration of the agent itself (discovery priority, screen/confirm state, audit/gate state, configurations power-of-all).

Risk if conflated: users read "Ring0" as entitlement or as blackball authority. Pane copy must state: configuration/view, read-only in slice 1, no adverse finding from screen alone, only exact serial confirm condemns.

## Proposed pane content (slice 1, read-only, operational semantics)

Interface expresses operational semantics, not underlying mathematical research. Routine protection must not depend on users manipulating mathematical parameters; parameters remain available for expert inspection/audit behind an explicitly labeled expert/audit disclosure, never as the default surface. Plain English full sentences; every number carries evidence class (live / recorded / NOT_TESTED) and scope.

1. Protection state (top, plain language): Are you protected right now? What is being checked, what has been established, what is still assumption/uncertain, and what (if anything) needs human judgment. No raw ratios, alpha/beta, or equation on default surface.
2. What Ring0 is doing for you: automatic selection/configuration of qualified protective mechanisms, adaptation to evidence/risk/economics, investigative resource allocation — stated as operational outcomes (dishonest participants caught before spread, confidence appropriate to evidence, protection cost bounded), each labeled live/recorded/NOT_TESTED. If mechanism not yet qualified/live, say so plainly; do not present research state as protection delivered.
3. Bad-apple discovery, operationally: new/untrusted and high-influence work checked first, backlog and detection latency in user terms (how long unchecked work could influence others), `[u]` trust-surface semantics preserved for expert view. No new prioritization engine in slice 1; no invented policy; absent backend = NOT_TESTED.
4. Confidence and uncertainty: established facts distinguished from assumptions; consequential findings explained in user-meaningful terms; uncertainty preserved where guarantees incomplete. Screen disagreement is "needs exact recheck", never an adverse finding; only exact serial confirmation can condemn.
5. Cost of protection: computational expense in operational terms, separately by branch/qualification, never blended. Qualified point: exact native CPU verification approximately 0.584 of native generation, count512/chunk8. GPU concurrency economics unqualified/exploratory; installed-generation ratios historical only. User should see protection is not excessively expensive without needing ratio mathematics; expert disclosure carries denominators/scope.
6. Escalation: decisions requiring human judgment/authority, clearly separated from routine mathematical tuning which Ring0 handles automatically. Zero mutating buttons in slice 1; escalation is display of owed human decision, not new authority.
7. Expert/audit disclosure (collapsed/secondary): four verification branches with qualification states, mathematics per branch, experiment gate/audit state, configurations power-of-all. Screen/confirm complementary, not exclusive; exact parallel verifier active branch; GPU3 correction pending; concurrent GPU exploratory; screening sensitivity unqualified (beta/forgery corpus owed); exact confirmation reference; enforcement unchanged. This preserves auditability without making research the user interface.
8. Explicit non-authority footer: nav is presentation switch; screen never condemns; blackball/confiscation requires exact confirmation + existing monitor rules, unchanged.

Acceptance criterion (governing): a user unfamiliar with the mathematics receives substantially the same protection as an expert operating the underlying mechanisms correctly. Slice-1 nav/view PASS alone does NOT establish this; it establishes only that operational surface is wired and intelligible. Full acceptance requires later evidence: non-expert task walkthrough (can state protection state, uncertainty, cost, escalation need without math), default settings equal expert-correct qualified settings, no routine tuning required, and qualified mechanisms actually delivering protection. Until then label acceptance NOT_TESTED, not implied by render.

Buttons: peer buttons horizontal, never stacked; controls beside values they update; read-only progress plain text next to buttons, never entry box (placement law 2026-12-23). Slice 1 preferably zero mutating buttons; if refresh button added, beside state line, traced button→allowlist→dispatch→handler→render (v192 lesson: mocked route bypassed broken allowlist).

## Files to change (proposed, confirm on fresh slice)

Expected minimal set, repo-relative, no prefix:
- `tools/byzantine_agent_smoke.py` — nav button, pane HTML/CSS/JS, `primaryArea('ring0')`, poll/refresh only while visible, in-place updates (never rebuild buttons per poll; v203/v204 click-eating lesson), dispose poll on teardown.
- `tests/test_*.py` (existing smoke/monitor test file on fresh slice; name TBD by detection) — unit tests: nav contains Ring0, area switching aria/hidden, presentation-switch-only (no lifecycle POST on click), NOT_TESTED rendering when backend absent, discriminative mutation (remove nav entry / break area switch → test fails for intended reason, restore → pass).
- Only if backend data needed beyond existing `/api/monitor` status: `tools/byzantine_agent_monitor.py` read-only status projection. Prefer slice 1 with zero backend change: reuse monitor status + labeled recorded detector state. Any new endpoint/action requires allowlist trace and separate header.
- No MCEL app code, no entitlement/Hub code, no detector engine/native code, no blackball policy code in this patch.
- Docs: pretty_docs entry only if user authorizes; otherwise plan/topic recording only.

Pre-patch detection twiddle (required, read-only, on user tree or fresh slice): locate primary nav definition, `primaryArea` equivalent, monitor pane id/API, test files covering nav, current version marker. Backend snapshot is stale; do not patch from it. If fresh slice unavailable, plan stays plan.

## Visual proof gate (no render, no zip)

- Actual rendered app through user's entry point (`python -u -m tools.byzantine_agent_smoke --run --scheduler --open` or backend equivalent real server), real click on Ring0 nav, screenshot PNG newer than newest UI edit, looked at by Muse, attached with patch.
- Check in render: nav order/labels, peer buttons horizontal, Ring0 pane visible only when selected, Monitor/Agent/Muse still switch correctly, fields populated by forcing action (refresh/status), NOT_TESTED labels visible where owed, no stacked peer buttons, no entry-box progress, layout oracle findings [] if oracle covers head mount (v37/v38 head-mount oracle; confirm on fresh slice).
- Operational-semantics check in render: default surface answers protection/confidence/cost/escalation in plain language without requiring math; equations/alpha/beta/ratios only in expert/audit disclosure; uncertainty and NOT_TESTED visible, not buried.
- Never mock delivered route/API. Backend/DOM pass is not visual proof. User screenshot outranks passing tests.
- Discriminative oracle: controlled violation (e.g. hide Ring0 pane / break aria) must fail intended check; restore, pass.

## Qualification / tests

- Unit tests above + existing monitor/smoke tests rerun; report exactly which ran, counts, what not run.
- Bare command verified end-to-end backend before zipping (help/selftest as applicable; no model load for slice 1).
- Claim scope in delivery: "nav/view wiring + visual placement, read-only, recorded/NOT_TESTED data labeled" — not detector, not entitlement, not authority.
- Zip: unique filename never repeated, repo-relative members, shown as own item, apply command own block, run command own block, restart only if host code requires (smoke relaunch, state plainly).

## Risks

1. Stale snapshot → wrong files/lines, patch fails or clobbers v655+ work. Mitigation: fresh slice + detection twiddle, cumulative patch on current tree.
2. Conflation Ring0 Agent vs Ring 0 Monitor vs Ring0 entitlement. Mitigation: copy, separate nav entry, configurations panel, no entitlement code touched.
3. Authority creep: pane implies screen can condemn/blackball. Mitigation: read-only slice 1, non-authority footer, exact-confirm language, no mutating buttons.
4. Evidence blending: recorded detector numbers shown as live. Mitigation: evidence-class labels per panel, scope labels travel with numbers, NOT_TESTED named.
5. Poll/rebuild click-eating, init race, watchdog hacks. Mitigation: in-place updates, synchronous init selection like other areas, no timers over races (v11 lesson), dispose polls.
6. Unbounded cost: pane triggers model loads/verifications. Mitigation: presentation switch only, reuse monitor status, no new guest/model.
7. Wrong-chat execution. Mitigation: relay to monitor + Ring0 chats; build there unless user redirects.
8. Branch conflation: screen/confirm presented as exclusive architecture, exact verifier subordinated, installed-generation denominator treated as governing, or GPU concurrency economics implied qualified. Mitigation: four-branch table, separate economics, qualification labels per branch (audit correction 2026-12-30).
9. Research-dashboard drift: pane exposes mathematics instead of operational protection, requiring tinkering/understanding, violating governing semantics and non-expert acceptance. Mitigation: operational default surface, expert disclosure secondary, acceptance walkthrough owed and labeled NOT_TESTED until done.
10. Audit subsystem skipped. Mitigation: header gate run (PASS cited above), claim-check before sending, read-back recording, audits A evidence / B persistence / C objective + mathematics + audit-the-audit on delivery.

## Mathematics (Rule 5)

There is no single governing verification equation; each branch carries its own mathematics and qualification state, and the pane must not subordinate exact parallel verification to probabilistic screening.

- Exact parallel verification: cost ratio r = verification time / generation time, lower better, target <= 0.5. Measured qualified point: native CPU r approximately 0.584, count512/chunk8, exactness-qualified against native generation. GPU exact placements 1/2/4/6/8 at count32 vs native serial; native GPU generation denominator still owed, so GPU economics are not yet qualified. Historical GPU ratios vs installed generation must not be presented as the governing denominator.
- GPU3 arithmetic correction (NJ_ATTN): exactness is binary per capture point; first divergence localizes the operator (layer 39 attention pre-gate). Correction cost enters r only after NJ_ATTN03.
- Concurrent GPU verification (NJ_GPU): aggregate throughput and r_s(c) vs concurrency c, exploratory; mechanism (kernel concurrency vs serialization) undetermined without counters.
- Probabilistic screening (screen/confirm, complementary): expected ratio R(c)=r_s(c)+[(1-pi)alpha(c)+pi(1-beta)]r_c, minimized subject to beta <= beta_max, false-negative cost growing with downstream consumers and time since entry (bad-apple spread). Alpha point observation only, beta/pi unmeasured, forgery corpus owed; sensitivity unqualified.

Nav patch changes none of these quantities; it makes each branch's operating point, qualification state, and owed quantities visible, separately labeled. If pane cannot state each branch's mathematics with measured/assumed labels, that absence is a finding blocking delivery.

## Audit subsystem check (Rule 6)

Gate skill loaded and read; header written and checker PASS exit 0; prior findings: screen/confirm recorded, GPU3 owned by architecture, NJ_GPU02 exploratory-not-qualification recorded, claim-check rule added after recording failure. This plan did not check: fresh user tree nav structure, monitor chat's current smoke version/pending v655-v659 state, Ring0 chat orientation output. Those are named owed before patch.

## Decision needed

Conditional approval recorded per audit, subject to evidence-presentation corrections and this operational-semantics revision. Approve slice 1 scope (nav + read-only operational pane, expert/audit disclosure secondary, zero backend change preferred, zero mutating buttons), or amend pane content. Non-expert-protection acceptance remains NOT_TESTED until walkthrough + qualified-mechanism evidence. On approval: fresh slice/detection twiddle first, then build in monitor/Ring0 chat under this header, visual proof attached, no zip without render.
