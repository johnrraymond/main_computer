from __future__ import annotations
from dataclasses import dataclass, field
initial = [3]
import right
completed = right.observed + 4

@dataclass
class State:
    count: int = 0
    entries: list = field(default_factory=list)

class ScopedError(ValueError):
    def __init__(self, status, reason):
        super().__init__(reason)
        self.status = status
        self.reason = reason

def fail(status):
    raise ScopedError(status, 'denied')
