# Proof examples, not claims about production SEH.
from tools.python3_to_bend2.proof_system import Nat, theorem, assume, prove


def admit(authenticated: bool, slot_available: bool) -> bool:
    return authenticated and slot_available


def route(same_tunnel: bool, authorized: bool) -> bool:
    return same_tunnel and authorized


def choose(active: bool, original: Nat, updated: Nat) -> Nat:
    if active:
        return updated
    else:
        return original


def add_zero(n: Nat) -> Nat:
    return n + 0


def copy_count(n: Nat) -> Nat:
    if n == 0:
        return 0
    else:
        return 1 + copy_count(n - 1)


@theorem
def no_unauthenticated_admission(authenticated: bool, slot_available: bool):
    assume(not authenticated)
    prove(not admit(authenticated, slot_available))


@theorem
def no_cross_tunnel_route(same_tunnel: bool, authorized: bool):
    assume(not same_tunnel)
    prove(not route(same_tunnel, authorized))


@theorem
def route_contract(same_tunnel: bool, authorized: bool):
    prove(route(same_tunnel, authorized) == (same_tunnel and authorized))


@theorem
def preserve_when_false(original: Nat, updated: Nat):
    prove(choose(False, original, updated) == original)


@theorem(induction="n")
def zero_identity(n: Nat):
    prove(add_zero(n) == n)


@theorem(induction="n")
def recursive_identity(n: Nat):
    prove(copy_count(n) == n)
