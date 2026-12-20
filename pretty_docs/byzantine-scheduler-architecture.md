# Byzantine Scheduler — Unified Architecture

Status: revised baseline adopted 2026-12-19. Open architectural list empty.
Implementation not yet authorized; next scope is BS01A–C only, backend-first,
on user "do it". Canon excluded: parked component of the RAG system. The
byzantine scheduler is the wide-sweeping operating layer governing the
lifecycle of every intelligence result in Main Computer.

Companion design: `BS01A-C_backend_design.md` (adoption addendum, contract
inventory, event envelope, reducer, ladder, package, scenario matrix).

## 1. Governing principle

The problem is not simply detecting malicious responses. It is managing the
consequences of having acted on intelligence whose reliability is not yet
established. The scheduler answers continuously: what was produced, what
evidence supports it, who relied on it, what is the cheapest way to resolve
uncertainty, what must be reconsidered if defective, and what the system is
authorized to do about it.

Delivery, settlement, verification, finality, and authorization to act are
five different things. A result can be paid, delivered, and incorporated
without being verified; a verified result grants no permission to execute
external actions. No silent state change to a user's history: every
transition is ledgered with cause, evidence, and authorizing policy, visible
to the owner.

## 2. Binding decisions AD01–AD12

- AD01 Delivery, settlement, verification, finality, authorization independent.
- AD02 Current state is a projection of append-only events over independent
  dimensions, not a flat status machine.
- AD03 Scheduler enforcement cannot depend on an unverified neural decision.
  AI output is evidence, not permission.
- AD04 Questioning window, retention lease, financial finality are
  independent clocks.
- AD05 Findings specify property, subject digest, scope, method, strength,
  limitations. Clearance is never global.
- AD06 Chat marking establishes recovery eligibility, not remedy consent.
  Consent is scoped: target, remedy, budget, expiry, bounded uses; atomically
  claimed; duplicates/restarts cannot double-regenerate.
- AD07 Response defect, execution deviation, and worker misconduct are
  distinct findings. Neural suspicion cannot authorize blackballing or
  confiscation without a generalized qualified evidentiary contract (BS01N)
  and Hub adjudication. A wrong answer is not fraud.
- AD08 Deterministic core qualifies independently of every live component.
- AD09 Validation planner v1 is a deterministic explainable ladder, not an
  uncalibrated optimizer.
- AD10 Worker investigations cannot disclose another user's private history:
  no identifiers, payloads, precise timing, per-user counts, chat existence.
- AD11 Presets qualify on previously unseen held-out test packages.
- AD12 Provisional delivery and held authoritative effects are visible.

Playback displays history, replay reconstructs it, verification creates
evidence, counterfactuals create separately identified branches. Never
equate replay with verification or charge for viewing history.

## 3. Measured foundation (2026-12-19, user machine)

- WEC06C live: thinking generation 154.8s, full-trajectory check ~31.6s
  (~4.9x faster), final-answer 26.3/15.2s. Non-thinking ~parity, tabled.
- Scheduler bundle live: mean generation 151.3s, mean natural check 26.2s,
  check/generation 0.173 (~5.8x); mutant flagged 5/5, natural 0/5; 4 chats,
  1 monitor worker, utilization 0.229, mean queue wait 0, mean lag 26.2s,
  max 51.7s. Ratchet proven: --replays=6 added exactly one entry.
- Caveats: serial scoring only (batch rejected, logits diverged), one prompt
  family, generation variance 36–484s, mean dominated by one entry.
- BA06D4: prior scoped evidence of bounded deterministic retrieval recovery
  (Ring 3 + Ring 0 monitoring, blackball, retrospective verification,
  invalidation, checkpoint restoration, receipt reuse). Not rerun; not
  arbitrary neural reasoning.
- `stable_hub_blackball.py` accepts only qualified deterministic contracts.
  WEC surprisal cannot wire to authoritative exclusion. Epistemology gate.

Working assumption: Ring 3 workers think; checking ~17% of generating; one
monitor worker drains several asynchronous chats, lag = check time. Six
paranoid chats will routinely be briefly behind; staffing measured, not
assumed (mean capacity ~5.77 generating workers per monitor worker).

