# Application-neutral executable operations; proof laws are kept independent.
from tools.python3_to_bend2.proof_operations import operation
from tools.python3_to_bend2.proof_system import Nat, theorem, assume, prove


@operation
def credit_balance(approved: bool, original: Nat, amount: Nat) -> Nat:
    ledger = {'balance': original}
    alias = ledger
    if approved:
        alias['balance'] += amount
    return ledger['balance']


@operation
def isolate_record(update: bool, left: Nat, right: Nat, amount: Nat) -> Nat:
    ledger = {'left': left, 'right': right}
    if update:
        ledger['left'] = amount
    return ledger['right']


@operation
def copy_isolation(original: Nat, amount: Nat) -> Nat:
    ledger = {'balance': original}
    snapshot = ledger.copy()
    ledger['balance'] = amount
    return snapshot['balance']


@operation
def retire(present: bool) -> bool:
    registry = {}
    if present:
        registry['entry'] = True
    if 'entry' in registry:
        del registry['entry']
    return 'entry' not in registry


@operation
def fifo_head(extra: bool, first: Nat, second: Nat) -> Nat:
    queue = [first, second]
    alias = queue
    if extra:
        alias.append(0)
    return queue[0]


@operation
def fifo_next(extra: bool, first: Nat, second: Nat) -> Nat:
    queue = [first, second]
    alias = queue
    if extra:
        alias.append(0)
    discarded = alias.pop(0)
    return queue[0]


@operation
def cleanup(failure: bool, amount: Nat) -> Nat:
    held = {'credit': amount}
    try:
        if failure:
            raise ValueError()
        held['credit'] += 1
    except ValueError:
        held['credit'] = amount
    finally:
        held['credit'] = 0
    return held['credit']


@operation
def early_result(failure: bool, amount: Nat) -> Nat:
    try:
        if failure:
            raise RuntimeError()
        return amount
    except RuntimeError:
        return 0
    finally:
        amount = 1


@operation
def fixed_batch(amount: Nat) -> Nat:
    queue = [amount, amount, amount]
    total = 0
    for i in range(3):
        total += queue[i]
    return total


@operation
def batch_stop(stop: bool) -> Nat:
    total = 0
    for i in range(3):
        if stop:
            break
        total += 1
    else:
        total += 1
    return total


@operation
def batch_continue(skip: bool) -> Nat:
    total = 0
    for i in range(2):
        if skip:
            continue
        total += 1
    return total


@operation
def receipt(approved: bool, amount: Nat) -> Nat:
    return credit_balance(approved, 0, amount)


@theorem
def refused_credit_preserves_balance(original: Nat, amount: Nat):
    prove(credit_balance(False, original, amount) == original)


@theorem
def accepted_credit_increases_balance(original: Nat, amount: Nat):
    prove(credit_balance(True, original, amount) == original + amount)


@theorem
def other_record_preserved(update: bool, left: Nat, right: Nat, amount: Nat):
    prove(isolate_record(update, left, right, amount) == right)


@theorem
def copied_snapshot_unchanged(original: Nat, amount: Nat):
    prove(copy_isolation(original, amount) == original)


@theorem
def retired_entry_absent(present: bool):
    prove(retire(present))


@theorem
def first_message_preserved(extra: bool, first: Nat, second: Nat):
    prove(fifo_head(extra, first, second) == first)


@theorem
def next_message_preserved(extra: bool, first: Nat, second: Nat):
    prove(fifo_next(extra, first, second) == second)


@theorem
def all_paths_release_credit(failure: bool, amount: Nat):
    prove(cleanup(failure, amount) == 0)


@theorem
def cleanup_does_not_change_return(amount: Nat):
    prove(early_result(False, amount) == amount)


@theorem
def failure_returns_zero(amount: Nat):
    prove(early_result(True, amount) == 0)


@theorem
def batch_conserves_quantity(amount: Nat):
    prove(fixed_batch(amount) == 0 + amount + amount + amount)


@theorem
def break_skips_loop_else():
    prove(batch_stop(True) == 0)


@theorem
def complete_runs_loop_else():
    prove(batch_stop(False) == 4)


@theorem
def continue_skips_update():
    prove(batch_continue(True) == 0)


@theorem
def continue_not_taken():
    prove(batch_continue(False) == 2)


@theorem
def receipt_refused(amount: Nat):
    prove(receipt(False, amount) == 0)


@theorem
def receipt_approved(amount: Nat):
    prove(receipt(True, amount) == 0 + amount)
