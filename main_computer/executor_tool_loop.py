from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import re
from typing import Any, Sequence

from main_computer.executor_backend import ExecutorBackend
from main_computer.executor_models import ExecutorRequest, ExecutorResult, normalize_executor_input_ids
from main_computer.ai.context import clip_text
from main_computer.ai_control import ai_control_prompt_text
from main_computer.models import ChatMessage
from main_computer.providers import LLMProvider


EXECUTOR_TOOL_LOOP_SYSTEM_PROMPT = """You are Main Computer's Linux execution planner.

You may ask the backend for exactly one Linux/Python execution step at a time by returning one JSON object.
Do not claim that a command was executed until the backend returns command_output.

When you need execution, return JSON only:
{
  "action": "execute_shell",
  "description": "short reason for the operator log",
  "command": "python - <<'PY'\nprint('hello')\nPY",
  "cwd": "/workspace",
  "timeout_s": 30,
  "network": false,
  "input_ids": []
}

Rules:
- Use only operator-selected /inputs/<upload_id>/payload.bin files.
- Request only input_ids from the operator-selected list. Omit input_ids to use that list.
- Write downloadable outputs under /outputs.
- Use network=false unless the operator explicitly asked for network access.
- Keep commands focused and inspect before transforming.
- After command_output is provided, either ask for the next execute_shell step or return a final answer.

For safe, deterministic computation, you may request the existing MCEL Calculator core (not shell execution):
{"action":"calculator.evaluate","expression":"3 m + 40 cm"}
This read-only action requires no shell approval. Use calculator_result as the authoritative
answer; do not invent results or claim that a rejected evaluation succeeded.

When finished, return JSON only:
{
  "action": "final",
  "content": "final answer for the user, including artifact download URLs when relevant"
}
"""


TOOL_RESULT_OUTPUT_LIMIT = 12_000
VALID_TOOL_ACTIONS = {"execute_shell", "docker_exec", "final", "calculator.evaluate"}


@dataclass(frozen=True)
class ExecutorToolLoopConfig:
    max_steps: int = 4
    max_timeout_s: float = 120.0
    auto_run: bool = False
    allow_network: bool = False


@dataclass(frozen=True)
class ExecutorToolLoopStep:
    index: int
    kind: str
    content: str = ""
    tool_request: dict[str, Any] | None = None
    executor_result: dict[str, Any] | None = None
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ExecutorToolLoopResult:
    ok: bool
    status: str
    provider: str
    model: str
    final_content: str
    steps: list[ExecutorToolLoopStep] = field(default_factory=list)
    needs_approval: bool = False
    tool_request: dict[str, Any] | None = None
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "status": self.status,
            "provider": self.provider,
            "model": self.model,
            "final_content": self.final_content,
            "steps": [step.as_dict() for step in self.steps],
            "needs_approval": self.needs_approval,
            "tool_request": self.tool_request,
            "error": self.error,
        }


