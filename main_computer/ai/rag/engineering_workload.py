"""LRA03: host-owned counterexample contract for one reviewed pure validator.

Ring 3 supplies bounded JSON data, not tests, predicates, commands or code.
The operator must review a new source digest before enabling a new version.
No discovery-cost or marketplace-readiness claim is made by this adapter.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from main_computer import model_execution_contract as validator

KIND = "model_result_counterexample_v1"
PATH = "main_computer/model_execution_contract.py"
REVIEWED_SHA256 = "4aa316f2e53f1dd3b32147c9eefa71e751b598d8e5d5718b9ae1b6b4ee7c90fc"
MODEL = "engineering-model"
MAX_CASES = 8
# Finite vocabulary: no arbitrary Worker text ever reaches admitted knowledge.
KEYS = frozenset({"status", "response", "solution", "model", "family"})
WORDS = frozenset({"success", "failed", MODEL, "other-model", ""})


def source_matches(digest: str) -> bool:
    """Only the installed, reviewed implementation may be invoked."""
    if digest != REVIEWED_SHA256:
        return False
    try:
        return hashlib.sha256(Path(validator.__file__).read_bytes()).hexdigest() == digest
    except (OSError, TypeError):
        return False


def work() -> dict:
    return {"model": MODEL, "operation": "chat.completions"}


def worker_contract(packet_id: str) -> dict:
    return {
        "packet_id": packet_id,
        "findings": [{"result": "bounded JSON result candidate"}],
        "max_findings": MAX_CASES,
        "fixed_work": work(),
        "allowed_keys": sorted(KEYS),
        "allowed_strings": sorted(WORDS),
        "instructions": (
            "Search the supplied public validator for result inputs that violate its "
            "controlled rejection contract. A successful result must contain response.model "
            "equal to engineering-model. An optional non-null solution must contain "
            "model.family equal to engineering-model. Other results must raise ModelContractError, "
            "not an unrelated exception. Valid results must return engineering-model. "
            "Return only JSON with packet_id and findings, each containing only result. "
            "Use the allowed keys and strings, null, booleans, integers -1 through 1, "
            "objects and arrays of at most five items, depth at most five. "
            "If no counterexample is found, return an empty findings list. "
            "No code, explanations, authority claims or follow-up tasks."
        ),
    }


def canonical_data(value, depth: int = 0):
    """Reconstruct bounded primitive data using only the host vocabulary."""
    if depth > 5:
        raise ValueError("case depth")
    if value is None or type(value) is bool:
        return value
    if type(value) is int and -1 <= value <= 1:
        return value
    if type(value) is str and value in WORDS:
        return next(word for word in WORDS if word == value)
    if type(value) is list and len(value) <= 5:
        return [canonical_data(item, depth + 1) for item in value]
    if type(value) is dict and len(value) <= 5 and value.keys() <= KEYS:
        return {key: canonical_data(value[key], depth + 1)
                for key in sorted(KEYS) if key in value}
    raise ValueError("case outside authorized grammar")


def expected_accepts(result) -> bool:
    """Independent host policy; do not infer it from Worker assertions."""
    if type(result) is not dict or result.get("status") != "success":
        return False
    response = result.get("response")
    if type(response) is not dict or response.get("model") != MODEL:
        return False
    solution = result.get("solution")
    if solution is None:
        return True
    if type(solution) is not dict:
        return False
    model = solution.get("model")
    return type(model) is dict and model.get("family") == MODEL


def verify_case(item, *, digest: str) -> dict | None:
    """Return a host-reproduced discrepancy, or None; no raw exception text."""
    if not source_matches(digest):
        raise ValueError("unreviewed validator identity")
    if type(item) is not dict or set(item) != {"result"}:
        raise ValueError("invalid counterexample envelope")
    result = canonical_data(item["result"])
    expected = "accept" if expected_accepts(result) else "controlled_rejection"
    try:
        actual = ("accept" if validator.verify_execution_result(work(), result) == MODEL
                  else "unexpected_return")
    except validator.ModelContractError:
        actual = "controlled_rejection"
    except (AttributeError, TypeError, KeyError, ValueError):
        # The fixed reviewed function is pure and these are data-dependent
        # validation failures. Infrastructure failures are not findings.
        actual = "unexpected_validation_exception"
    if expected == actual:
        return None
    return {"work": work(), "result": result, "expected": expected, "observed": actual}
