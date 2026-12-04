# FA12F — Functional evidence provenance and source scope

Functional acceptance is an inventory of validated scoped evidence, not an
attestation of the current release candidate. The original report bytes,
source manifest/hash, operation timestamp, transaction identifiers and cleanup
records remain immutable. The candidate certification path (`--certify`)
continues to demand its exact candidate identity, evidence bindings and fresh
browser evidence; nothing in this migration awards release approval.

## Core scope

FA06/07, FA10B and FA11 compare original and current complete manifests with
an explicit audited application-leaf exclusion policy in
`tools/fa12_evidence_scope.py`. The three Email and OnlyOffice leaf paths are
excluded from invalidation, not removed from original receipts. Shared routing,
authorization, accounting, transport, test inputs and unclassified changes
remain invalidating. The specific changes to the acceptance-only validator
files in FA12F are admitted by exact before/after file hashes, not wildcard
exclusions. Original hashes and source comparison results are exposed in the
functional inventory. New app exceptions require an explicit dependency audit.
No automatic import-graph proof of dynamic route independence is claimed.

## Browser proof

The original browser report's aggregate source hash is retained even when it
no longer matches the current source. Historical functional admission still
requires the canonical network/route, original report window, gate evidence
link, all proof marks and all required cleanup. The historical time policy
removes only the age limit at review time; missing/future timestamps remain
invalid. The original aggregate alone does not establish current-source
compatibility. The default live validators and candidate review retain the
60-minute age check and exact source fingerprint requirement.

## Recovery of the completed work-cycle

`python -m tools.fa12_reconcile_completed --bundle <original-bundle> --apply`
checks the original local receipts, failure bundle manifest, exact local
journals, correlated request/session, all 18 marketplace checkpoints, revoked
MSK, sustained withdrawal, policy restoration and gateway session revocation.
It requires two Windows process-inventory samples showing no Chromium or
competing acceptance processes. The new recovery archive is under the original
run directory (`late-cleanup-recovery-v2`), containing the original receipts,
original bundle and a separate content-bound late cleanup witness. It commits
by directory rename, never overwrites the original UNVERIFIED report, and
keeps the existing financial replay quarantine. The functional inventory
revalidates the archive and original journals on discovery. It does not invoke
work, sign, fund, revoke, stop processes, or extend the original timestamp.
Historical evidence does not prove present ledger balance or current runtime
readiness. The permanent Chromium teardown defect remains separate.
