"""Pure deterministic reducer over independent state dimensions (AD02).

No I/O, clock, model, or network. Same ordered events -> same projection.
Replay never recomputes policy from current defaults; planner decisions and
consent claims are events. Validate before regenerate; consent scoped and
atomically claimed; abandoned branches preserved.
"""
from __future__ import annotations

import copy

from main_computer.byzantine_ledger.contracts import validate_amount, validate_finding

DEFAULT_WINDOW_TICKS = 7  # experimental; anchored to turn delivery


def empty_projection():
    return {"turns": {}, "obligations": {}, "consents": {}, "budgets": {},
            "findings": [], "branches": {}, "remedies_claimed": {},
            "blackballed_workers": [], "policy_revision": "bs01-v1"}


def _turn(proj, turn_id):
    return proj["turns"].setdefault(turn_id, {
        "execution": "requested", "settlement": "pending", "exposure": "private",
        "finality": "open", "remedy": "none", "evidence": {},
        "worker_id": None, "epoch": None, "owner_scope": None,
        "dependencies": [], "held": False, "suspect": False,
        "window_deadline_tick": None, "branch": "main", "replacement_of": None,
    })


def apply(proj, event):
    proj = copy.deepcopy(proj)
    kind, subject, p, tick = event["kind"], event["subject"], event["payload"], event["tick"]
    if kind == "TURN_GENERATED":
        t = _turn(proj, subject)
        t.update(execution="generated", worker_id=p.get("worker_id"),
                 epoch=p.get("epoch"), owner_scope=event["owner_scope"],
                 result_digest=p.get("result_digest"))
    elif kind == "TURN_DELIVERED":
        t = _turn(proj, subject)
        t["exposure"] = "delivered"
        window = p.get("window_ticks", DEFAULT_WINDOW_TICKS)
        t["window_deadline_tick"] = tick + int(window)  # delivery-anchored
    elif kind == "SETTLEMENT_OBSERVED":
        _turn(proj, subject)["settlement"] = "settled"
    elif kind == "SETTLEMENT_DISPUTE_OBSERVED":
        _turn(proj, subject)["settlement"] = "disputed"
    elif kind == "DEPENDENCY_RECORDED":
        t = _turn(proj, subject)
        if p["depends_on"] not in t["dependencies"]:
            t["dependencies"].append(p["depends_on"])
    elif kind == "RELIANCE_RECORDED":
        _turn(proj, subject)["exposure"] = "relied_upon"
    elif kind == "SUSPICION_RECORDED":
        _turn(proj, subject)["suspect"] = True
    elif kind == "BLACKBALL_OBSERVED":
        # External authoritative exclusion observed; scheduler never self-creates.
        worker = p["worker_id"]
        if worker not in proj["blackballed_workers"]:
            proj["blackballed_workers"].append(worker)
        for t in proj["turns"].values():
            if t["worker_id"] == worker and not _fully_validated(t):
                t["suspect"] = True  # unverified window retained as suspect
    elif kind == "FINDING_RECORDED":
        validate_finding(p)
        proj["findings"].append(dict(p, subject=subject, tick=tick))
        t = _turn(proj, subject)
        key = f"{p['property']}:{p['scope']}"
        # Scoped evidence only; never global clearance (AD05).
        t["evidence"][key] = {"outcome": p["outcome"], "strength": p["strength"],
                              "method": p["method"]}
        if p["outcome"] == "adverse":
            t["suspect"] = True
        elif p["outcome"] == "support" and _fully_validated(t):
            t["suspect"] = False
        # inconclusive: remains suspect, never silently cleared
    elif kind == "OBLIGATION_CREATED":
        proj["obligations"][subject] = {"status": "open", "turn_id": p.get("turn_id"),
                                        "property": p.get("property"), "scope": p.get("scope")}
    elif kind == "OBLIGATION_RESOLVED":
        if subject in proj["obligations"]:
            proj["obligations"][subject]["status"] = "resolved"
    elif kind == "WINDOW_CLOSED":
        _turn(proj, subject)["finality"] = "time_sealed"
    elif kind == "CHAT_REOPENED":
        _turn(proj, subject)["finality"] = "reopened"
    elif kind == "CONSENT_GRANTED":
        proj["consents"][subject] = {
            "owner_scope": event["owner_scope"], "target": p["target"],
            "remedy": p["remedy"], "max_cost_minor": str(validate_amount(p["max_cost_minor"])),
            "expiry_tick": int(p["expiry_tick"]), "uses_left": int(p.get("uses", 1)),
            "revoked": False}
    elif kind == "CONSENT_REVOKED":
        if subject in proj["consents"]:
            proj["consents"][subject]["revoked"] = True
    elif kind == "REMEDY_CLAIMED":
        # Semantic idempotency: same remedy identity cannot claim twice,
        # even under distinct event IDs (BS26).
        remedy_id = p["remedy_id"]
        if remedy_id not in proj["remedies_claimed"]:
            consent = proj["consents"].get(p["consent_id"])
            cost = validate_amount(p.get("cost_minor", "0"))
            if consent and not consent["revoked"] and consent["uses_left"] > 0 \
                    and tick <= consent["expiry_tick"] \
                    and cost <= int(consent["max_cost_minor"]):
                consent["uses_left"] -= 1
                proj["remedies_claimed"][remedy_id] = {
                    "target": p["target"], "consent_id": p["consent_id"],
                    "cost_minor": str(cost), "tick": tick}
                _turn(proj, p["target"])["remedy"] = "replacement_pending"
    elif kind == "TURN_INVALIDATED":
        _turn(proj, subject)["remedy"] = "invalidated"
    elif kind == "REPLACEMENT_LINKED":
        t = _turn(proj, subject)
        t["replacement_of"] = p["replaces"]
        _turn(proj, p["replaces"])["remedy"] = "replaced"
    elif kind == "BRANCH_ABANDONED":
        # Preserved, never deleted: functionally abandoned branch.
        proj["branches"][subject] = {"status": "abandoned", "preserved": True,
                                     "turns": list(p.get("turns", [])),
                                     "cause": p.get("cause")}
        for turn_id in p.get("turns", []):
            _turn(proj, turn_id)["branch"] = subject
    elif kind == "DEPENDENCY_HELD":
        t = _turn(proj, subject); t["held"] = True; t["remedy"] = "held"
    elif kind == "DEPENDENCY_RELEASED":
        t = _turn(proj, subject); t["held"] = False
        if t["remedy"] == "held":
            t["remedy"] = "none"
    elif kind == "BUDGET_RESERVED":
        b = proj["budgets"].setdefault(subject, {"reserved_minor": "0"})
        b["reserved_minor"] = str(int(b["reserved_minor"]) + validate_amount(p["amount_minor"]))
    elif kind == "BUDGET_RELEASED":
        b = proj["budgets"].setdefault(subject, {"reserved_minor": "0"})
        b["reserved_minor"] = str(max(0, int(b["reserved_minor"]) - validate_amount(p["amount_minor"])))
    elif kind == "POLICY_VERSION_ADOPTED":
        proj["policy_revision"] = p["policy_revision"]
    # Other catalogue kinds are recorded facts with no projection change yet.
    return proj


