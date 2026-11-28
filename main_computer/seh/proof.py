# SEH's high-level proof specification. Verification only: neither the relay
# nor its Docker image imports this file. Run:
#   python -m tools.python3_to_bend2 proof seh --wsl --timeout 600
#
# The proof linker supplies the functions below from the pinned relay, writer
# and native guard sources. Do not copy an implementation into this file.
# Boolean parameters denote observations of the relevant source predicates,
# not independent authorization tokens. Every theorem quantifies over those
# observations. No claim about atomicity, cryptography, actual delivery,
# queue ownership, or the complete deployed service follows from these laws.
from tools.python3_to_bend2.proof_system import theorem, assume, prove


# An authenticated SLH tunnel is necessary; a valid client transport is not
# itself a Worker/admin identity proof. The relay does not terminate that TLS.
@theorem
def wrong_proof_type_refused(proof_type_ok: bool, signature_ok: bool):
    assume(not proof_type_ok)
    prove(auth_refusal(proof_type_ok, signature_ok))


@theorem
def invalid_signature_refused(proof_type_ok: bool, signature_ok: bool):
    assume(not signature_ok)
    prove(auth_refusal(proof_type_ok, signature_ok))


@theorem
def valid_proof_passes_guard(proof_type_ok: bool, signature_ok: bool):
    assume(proof_type_ok and signature_ok)
    prove(not auth_refusal(proof_type_ok, signature_ok))


@theorem
def admission_requires_tunnel(total_limit_hit: bool, pending_limit_hit: bool, is_admin: bool, admin_limit_hit: bool):
    prove(refuse_admission(True, total_limit_hit, pending_limit_hit, is_admin, admin_limit_hit))


@theorem
def admission_respects_total_capacity(tunnel_missing: bool, pending_limit_hit: bool, is_admin: bool, admin_limit_hit: bool):
    prove(refuse_admission(tunnel_missing, True, pending_limit_hit, is_admin, admin_limit_hit))


@theorem
def admission_respects_pending_capacity(tunnel_missing: bool, total_limit_hit: bool, is_admin: bool, admin_limit_hit: bool):
    prove(refuse_admission(tunnel_missing, total_limit_hit, True, is_admin, admin_limit_hit))


@theorem
def admission_respects_admin_capacity(tunnel_missing: bool, total_limit_hit: bool, pending_limit_hit: bool):
    prove(refuse_admission(tunnel_missing, total_limit_hit, pending_limit_hit, True, True))


@theorem
def admin_limit_does_not_block_worker(admin_limit_hit: bool):
    prove(not refuse_admission(False, False, False, False, admin_limit_hit))


@theorem
def eligible_admin_passes_guard(tunnel_missing: bool, total_limit_hit: bool, pending_limit_hit: bool, admin_limit_hit: bool):
    assume(not tunnel_missing and not total_limit_hit and not pending_limit_hit and not admin_limit_hit)
    prove(not refuse_admission(tunnel_missing, total_limit_hit, pending_limit_hit, True, admin_limit_hit))


@theorem
def native_admission_matches_python(total_limit_hit: bool, pending_limit_hit: bool, is_admin: bool, admin_limit_hit: bool):
    prove(native_refusal(total_limit_hit, pending_limit_hit, is_admin, admin_limit_hit) == refuse_admission(False, total_limit_hit, pending_limit_hit, is_admin, admin_limit_hit))


# Scope: registry selection, not the correctness of the map or its lifetime.
@theorem
def lab_never_falls_back_to_primary_client(primary_present: bool, lab_present: bool):
    prove(client_registry(True, primary_present, lab_present) == lab_present)


@theorem
def primary_never_falls_back_to_lab_client(primary_present: bool, lab_present: bool):
    prove(client_registry(False, primary_present, lab_present) == primary_present)


@theorem
def lab_never_falls_back_to_primary_tunnel(primary_present: bool, lab_present: bool):
    prove(tunnel_registry(True, primary_present, lab_present) == lab_present)


@theorem
def primary_never_falls_back_to_lab_tunnel(primary_present: bool, lab_present: bool):
    prove(tunnel_registry(False, primary_present, lab_present) == primary_present)


@theorem
def lab_duplicate_or_full_refused(duplicate: bool, full: bool):
    prove(lab_refusal(duplicate, full) == (duplicate or full))


@theorem
def readiness_requires_primary_tunnel(primary_ready: bool):
    prove(health_status_ok(False, primary_ready) == primary_ready)


@theorem
def liveness_independent_of_primary_tunnel(primary_ready: bool):
    prove(health_status_ok(True, primary_ready))


# Accepted data has the expected type and size, before forwarding. These are
# input policy checks; the actual WebSocket/base64 parser is an effect boundary.
@theorem
def invalid_worker_frame_refused(binary: bool, oversized: bool):
    prove(worker_frame_refusal(binary, oversized) == (not binary or oversized))


@theorem
def invalid_tunnel_data_refused(text: bool, oversized: bool):
    prove(encoded_data_refusal(text, oversized) == (not text or oversized))


@theorem
def native_budget_cannot_pass_when_over_limit(stream_limit_hit: bool, aggregate_limit_hit: bool):
    prove(native_charge_refusal(stream_limit_hit, aggregate_limit_hit) == (stream_limit_hit or aggregate_limit_hit))


@theorem
def native_budget_matches_python(frame_limit_hit: bool, stream_limit_hit: bool, aggregate_limit_hit: bool):
    assume(not frame_limit_hit or stream_limit_hit)
    prove(native_charge_refusal(stream_limit_hit, aggregate_limit_hit) == python_charge_refusal(frame_limit_hit, stream_limit_hit, aggregate_limit_hit))
