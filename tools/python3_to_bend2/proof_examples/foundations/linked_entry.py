from tools.python3_to_bend2.proof_operations import operation
from tools.python3_to_bend2.proof_system import Nat, theorem, assume, prove
from objects import Cell, Lease, add_to


@operation
def alias_credit(original: Nat, amount: Nat) -> Nat:
    cell = Cell(original)
    alias = cell
    add_to(alias, amount)
    return cell.value


@operation
def separate_cell(original: Nat, amount: Nat) -> Nat:
    cell = Cell(original)
    other = Cell(0)
    add_to(other, amount)
    return cell.value


@operation
def object_identity() -> bool:
    cell = Cell(0)
    alias = cell
    other = Cell(0)
    return alias is cell and other is not cell


@operation
def shallow_copy(original: Nat, amount: Nat) -> Nat:
    cell = Cell(original)
    cells = {'first': cell}
    snapshot = cells.copy()
    alias = snapshot['first']
    add_to(alias, amount)
    return cells['first'].value


@operation
def iterate_objects(amount: Nat) -> Nat:
    cell = Cell(0)
    cells = [cell, cell, cell]
    for item in cells:
        item.add(amount)
    return cell.value


@operation
def cleanup(failure: bool, amount: Nat) -> Nat:
    lease = Lease(amount, False)
    cell = Cell(0)
    try:
        with lease as active:
            cell.fail(failure)
    except RuntimeError:
        pass
    return lease.held


@operation
def suppress_exception(failure: bool) -> bool:
    lease = Lease(1, True)
    cell = Cell(0)
    try:
        with lease:
            cell.fail(failure)
    except RuntimeError:
        return False
    return True


@operation
def propagate_exception(failure: bool) -> bool:
    lease = Lease(1, False)
    cell = Cell(0)
    try:
        with lease:
            cell.fail(failure)
    except RuntimeError:
        return True
    return False


@operation
def count_items(n: Nat) -> Nat:
    total = 0
    for i in range(n):
        total += 1
    return total


@theorem
def alias_observes_credit(original: Nat, amount: Nat):
    prove(alias_credit(original, amount) == original + amount)


@theorem
def other_identity_isolated(original: Nat, amount: Nat):
    prove(separate_cell(original, amount) == original)


@theorem
def identity_not_value_equality():
    prove(object_identity())


@theorem
def shallow_copy_keeps_inner_reference(original: Nat, amount: Nat):
    prove(shallow_copy(original, amount) == original + amount)


@theorem
def loop_preserves_aliases(amount: Nat):
    prove(iterate_objects(amount) == 0 + amount + amount + amount)


@theorem
def normal_and_exception_exit_release(failure: bool, amount: Nat):
    prove(cleanup(failure, amount) == 0)


@theorem
def suppressing_exit_consumes_exception(failure: bool):
    prove(suppress_exception(failure))


@theorem
def non_suppressing_exit_propagates(failure: bool):
    prove(propagate_exception(failure) == failure)


@theorem(induction='n')
def count_arbitrary_length(n: Nat):
    prove(count_items(n) == n)
