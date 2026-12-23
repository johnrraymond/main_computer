"""Integrated economics Hub endpoint.

One MSK-authenticated drive through Hub-owned state: calibration
GLM advertisement, matching score, completion timing, payout gate,
reliability record, blackball proof, whitelist, offered filtering,
dashboard state. Lab fake workers must be labeled by caller; this
handler is the real endpoint seam.
"""
from tools.proof_packet import (evaluate_completion, fit_glm, glm_bucket,
    matching_score, offered_workers, price_under,
    whitelist_from_hub_entitlement)
from main_computer.stable_hub_blackball_endpoint import blackball_rollup


def handle_integrated_economics(service, registry, directory, body):
    validation = service.validate_key(body, allow_blackballed=True)
    if not validation.get("valid"):
        return {"ok": False, "error": "msk_required",
                "validation": validation}
    filer = validation["wallet_address"]
    rows = body.get("calibration_rows") or []
    if not rows:
        return {"ok": False, "error": "calibration_rows_required"}
    glm = fit_glm(rows)
    workers = body.get("workers") or []
    scores, outcomes = [], {}
    for spec in workers:
        worker = {"name": spec["name"], "glm": glm,
                  "base_price": spec.get("base_price", 50),
                  "discount_dial": spec.get("discount_dial", 0.75),
                  "reliability": spec.get("reliability", 0.5)}
        scores.append(matching_score(worker, 2000, 100))
        ev = evaluate_completion(
            glm, 2000, 100, spec.get("actual_seconds", 20),
            worker["base_price"], spec.get("script_present", True),
            spec.get("partial", False))
        report = directory.record_reliability_outcome(
            worker_id=spec["name"], context_tokens=2000,
            outcome=1.0 if ev["promise_kept"] else 0.0)
        outcomes[spec["name"]] = {
            **ev, "reliability_report": report,
            "price_under": price_under(worker["reliability"])}
    target = body.get("blackball_target")
    target_address = body.get("blackball_target_address") or target
    blackball = None
    if target:
        target_ent = service.ring0_registry.entitlement(target_address)
        whitelist_from_hub_entitlement(registry, filer, target_address, target_ent)
        blackball = registry.file_blackball(
            filer, target_address, proof=body.get("proof_skeleton"),
            ring=service.ring0_registry.entitlement(filer).get(
                "entitled_ring", 3),
            target_ring=target_ent.get("entitled_ring", 3))
    offered_addresses = offered_workers(
        registry, filer,
        [w.get("wallet_address") or w["name"] for w in workers])
    offered = [w["name"] for w in workers
               if (w.get("wallet_address") or w["name"])
               in offered_addresses]
    dashboard = {"glm": glm, "bucket_0": glm_bucket(glm, 0),
                 "bucket_16000": glm_bucket(glm, 16000),
                 "scores": scores, "outcomes": outcomes,
                 "blackball": blackball, "offered": offered,
                 "rollup": blackball_rollup(registry)}
    checks = {
        "honest_paid": outcomes.get("honest", {}).get("payout", 0) > 0,
        "liar_unpaid": outcomes.get("liar", {}).get("payout") == 0,
        "empty_unpaid": outcomes.get("empty", {}).get("payout") == 0,
        "partial_unpaid": outcomes.get("partial", {}).get("payout") == 0,
        "blackball_realized": bool(blackball and blackball["realized"]),
        "offered_filters_target": target not in offered}
    return {"ok": True, "filer": filer, "dashboard": dashboard,
            "checks": checks,
            "verdict": "PASS" if all(checks.values()) else "FAIL"}
