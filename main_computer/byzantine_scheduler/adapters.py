"""BS01E-I/L seam adapters: external facts -> ledger events.

Adapters translate observations; they never manufacture authority. WEC and
NanoJev produce suspicion/findings only (AD07, BS01N gate). Hub remains
settlement/blackball authority. Bastion remains admission authority.
HCE01 lease generations fence stale writes.
"""
from __future__ import annotations

from main_computer.byzantine_ledger import make_event


def hub_receipt_event(receipt, *, tick, event_id):
    """Hub settlement observation; fixture issuer typed as fixture."""
    return make_event(event_id=event_id, kind="SETTLEMENT_OBSERVED",
                      owner_scope=receipt["owner_scope"], subject=receipt["turn_id"],
                      payload={"receipt_id": receipt["receipt_id"],
                               "charged_minor": receipt.get("charged_minor", "0"),
                               "worker_id": receipt.get("worker_id")},
                      tick=tick, actor="hub", authority_ref="hub-receipt",
                      source=receipt.get("source", "fixture"))


def hub_blackball_event(observation, *, tick, event_id):
    if observation.get("contract") != "qualified_deterministic":
        raise ValueError("unqualified contract cannot authorize exclusion (BS01N)")
    return make_event(event_id=event_id, kind="BLACKBALL_OBSERVED",
                      owner_scope=observation["owner_scope"],
                      subject=observation["worker_id"],
                      payload={"worker_id": observation["worker_id"],
                               "contract": observation["contract"]},
                      tick=tick, actor="hub", authority_ref="hub-blackball",
                      source=observation.get("source", "fixture"))


def wec_finding_event(result, *, tick, event_id):
    """WEC surprisal flag = heuristic finding, never misconduct/blackball."""
    flagged = bool(result["flagged"])
    return make_event(
        event_id=event_id, kind="FINDING_RECORDED",
        owner_scope=result["owner_scope"], subject=result["turn_id"],
        payload={"subject_digest": result["result_digest"],
                 "property": "trajectory_consistency", "scope": "full_trajectory",
                 "method": "wec_surprisal", "strength": "heuristic",
                 "outcome": "adverse" if flagged else "support",
                 "corroboration": "ring0_check",
                 "corroborator_id": result.get("checker_id", "ring0-monitor"),
                 "corroborator_ring": 0,
                 "independence_group": result.get("independence_group", "wec"),
                 "limitation": "surprisal flag is not fraud evidence (BS01N)"},
        tick=tick, actor="monitor", authority_ref="wec", source="fixture")


def nanojev_paranoia_event(result, *, tick, event_id):
    """Shadow mode: signal only, promotes priority, never exempts/blackballs."""
    return make_event(
        event_id=event_id, kind="SUSPICION_RECORDED",
        owner_scope=result["owner_scope"], subject=result["turn_id"],
        payload={"reason": "nanojev_paranoia", "strength": "signal",
                 "paranoia_level": result["paranoia_level"],
                 "detector_version": result.get("detector_version", "shadow-v0"),
                 "shadow_mode": True},
        tick=tick, actor="nanojev", authority_ref="shadow",
        source=result.get("source", "fixture"))


def bastion_hold_event(turn_id, *, owner_scope, tick, event_id, reason, source="fixture"):
    return make_event(event_id=event_id, kind="DEPENDENCY_HELD",
                      owner_scope=owner_scope, subject=turn_id,
                      payload={"reason": reason}, tick=tick,
                      actor="bastion", authority_ref="bastion-admission",
                      source=source)


class LeaseFence:
    """HCE01 lease-generation fencing: stale generations rejected."""

    def __init__(self):
        self.current = {}

    def grant(self, chat_id, generation, worker_id):
        if generation <= self.current.get(chat_id, {}).get("generation", 0):
            raise ValueError("lease generation must increase")
        self.current[chat_id] = {"generation": generation, "worker_id": worker_id}

    def check_write(self, chat_id, generation, worker_id):
        lease = self.current.get(chat_id)
        if lease is None:
            return False, "no lease"
        if generation != lease["generation"]:
            return False, "stale lease generation rejected"
        if worker_id != lease["worker_id"]:
            return False, "lease held by another worker"
        return True, "authorized"


def nanojev_stub_signal(turn_id, *, owner_scope="user-1"):
    """Effective stub for the main pathway: everything passes.

    Semi-reliable signal placeholder -- constant low probability of
    malice, detector_version stub-v0. Low paranoia buys nothing: the
    turn still gets normal verification. Replace this producer with a
    real scorer; nothing downstream changes.
    """
    return {"owner_scope": owner_scope, "turn_id": turn_id,
            "paranoia_level": "low", "detector_version": "stub-v0",
            "source": "bs01-nanojev-stub"}
