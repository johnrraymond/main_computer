"""Deterministic validation ladder v1 (AD09): explainable, no optimizer.

Reuse qualified findings -> bindings -> deterministic oracle -> targeted
checks (paranoia promotes priority only) -> scoped independent assessment ->
stop unresolved. Regeneration is a remedy, outside the ladder.
"""
from __future__ import annotations

from main_computer.byzantine_ledger.contracts import validate_amount

LADDER_RANK = {"reuse": 0, "binding": 1, "oracle": 2, "targeted": 3,
               "independent": 4}


def plan(obligation, methods, *, budget_minor):
    budget = validate_amount(budget_minor)
    considered = []
    for method in sorted(methods, key=lambda m: LADDER_RANK[m["ladder"]]):
        cost = validate_amount(method.get("cost_minor", "0"))
        if method["property"] != obligation["property"]:
            considered.append({"method": method["id"], "rejected": "property mismatch"})
        elif method.get("scope") not in (obligation["scope"], "*"):
            considered.append({"method": method["id"], "rejected": "scope mismatch"})
        elif cost > budget:
            considered.append({"method": method["id"], "rejected": "over budget"})
        else:
            return {"status": "planned", "selected": method["id"],
                    "ladder": method["ladder"], "cost_minor": str(cost),
                    "considered": considered,
                    "reason": "cheapest applicable rung of deterministic ladder"}
    return {"status": "unresolved", "selected": None, "considered": considered,
            "reason": "no qualified method within budget; insufficient evidence "
                      "is a legitimate terminal outcome"}
