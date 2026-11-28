# Exact two-slot state domain, arbitrary Nat payloads in the two-key map.
# No claim that this abstraction refines the real 64-slot ledger.
from tools.python3_to_bend2.proof_system import Nat, record, theorem, assume, prove

@record
class Entry:
    live: bool
    pending: bool

@record
class Ledger:
    left: Entry
    right: Entry

@record
class PairMap:
    left: Nat
    right: Nat


def choose(flag: bool, yes: bool, no: bool) -> bool:
    if flag:
        return yes
    else:
        return no


def count(flag: bool) -> Nat:
    if flag:
        return 1
    else:
        return 0


def live_count(s: Ledger) -> Nat:
    return count(s.left.live) + count(s.right.live)


def pending_count(s: Ledger) -> Nat:
    return count(s.left.pending) + count(s.right.pending)


def ledger_valid(s: Ledger) -> bool:
    return (not s.left.pending or s.left.live) and (not s.right.pending or s.right.live) and pending_count(s) <= 1 and live_count(s) <= 2


def can_admit(s: Ledger, right: bool) -> bool:
    return not choose(right, s.right.live, s.left.live) and pending_count(s) < 1


def admit(s: Ledger, right: bool) -> Ledger:
    return Ledger(Entry(s.left.live or (not right and can_admit(s, right)), s.left.pending or (not right and can_admit(s, right))), Entry(s.right.live or (right and can_admit(s, right)), s.right.pending or (right and can_admit(s, right))))


def authenticate(s: Ledger, right: bool) -> Ledger:
    return Ledger(Entry(s.left.live, s.left.pending and right), Entry(s.right.live, s.right.pending and not right))


def retire(s: Ledger, right: bool) -> Ledger:
    return Ledger(Entry(s.left.live and right, s.left.pending and right), Entry(s.right.live and not right, s.right.pending and not right))


def lookup(right: bool, m: PairMap) -> Nat:
    if right:
        return m.right
    else:
        return m.left


def update(right: bool, m: PairMap, value: Nat) -> PairMap:
    if right:
        return PairMap(m.left, value)
    else:
        return PairMap(value, m.right)


@theorem
def admission_preserves_limits(s: Ledger, right: bool):
    assume(ledger_valid(s))
    prove(ledger_valid(admit(s, right)))


@theorem
def authentication_preserves_limits(s: Ledger, right: bool):
    assume(ledger_valid(s))
    prove(ledger_valid(authenticate(s, right)))


@theorem
def retirement_preserves_limits(s: Ledger, right: bool):
    assume(ledger_valid(s))
    prove(ledger_valid(retire(s, right)))


@theorem
def refusal_does_not_increase_count(s: Ledger, right: bool):
    assume(not can_admit(s, right))
    prove(live_count(admit(s, right)) == live_count(s))


@theorem
def update_read_own(right: bool, m: PairMap, value: Nat):
    prove(lookup(right, update(right, m, value)) == value)


@theorem
def update_preserves_other(right: bool, m: PairMap, value: Nat):
    prove(lookup(not right, update(right, m, value)) == lookup(not right, m))