## 4. Components, authority, packages

Packages: `main_computer/byzantine_ledger/` and
`main_computer/byzantine_scheduler/` separate; ledger knows no scheduler
policy, scheduler imports ledger contracts, never reverse. Runner:
`tools/byzantine_scheduler_smoke.py` (proposed, not implemented).

- User: expenditure, acceptable risk, chat modification, regeneration.
- Hub: identity, entitlement, settlement, authoritative blackballing.
- Byzantine Ledger: reusable reconciliation machinery — ingestion and
  provenance, identity/receipt binding, deduplication, causal ordering,
  conflict detection/reconciliation, authority-specific validation,
  deterministic replay, audit. Authoritative about what was recorded and how
  it reconciled, not about truth of recorded claims. Contradiction preserved;
  unresolved uncertainty is ground-truth state; suspect retained until
  identity established; no silent overwrite. Distinct from independently
  authored expected test ledgers.
- Scheduler: obligations, policy, transitions, remedy coordination, damage
  tracking, easiest-double-check solving, capacity/cost.
- Monitor: independent verification evidence, dispatch (Reported response >
  Reported Worker > Routine, burst 3, one-in-four Routine reservation).
- Worker: produces intelligence. Agent: mission use of intelligence.
- Bastion: admission from provisional to authoritative state, quarantine,
  checkpoints, recovery. BA06D4 rollback code used as-is.
- NanoJev: experimental paranoia triage, shadow mode first; high paranoia may
  promote queue priority, low paranoia never exempts mandatory verification.
- HCE01: stateful chat identity/lineage/revision/lease; converge C/D/G.
- WEC: trajectory checking, frozen bundles, measured costs.

Existing seams imported, not reimplemented: Hub session/settlement APIs,
blackball preflight/authorize/settle, agent campaigns/checkpoints/suspicion,
Monitor dispatch, wec_scheduler bundle/arrivals, trust-contract classes,
chat execution contract, Bastion WorkPacket/Admission, rag_live Economy.

## 5. Questionable history and state dimensions

Per turn append-only lineage: requester/chat/lineage/revision, request/
session/run/receipt IDs, worker/wallet/ring/epoch, model/runtime/config,
input/output digests, prompt/trajectory/final references, generation time,
cost, policy revision, dependency edges, evidence references. Preserve/
hydrate saved chats (bundle is prototype); versioned format; refuse or
migrate what cannot be faithfully restored.

Dimensions: Execution (requested/running/generated/failed), Settlement
(pending/settled/disputed/reversed), Evidence (property-by-scope findings),
Finality (open/time-sealed/reopened), Remedy (none/held/invalidated/
replacement pending/replaced), Exposure (private/delivered/relied upon/
admitted). User-visible states derive: settled-provisional, verified,
suspect-by-association, flagged, validated-clean (scoped), damaged,
time-sealed, corrupted-time-sealed (settled+suspect+time-sealed), invalidated,
regenerated (linked), quarantined. Inconclusive stays suspect.

Blackball blast radius: suspected period, defective results, unverified
results, previously validated scopes, downstream dependents are five sets.
Isolated sample does not close an interval; continuously qualified checkpoint
requires continuous coverage for required properties. Lag x arrival rate =
invalidation window. Validate existing work for brain damage before any
regeneration; regeneration only damaged turns, only with consent, new linked
entry. Finished chats not auto-rehydrated for possible damage; read-only
validation may run inside questioning window (anchored to turn delivery, 7
days experimental default); past window final unless user reopens.

Rollback: BA06D4 checkpoint granularity is coarse (suffix invalidation,
bounded retrieval proof) but code used as-is; scheduler dependency/scoped
findings select earliest affected checkpoint. Rolled-back work preserved
never deleted: invalidated suffix becomes functionally abandoned branch
(turns/trajectories/receipts/workspace/findings intact, not authoritative),
recovery on new linked branch. Enables adjudication evidence, selective
salvage/re-admission after validation, honest audit. Filesystem rewind never
rewinds Hub ledger, blackball, consent, or evidence. Irreversible actions
need stronger admission before execution.

