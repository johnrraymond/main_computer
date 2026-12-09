# RC05A — Evidence applicability and remaining release gaps

## Purpose

RC05 is a proposed gap-closing tranche of the 0.1.0 release process, not a new certification authority or a new mandatory P0. The governing release policy and the existing `tools.release_acceptance` validators retain authority. Historical functional evidence may be reused only within its established scope, after the required source/deployment comparison. Release approval remains separate. This tool performs no live tests, payments, deployments, service restarts, installations, rollbacks or changes to operator review records.

## Run

From the repository root:

```powershell
python -m pytest -q --confcutdir=tests tests/test_rc05a_evidence_audit.py
python -u -B -m tools.rc05a_evidence_audit
```

The default installer campaign is the clean RC04I5B run `44ae4674501e4503b8033677ec2efe37`; the independent install path receipt is `b63ba14db9184886a35b9d1bd02d9de2`. Both identifiers can be explicitly overridden using `--campaign` and `--fresh` for the same campaign structure. No discovery of unrelated installer operations is attempted.

Reports are written only to a new `runtime/reports/rc05a/<uuid>/` folder by the new audit code. Start, stage transitions and ten-second heartbeats are printed. Each stage runs in a separate bounded process; limits are 150, 240, 180, 120 and 150 seconds respectively. The existing bounded RC01 source scanner is reused; the witness is an instrumentation-source digest, not a complete release manifest, and excludes independently maintained Game, NanoJev and py2bend trees. Git identity is reported separately; a missing or dirty checkout is not treated as a clean candidate.

## Outputs and interpretation

- `source-before.json` and `source-after.json`: current scoped source and Git identity. A changed source witness makes the audit incomplete. RC01 prior regression receipt is correlated to this witness when available; an older regression is not automatically a current candidate result.
- `functional.json`: the existing functional authority's fresh read-only evaluation, including exact required proof keys, rejected reports, historical evidence and the existing per-proof source comparison/revalidation plan. No historical `PASS` is rewritten. Known isolated refresh commands are surfaced but never executed. Missing proof, stale scope, changed/unclassified source, and deployment/candidate binding are separate matters. A proof with no original manifest cannot acquire one retrospectively.
- `applications.json`: existing application authority and truth gate (`--no-write`), including freshness and repository-binding checks. A blocked application is not automatically a product defect.
- `local-receipts.json`: correlate the clean RC04 lifecycle campaign and independent Install receipt with the exact Setup.exe bytes and tested build/manifest, including the original and edited fixture digests and recorded clean path results. This validates report correlations; it does not repeat verification of all archived native reports, journals, user data or backup contents. If the executable changes, the historical operation evidence remains historical. RC03 isolated TLS and live domain evidence are distinguished, including explicit Safe coverage. No new live domain sessions are created. Additional bounded locators find CM06 Gofer and SLH stress/soak/lab-exit receipts, but do not admit them or infer production coverage from their status. Other backend and native component reports require separate inventory where relevant to the release.
- `report.json`: consolidated counts, deduplicated changed/unclassified paths, proof-specific remaining work, application blockers, local receipt dispositions and phase report hashes. `AUDIT_COMPLETE` means the inventory ran and the scoped source remained stable, **not** that release gates passed. `AUDIT_INCOMPLETE` means a phase failed/interrupted or the scoped source changed. Missing, blocked or historical evidence remains explicitly visible even when the audit completed. No release approval is generated.

The next decision is based on actual audit findings. Review changed proof dependencies and candidate/deployment provenance before choosing which isolated regression or live test to run. No automatic financial replay; separately authorize any paid or mutating test, and never disrupt a deployed Mainnet Hub for fault testing. Review backend failure evidence for shipped critical dependencies. Require bounded mixed-workload resource stability only to the extent necessary to demonstrate the shipped operation's correctness; large-scale capacity is P2 unless it undermines a P0 or an advertised release promise. The audit does not set arbitrary throughput or duration targets.

## Scope and safety

This is a new audit module, tests and documentation only; no existing production modules, acceptance validators or reports are replaced. The source API was inspected in the December 5 repository export; the later RC04I4D patch was inspected for the installer receipt format. Actual current Windows sources and runtime reports are only available on the operator machine. If an existing authority API has changed, the corresponding phase fails visibly instead of falling back to weaker criteria. The source comparison uses the existing accepted proof-scope policy; it does not establish a new exemption list.
