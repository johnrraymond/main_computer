"""AI05: fail-closed model requests and shared Docker/WSL execution receipts."""
from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path

import pytest

from main_computer.docker_executor import DockerExecutor
from main_computer.executor_models import ExecutorRequest, ExecutorResult
from main_computer.executor_tool_loop import (
    ExecutorToolLoopConfig, extract_executor_tool_request, run_executor_tool_loop,
)
from main_computer.models import ChatResponse
from main_computer.wsl_executor import WslExecutor


class Provider:
    name = "fixture"
    model = "fixture"

    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []

    def chat(self, messages):
        self.calls.append(list(messages))
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return ChatResponse(response, self.name, self.model)


class Backend:
    backend_name = "docker"

    def __init__(self, *, result=None):
        self.calls = []
        self.result = result

    def run(self, request):
        self.calls.append(request)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result or ExecutorResult(True, "fixture", request.command, request.cwd, 0, "ok", "", False, 0)


def loop(provider, backend, *, auto_run=True, network=False, uploads=()):
    return run_executor_tool_loop(provider=provider, prompt="fixture", context_text="",
        executor_backend=backend, config=ExecutorToolLoopConfig(max_steps=3, auto_run=auto_run, allow_network=network), upload_ids=uploads)


SHELL = '{"action":"execute_shell","command":"echo fixture"}'
FINAL = '{"action":"final","content":"done"}'
ID_A = "upload_0123456789abcdef"
ID_B = "upload_fedcba9876543210"


@pytest.mark.parametrize("text", [
    '{"action":"unknown","nested":' + SHELL + '}',
    '[' + SHELL + ']', SHELL + '\n' + FINAL,
    '{"action":"final","action":"execute_shell","command":"echo fixture"}',
    '{"action":"final","tool":"execute_shell","command":"echo fixture"}',
    '{"action":"execute_shell","command":"echo fixture","timeout_s":NaN}',
    '{"action":"execute_shell","command":"echo fixture",',
])
def test_malformed_or_ambiguous_tool_output_never_executes(text):
    backend = Backend()
    result = loop(Provider(text), backend)
    assert not result.ok and result.status == "invalid_tool_request"
    assert backend.calls == []


def test_legacy_shell_alias_and_fenced_request_remain_supported():
    request = extract_executor_tool_request('Plan.\n```json\n{"tool":"docker_exec","command":"echo fixture"}\n```')
    assert request == {"action": "docker_exec", "command": "echo fixture"}
    backend = Backend()
    result = loop(Provider(json.dumps(request), FINAL), backend)
    assert result.ok and len(backend.calls) == 1
    assert extract_executor_tool_request('A normal final response.') is None


@pytest.mark.parametrize("args", [
    {"input_ids": [ID_B]}, {"input_ids": [ID_A], "inputs": [ID_B]},
    {"cwd": "/workspace-escape"}, {"cwd": "/workspace/../outside"},
    {"network": "false"}, {"metadata": {"approved": True}},
    {"command": ["echo fixture"]},
])
def test_invalid_model_arguments_refused_before_backend(args):
    backend = Backend()
    payload = dict(action="execute_shell", command="echo fixture", **{k:v for k,v in args.items() if k != "command"})
    payload.update(args)
    result = loop(Provider(json.dumps(payload)), backend, uploads=[ID_A])
    assert not result.ok and result.status == "invalid_executor_request"
    assert backend.calls == []


def test_operator_selection_and_approval_are_preserved():
    backend = Backend()
    result = loop(Provider(SHELL), backend, auto_run=False, uploads=[ID_A])
    assert result.needs_approval and result.tool_request["input_ids"] == [ID_A]
    assert not backend.calls
    result = loop(Provider(SHELL, FINAL), backend, uploads=[ID_A])
    assert result.ok and backend.calls[0].input_ids == [ID_A]


def test_network_hard_block_is_not_an_approval_offer():
    backend = Backend()
    result = loop(Provider('{"action":"execute_shell","command":"echo fixture","network":true}'), backend)
    assert not result.ok and result.status == "blocked" and not result.needs_approval
    assert not backend.calls


def test_wsl_model_directed_shell_refused_without_isolation():
    backend = Backend()
    backend.backend_name = "wsl"
    result = loop(Provider(SHELL), backend)
    assert not result.ok and result.status == "blocked" and not backend.calls


def test_provider_failure_keeps_previous_receipt_without_reexecution():
    backend = Backend()
    provider = Provider(SHELL, RuntimeError("private detail"))
    result = loop(provider, backend)
    assert result.status == "provider_error" and not result.ok
    assert len(backend.calls) == 1
    assert any(s.kind == "command_output" and s.executor_result["ok"] for s in result.steps)
    assert "private detail" not in result.error