## 6. Findings, strength, corroboration

Categorical strength, not numerical: Signal (reason to investigate),
Heuristic (non-conclusive evidence), Corroborated (meaningfully independent
agreement), Qualified reference (agreement/disagreement within exact scope),
Formal (property under declared assumptions). Categories are not
interchangeable confidence levels; formal proof of a function does not prove
a worker executed it; execution fidelity does not prove semantic correctness.
Outcome separate from strength: support / adverse / inconclusive-abstain.

Corroborated subcategories by corroborator: self-attestation, same-worker
rerun, peer Ring 3 rerun, Ring 0 check, deterministic oracle/qualified
reference, formal. Each records corroborator identity, ring, epoch, method,
independence group. Correlated duplicates do not multiply strength;
conflicting qualified findings unresolved absent versioned adjudication rule.

Easiest double check: maximize justified confidence per cost. Damage classes
map to methods (transport hash, identity evidence, schema, oracle/test,
final-answer assessment, WEC trajectory, pinned source, semantic assessment,
code test/proof, upstream dependency first). Ladder v1: reuse qualified
findings, validate bindings, deterministic oracle/invariant, inexpensive
targeted checks (paranoia promotes priority only), scoped independent
assessment, stop unresolved when no method/budget/deadline/consent suffices.
Insufficient evidence is a legitimate terminal outcome. Plans record
considered/rejected methods and reasons. Regeneration is remedy, outside
ladder.

## 7. Capacity, dispatch, dials, presets

Control target is bounded exposure, not utilization. Admission controls:
arrival rate, reserved verification capacity, max unchecked age, dependent
work accumulation. Never silently reduce promised coverage. Metrics: arrival/
service rates, lag mean/median/p95/max, oldest unchecked age, unchecked by
worker, retrospective demand, exposed descendants, suspicion-to-finding and
finding-to-recovery times. Dispatch classes add critical containment,
worker investigation, recovery prerequisite; containment bounded, cannot
starve Routine; per-user fairness within classes; obligations survive
pause/restart with age intact.

Dials: chats/arrival/variance, monitor workers shared vs reserved, check
scope, serial vs batch, sampling/coverage, priority burst/fairness, paranoid
bound, threshold, questioning window, consent/retention/finality, budget,
distrust rate, NanoJev threshold/promotion, bundle size/variety. User surface:
Paranoid (exhaustive, bounded provisional exposure, authoritative effects
held), Standard (adaptive, mandatory adverse investigation), Relaxed
(reduced routine sampling, authority boundaries preserved), questioning
window, recovery-eligibility marking, per-result distrust action (response /
worker / reasoning / retrieved evidence). Advanced dials underneath.

## 8. Storage and budget

Single container; scheduler itself need not be Byzantine; no FDB. SQLite
adopted for deterministic foundation: single database for ledger, obligation
identities, budget reservations, remedy claims; WAL mode synchronous=FULL;
database directory on persistent local storage outside disposable container
filesystem; backups through SQLite backup API only (WAL is state, copying DB
file alone unacceptable). Crash/restore tests: kill during transaction = no
partial transition; container removed/recreated = ledger survives; crash
after commit = obligations/claims recovered; backup restored = identical
projection; projection deleted = rebuilt from ledger. Qualification choice,
not production-store decision.

Budget: Ethereum-compatible BigInt integer minor units, never floats;
canonical decimal-string serialization; uint256 bounds validated on ingress.
Costs, reservations, releases, consent caps, charged credits exact.

## 9. Deterministic package, massive smoke, Taguchi

Frozen package: manifest, workload (chats/turns/dependencies), evidence
(completions/trajectories/receipts/outcomes), scenarios (arrivals/faults/
user actions incl. distrust clicks/paranoia inputs), policies, evaluator-only
expected ledger/projection/metrics. Ratchet grows only to demand, entries
immutable, regenerate creates new generation, mixed-model refused, held-out
generation never loaded by tuning. Scheduler cannot inspect expected results
or fault labels. Expected ledgers independently specified, never generated
solely by implementation under test.

