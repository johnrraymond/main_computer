# RC01B — Certification instrumentation acceptance

## Independent acceptance targets

Functional acceptance evaluates the 40 economic/authorization criteria. Release certification additionally requires the exact candidate, installation, operational and application evidence, and explicit approval. The instrumentation regression campaign is separate from both. Run it during parallel development without creating a candidate or authorizing any financial action:

```powershell
python -m tools.release_harness_acceptance
```

The fixed isolated regression suite checks every collected test's setup, body and teardown, rejects deselection, collection errors, xfails and unauthorized skips, compares the source manifest before and after, and writes a unique report under `runtime/reports/release-harness-acceptance`. The known Windows symlink case may be inapplicable due to privilege restrictions. A PASS_IMPLEMENTED_HARNESS result means the implemented instrument passed its tests, not that the full instrument is implemented or the product certified. The separate full_harness_status intentionally remains INCOMPLETE.

## Historical versus applicable evidence

Both inventory modes now discover completed native browser and independently reconciled late-cleanup proof without an age-at-review expiration. The original operation, timestamps and source fingerprints are not rewritten. Candidate review still requires current-source and live browser freshness; recovered historical proof cannot bypass that requirement. For six native/organizational receipt families, an original manifest and substantive postconditions can be validated independently of the current source. Stale valid receipts are reported separately in `historical_but_not_current`; these are not promoted to functional PASS. The per-proof `proof_revalidation_plan` deduplicates the consumers and identifies relevant/unclassified changed paths, missing proofs and applicable isolated refresh commands. No replay is authorized. Current dependency equivalence remains conservative: the FA12F audited exemptions and exact validator transitions are unchanged. Original hash-only receipts cannot establish transitive source or deployed-artifact equivalence on their own.

## Mandatory application gate

Certification now invokes the existing MCEL application-authority reconciliation and release-grade truth auditor with fresh canonical, repository-matched runtime and acceptance evidence. It also parses the requirements registry from the authored docs. Every canonical advertised application must have a truth entry, proven runtime and acceptance, an enrolled acceptance contract and a complete requirements contract; active semantic routes require semantic-runtime proof. The registry must be strict-schema ready. A package-only candidate does not automatically count as a shipped canonical route. Legacy canonical routes are not silently exempt; they can pass only with actual relevant requirements and evidence. A reviewer cannot override the machine gate. Functional economic acceptance does not run this gate.

Historical snapshot: the supplied 2026-12-03 13:57 export plus RC01A has 22 canonical routes; the application gate correctly blocks (36 registry warnings; runtime reports absent in export). The broad product-test trial also identified obsolete application-package layout assertions and strict-schema failures. These require diagnosis and correction at the appropriate authority, not instrumentation test skips or automatic classification as operational product defects. The fixed instrumentation suite uses independent reducer/validator fixtures rather than those product-state assertions.

## Current implementation obligations (December 8, 2026)

RC04 executable Windows setup and upgrade/backup/restore/revert/reupgrade drivers have since been implemented and exercised. The RC05A2 audit (`runtime/reports/rc05a/113a8f7d33244b2fab20d837524bec3f/report.json`) reports `SCOPED_RECEIPTS_PASS` for the installer and `PASS_FUNCTIONAL_ACCEPTANCE` for all 40 criteria across 15 P0 gates. See the [evidence register](release-acceptance-0.1.0-evidence.md) for original path receipts and tested artifact identity. Do not repeat the successful campaign solely because final certification is incomplete.

The current `tools/release_acceptance.py` still explicitly refuses PASS for `PACKAGE/clean-install`, `PACKAGE/upgrade-rollback` and `CRITICAL/defect-review` with `SUBSTANTIVE_CERTIFICATION_VALIDATOR_REQUIRED`. Finish the actual validators using existing receipts and fail-closed negative tests, not manual flags or weaker gates. Candidate binding, original deployed-artifact provenance, and applicable browser freshness remain mandatory. The existing application gate requires current canonical truth and acceptance; integrate the already implemented package-local requirements/acceptance authorities and resolve actual schema/binding deficiencies. Retain all mandatory application criteria and reconcile advertised scope under the release policy rather than silently excluding routes.

Integrated security/endurance and publication/post-release acceptance remain open to the extent not already covered by applicable receipts. The [release patch plan](release-acceptance-0.1.0-patch-plan.md) is the current queue. The independent harness regression result is not final certification; no release approval or publication occurs from this documentation update.
