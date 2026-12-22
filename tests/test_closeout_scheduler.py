from tools.closeout_scheduler_smoke import simulate, BLACKLIST_CAP, Requester

def test_closeout_scheme():
    r = simulate()
    assert all(r["checks"].values()), r["checks"]
    assert r["payouts"] >= 1

def test_blacklist_cap_evicts_oldest():
    req = Requester("r")
    for i in range(BLACKLIST_CAP + 5):
        req.personal_blackball(f"slug-{i}")
    assert len(req.blacklist) == BLACKLIST_CAP
    assert "slug-0" not in req.blacklist