Qualification architecture: function tests prove invariants, component tests
prove capability independently, seam tests prove exchange, unified smoke
proves composition only. Failure localizes to component or named interface.
Import-graph enforcement is existing principle. Component change requalifies
affected contracts, not whole system.

Massive smoke imports Hub, agent smoke, monitor smoke; scheduler over them;
package chats workload; six paranoid chats (honest control, single damage,
multiple suspects mostly clean, long dependency chain, time-sealed finished,
agent mission with Bastion checkpoints). Layers: deterministic fixture, real
Hub Lab, native WEC, Bastion, HCE01, integrated. Live modes explicit, never
silent fixture fallback; fixture success never masquerades as live success.
Scenarios BS01–BS36 incl. crash during planning, duplicate consent/remedy,
scoped clearance, conflicting identity, expired/revoked consent, suspicion vs
damage vs exclusion, late finding after sealing, correlated/contradictory
evidence, cross-user denial, playback/replay/verification/counterfactual,
incompatible package, BS36 negative controls proving smoke fails when
behavior violated.

Taguchi: correctness separate from optimization. Block A load/staffing/
coverage/scope/priority/triage; Block B window/budget/consent/finality.
L27-class screening, responses detection latency, max unchecked exposure,
affected descendants, validation cost, effectiveness, false positives,
utilization, provisional delay, recovery cost, unnecessary regenerations.
Confirmation experiments for interactions: chats x workers, coverage x
window, priority x fairness, scope x damage type, NanoJev threshold x
workload, lag x dependency growth. Screen cheap deterministic, confirm native
WEC only worthwhile configurations. Presets tuned on tuning package, confirmed
held-out.

## 10. Campaigns and gates

BS01A–M roadmap, not one campaign: Foundation A–C (contract inventory,
Byzantine Ledger + reducer, frozen package + independent evaluator,
`--fixture` smoke); Composition D–G (Monitor fix qualified separately first,
Hub receipts/blackball, validation planner/consent, Bastion recovery);
Evidence research H–I + BS01N neural adjudication gate; Policy J–K Taguchi +
held-out presets; Stateful L HCE01; Acceptance M unified smoke. BS01N does
not block foundation or qualified deterministic contracts.

Invariants: no duplicate paid work or verification charge, no silent
forgiveness/history modification/consent escalation, no unauthorized
authoritative effect, no lost obligations after restart, no stale lease
writes, no cross-user disclosure, no false qualification. Reports under
runtime/reports/byzantine-scheduler/ with verdict, failing component,
evidence class, package/policy identity, source revision, metrics,
incomplete stages.

Success: deliver provisional intelligence quickly, question it economically,
know exactly where defective intelligence propagated, preserve valid work,
prevent provisional intelligence acquiring unauthorized authority, recover
without regenerating everything, preserve complete history of what happened
and why. Scheduler manages uncertainty; Bastion contains consequences;
Byzantine Ledger ensures neither can conceal what occurred.

## 11. Campaign space record (Monitor Agent Work)

The Monitor Agent Work space is the campaign visibility surface; this
document and the repository remain source of truth. Space state at adoption
(2026-12-19): claims 1-14 cover Monitor dispatch, deviation, Hub phase10
(smoke, user-machine run outstanding), empty-answer and None-receipt fixes
(proven in rebase, patch awaiting authorization), canon claims parked.
Claim 15: WEC06C x HCE01 intersection join obligation. Claim 16: questionable
history, preserve/hydrate, validate before regenerate, consent. Claim 17:
massive unified smoke as composition proof. Claim 18: BS01 baseline
AD01-AD12, Byzantine Ledger, abandoned-branch rollback. Runs logged: WEC06C
live checking-vs-generating, scheduler bundle live replays=5 and ratchet
replays=6, backend scheduler tests, monitor rebase 48p/0f/2s, smoke-index
dry-run. Open tasks include phase10 Hub run, deviation metric redesign,
BS01A-C build on user authorization. Space parameters record assumed values
(tolerance 0.5, burst 3, bank cap 8) with sources; assumed is not calibrated.
