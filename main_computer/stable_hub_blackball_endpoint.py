"""MSK-authenticated /blackball endpoint handler.

Requires MSK; from there it all works out. Filer and target ring
knowledge comes from hub Ring0Registry entitlement, never claimed
ring. Same blackball function for everyone. Ring 0 actors can
request the blackball list to weave into agent work.
"""
from tools.proof_packet import (BlackballRegistry, chooser_weights,
                                offered_workers,
                                whitelist_from_hub_entitlement)


def handle_blackball(service, registry, body):
    validation = service.validate_key(body, allow_blackballed=True)
    if not validation.get("valid"):
        return {"ok": False, "error": "msk_required",
                "validation": validation}
    filer = validation["wallet_address"]
    target = body.get("target_wallet")
    if not target:
        return {"ok": False, "error": "target_wallet_required"}
    filer_ent = service.ring0_registry.entitlement(filer)
    target_ent = service.ring0_registry.entitlement(target)
    whitelist_from_hub_entitlement(registry, filer, target, target_ent)
    result = registry.file_blackball(
        filer, target, proof=body.get("proof_skeleton"),
        ring=filer_ent.get("entitled_ring", 3),
        target_ring=target_ent.get("entitled_ring", 3))
    return {"ok": True, "filer": filer, "target": target,
            "result": result,
            "offered_workers": offered_workers(
                registry, filer, body.get("candidate_workers", []))}


def handle_blackball_list(service, registry, body):
    validation = service.validate_key(body, allow_blackballed=True)
    if not validation.get("valid"):
        return {"ok": False, "error": "msk_required"}
    filer = validation["wallet_address"]
    entitlement = service.ring0_registry.entitlement(filer)
    if entitlement.get("entitled_ring") != 0:
        return {"ok": False, "error": "ring0_required_for_blackball_list"}
    rows = [{"user": user, "worker": worker, "proof": proof}
            for (user, worker), proof in sorted(registry.blacklist.items())]
    return {"ok": True, "blackballs": rows,
            "rollup": blackball_rollup(registry),
            "chooser_weights": chooser_weights(
                [{"wallet": r["user"], "riding": 1} for r in rows])}


def blackball_rollup(registry):
    """Rollup for Ring 0 UI hook: who is being blackballed,
    by whom, proof value, behavioral Ring 0 cleanup visibility."""
    by_target = {}
    by_filer = {}
    for (user, worker), proof in sorted(registry.blacklist.items()):
        by_target.setdefault(worker, []).append(
            {"filer": user, "proof": proof})
        by_filer.setdefault(user, []).append(worker)
    return {
        "targets": [{"worker": worker, "filers": rows,
                     "count": len(rows)}
                    for worker, rows in sorted(by_target.items())],
        "filers": [{"wallet": user, "targets": targets,
                    "count": len(targets),
                    "behavioral_ring0_cleanup": len(targets) >= 3}
                   for user, targets in sorted(by_filer.items())],
        "total_blackballs": len(registry.blacklist),
    }


def force_next_check(registry, round_id, rewards=None):
    """Ring 0 UI action: force agent to do a check next and
    push rewards, if any, to winner of that round.

    Careful: forcing check does not bypass proof, whitelist,
    dedupe, or honesty time-exchange scoring. It only moves
    selected blackball to front of agent duty cycle. Reward
    pushes only to round winner with value-added proof.
    """
    rewards = rewards or {}
    queue = sorted(registry.blacklist.items())
    if not queue:
        return {"ok": False, "error": "no_blackballs_to_check",
                "round": round_id}
    (user, worker), proof = queue[0]
    winner = user if proof else None
    reward = rewards.get(round_id, 0) if winner else 0
    return {"ok": True, "round": round_id, "check_next": {
                "filer": user, "worker": worker, "proof": proof},
            "winner": winner, "reward_pushed": reward,
            "rollup": blackball_rollup(registry)}
