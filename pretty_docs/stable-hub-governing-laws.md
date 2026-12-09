# Stable Hub governing laws and scoped acceptance

LAW-SLH consolidates the audit of the December 5 production source, Stable Hub financial contracts and the existing Lean/Bend proof books. It corrects the identified reservation/first-charge and claim replay violations at the ledger authority boundary. The IDs and exact-credit accounting arithmetic are unchanged. It does not change the external settlement rails, make a live payment, or authorize production promotion.

## Governing requirements (independent of implementation)

| Law family | Required system property | Current evidence and open obligation |
|---|---|---|
| Value and provenance | Every account, reservation, charge, earning, claim, batch and payout conserves authorized exact wei by identity and denomination; aggregate conservation cannot excuse a wrong beneficiary. | Source-linked arithmetic, existing aggregate histories, new per-obligation and account-identity laws. Universal multi-record, multi-rail refinement is open. |
| Financial intention | Every durable operation key names a single immutable authorization. A conflicting replay returns no success and commits no change. | New reservation and charge guards, claim selector binding, concrete rejection/effect witnesses. Historic evidence and empty-claim semantics are limited below. |
| Settlement | Only a funded, authorized completed obligation creates an earning; it can be claimed, batched and settled at most once by the rightful beneficiary. | Existing charge/claim/batch models and effect witnesses; external settlement finality remains open. |
| Identity and authority | Effects require the authenticated actor, authorized account, correct scope and current owner generation. | Existing authentication, worker ownership and fencing contracts; complete acquisition and all paths remain open. |
| Atomicity and recovery | Refusal/rollback leaves durable state unchanged; a committed intention cannot be applied twice across restart or lost acknowledgments. | Deterministic optimistic-transaction fake and replay tests, including new conflicting cross-hub reserve/claim races. Live FDB and arbitrary interleavings remain open. |
| Privacy | Response fields and financial provenance are disclosed only to their authorized audience. | Existing financial privacy regressions; formal information-flow and timing/diagnostic noninterference remain open. |
| Progress | Given fair scheduling and functioning durable dependencies, every accepted obligation eventually resolves or is explicitly recovered. | Lifecycle safety is modeled; liveness and external availability are not proved. |
| Executable correspondence | Compiled execution preserves source-level law-relevant behavior and refuses invalid ownership. | Current-source translation, partition inventory, Lean/Bend gates and native probes; actual endpoint and universal compiler refinement remain open. |

## Production corrections

1. `StableHubPayoutLedgerDirectory.create_hold` must reject an existing hold whose stored requester wallet, run, partition or normalized price ceiling differs. Existing session/worker/amount/unit/finalization guards remain intact. Exact identical held replays have no effects.
2. `spend_request_credit` must not create the first charge with a different run, partition or ceiling than the held authorization. New-style committed charge replays also require the hold to agree on these fields. The B03U historical receipt compatibility rules are retained; missing historical values are not invented from retries.
3. `record_worker_claim` must bind nonempty successful claims to the canonical set of requested earning IDs. A retry can change ordering or repeat the same ID but cannot substitute, add or remove an earning. An empty selector is the select-all operation, not a later recomputation of the original selection; an identical keyed select-all retry returns the original committed claim. The actual earning order and the historical claim ID algorithm are unchanged. Empty results still do not create a durable economic claim and do not consume an idempotency key; this is an explicit remaining boundary, not certified exactly-once empty-response semantics. Historic claims did not preserve the original selector: explicit retries must match recorded earnings, while implicit retries retain compatibility. No migration invents historical intent.

New guards are separately enrolled in the source-linked Bend decision inventory. Three modified production method pins were reviewed and updated; the old arithmetic/decision projections and negative controls remain. The transactional fake fixtures now submit the same run, partition and ceiling at reservation and charge (not inconsistent placeholder values).

## Mathematical and executable evidence

`SLHGoverningLaws.lean` defines an abstract immutable obligation and guarded one-way lifecycle, proves identity/value preservation across arbitrary finite serial histories of that model, proves terminal inertness, exact canonical-selector equality and account-locality. It assumes observations have already been normalized and authorized; it is not a proof that Python, the database or network implements that relation. Concrete witnesses evaluate the exact production ledger source with independent expected values and whole-document no-write checks. Each mutation must introduce a new mismatch relative to a passing production observation; source drift or a tool failure is not a mutation detection. The full campaign runs the existing B03 source arithmetic/decision and adversarial Lean books as well as the new book and independent concrete witness theorems. No `sorryAx` or unapproved axioms are accepted.

Run from the repository root:

```powershell
python -m tools.python3_to_bend2.law_slh
```

This is the consolidated campaign, using the existing certified Docker image (20 GiB maximum; 16 GiB per native stage; two CPUs). A fast focused kernel/witness check is available with `--new-laws-only`; `--proof-only` adds the old B03 and adversarial campaigns and transactional regressions without compiling. `--source-only` is diagnostic only and cannot certify the kernel. Reports and exact checker diagnostics are retained under `runtime/reports/law-slh/` and the existing B03 report directories.

For the full campaign a fresh non-Temporal B03D translation is mandatory. The B03V9B compact emitter is revalidated against its historical stock C controls using the retained B03D run `1796367500673411743-3a5980ca`, B03V7/V8/V9A artifacts and certified toolchain. A distinct target manifest is made from the new source. Old C references transfer only if part ID, generated source hash and every asset hash match. Old objects are reused only through the existing exact recipe and byte/hash checks, preserving their original compiler identities and receipts. Changed objects are rebuilt, with the normal B03V6 structural, mathematical and native preconditions. The target certificate identifies the historical emitter evidence separately, not a proof of byte-equivalence for changed inputs. A prior complete ELF is never counted as verification of repaired source. Keep the retained historical reports and caches. A re-run can reuse exact matching objects from previous target builds.

A successful full campaign reports `LAW_SLH_CURRENT_ELF_SCOPED_GATES_PASS_SUFFICIENCY_OPEN`. This proves neither full live service correctness nor sufficiency of the law set. The implementation census remains an inventory of candidates, not a complete semantic effect map. Complete record-level, concurrent, external-commit, information-flow and liveness refinement remain required for whole-service certification. No real funds or live network/database settlement are exercised.
