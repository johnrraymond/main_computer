"""Ledger reconciliation: duplicate, delayed, contradictory observations.

Authoritative about what was recorded and how it reconciled, not about the
truth of recorded claims. Contradiction is preserved; suspect is retained
until identity is established; nothing is silently overwritten.
"""
from __future__ import annotations


def reconcile_observations(observations):
    """Group accounts of the same receipt; report reconciled/conflict/missing."""
    by_receipt = {}
    for obs in observations:
        by_receipt.setdefault(obs["receipt_id"], []).append(obs)
    results = {}
    for receipt_id, accounts in sorted(by_receipt.items()):
        digests = {a["result_digest"] for a in accounts}
        sources = sorted({a["source"] for a in accounts})
        if len(digests) == 1:
            status = "reconciled"
        else:
            status = "conflict"
        results[receipt_id] = {
            "status": status,
            "digests": sorted(digests),
            "sources": sources,
            "accounts": len(accounts),
            # Conflict keeps the turn in the suspect set (blast-radius safety).
            "suspect_retained": status == "conflict",
            "worker_misconduct_established": False,
        }
    return results
