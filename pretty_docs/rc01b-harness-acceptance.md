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

The supplied 2026-12-03 13:57 export plus RC01A has 22 canonical routes; the application gate correctly blocks (36 registry warnings; runtime reports absent in export). The broad product-test trial also identified obsolete application-package layout assertions and strict-schema failures. These remain product issues to resolve, not instrumentation test skips. The fixed instrumentation suite uses independent reducer/validator fixtures rather than those product-state assertions.

## Remaining implementation obligations

The full release harness is not complete. Clean Windows installation and actual upgrade/backup/restore/rollback still need executable candidate-bound drivers. Existing source-package verification and staged tests are not those drivers. Complete original-deployed-artifact equivalence is not established by legacy identity observations; the browser's original hash-only evidence still requires proof applicability. Integrated critical-defect/security/endurance and publication/post-release drivers remain outstanding. These gaps must not be bypassed or described as product failures. The existing substantive-validator refusal paths for the package lifecycle and critical review remain in force. No release approval or publication occurs from the new runner.
