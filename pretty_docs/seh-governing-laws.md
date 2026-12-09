# SEH governing laws and sufficiency acceptance

This supplement to the [real relay specification](seh-real-relay-deployment-and-acceptance.md) defines obligations independently of the current implementation. It applies to the current Python relay and any native replacement, not only the historically pinned specialized Bend candidate. No deployment is authorized by this campaign.

## Governing obligations

| ID | Requirement | Implementation/effect boundary | Evidence | Remaining refinement |
|---|---|---|---|---|
| AUTH | Only the enrolled SLH can publish a fresh, scope-bound authenticated tunnel. Every non-object decoded authentication response is refused with code 1008 and no registry publication. | `_handle_slh`, `verify_object`, challenge creation and registry publication | Source-linked decisions, real signature witnesses, JSON domain controls, Lean `auth_exact`, actual native peer | Entropy/crypto assumptions, all parser limits and errors, cryptographic implementation refinement |
| OWNER | The primary channel and each lab have separate namespaces. A stream's original tunnel is its authority for send, data, authentication and cleanup. Replacing a registry entry does not transfer authority. | `_send_slh`, `_handle_slh`, `_handle_client`, `_client_tunnels` | Existing effect routing and inbound controls, owner/scope induction, native lab and reconnect cases | Linearization of every concurrent effect, transport failure semantics |
| ID | IDs are unique within a process, never wrap, and exhaustion refuses new streams. | `_new_stream_id`, `_handle_client` | Existing allocator proof and tests | Across process restart the nonce is probabilistic; no durable uniqueness theorem |
| RESOURCE | Capacity applies jointly across channels: configured live cap <=64, pending <=16, admin <=8, lab tunnels <=2; queue bytes include in-flight sends, aggregate <=8 MiB. | Admission, timers, writer `offer`, drain, `_run`, `SharedWriteBudget` | Existing ledger composition, serial resource laws, effect controls, native capacity and endurance | Thread/socket allocation and cleanup across arbitrary schedules |
| RECOVERY | A departing owner cannot close a replacement owner's streams; expiry or retirement cannot revive a stream. Non-object authenticated envelopes terminate that tunnel through normal cleanup. | `_expire_pending`, `_retire_pending`, `_handle_slh` finally, `_handle_client` finally, `stop`, writer failure | Inductive identity and retired-state law, source witnesses, native recovery | Timers, blocking sends, shutdown, process failures and actual thread interleavings |
| PRIVACY | Relay possesses only the public SLH key and opaque traffic; primary readiness is independent of lab occupancy and payload. Diagnostics may expose only approved bounded metadata to the appropriate authority. | `process_request`, `_stream_event`, `diagnostics_for_relay_ports`, TLS termination at SLH | Readiness projection theorem, wire isolation | Diagnostics access control, timing channels, TLS and key custody outside relay |
| PROGRESS | Under stated fairness and transport termination assumptions, pending admissions eventually authenticate or expire; retired streams relinquish resources after in-flight work terminates. | Timer callbacks, `_schedule_client_close`, `_run`, shutdown | Native endurance and capacity reuse, bounded lifetime tests | Liveness under quantified scheduler/transport assumptions, not proven by safety induction |
| CORRESPONDENCE | A candidate must be freshly compiled from reviewed source and preserve the checked observable behavior. | Python → Bend → C → ELF, actual linked service | Existing general compiler B01/B02 gates plus JSON-domain wire case | Universal semantic refinement and full production acceptance remain open |

The new Lean book `tools/python3_to_bend2/SEHGoverningLaws.lean` proves exact abstract authorization, generation/scope noninterference, immutable identity over serial histories, terminal-state stability, and public readiness independence. It does not assert that actual Python transitions satisfy the model merely because the model is safe. It supplements rather than replaces existing allocator, resource and adversarial books. `law_seh.py` runs concrete witnesses of both structural guards and proves the observed equalities and mutant inequalities separately. The source census is intentionally conservative and marks semantic refinement unestablished; an inventory entry is not a completed proof.

## Correction

Previously valid JSON of non-object shape escaped `_handle_slh` as an `AttributeError`. A non-object proof now closes with `SLH_IDENTITY_REJECTED` before publication. A non-object message after authentication ends the owning tunnel's read loop and executes its cleanup. The existing signature check remains unchanged. The historic native source pins are not transferred. The actual-source native build is required for new evidence.

## One acceptance command

From the repository root:

```powershell
python -m tools.python3_to_bend2.law_seh
```

This routes through the pinned Docker compiler/Lean toolchain, checks the new Lean model and observed counterexamples, runs all current SEH systematic proof cases, retains the prior combined effect/adversarial checks, exercises the Python wire, and rebuilds and executes the actual SEH native service including malformed authentication and reconnection. It never deploys. Reports, full nested evidence, and exact failures are written under `runtime/reports/law-seh/`. The original scope limitations remain mandatory. The expected success status is `LAW_SEH_SCOPED_PASS_SUFFICIENCY_OPEN`; `law_sufficiency` and `whole_service_proof` remain `NOT_ESTABLISHED`. A complete sufficiency certificate must discharge all remaining obligations, not merely have a green local gate.