@pytest.mark.parametrize("outcome", [RuntimeError("unknown transport outcome"),
    ExecutorResult(False, "fixture", "echo fixture", "/workspace", None, "partial", "", True, 1),
    ExecutorResult(False, "fixture", "echo fixture", "/workspace", None, "", "", False, 1)])
def test_unknown_executor_outcome_stops_automatic_continuation(outcome):
    backend = Backend(result=outcome)
    provider = Provider(SHELL, SHELL, FINAL)
    result = loop(provider, backend)
    assert result.status == "executor_error" and not result.ok
    assert len(backend.calls) == len(provider.calls) == 1
    if isinstance(outcome, ExecutorResult):
        assert result.steps[-1].executor_result["stdout"] == outcome.stdout


def test_confirmed_nonzero_exit_can_be_recovered_within_step_budget():
    backend = Backend(result=ExecutorResult(False, "fixture", "echo fixture", "/workspace", 1, "", "bad input", False, 1))
    provider = Provider(SHELL, FINAL)
    result = loop(provider, backend)
    assert result.ok and len(backend.calls) == 1
    assert '"exit_code": 1' in provider.calls[1][-1].content


def test_docker_mounts_only_operator_selected_uploads(tmp_path):
    calls = []
    def runner(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
    executor = DockerExecutor(image="fixture", runtime_root=tmp_path, enabled=True, runner=runner)
    a = executor.save_upload(filename="a.txt", stream=io.BytesIO(b"a"), content_length=1)
    b = executor.save_upload(filename="b.txt", stream=io.BytesIO(b"b"), content_length=1)
    assert executor.run(ExecutorRequest("echo fixture", input_ids=[a.id])).ok
    volumes = [calls[0][i+1] for i, value in enumerate(calls[0][:-1]) if value == "-v"]
    assert any(volume.endswith(f":/inputs/{a.id}:ro") for volume in volumes)
    assert not any(b.id in volume or volume == f"{executor.inputs_root}:/inputs:ro" for volume in volumes)
    assert executor.run(ExecutorRequest("echo fixture")).ok
    assert any("empty-inputs:/inputs:ro" in value for value in calls[1])
    with pytest.raises(ValueError, match="Unavailable executor input"):
        executor.run(ExecutorRequest("echo fixture", input_ids=[ID_A]))
    assert len(calls) == 2


@pytest.mark.parametrize("backend_type", ["docker", "wsl"])
@pytest.mark.parametrize("mode", ["success", "nonzero", "runtime_timeout", "transport_timeout", "missing"])
def test_transports_share_execution_receipt_contract(tmp_path, backend_type, mode):
    def runner(command, **kwargs):
        if mode == "transport_timeout":
            raise subprocess.TimeoutExpired(command, kwargs["timeout"], output=b"partial", stderr=b"timeout")
        if mode == "missing":
            raise FileNotFoundError("fixture")
        return subprocess.CompletedProcess(command, {"success":0,"nonzero":1,"runtime_timeout":124}[mode], stdout="output", stderr="")
    cls = DockerExecutor if backend_type == "docker" else WslExecutor
    kwargs = {"image":"fixture"} if backend_type == "docker" else {}
    backend = cls(runtime_root=tmp_path, enabled=True, runner=runner, **kwargs)
    result = backend.run(ExecutorRequest("echo fixture"))
    assert result.backend == backend_type and result.ok == (mode == "success")
    assert result.timed_out == (mode in {"transport_timeout", "runtime_timeout"})
    assert result.exit_code == {"success":0,"nonzero":1,"runtime_timeout":124,"transport_timeout":None,"missing":None}[mode]
    if mode == "transport_timeout":
        assert result.stdout == "partial" and result.stderr == "timeout"


def test_artifact_receipt_and_download_share_confinement(tmp_path):
    from main_computer.executor_backend import collect_executor_artifacts, resolve_executor_artifact
    root = tmp_path / "outputs"
    job = root / "0123456789abcdef"
    job.mkdir(parents=True)
    (job / "valid.txt").write_bytes(b"ok")
    outside = tmp_path / "private.txt"
    outside.write_bytes(b"private")
    try:
        (job / "redirect.txt").symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is unavailable on this host")
    assert [a.name for a in collect_executor_artifacts(root, job.name)] == ["valid.txt"]
    assert resolve_executor_artifact(root, job.name, "valid.txt").read_bytes() == b"ok"
    with pytest.raises(ValueError):
        resolve_executor_artifact(root, job.name, "redirect.txt")
    with pytest.raises(ValueError):
        resolve_executor_artifact(root, job.name, "../private.txt")
