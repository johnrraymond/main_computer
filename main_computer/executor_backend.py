from __future__ import annotations

from pathlib import Path, PurePosixPath
import re
import subprocess
import time
from typing import Any, BinaryIO, Callable, Protocol

from main_computer.executor_models import ExecutorArtifact, ExecutorRequest, ExecutorResult


class ExecutorBackend(Protocol):
    """Common control surface for local execution backends.

    Docker and WSL implementations should both expose this shape so route,
    tool-loop, and smoke-test code can switch backends through configuration
    instead of importing backend-specific modules.
    """

    backend_name: str
    inputs_root: Path
    outputs_root: Path
    jobs_root: Path

    def status(self) -> dict[str, Any]:
        ...

    def save_upload(
        self,
        *,
        filename: str,
        stream: BinaryIO,
        content_length: int,
        mime_type: str | None = None,
    ) -> Any:
        ...

    def list_uploads(self, *, limit: int = 200) -> list[dict[str, Any]]:
        ...

    def run(self, request: ExecutorRequest) -> ExecutorResult:
        ...

    def artifact_path(self, job_id: str, relative_path: str) -> Path:
        ...


def normalize_executor_backend(value: str | None) -> str:
    raw = str(value or "docker").strip().lower()
    aliases = {
        "": "docker",
        "container": "docker",
        "containers": "docker",
        "docker": "docker",
        "wsl": "wsl",
        "wsl2": "wsl",
        "windows-subsystem-linux": "wsl",
    }
    try:
        return aliases[raw]
    except KeyError as exc:
        allowed = ", ".join(sorted({"docker", "wsl"}))
        raise ValueError(f"Unsupported executor backend {value!r}; expected one of: {allowed}") from exc


def create_executor_backend(config: Any, *, runtime_root: Path | str) -> ExecutorBackend:
    """Build the configured executor backend.

    Docker remains the default and existing production-like path. WSL is an
    alternate local backend selected with:

        MAIN_COMPUTER_EXECUTOR_BACKEND=wsl

    Dev/test WSL users should point MAIN_COMPUTER_EXECUTOR_WSL_DISTRIBUTION at
    MainComputerExecutorTest. Production WSL can point it at MainComputerExecutor.
    """

    backend = normalize_executor_backend(getattr(config, "executor_backend", "docker"))
    if backend == "docker":
        from main_computer.docker_executor import DockerExecutor

        return DockerExecutor(
            image=getattr(config, "executor_image", "main-computer-executor:latest"),
            runtime_root=runtime_root,
            enabled=getattr(config, "executor_enabled", False),
            max_timeout_s=getattr(config, "executor_timeout_s", 120.0),
            max_upload_bytes=getattr(config, "executor_max_upload_bytes", 2 * 1024 * 1024 * 1024),
            max_output_chars=getattr(config, "executor_max_output_chars", 128_000),
        )

    if backend == "wsl":
        from main_computer.wsl_executor import WslExecutor

        return WslExecutor(
            distribution=getattr(config, "executor_wsl_distribution", "MainComputerExecutorTest"),
            wsl_command=getattr(config, "executor_wsl_command", "wsl.exe"),
            runtime_root=runtime_root,
            enabled=getattr(config, "executor_enabled", False),
            max_timeout_s=getattr(config, "executor_timeout_s", 120.0),
            max_upload_bytes=getattr(config, "executor_max_upload_bytes", 2 * 1024 * 1024 * 1024),
            max_output_chars=getattr(config, "executor_max_output_chars", 128_000),
        )

    # normalize_executor_backend should have rejected everything else.
    raise AssertionError(f"Unhandled executor backend: {backend}")


def run_executor_process(
    *, request: ExecutorRequest, command: list[str], runner: Callable[..., subprocess.CompletedProcess[str]],
    runtime_root: Path, job_id: str, backend: str, max_timeout_s: float,
    max_output_chars: int, collect_artifacts: Callable[[str], list[ExecutorArtifact]],
    missing_executable_error: str,
) -> ExecutorResult:
    """Single subprocess receipt boundary for the existing Docker and WSL transports."""
    started = time.monotonic()
    timeout = min(float(request.timeout_s), max_timeout_s)

    def output(value: str | bytes | None) -> str:
        text = value.decode("utf-8", errors="replace") if isinstance(value, bytes) else (value or "")
        return text if len(text) <= max_output_chars else text[:max_output_chars] + f"\n[truncated after {max_output_chars} characters]"

    def receipt(*, exit_code=None, stdout="", stderr="", timed_out=False, error=None, artifacts=None):
        return ExecutorResult(
            ok=exit_code == 0 and not timed_out and error is None, job_id=job_id,
            command=request.command, cwd=request.cwd, exit_code=exit_code, stdout=output(stdout),
            stderr=output(stderr), timed_out=timed_out, duration_ms=int((time.monotonic() - started) * 1000),
            artifacts=artifacts if artifacts is not None else [], error=error, backend=backend,
        )

    try:
        completed = runner(command, cwd=str(runtime_root), capture_output=True, text=True, timeout=timeout + 5.0, check=False)
    except subprocess.TimeoutExpired as exc:
        return receipt(stdout=exc.stdout, stderr=exc.stderr, timed_out=True,
                       error=f"Command timed out after {timeout:g} seconds.", artifacts=collect_artifacts(job_id))
    except FileNotFoundError as exc:
        return receipt(stderr=str(exc), error=missing_executable_error)
    timed_out = completed.returncode == 124
    return receipt(exit_code=completed.returncode, stdout=completed.stdout, stderr=completed.stderr,
                   timed_out=timed_out, error=f"Command timed out after {timeout:g} seconds." if timed_out else None,
                   artifacts=collect_artifacts(job_id))


def _executor_job_root(outputs_root: Path, job_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{16}", str(job_id or "")):
        raise ValueError("Invalid job id.")
    base = outputs_root.resolve()
    root = base / job_id
    if root.resolve() != root:
        raise ValueError("Executor job root must not redirect to another location.")
    return root


def resolve_executor_artifact(outputs_root: Path, job_id: str, relative_path: str) -> Path:
    """The same confinement rules govern both receipt enumeration and download."""
    root = _executor_job_root(outputs_root, job_id)
    raw = str(relative_path or "").replace("\\", "/")
    posix = PurePosixPath(raw)
    if posix.is_absolute() or not posix.parts or ".." in posix.parts:
        raise ValueError("Artifact path must be relative and must not traverse directories.")
    if any(any(ch in part for ch in "\x00\r\n/\\:") for part in posix.parts):
        raise ValueError("Artifact path contains an unsafe segment.")
    candidate = root.joinpath(*posix.parts)
    target = candidate.resolve()
    target.relative_to(root)
    if target != candidate:
        raise ValueError("Artifact paths must not redirect to another location.")
    if not target.is_file():
        raise FileNotFoundError(relative_path)
    return target


def collect_executor_artifacts(outputs_root: Path, job_id: str) -> list[ExecutorArtifact]:
    root = _executor_job_root(outputs_root, job_id)
    if not root.exists():
        return []
    artifacts = []
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        try:
            target = resolve_executor_artifact(outputs_root, job_id, relative)
            size = target.stat().st_size
        except (ValueError, OSError, RuntimeError):
            # A symlink, vanished file or invalid output is not an admitted artifact.
            continue
        artifacts.append(ExecutorArtifact(target.name, relative, size, f"/api/executor/artifacts/{job_id}/{relative}"))
        if len(artifacts) >= 500:
            break
    return artifacts
