"""Unit tests: Ring 3 market values panel wiring (step 3)."""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]

def test_dsl_declares_market_values_read_only():
    dsl = (ROOT / "mcel_apps/worker/application.js").read_text()
    assert "market-values" in dsl
    assert "observeWorkerMarketValues" in dsl
    assert "refresh-market-values" in dsl
    assert "unavailable is not assumed" in dsl

def test_ports_admit_refresh_market_values():
    ports = (ROOT / "main_computer/web/applications/scripts/mcel-semantic-worker-ports.js").read_text()
    assert "intent:refresh-market-values" in ports
    assert "external-read" in ports

def test_host_observation_unavailable_not_assumed():
    host = (ROOT / "main_computer/viewport_routes_energy.py").read_text()
    assert '"marketValues"' in host
    assert "market_values_shape" in host
    assert "worker_market_backend" in host
