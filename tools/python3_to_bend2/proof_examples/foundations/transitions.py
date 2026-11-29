from tools.python3_to_bend2.proof_operations import operation
from tools.python3_to_bend2.proof_system import Nat, theorem, assume, prove


@operation
def exclusive(left: bool, right: bool) -> bool:
    return not (left and right)


@operation
def next_left(left: bool, right: bool, actor_left: bool, acquire: bool, cancel: bool) -> bool:
    if actor_left:
        if cancel:
            return False
        if acquire and not right:
            return True
    return left


@operation
def next_right(left: bool, right: bool, actor_left: bool, acquire: bool, cancel: bool) -> bool:
    if not actor_left:
        if cancel:
            return False
        if acquire and not left:
            return True
    return right


@operation
def atomic_receipt(debited: bool, credited: bool, receipt: bool) -> bool:
    return debited == credited and credited == receipt


@operation
def next_debit(debited: bool, credited: bool, receipt: bool, request: bool, committed: bool, ack: bool) -> bool:
    if request and committed and not receipt:
        return True
    return debited


@operation
def next_credit(debited: bool, credited: bool, receipt: bool, request: bool, committed: bool, ack: bool) -> bool:
    if request and committed and not receipt:
        return True
    return credited


@operation
def next_receipt(debited: bool, credited: bool, receipt: bool, request: bool, committed: bool, ack: bool) -> bool:
    if request and committed and not receipt:
        return True
    return receipt


@operation
def next_balance(balance: Nat, receipt: bool, request: bool, committed: bool, amount: Nat) -> Nat:
    if request and committed and not receipt:
        return balance + amount
    return balance


@operation
def retry_balance(balance: Nat, amount: Nat) -> Nat:
    after = next_balance(balance, False, True, True, amount)
    saved = next_receipt(False, False, False, True, True, False)
    return next_balance(after, saved, True, True, amount)


@operation
def authorized(available: bool, verified: bool, bound_key: bool, bound_payload: bool) -> bool:
    if available and verified and bound_key and bound_payload:
        return True
    return False


@operation
def workflow_order(started: bool, finished: bool) -> bool:
    return not finished or started


@operation
def next_started(started: bool, finished: bool, submit: bool, result: bool, persist: bool) -> bool:
    return started or (submit and persist)


@operation
def next_finished(started: bool, finished: bool, submit: bool, result: bool, persist: bool) -> bool:
    return finished or (started and result and persist)


@theorem
def competing_actor_refused(cancel: bool):
    prove(next_right(True, False, False, True, cancel) == False)


@theorem
def uncontended_acquire():
    prove(next_left(False, False, True, True, False))


@theorem
def cancel_releases_owner(acquire: bool):
    prove(next_left(True, False, True, acquire, True) == False)


@theorem
def cancel_preserves_other(acquire: bool):
    prove(next_right(False, True, True, acquire, True))


@theorem
def aborted_transaction_no_debit(ack: bool):
    prove(next_debit(False, False, False, True, False, ack) == False)


@theorem
def committed_receipt_independent_of_ack(ack: bool):
    prove(next_receipt(False, False, False, True, True, ack))


@theorem
def receipt_prevents_reapplication(balance: Nat, amount: Nat):
    prove(next_balance(balance, True, True, True, amount) == balance)


@theorem
def committed_credit_exact(balance: Nat, amount: Nat):
    prove(next_balance(balance, False, True, True, amount) == balance + amount)


@theorem
def lost_ack_retry_once(balance: Nat, amount: Nat):
    prove(retry_balance(balance, amount) == balance + amount)


@theorem
def unavailable_effect_fails_closed(verified: bool, bound_key: bool, bound_payload: bool):
    prove(authorized(False, verified, bound_key, bound_payload) == False)


@theorem
def mismatched_key_refused(available: bool, verified: bool, bound_payload: bool):
    prove(authorized(available, verified, False, bound_payload) == False)


@theorem
def mismatched_payload_refused(available: bool, verified: bool, bound_key: bool):
    prove(authorized(available, verified, bound_key, False) == False)


@theorem
def valid_effect_result_accepted():
    prove(authorized(True, True, True, True))


@theorem
def unverified_effect_refused(available: bool, bound_key: bool, bound_payload: bool):
    prove(authorized(available, False, bound_key, bound_payload) == False)


@theorem
def no_completion_without_start(submit: bool, persist: bool):
    prove(next_finished(False, False, submit, True, persist) == False)


@theorem
def completion_requires_persistence(submit: bool):
    prove(next_finished(True, False, submit, True, False) == False)


@theorem
def persisted_completion_is_durable(submit: bool, result: bool, persist: bool):
    prove(next_finished(True, True, submit, result, persist))