def run_executor_tool_loop(
    *,
    provider: LLMProvider,
    prompt: str,
    context_text: str,
    executor_backend: ExecutorBackend | None = None,
    docker_executor: ExecutorBackend | None = None,
    config: ExecutorToolLoopConfig,
    upload_ids: Sequence[str] | None = None,
) -> ExecutorToolLoopResult:
    """Run a bounded model/tool loop against the configured executor backend.

    This is intentionally explicit and conservative. If ``config.auto_run`` is
    false, the first execute_shell request is returned for operator approval
    instead of being executed.

    ``docker_executor`` remains as a backward-compatible keyword while callers
    migrate to the neutral ``executor_backend`` name.
    """

    active_executor = executor_backend or docker_executor
    if active_executor is None:
        raise ValueError("executor_backend is required.")

    prompt_text = str(prompt or "").strip()
    if not prompt_text:
        raise ValueError("Prompt is required.")

    uploads = normalize_executor_input_ids(upload_ids)
    upload_context = _upload_context_text(uploads)

    messages: list[ChatMessage] = [
        ChatMessage(role="system", content=ai_control_prompt_text("executor_tool_loop.system", EXECUTOR_TOOL_LOOP_SYSTEM_PROMPT)),
        ChatMessage(role="system", content=context_text),
        ChatMessage(
            role="user",
            content="\n\n".join(
                part
                for part in [
                    f"User request:\n{prompt_text}",
                    upload_context,
                    "Return exactly one execute_shell, calculator.evaluate, or final JSON object.",
                ]
                if part
            ),
        ),
    ]
    steps: list[ExecutorToolLoopStep] = []
    provider_name = getattr(provider, "name", "unknown")
    model_name = getattr(provider, "model", "unknown")

    max_steps = max(1, int(config.max_steps))
    for index in range(1, max_steps + 1):
        try:
            response = provider.chat(messages)
        except Exception as exc:
            # A failed model call is terminal. Never retry an earlier side effect.
            error = f"Provider call failed: {type(exc).__name__}"
            return ExecutorToolLoopResult(False, "provider_error", provider_name, model_name, "",
                [*steps, ExecutorToolLoopStep(index=index, kind="error", error=error)], error=error)
        provider_name = response.provider
        model_name = response.model
        model_content = response.content
        steps.append(ExecutorToolLoopStep(index=index, kind="model", content=model_content))

        try:
            tool_request = extract_executor_tool_request(model_content)
        except ValueError as exc:
            return ExecutorToolLoopResult(
                ok=False,
                status="invalid_tool_request",
                provider=provider_name,
                model=model_name,
                final_content=model_content,
                steps=[*steps, ExecutorToolLoopStep(index=index, kind="error", error=str(exc))],
                error=str(exc),
            )

        if tool_request is None:
            return ExecutorToolLoopResult(
                ok=True,
                status="complete",
                provider=provider_name,
                model=model_name,
                final_content=model_content,
                steps=steps,
            )

        action = str(tool_request.get("action") or "").strip()
        if action == "final":
            content = str(tool_request.get("content") or tool_request.get("final") or "").strip()
            return ExecutorToolLoopResult(
                ok=True,
                status="complete",
                provider=provider_name,
                model=model_name,
                final_content=content or model_content,
                steps=steps,
            )

        if action == "calculator.evaluate":
            from main_computer.mcel_calculator_ai_tool import (
                CalculatorAiToolError, execute_calculator_ai_tool,
            )
            try:
                receipt = execute_calculator_ai_tool(tool_request)
            except CalculatorAiToolError as exc:
                return ExecutorToolLoopResult(
                    ok=False, status="invalid_tool_request", provider=provider_name,
                    model=model_name, final_content="",
                    steps=[*steps, ExecutorToolLoopStep(index=index, kind="error",
                        tool_request=tool_request, error=str(exc))],
                    tool_request=tool_request, error=str(exc),
                )
            steps.append(ExecutorToolLoopStep(
                index=index, kind="calculator_result", tool_request=tool_request,
                executor_result=receipt,
            ))
            messages.append(ChatMessage(role="assistant", content=model_content))
            messages.append(ChatMessage(
                role="user", content="calculator_result:\n" + json.dumps(receipt, ensure_ascii=False)
                + "\nReport the Calculator result exactly; do not recalculate it.",
            ))
            continue

        try:
            executor_request = ExecutorRequest.from_mapping(
                _executor_request_mapping(tool_request, uploads),
                max_timeout_s=config.max_timeout_s,
            )
        except ValueError as exc:
            return ExecutorToolLoopResult(
                ok=False,
                status="invalid_executor_request",
                provider=provider_name,
                model=model_name,
                final_content="",
                steps=[*steps, ExecutorToolLoopStep(index=index, kind="error", tool_request=tool_request, error=str(exc))],
                tool_request=tool_request,
                error=str(exc),
            )

        if executor_request.network and not config.allow_network:
            return ExecutorToolLoopResult(
                ok=False,
                status="blocked",
                provider=provider_name,
                model=model_name,
                final_content="",
                steps=[*steps, ExecutorToolLoopStep(index=index, kind="blocked", tool_request=executor_request.as_dict(), error="Network execution is disabled.")],
                needs_approval=False,
                tool_request=executor_request.as_dict(),
                error="Network execution is disabled for executor AI tool loops.",
            )

        if getattr(active_executor, "backend_name", "") == "wsl":
            # The current WSL transport explicitly lacks Docker-equivalent isolation
            # and rewires shared paths. Manual/operator execution remains available.
            error = "WSL does not provide the isolation required for model-directed execution."
            return ExecutorToolLoopResult(False, "blocked", provider_name, model_name, "",
                [*steps, ExecutorToolLoopStep(index=index, kind="blocked", tool_request=executor_request.as_dict(), error=error)],
                tool_request=executor_request.as_dict(), error=error)

        if not config.auto_run:
            return ExecutorToolLoopResult(
                ok=True,
                status="tool_requested",
                provider=provider_name,
                model=model_name,
                final_content="",
                steps=[*steps, ExecutorToolLoopStep(index=index, kind="tool_request", tool_request=executor_request.as_dict())],
                needs_approval=True,
                tool_request=executor_request.as_dict(),
            )

        try:
            executor_result = active_executor.run(executor_request)
        except Exception as exc:
            # The transport may have performed effects before raising. Preserve the
            # request and previous receipts, do not pretend completion or retry.
            error = f"Executor outcome unconfirmed: {type(exc).__name__}"
            return ExecutorToolLoopResult(False, "executor_error", provider_name, model_name, "",
                [*steps, ExecutorToolLoopStep(index=index, kind="error", tool_request=executor_request.as_dict(), error=error)],
                tool_request=executor_request.as_dict(), error=error)
        result_payload = _executor_result_for_model(executor_result)
        steps.append(
            ExecutorToolLoopStep(
                index=index,
                kind="command_output",
                tool_request=executor_request.as_dict(),
                executor_result=result_payload,
                error=executor_result.error,
            )
        )
        if executor_result.timed_out or executor_result.exit_code is None:
            error = "Executor timed out or did not return a confirmed exit code; automatic continuation refused."
            return ExecutorToolLoopResult(False, "executor_error", provider_name, model_name, "", steps,
                tool_request=executor_request.as_dict(), error=error)
        messages.append(ChatMessage(role="assistant", content=model_content))
        messages.append(
            ChatMessage(
                role="user",
                content="command_output:\n" + json.dumps(result_payload, indent=2, ensure_ascii=False),
            )
        )

    return ExecutorToolLoopResult(
        ok=False,
        status="max_steps",
        provider=provider_name,
        model=model_name,
        final_content="",
        steps=steps,
        error=f"Executor tool loop stopped after {max_steps} steps.",
    )


