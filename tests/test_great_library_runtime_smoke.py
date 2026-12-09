import pytest
from tools import great_library_runtime_smoke as smoke


def responses(monkeypatch, *, runtime_id="great-library", version="0.1.0", unknown=404):
    def get(base, route, timeout=5):
        return {
            "/healthz": (200, {"ok": True, "runtime_id": runtime_id}),
            "/readyz": (200, {"ok": True, "scope": "runtime_foundation", "dependencies": {}}),
            "/api/v1/runtime": (200, {"schema": smoke.SCHEMA, "runtime_id": runtime_id, "api_version": "v1", "runtime_version": version, "capabilities": {"runtime_foundation": True, "persistence": False}}),
            "/openapi.json": (200, {"openapi": "3.1.0", "info": {"version": version}, "paths": {r: {"get": {}} for r in ("/healthz", "/readyz", "/api/v1/runtime")}}),
        }.get(route, (unknown, None))
    monkeypatch.setattr(smoke, "get", get)


def verify():
    return smoke.verify_http("http://127.0.0.1:8000", {"runtime_version": "0.1.0"}, lambda name, fn: fn(), 1)


def test_contract(monkeypatch):
    responses(monkeypatch)
    verify()


@pytest.mark.parametrize("options", [{"runtime_id": "wrong"}, {"version": "0.2.0"}, {"unknown": 200}])
def test_wrong_runtime_rejected(monkeypatch, options):
    responses(monkeypatch, **options)
    with pytest.raises(RuntimeError):
        verify()


@pytest.mark.parametrize("url", ["http://example.com", "http://user:password@localhost", "https://example.com/api", "https://example.com?x=y"])
def test_bad_origin(url):
    with pytest.raises(RuntimeError):
        smoke.validate_base_url(url)
