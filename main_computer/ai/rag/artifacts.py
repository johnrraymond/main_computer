"""Shared RAG evidence, file replacement and Docker verification primitives."""
from __future__ import annotations

from main_computer.ai.context import clip_text

from dataclasses import asdict, dataclass
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
from typing import Any, Sequence

from main_computer.container_runtime import resolve_container_runtime
from main_computer.docker_executor import default_docker_instance_pool


DEFAULT_DOCKER_IMAGE = "python:3.12-slim"


DEFAULT_VERIFY_COMMAND = "echo > /dev/null"


@dataclass(frozen=True)
class DockerCommandResult:
    """Result from a repo-mounted Docker verification command."""

    ok: bool
    label: str
    command: list[str]
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_think(value: Any) -> bool | str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    text = str(value).strip()
    if not text:
        return None
    lowered = text.lower()
    if lowered in {"1", "true", "yes", "on"}:
        return True
    if lowered in {"0", "false", "no", "off"}:
        return False
    return text


def normalize_ollama_base_url(base_url: str) -> str:
    """Normalize a user-supplied Ollama URL to the server root."""

    url = str(base_url or "").strip().rstrip("/")
    for suffix in ("/api/chat", "/api/generate", "/api/tags"):
        if url.endswith(suffix):
            return url[: -len(suffix)]
    return url


def extract_json_object(text: str) -> dict[str, Any]:
    """Extract the first JSON object from a model response."""

    raw = str(text or "").strip()
    if not raw:
        raise ValueError("AI response was empty.")

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        parsed = None
    if isinstance(parsed, dict):
        return parsed

    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        try:
            parsed = json.loads(fenced.group(1))
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict):
            return parsed

    start = raw.find("{")
    if start < 0:
        raise ValueError("AI response did not contain a JSON object.")

    depth = 0
    in_string = False
    escape = False
    for index in range(start, len(raw)):
        char = raw[index]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                parsed = json.loads(raw[start : index + 1])
                if not isinstance(parsed, dict):
                    raise ValueError("AI JSON payload was not an object.")
                return parsed

    raise ValueError("AI response contained an unterminated JSON object.")


def _preview(value: Any, *, limit: int = 500) -> str:
    text = str(value or "").strip().replace("\r\n", "\n").replace("\r", "\n")
    text = " ".join(part for part in text.split())
    if len(text) > limit:
        return text[: max(0, limit - 1)].rstrip() + "…"
    return text