def extract_executor_tool_request(content: str) -> dict[str, Any] | None:
    """Extract one executor tool request from model text.

    Supports raw JSON and fenced JSON blocks. Returns None when the model sent
    ordinary final text with no structured tool request.
    """

    text = str(content or "").strip()
    if not text:
        return None

    # Never execute an object extracted from inside a rejected enclosing object.
    # Accept one complete object (raw, fenced or surrounded by prose), not a batch.
    decoder = json.JSONDecoder(object_pairs_hook=_unique_json_object, parse_constant=_reject_json_constant)
    objects = []
    offset = 0
    while offset < len(text):
        match = re.search(r"[\[{]", text[offset:])
        if match is None:
            break
        start = offset + match.start()
        try:
            data, end = decoder.raw_decode(text[start:])
        except (ValueError, RecursionError) as exc:
            if _looks_like_tool_json(text):
                raise ValueError("Model returned malformed executor tool JSON.") from exc
            return None
        objects.append(data)
        offset = start + end
    if not _looks_like_tool_json(text) and not any(isinstance(obj, dict) and ("action" in obj or "tool" in obj) for obj in objects):
        return None
    if len(objects) != 1 or not isinstance(objects[0], dict):
        raise ValueError("Expected exactly one top-level executor tool object.")
    data = objects[0]
    action = data.get("action", data.get("tool"))
    if not isinstance(action, str) or action not in VALID_TOOL_ACTIONS:
        raise ValueError("Unsupported executor tool action.")
    if "action" in data and "tool" in data and data["action"] != data["tool"]:
        raise ValueError("Conflicting executor tool action aliases.")
    if "tool" in data:
        data = dict(data)
        data.pop("tool")
        data["action"] = action
    if action == "final" and (set(data) - {"action", "content", "final"} or
                             any(not isinstance(data[k], str) for k in ("content", "final") if k in data)):
        raise ValueError("Invalid final response arguments.")
    return data


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> Any:
    raise ValueError(f"Non-finite JSON value: {value}")


def _looks_like_tool_json(text: str) -> bool:
    lowered = text.lower()
    return any(f'"{key}"' in lowered for key in ("action", "tool")) or any(action in lowered for action in ("execute_shell", "docker_exec", "calculator.evaluate"))


def _executor_request_mapping(tool_request: dict[str, Any], upload_ids: list[str]) -> dict[str, Any]:
    mapping = dict(tool_request)
    mapping.pop("action", None)
    allowed = {"command", "cwd", "timeout_s", "network", "description", "input_ids", "inputs", "artifact_globs", "env"}
    if set(mapping) - allowed:
        raise ValueError("Unsupported model-directed executor arguments.")
    if not isinstance(mapping.get("command"), str):
        raise ValueError("Executor command must be a string.")
    if "input_ids" in mapping and "inputs" in mapping:
        raise ValueError("Specify only one input id field.")
    if "network" in mapping and not isinstance(mapping["network"], bool):
        raise ValueError("Model network argument must be a JSON boolean.")
    selected = normalize_executor_input_ids(mapping.get("input_ids", mapping.get("inputs", upload_ids)))
    if not set(selected).issubset(upload_ids):
        raise ValueError("Model requested an upload outside the operator-selected inputs.")
    mapping.pop("inputs", None)
    mapping["input_ids"] = selected
    return mapping


def _executor_result_for_model(result: ExecutorResult) -> dict[str, Any]:
    payload = result.as_dict()
    payload["stdout"] = _truncate(payload.get("stdout", ""), TOOL_RESULT_OUTPUT_LIMIT)
    payload["stderr"] = _truncate(payload.get("stderr", ""), TOOL_RESULT_OUTPUT_LIMIT)
    if payload.get("artifacts"):
        payload["artifact_download_urls"] = [
            artifact.get("download_url")
            for artifact in payload["artifacts"]
            if isinstance(artifact, dict) and artifact.get("download_url")
        ]
    return payload


def _upload_context_text(upload_ids: list[str]) -> str:
    if not upload_ids:
        return ""
    lines = ["Uploaded files available to executor:"]
    for upload_id in upload_ids:
        lines.append(f"- {upload_id}: /inputs/{upload_id}/payload.bin")
    return "\n".join(lines)


def _truncate(value: Any, limit: int) -> str:
    return clip_text(str(value or ""), limit, suffix=f"\n[truncated after {limit} characters]")[0]
