# Executable pure state machine. This is not the deployed relay implementation.
from tools.python3_to_bend2.proof_system import Nat, record, theorem, assume, prove

@record
class Slot:
    live: bool
    verified: bool

@record
class Queue:
    first_present: bool
    second_present: bool
    first: bool
    second: bool

@record
class Credit:
    held: bool
    amount: Nat


def choose_bool(flag: bool, yes: bool, no: bool) -> bool:
    if flag:
        return yes
    else:
        return no


def choose_amount(flag: bool, yes: Nat, no: Nat) -> Nat:
    if flag:
        return yes
    else:
        return no


def valid(s: Slot) -> bool:
    return not s.verified or s.live


def admit_slot(s: Slot, allowed: bool) -> Slot:
    return Slot(s.live or allowed, s.live and s.verified)


def authenticate_slot(s: Slot, proof_ok: bool) -> Slot:
    return Slot(s.live, s.live and (s.verified or proof_ok))


def retire_slot(s: Slot) -> Slot:
    return Slot(False, False)


def route_slot(s: Slot, same_tunnel: bool) -> bool:
    return s.live and s.verified and same_tunnel


def transition(s: Slot, do_retire: bool, do_auth: bool, accepted: bool) -> Slot:
    return Slot(choose_bool(do_retire, False, choose_bool(do_auth, authenticate_slot(s, accepted).live, admit_slot(s, accepted).live)), choose_bool(do_retire, False, choose_bool(do_auth, authenticate_slot(s, accepted).verified, admit_slot(s, accepted).verified)))


def two_steps(s: Slot, retire_a: bool, auth_a: bool, accepted_a: bool, retire_b: bool, auth_b: bool, accepted_b: bool) -> Slot:
    return transition(transition(s, retire_a, auth_a, accepted_a), retire_b, auth_b, accepted_b)


def queue_valid(q: Queue) -> bool:
    return not q.second_present or q.first_present


def enqueue(q: Queue, value: bool) -> Queue:
    return Queue(True, q.first_present or q.second_present, choose_bool(q.first_present, q.first, value), choose_bool(q.second_present, q.second, choose_bool(q.first_present, value, q.second)))


def dequeue(q: Queue) -> Queue:
    return Queue(q.second_present, False, q.second, False)


def reserve_credit(c: Credit, granted: bool, amount: Nat) -> Credit:
    return Credit(c.held or granted, choose_amount(c.held, c.amount, choose_amount(granted, amount, 0)))


def release_credit(c: Credit) -> Credit:
    return Credit(False, 0)


@theorem
def base_safe(dummy: bool):
    prove(valid(Slot(False, False)))


@theorem
def transition_closed(s: Slot, do_retire: bool, do_auth: bool, accepted: bool):
    assume(valid(s))
    prove(valid(transition(s, do_retire, do_auth, accepted)))


@theorem
def composed_closed(s: Slot, retire_a: bool, auth_a: bool, accepted_a: bool, retire_b: bool, auth_b: bool, accepted_b: bool):
    assume(valid(s))
    prove(valid(two_steps(s, retire_a, auth_a, accepted_a, retire_b, auth_b, accepted_b)))


@theorem
def no_forged_authentication(s: Slot, proof_ok: bool):
    assume(not s.verified and not proof_ok)
    prove(not authenticate_slot(s, proof_ok).verified)


@theorem
def no_admission_authentication(s: Slot, allowed: bool):
    assume(not s.verified)
    prove(not admit_slot(s, allowed).verified)


@theorem
def retire_revokes(s: Slot, same_tunnel: bool):
    prove(not route_slot(retire_slot(s), same_tunnel))


@theorem
def cross_tunnel_refused(s: Slot, same_tunnel: bool):
    assume(not same_tunnel)
    prove(not route_slot(s, same_tunnel))


@theorem
def queue_enqueue_closed(q: Queue, value: bool):
    assume(queue_valid(q))
    prove(queue_valid(enqueue(q, value)))


@theorem
def queue_dequeue_closed(q: Queue):
    prove(queue_valid(dequeue(q)))


@theorem
def fifo_head_preserved(q: Queue, value: bool):
    assume(q.first_present)
    prove(enqueue(q, value).first == q.first)


@theorem
def fifo_next_after_pop(q: Queue, value: bool):
    assume(q.first_present and not q.second_present)
    prove(dequeue(enqueue(q, value)).first == value and dequeue(enqueue(q, value)).first_present)


@theorem
def full_queue_no_overwrite(q: Queue, value: bool):
    assume(q.first_present and q.second_present)
    prove(enqueue(q, value).first == q.first and enqueue(q, value).second == q.second)


@theorem
def credit_cannot_be_double_reserved(c: Credit, granted: bool, amount: Nat):
    prove(reserve_credit(Credit(True, c.amount), granted, amount).amount == c.amount)


@theorem
def credit_amount_when_granted(c: Credit, amount: Nat):
    prove(reserve_credit(Credit(False, c.amount), True, amount).amount == amount)


@theorem
def credit_released(c: Credit):
    prove(release_credit(c).amount == 0)


@theorem
def credit_release_ownership(c: Credit):
    prove(not release_credit(c).held)
