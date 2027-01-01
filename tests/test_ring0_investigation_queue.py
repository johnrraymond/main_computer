from tools.ring0_investigation_queue import InvestigationQueue

def test_screen_is_not_finding_until_confirmed():
    q = InvestigationQueue(lambda item: {"confirmed": None})
    q.enqueue("0x" + "ab" * 20, "p", [1, 2], [0], screen="batch64")
    d = q.process_one()
    assert d["finding"] == "cleared" and d["latency_seconds"] >= 0

def test_confirmed_contradiction_is_bad_apple_and_records():
    seen = []
    q = InvestigationQueue(lambda item: {"confirmed": 1},
                           record=lambda w, r: seen.append((w, r["confirmed"])))
    q.enqueue("0x" + "cd" * 20, "p", [1, 2], [1], screen="batch64")
    d = q.process_one()
    assert d["finding"] == "bad_apple" and seen and q.summary()["bad_apples"] == 1

def test_feed_screen_positives_enqueues_only_positives():
    from tools.ring0_investigation_queue import feed_screen_positives
    q = InvestigationQueue(lambda item: {"confirmed": None})
    n = feed_screen_positives(q, "0x" + "ab" * 20, "p", [1, 2, 3],
                              {"batch64": [2], "batch8": [], "margin": [0, 2]})
    assert n == 2 and q.summary()["pending"] == 2
    decisions = q.process_all()
    assert all(d["finding"] == "cleared" for d in decisions)
