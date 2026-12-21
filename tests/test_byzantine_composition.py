import pytest

from main_computer.byzantine_scheduler import (DispatchQueue, LeaseFence,
                                               hub_blackball_event,
                                               qualify_preset, screen)


def test_dispatch_burst_and_pause_preserves_obligations():
    q = DispatchQueue()
    for i, cls in enumerate(["reported_response"] * 3 + ["routine", "reported_response"]):
        q.enqueue(f"d{i+1}", cls, "u1", i)
    q.pause()
    assert q.dispatch_next() is None and q.status()["pending"] == 5
    q.resume()
    assert q.drain() == ["d1", "d2", "d3", "d4", "d5"]


def test_neural_blackball_gate():
    with pytest.raises(ValueError):
        hub_blackball_event({"owner_scope": "u", "worker_id": "w1",
                             "contract": "wec_surprisal"}, tick=1, event_id="x")


def test_lease_fence_and_taguchi_and_presets():
    fence = LeaseFence()
    fence.grant("c", 2, "w2")
    assert not fence.check_write("c", 1, "w1")[0]
    assert fence.check_write("c", 2, "w2")[0]
    result = screen()
    assert result["runs"] == 27 and result["ranking"]
    assert qualify_preset("paranoid", [{"id": "h", "adverse_evidence": True}])["result"] == "PASS"
