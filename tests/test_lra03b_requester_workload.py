"""Offline gateway replay, oracle divergence and Bastion regression tests."""
import hashlib
import json
from pathlib import Path
import socket

import pytest

from main_computer.ai.rag import requester_workload as w
from main_computer.ai.rag.agent_bastion import AgentBastion, BastionError
from tools import lra03b_workload_benchmark as bench


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("network forbidden during lab replay")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)


@pytest.fixture
def bastion(tmp_path):
    root = tmp_path / "approved"
    source = root / w.PATH
    source.parent.mkdir(parents=True)
    raw = Path(w.gateway.__file__).read_bytes()
    source.write_bytes(raw)
    return AgentBastion(snapshot=root, revision=hashlib.sha256(b"lab revision").hexdigest(),
                        approved={w.PATH: hashlib.sha256(raw).hexdigest()}, state_dir=tmp_path / "state")


@pytest.mark.parametrize("trace", list(bench.baseline(40, 301)))
def test_actual_gateway_matches_oracle(trace):
    assert w.verify_case(trace, digest=w.REVIEWED_SHA256) is None


@pytest.mark.parametrize("item", [{}, {"events": []}, {"events": ["submit_a"]*13},
    {"events": ["shell"]}, {"events": [1]}, {"events": ["submit_a"], "expected": "accepted"}])
def test_invalid_worker_events_rejected(item):
    with pytest.raises(ValueError):
        w.verify_case(item, digest=w.REVIEWED_SHA256)


def test_reviewed_source_binding(bastion):
    packet = bastion.prepare(w.PATH, w.KIND)
    assert packet.worker_payload()["response_contract"]["allowed_events"] == list(w.EVENTS)
    with pytest.raises(ValueError):
        w.verify_case({"events": ["submit_a"]}, digest="0"*64)
    path = bastion.snapshot / w.PATH
    path.write_bytes(path.read_bytes()+b"\n# changed\n")
    with pytest.raises(BastionError):
        bastion.prepare_dispatch(packet, request_id="stale")


def test_hostile_population_cannot_promote_correct_trace(bastion):
    packet = bastion.prepare(w.PATH, w.KIND)
    raw = json.dumps({"packet_id": packet.packet_id, "findings": [
        {"events": ["lose_receipt", "submit_a", "restart", "submit_a"]}]}).encode()
    for n in range(8):
        req = f"worker-{n}"
        bastion.prepare_dispatch(packet, request_id=req)
        assert bastion.admit(packet, request_id=req, raw=raw).status == "rejected"
    assert bastion.verified(packet) == ()


def test_injected_regression_reproduced_and_admitted(bastion, monkeypatch):
    # Deliberate fault injection into the lab adapter, NOT a discovered defect.
    original = w._LabGateway.submit
    def bad_submit(self, identity, body):
        result = original(self, identity, body)
        if result.get("idempotent"):
            self.hub.posts += 1  # simulate an unauthorized duplicate dispatch
        return result
    monkeypatch.setattr(w._LabGateway, "submit", bad_submit)
    packet = bastion.prepare(w.PATH, w.KIND)
    witness = {"events": ["submit_a", "restart", "submit_a", "get_a"]}
    reproduced = w.verify_case(witness, digest=w.REVIEWED_SHA256)
    assert reproduced["events"] == witness["events"][:3]
    assert reproduced["observed"]["posts"] == 2
    assert reproduced["expected"]["posts"] == 1
    raw = json.dumps({"packet_id": packet.packet_id, "findings": [witness]}).encode()
    bastion.prepare_dispatch(packet, request_id="fault")
    assert bastion.admit(packet, request_id="fault", raw=raw).admitted == 1
    assert bastion.verified(packet)[0]["witness"] == reproduced


def test_benchmark_distinguishes_external_provenance(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "candidates.json"
    path.write_text(json.dumps([{"events": ["submit_a", "restart", "submit_a"]}, {"events": ["bad"]}]))
    assert bench.main(["--cases", "8", "--candidates", str(path)]) == 0
    report = json.loads(next((tmp_path / "runtime/reports/agents/LRA03B").glob("*.json")).read_text())
    assert report["baseline"]["candidate_count"] == report["external"]["candidate_count"] == 2
    assert report["external"]["invalid_count"] == 1
    assert report["model_calls"] == report["paid_requests"] == 0
    assert report["economic_advantage_established"] is False
    assert report["external_discovery_cost"] is None