def _record(
    activity_bus: Any | None,
    *,
    run_id: str,
    title: str,
    message: str = "",
    source: str = "rag-assisted-thinking",
    kind: str = "ai",
    status: str = "",
    severity: str = "info",
    tags: Sequence[str] = ("rag", "thinking", "local-ai"),
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if activity_bus is None:
        return {}
    payload = dict(data or {})
    payload.setdefault("run_id", run_id)
    return activity_bus.record(
        source=source,
        kind=kind,
        time_model="parallel",
        severity=severity,
        title=title,
        message=message,
        status=status,
        tags=list(tags),
        data=payload,
        fault=severity in {"warn", "error"},
    )


def _safe_relative_path(rel_path: str) -> str:
    raw = str(rel_path or "").replace("\\", "/").strip()
    while raw.startswith("./"):
        raw = raw[2:]
    if not raw:
        raise ValueError("Empty repository-relative path.")
    pure = PurePosixPath(raw)
    if pure.is_absolute() or ".." in pure.parts or any(":" in part for part in pure.parts):
        raise ValueError(f"Unsafe repository-relative path: {rel_path!r}")
    return str(pure)


def _safe_repo_target(repo_dir: Path, rel_path: str) -> Path:
    safe = _safe_relative_path(rel_path)
    target = (repo_dir / safe).resolve()
    repo_resolved = repo_dir.resolve()
    try:
        target.relative_to(repo_resolved)
    except ValueError as exc:
        raise ValueError(f"Path escapes repository root: {rel_path!r}") from exc
    return target


def _normalize_allowed_paths(paths: Sequence[str] | None) -> set[str]:
    allowed: set[str] = set()
    for path in paths or []:
        allowed.add(_safe_relative_path(path))
    return allowed


def read_retrieved_context(
    *,
    repo_dir: Path | str,
    paths: Sequence[str],
    max_files: int = 16,
    max_file_chars: int = 16_000,
    max_total_chars: int = 80_000,
) -> list[dict[str, Any]]:
    repo_path = Path(repo_dir).resolve()
    context: list[dict[str, Any]] = []
    used_chars = 0

    for raw_path in paths:
        if len(context) >= max_files or used_chars >= max_total_chars:
            break
        try:
            safe = _safe_relative_path(raw_path)
            path = _safe_repo_target(repo_path, safe)
        except ValueError:
            continue
        if not path.is_file():
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue

        budget = max(0, min(max_file_chars, max_total_chars - used_chars))
        content, truncated = clip_text(content, budget)
        if not content:
            continue

        context.append({"path": safe, "content": content, "chars": len(content), "truncated": truncated})
        used_chars += len(content)

    return context


def run_docker_verification(
    *,
    repo_dir: Path | str,
    run_id: str,
    activity_bus: Any | None = None,
    image: str = DEFAULT_DOCKER_IMAGE,
    command: str = DEFAULT_VERIFY_COMMAND,
    label: str = "verify",
    timeout_s: float = 180.0,
    allow_network: bool = False,
) -> DockerCommandResult:
    """Run a repo-mounted Docker verification command."""

    repo_path = Path(repo_dir).resolve()
    if not repo_path.exists() or not repo_path.is_dir():
        raise ValueError(f"repo_dir does not exist or is not a directory: {repo_path}")

    command_text = str(command or "").strip()
    if not command_text:
        raise ValueError("docker verification command is required")

    runtime = resolve_container_runtime(cwd=repo_path, probe=False)
    docker_command = runtime.container_args("run", "--rm")
    if not allow_network:
        docker_command.extend(["--network", "none"])
    docker_command.extend(["-v", f"{str(repo_path)}:/workspace", "-w", "/workspace", str(image or DEFAULT_DOCKER_IMAGE), "sh", "-lc", command_text])

    pool = default_docker_instance_pool()
    try:
        lease = pool.request(
            run_id=run_id,
            image=str(image or DEFAULT_DOCKER_IMAGE),
            command_preview=command_text,
            label=label,
            activity_bus=activity_bus,
        )
    except Exception as exc:
        _record(
            activity_bus,
            run_id=run_id,
            title=f"Docker verification failed to acquire pool slot: {label}",
            message=_preview(exc),
            source="executor",
            kind="subprocess",
            status="failed",
            severity="warn",
            tags=["rag", "thinking", "docker", "executor", "subprocess", "pool"],
            data={
                "phase": label,
                "image": image,
                "command_preview": command_text,
                "network": bool(allow_network),
                "error": _preview(exc),
                "rag_type": "docker_executor",
            },
        )
        return DockerCommandResult(
            ok=False,
            label=label,
            command=docker_command,
            returncode=125,
            stdout="",
            stderr=str(exc),
            error=str(exc),
        )

    result: DockerCommandResult | None = None
    try:
        _record(
            activity_bus,
            run_id=run_id,
            title=f"Docker verification started: {label}",
            message=_preview(command_text),
            source="executor",
            kind="subprocess",
            status="running",
            tags=["rag", "thinking", "docker", "executor", "subprocess"],
            data={
                "phase": label,
                "image": image,
                "command_preview": command_text,
                "network": bool(allow_network),
                "docker_pool_lease": lease.as_dict(),
                "lease_id": lease.lease_id,
                "slot": lease.slot,
                "running_text": f"docker slot {lease.slot} running {label}: {command_text}",
                "rag_type": "docker_executor",
            },
        )

        try:
            completed = subprocess.run(
                docker_command,
                cwd=str(repo_path),
                text=True,
                capture_output=True,
                timeout=max(1.0, float(timeout_s)),
            )
            result = DockerCommandResult(
                ok=completed.returncode == 0,
                label=label,
                command=docker_command,
                returncode=int(completed.returncode),
                stdout=completed.stdout,
                stderr=completed.stderr,
            )
        except FileNotFoundError as exc:
            result = DockerCommandResult(
                ok=False,
                label=label,
                command=docker_command,
                returncode=127,
                stdout="",
                stderr="Container runtime executable was not found on PATH.",
                error=str(exc),
            )
        except subprocess.TimeoutExpired as exc:
            result = DockerCommandResult(
                ok=False,
                label=label,
                command=docker_command,
                returncode=124,
                stdout=exc.stdout or "",
                stderr=exc.stderr or f"Docker verification timed out after {timeout_s}s.",
                timed_out=True,
                error="timeout",
            )

        _record(
            activity_bus,
            run_id=run_id,
            title=f"Docker verification {'completed' if result.ok else 'failed'}: {label}",
            message=f"returncode={result.returncode}",
            source="executor",
            kind="subprocess",
            status="completed" if result.ok else "failed",
            severity="info" if result.ok else "warn",
            tags=["rag", "thinking", "docker", "executor", "subprocess"],
            data={
                "phase": label,
                "returncode": result.returncode,
                "stdout_preview": result.stdout[-2000:],
                "stderr_preview": result.stderr[-2000:],
                "timed_out": result.timed_out,
                "docker_pool_lease": lease.as_dict(),
                "lease_id": lease.lease_id,
                "slot": lease.slot,
                "ran_text": f"docker slot {lease.slot} finished {label} with returncode={result.returncode}",
                "rag_type": "docker_executor",
            },
        )
        return result
    finally:
        pool.release(
            lease,
            activity_bus=activity_bus,
            status="completed" if result and result.ok else "failed",
            returncode=result.returncode if result else None,
            error=result.error if result else None,
        )


def apply_replacement_files(
    *,
    repo_dir: Path | str,
    payload: dict[str, Any],
    allowed_write_paths: Sequence[str],
    run_id: str = "",
    activity_bus: Any | None = None,
) -> list[str]:
    """Apply complete replacement files from an AI payload with path allow-listing."""

    repo_path = Path(repo_dir).resolve()
    allowed = _normalize_allowed_paths(allowed_write_paths)
    if not allowed:
        raise ValueError("allowed_write_paths is required before replacement files can be applied")

    files = payload.get("files")
    if not isinstance(files, list):
        return []

    written: list[str] = []
    for item in files:
        if not isinstance(item, dict):
            raise ValueError("replacement file entry must be an object")
        rel_path = _safe_relative_path(str(item.get("path") or ""))
        if rel_path not in allowed:
            raise ValueError(f"replacement path is not allowed: {rel_path}")
        content = item.get("content")
        if not isinstance(content, str) or not content:
            raise ValueError(f"replacement content is empty for {rel_path}")
        target = _safe_repo_target(repo_path, rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        written.append(rel_path)

    if written:
        _record(
            activity_bus,
            run_id=run_id,
            title="RAG-assisted thinking replacement files applied",
            message=f"Wrote {len(written)} replacement file(s).",
            status="completed",
            tags=["rag", "thinking", "local-ai", "repair", "file-write"],
            data={"written_paths": written},
        )
    return written


