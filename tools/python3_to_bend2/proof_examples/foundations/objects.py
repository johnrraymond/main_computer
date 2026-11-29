from tools.python3_to_bend2.proof_system import Nat


class Cell:
    def __init__(self, value: Nat):
        self.value = value

    def add(self, amount: Nat):
        self.value += amount

    def fail(self, failure: bool):
        if failure:
            raise RuntimeError()


class Lease:
    def __init__(self, amount: Nat, suppress: bool):
        self.amount = amount
        self.held = 0
        self.suppress = suppress

    def __enter__(self):
        self.held = self.amount
        return self

    def __exit__(self, kind, value, trace):
        self.held = 0
        return self.suppress


def add_to(cell: Cell, amount: Nat):
    cell.add(amount)
