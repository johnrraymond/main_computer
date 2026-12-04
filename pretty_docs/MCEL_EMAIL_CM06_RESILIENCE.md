# CM06 — Operational resilience

## Authority and boundaries

This campaign inherits the successful CM05B report and its CM05A/CM05/CM04 chain. It admits only the retained disposable managed RFC fixture, revalidates its controller, resource UUID, mailbox inventory, account inventory, container and storage, and uses the existing protected acceptance journal. The production MCEL/Gofer APIs remain the authorities. No UI modification, reprovisioning, remote delete, account replacement, manual synchronization, or manual prefetch is part of the campaign.

The Gofer stop/start temporarily interrupts all accounts in that container. Run during a quiet period and avoid concurrent Email mutations or controller changes. The optional fixture endpoint outage stops only the admitted remote service, with Docker cleanup disabled. It is an endpoint-availability test, not a packet-level network partition. It submits one disposable message while the endpoint is offline and independently checks eventual unique delivery; no retry is issued by the harness.

## Task lifecycle law

A CM03 worker holds an OS-owned cross-process task lease from before the RUNNING receipt is committed until its worker exits. The existing lifecycle lock serializes journal mutations. A status reader never marks an operation interrupted merely because a process-local ACTIVE set is empty. Only a reader that can acquire both locks may reload the protected journal and persist INTERRUPTED. Recovery is a separate explicit action. No remote mutation is performed by stale-receipt reconciliation. The CM04 journal waiter also performs this reconciliation, so a dead worker does not consume the entire deployment timeout. Legacy workers holding the lifecycle lock are protected; install/restart the backend only when no operation is active.

## Live checkpoints

1. Validate previous evidence and fixture ownership. Admit network-ID drift only with explicit authorization and unchanged network membership, container, mounts, and incumbent account inventory.
2. Start a CM03 diagnostic worker in a disposable process. Terminate that process abruptly at the production status call. Verify the durable RUNNING receipt is reconciled to INTERRUPTED by another process, then use the actual recovery action on the same resource.
3. Enroll the two existing test mailboxes, send one tagged message, and capture local identity.
4. Stop the existing Gofer container, send an independent SMTP message while it is down, independently verify the remote message, and restart the exact same container ID. Verify changed process start time, unchanged mounts/network/account inventory, autonomous backlog hydration, original local message identity, and remote message uniqueness.
5. Start an actual managed password transaction in a fresh process. Exit at REMOTE_VERIFIED before Gofer's credential update. Verify the protected transaction survives, the remote accepts the new password and rejects the old one, and a different transaction owner cannot inspect or recover it. Recover using the original transaction owner, reject replay, verify bidirectional mail and original message identity, then restore the original password using the native coordinated operation.
6. Optional endpoint outage: verify owned resource, stop with Docker cleanup disabled, observe all mail ports unavailable, submit once through Gofer, start the same service, verify authentication and autonomous delivery with independent exact envelope/body uniqueness. Any ambiguous stop/start or write retains the protected recovery state.
7. Check exact inventory and original message identity; remove only disposable local accounts and temporary fixture trust, verify incumbent identity, and retain the remote fixture.

The live campaign must not be represented as a proof of full supervised MC backend restart, packet-level network partition, per-local-user mailbox isolation, or live UI recovery. The Gofer store is installation-scoped; transaction-owner denial is narrower than user-level mailbox ACLs. The Linux isolated tests exercise actual subprocess death and lock release; Windows lock behavior requires the live campaign. If an operation is interrupted, preserve the report and protected journal; do not rerun or remove accounts until recovery state is reconciled. The report is under runtime/reports/mcel_email_cm06_acceptance/<run>/report.json.
