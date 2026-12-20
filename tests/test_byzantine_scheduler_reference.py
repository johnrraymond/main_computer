"""Reference functional tests: scheduler smoke defaults, selftest, UI pane."""
from tools.byzantine_scheduler_smoke import scheduler_status_rows, selftest


def test_selftest_passes():
    assert selftest() == 0


def test_status_rows_shape():
    data = scheduler_status_rows()
    assert data["verdict"] == "PASS"
    assert data["rows"]
    for row in data["rows"]:
        assert {"id", "title", "detail", "value", "status", "source"} <= set(row)


def test_agent_smoke_has_scheduler_pane():
    from tools.byzantine_agent_smoke import generate
    html = generate('test-token')[0].decode('utf-8', 'ignore')
    assert "ba-scheduler-nav" in html
    assert "Byzantine Scheduler" in html
