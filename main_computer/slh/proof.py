"""Stable Hub mathematical laws, verification only (never imported at runtime).

The B03 linker supplies the arithmetic functions from the actual production
ledger AST. Integer values are exact credit wei, not displayed whole credits.
These are conditional local transition laws, not a proof of database atomicity,
identity acquisition, or a complete ledger history. No implementation is copied
here. The independent Lean kernel checks the resulting integer propositions.
"""
from tools.python3_to_bend2.proof_system import theorem, assume, prove

@theorem
def reserve_conserves_balance(a: int, h: int, m: int):
    assume(a >= 0 and h >= 0 and m > 0 and not reserve_insufficient(a, m))
    prove(reserve_available(a, m) >= 0 and reserve_held(h, m) >= 0 and reserve_available(a, m) + reserve_held(h, m) == a + h)

@theorem
def release_conserves_balance(a: int, h: int, m: int):
    assume(a >= 0 and h >= 0 and m > 0 and not release_insufficient(h, m))
    prove(release_available(a, m) >= 0 and release_held(h, m) >= 0 and release_available(a, m) + release_held(h, m) == a + h)

@theorem
def release_reverses_reservation(a: int, h: int, m: int):
    assume(a >= 0 and h >= 0 and m > 0 and not reserve_insufficient(a, m))
    prove(release_available(reserve_available(a, m), m) == a and release_held(reserve_held(h, m), m) == h)

@theorem
def direct_charge_never_spends_held(a: int, h: int, s: int, m: int):
    assume(a >= 0 and h >= 0 and s >= 0 and m > 0 and not spend_insufficient(a, m))
    prove(direct_available(a, m) >= 0 and direct_held(h, m) == h and charge_spent(s, m) >= s and direct_available(a, m) + direct_held(h, m) + charge_spent(s, m) == a + h + s)

@theorem
def reserved_charge_never_spends_available(a: int, h: int, s: int, m: int):
    assume(a >= 0 and h >= 0 and s >= 0 and m > 0 and not spend_insufficient(h, m))
    prove(held_available(a, m) == a and held_held(h, m) >= 0 and charge_spent(s, m) >= s and held_available(a, m) + held_held(h, m) + charge_spent(s, m) == a + h + s)

@theorem
def reserve_transfer_conserves_available(a: int, r: int, m: int):
    assume(a >= 0 and r >= 0 and m > 0 and not pinky_insufficient(a, m))
    prove(pinky_debit(a, m) >= 0 and pinky_credit(r, m) >= 0 and pinky_debit(a, m) + pinky_credit(r, m) == a + r)

@theorem
def org_transfer_conserves_available(a: int, r: int, m: int):
    assume(a >= 0 and r >= 0 and m > 0 and not org_insufficient(a, m))
    prove(org_delta(a, org_sender_delta(m)) >= 0 and org_delta(r, org_recipient_delta(m)) >= 0 and org_delta(a, org_sender_delta(m)) + org_delta(r, org_recipient_delta(m)) == a + r)

@theorem
def bridge_completion_credits_exact_verified_amount(a: int, c: int, m: int):
    assume(a >= 0 and c >= 0 and m > 0)
    prove(bridge_available(a, m) - a == m and bridge_completed(c, m) - c == m and bridge_available(a, m) >= 0 and bridge_completed(c, m) >= 0)

@theorem
def wallet_settlement_credits_exact_published_amount(a: int, e: int, m: int):
    assume(a >= 0 and e >= 0 and m > 0)
    prove(settle_available(a, m) - a == m and settle_earned(e, m) - e == m and settle_available(a, m) >= 0 and settle_earned(e, m) >= 0)

@theorem
def claim_accumulation_is_exact(total: int, earning: int):
    assume(total >= 0 and earning >= 0)
    prove(claim_sum(total, earning) >= total and claim_sum(total, earning) - total == earning)

@theorem
def batch_accumulation_is_exact(total: int, claim: int):
    assume(total >= 0 and claim >= 0)
    prove(batch_sum(total, claim) >= total and batch_sum(total, claim) - total == claim)

@theorem
def next_lease_epoch_strictly_increases(epoch: int):
    assume(epoch >= 0)
    prove(next_epoch(epoch) > epoch and next_epoch(epoch) == epoch + 1)