def _fully_validated(turn):
    return bool(turn["evidence"]) and all(
        e["outcome"] == "support" for e in turn["evidence"].values())


def rebuild(events):
    proj = empty_projection()
    for event in events:
        proj = apply(proj, event)
    return proj


def derived_status(turn):
    if turn["finality"] == "time_sealed" and turn["suspect"]:
        return "corrupted-time-sealed"
    if turn["remedy"] == "invalidated":
        return "invalidated"
    if turn["held"]:
        return "quarantined"
    if any(e["outcome"] == "adverse" for e in turn["evidence"].values()):
        return "damaged"
    if turn["suspect"]:
        return "suspect-by-association"
    if _fully_validated(turn):
        return "validated-clean"
    if turn["finality"] == "time_sealed":
        return "time-sealed"
    if turn["settlement"] == "settled" and turn["exposure"] == "delivered":
        return "settled-provisional"
    return turn["execution"]


def blast_radius(proj, worker_id):
    """Five distinct sets; affected is not damaged."""
    suspected, damaged, unverified, validated, descendants = set(), set(), set(), set(), set()
    for turn_id, t in proj["turns"].items():
        if t["worker_id"] != worker_id:
            continue
        if t["suspect"]:
            suspected.add(turn_id)
        if any(e["outcome"] == "adverse" for e in t["evidence"].values()):
            damaged.add(turn_id)
        elif _fully_validated(t):
            validated.add(turn_id)
        else:
            unverified.add(turn_id)
    frontier = set(suspected | damaged)
    changed = True
    while changed:
        changed = False
        for turn_id, t in proj["turns"].items():
            if turn_id not in frontier and frontier.intersection(t["dependencies"]):
                descendants.add(turn_id); frontier.add(turn_id); changed = True
    return {"suspected": sorted(suspected), "damaged": sorted(damaged),
            "unverified": sorted(unverified), "validated": sorted(validated),
            "descendants": sorted(descendants)}


def decide_remedy(proj, *, consent_id, remedy_id, target, cost_minor, tick):
    """Authorization check; returns (allowed, reason). No neural decision (AD03)."""
    if remedy_id in proj["remedies_claimed"]:
        return False, "remedy already claimed (idempotent)"
    consent = proj["consents"].get(consent_id)
    if consent is None:
        return False, "no consent grant (eligibility is not consent)"
    if consent["revoked"]:
        return False, "consent revoked"
    if tick > consent["expiry_tick"]:
        return False, "consent expired"
    if consent["uses_left"] <= 0:
        return False, "consent uses exhausted"
    if validate_amount(cost_minor) > int(consent["max_cost_minor"]):
        return False, "cost exceeds consent budget"
    if consent["target"] != target:
        return False, "consent target mismatch"
    return True, "authorized"
