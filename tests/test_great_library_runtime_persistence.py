import hashlib
import io
import json
import tarfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools.great_library_compose import Stack
from tools import great_library_runtime_persistence as persistence


class Engine:
    def compose_args(self, *args):
        return ["docker", "compose", *args]

    def container_args(self, *args):
        return ["docker", *args]


def stack(tmp_path, **kwargs):
    return Stack(Engine(), tmp_path, "mc-glr01-" + "a" * 32, tmp_path, **kwargs)


def test_project_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPOSE_PROJECT_NAME", "incumbent")
    monkeypatch.setenv("COMPOSE_FILE", "incumbent.yaml")
    monkeypatch.setenv("GLR_DB_PASSWORD", "incumbent-secret")
    with pytest.raises(ValueError):
        Stack(Engine(), tmp_path, "incumbent", tmp_path)
    s = stack(tmp_path, acceptance=True)
    try:
        assert "COMPOSE_FILE" not in s.env and "COMPOSE_PROJECT_NAME" not in s.env
        assert s.env["GLR_DB_PASSWORD"] != "incumbent-secret"
        assert json.loads(s.override.read_text())["services"]["great-library"] == {"ports": ["127.0.0.1::8080"], "environment": {"GLR_ACCEPTANCE": "1"}}
        calls = []
        def run(command, **kwargs):
            calls.append(command)
            return b""
        monkeypatch.setattr(s, "run", run)
        s.up()
        assert calls[0][:4] == ["docker", "compose", "--project-name", s.project]
        assert s.cleanup()["resources_remaining"] == 0
        assert all(s.project in " ".join(c) for c in calls)
        assert "--volumes" in calls[1]
    finally:
        s.temp.cleanup()


@pytest.mark.parametrize("value,expected", [("127.0.0.1:50000", 50000), ("0.0.0.0:50000", None), ("127.0.0.1:50000\n[::]:50000", None)])
def test_port_binding(tmp_path, monkeypatch, value, expected):
    s = stack(tmp_path)
    try:
        monkeypatch.setattr(s, "text", lambda *args: value)
        if expected:
            assert s.port() == expected
        else:
            with pytest.raises(RuntimeError):
                s.port()
    finally:
        s.temp.cleanup()


def archive(name, data):
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w") as tar:
        member = tarfile.TarInfo(name)
        member.size = len(data)
        tar.addfile(member, io.BytesIO(data))
    return output.getvalue()


@pytest.mark.parametrize("valid", [True, False])
def test_backup_validates_asset_archive(valid):
    data = b"abc\x00\xff"
    digest = hashlib.sha256(data).hexdigest()
    asset = archive(digest if valid else "../unsafe", data)
    class Fake:
        def compose(self, *args, **kwargs):
            return b"PGDMP-test" if "database" in args else asset
    if valid:
        assert persistence.backup(Fake(), {"sha256": digest}) == (b"PGDMP-test", asset)
    else:
        with pytest.raises(RuntimeError):
            persistence.backup(Fake(), {"sha256": digest})


def test_binary_restore_passthrough():
    calls = []
    fake = SimpleNamespace(compose=lambda *args, **kwargs: calls.append((args, kwargs)))
    data = b"PGDMP\x00\xff"
    persistence.restore_database(fake, data)
    assert calls[0][1]["data"] is data
    assert "--single-transaction" in calls[0][0][-1]
