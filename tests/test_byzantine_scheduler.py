from main_computer.byzantine_ledger import make_event
from main_computer.byzantine_scheduler import (blast_radius, decide_remedy,
                                               derived_status, plan, rebuild)


def ev(i, kind, subject, payload, tick):
    return make_event(event_id=f"e{i}", kind=kind, owner_scope="u",
                      subject=subject, payload=payload, tick=tick)


def test_scoped_finding_not_global_clearance():
    proj = rebuild([
        ev(1, "TURN_GENERATED", "t1", {"worker_id": "w1"}, 1),
        ev(2, "SUSPICION_RECORDED", "t1", {}, 2),
        ev(3, "FINDING_RECORDED", "t1",
           {"subject_digest": "a", "property": "answer", "scope": "final",
            "method": "oracle", "strength": "qualified_reference",
            "outcome": "support", "limitation": "trajectory not evaluated"}, 3),
        ev(4, "OBLIGATION_CREATED", "o1",
           {"turn_id": "t1", "property": "trajectory", "scope": "full"}, 4)])
    assert list(proj["turns"]["t1"]["evidence"]) == ["answer:final"]
    assert proj["obligations"]["o1"]["status"] == "open"


def test_consent_scoped_and_single_claim():
    proj = rebuild([
        ev(1, "TURN_GENERATED", "t1", {"worker_id": "w1"}, 1),
        ev(2, "CONSENT_GRANTED", "c1",
           {"target": "t1", "remedy": "regenerate", "max_cost_minor": "100",
            "expiry_tick": 9, "uses": 1}, 2)])
    assert decide_remedy(proj, consent_id="c1", remedy_id="r1", target="t1",
                         cost_minor="50", tick=3)[0]
    assert not decide_remedy(proj, consent_id="c1", remedy_id="r1", target="t1",
                             cost_minor="500", tick=3)[0]
    assert not decide_remedy(proj, consent_id="missing", remedy_id="r1",
                             target="t1", cost_minor="50", tick=3)[0]


def test_blast_radius_separates_sets_and_descendants():
    proj = rebuild([
        ev(1, "TURN_GENERATED", "t1", {"worker_id": "w1"}, 1),
        ev(2, "TURN_GENERATED", "t2", {"worker_id": "w2"}, 2),
        ev(3, "DEPENDENCY_RECORDED", "t2", {"depends_on": "t1"}, 3),
        ev(4, "BLACKBALL_OBSERVED", "w1", {"worker_id": "w1"}, 4)])
    radius = blast_radius(proj, "w1")
    assert radius["suspected"] == ["t1"]
    assert radius["damaged"] == []
    assert radius["descendants"] == ["t2"]


def test_corrupted_time_sealed_derived():
    proj = rebuild([
        ev(1, "TURN_GENERATED", "t1", {"worker_id": "w1"}, 1),
        ev(2, "TURN_DELIVERED", "t1", {"window_ticks": 7}, 2),
        ev(3, "WINDOW_CLOSED", "t1", {}, 10),
        ev(4, "BLACKBALL_OBSERVED", "w1", {"worker_id": "w1"}, 11)])
    assert derived_status(proj["turns"]["t1"]) == "corrupted-time-sealed"
    assert proj["turns"]["t1"]["window_deadline_tick"] == 9


def test_planner_ladder_and_unresolved():
    methods = [
        {"id": "wec", "ladder": "independent", "property": "trajectory",
         "scope": "full", "cost_minor": "900"},
        {"id": "hash", "ladder": "binding", "property": "trajectory",
         "scope": "full", "cost_minor": "10"}]
    result = plan({"property": "trajectory", "scope": "full"}, methods,
                  budget_minor="1000")
    assert result["selected"] == "hash"
    assert plan({"property": "trajectory", "scope": "full"}, methods,
                budget_minor="5")["status"] == "unresolved"
