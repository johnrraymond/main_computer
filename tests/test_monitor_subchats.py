from tools.monitor_subchats import MonitorSubchats


def test_natural_chat_never_flags():
    m = MonitorSubchats()
    chat = m.add_chat("natural")
    assert not any(t["flagged"] for t in chat["turns"])


def test_fault_chat_invalidates_only_malicious_worker():
    m = MonitorSubchats()
    m.add_chat("natural")
    chat = m.add_chat("fault")
    pool = {w["slug"]: w for w in m.state()["worker_pool"]}
    invalidated = [s for s, w in pool.items() if w["invalidated"]]
    assert len(invalidated) == 1
    assert pool[invalidated[0]]["mismatches"] >= 2
    assert any("locally invalidated" in e for e in chat["events"])


def test_sidecars_duplicate_pay_and_build_receipts():
    m = MonitorSubchats()
    chat = m.add_chat("natural")
    st = m.state()
    ds = st["decision_surface"]
    assert ds["sidecars"]["agreements"] == len(chat["turns"])
    assert ds["sidecars"]["disagreements"] == 0
    assert ds["clearance_spent_credits"] > 0
    assert ds["receipts_total"] == 2 * len(chat["turns"])
    for turn in chat["turns"]:
        assert turn["sidecars"]
        assert all(s["worker_slug"] != turn["worker_slug"]
                   for s in turn["sidecars"])


def test_sidecar_disagreement_forces_check_and_budget_gates():
    m = MonitorSubchats()
    m.add_chat("fault")
    ds = m.state()["decision_surface"]
    assert ds["sidecars"]["disagreements"] >= 1
    m2 = MonitorSubchats()
    m2.set_default("clearance_budget", 0)
    m2.add_chat("natural")
    ds2 = m2.state()["decision_surface"]
    assert ds2["clearance_spent_credits"] == 0
    assert ds2["sidecars"]["skipped_budget"] >= 1
    m3 = MonitorSubchats()
    m3.set_default("sidecars", 0)
    m3.add_chat("natural")
    assert m3.state()["decision_surface"]["receipts_total"] == 0
