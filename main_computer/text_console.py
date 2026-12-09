from __future__ import annotations

from main_computer.ai.context import assemble_messages, clip_text

from dataclasses import asdict, dataclass, replace
from pathlib import Path
import hashlib
import json
import re
from typing import Any

from main_computer.ai_control import ai_control_prompt_text
from main_computer.config import MainComputerConfig
from main_computer.models import ChatMessage, ChatResponse
from main_computer.router import MainComputer, SYSTEM_PROMPT as ROUTER_SYSTEM_PROMPT


TEXT_CONSOLE_AI_SYSTEM_PROMPT = """You are writing into the Main Computer text console.

The text console is rooted at the current local working directory supplied in
the deterministic context pack. Use that context as the local project ground
truth. A requested action is not evidence that it occurred. Use the available preview affordance when appropriate, preserve verified partial results, and do not claim access or completion beyond the supplied context. For a text transformation, preserve all properties outside the requested change.

The text console supports preview-only local computer mount requests.

A preview-only computer mount request is not execution. When the user explicitly
asks for a computer mount, Terminal mount, Terminal request, or asks you to
request Terminal to run/list/check something, respond with normal assistant
text when useful and include a fenced block tagged exactly as computer.

Inside a computer fence, write one or more exact /act lines only. A single /act
line is one preview mount request. Multiple /act lines in one computer fence are
a sequential plan request.

Use terminal commands that are reviewable. Do not claim that any command,
snippet, mount request, or Terminal action was executed unless the user actually
ran it and provided the result.

Do not say the Terminal or computer-mount interface is unavailable merely
because execution is preview-only. The correct behavior is to request the
preview mount with a computer fence.
"""


THREAD_TERMINAL_RESULT_CONTEXT_PROMPT = """The following messages are persisted text-console thread context from earlier turns.
They are provided as separate chat messages, not pasted into the current user
prompt. Treat Terminal result context as evidence of what the user executed, but
do not re-execute historic mounts. Continue the conversation from the final user
message.
"""


CLOB_GROUNDED_ANSWER_PROMPT = """You are the Main Computer text-console clob-grounded answerer.

Answer the current user from the side-loaded clob lookup evidence supplied in
this request. The evidence was retrieved at runtime from large Terminal output
or another saved text-console clob; the full clob payload is intentionally not
available in the prompt.

Rules:
- Use only the supplied grounding_evidence lines as runtime evidence.
- Treat evidence_id and clob_id values as internal proof labels only.
- Do not print evidence_id values, clob_id values, or clob-evidence-* labels in
  the user-facing answer.
- Ground the answer by quoting exact retrieved text or by naming the relevant
  file/path/line content in normal user-facing language. Preserve qualifiers,
  attribution, chronology, and relationships; do not infer facts merely because
  the evidence contains related words. Distinguish established partial results
  from conclusions that require more evidence.
- Keep the answer concise.
- Do not request Terminal actions, repo edits, or computer mounts in this path.
- If the evidence is insufficient, say that the clob lookup evidence is
  insufficient and quote the closest retrieved text, not internal IDs.
"""


_PUBLIC_CLOB_EVIDENCE_PARENS_RE = re.compile(
    r"\s*\(\s*(?:evidence[_\s-]*id|clob[_\s-]*id)\s*=\s*"
    r"(?:clob-evidence-\d{3,}|clob-[A-Za-z0-9][A-Za-z0-9_.-]{8,})\s*\)",
    re.IGNORECASE,
)
_PUBLIC_CLOB_EVIDENCE_ASSIGNMENT_RE = re.compile(
    r"\b(?:evidence[_\s-]*id|evidence)\s*[:=]\s*clob-evidence-\d{3,}\b\s*[:;,.-]?\s*",
    re.IGNORECASE,
)
_PUBLIC_CLOB_EVIDENCE_TOKEN_RE = re.compile(
    r"\bclob-evidence-\d{3,}\b\s*[:;,.-]?\s*",
    re.IGNORECASE,
)
_PUBLIC_CLOB_ID_ASSIGNMENT_RE = re.compile(
    r"\bclob[_\s-]*id\s*[:=]\s*clob-[A-Za-z0-9][A-Za-z0-9_.-]{8,}\b\s*[:;,.-]?\s*",
    re.IGNORECASE,
)
_PUBLIC_CLOB_ID_TOKEN_RE = re.compile(
    r"\bclob-[A-Za-z0-9][A-Za-z0-9_.-]{8,}\b\s*[:;,.-]?\s*",
    re.IGNORECASE,
)


def sanitize_text_console_clob_public_answer(content: str) -> str:
    """Remove internal clob proof labels from user-facing answers.

    The model is still allowed to see evidence_id values in the hidden prompt so
    tests and server metadata can verify runtime grounding.  Those labels are
    implementation details, though, and should not be displayed to users as
    citations.
    """

    public = str(content or "")
    if not public:
        return public
    public = _PUBLIC_CLOB_EVIDENCE_PARENS_RE.sub("", public)
    public = _PUBLIC_CLOB_EVIDENCE_ASSIGNMENT_RE.sub("", public)
    public = _PUBLIC_CLOB_EVIDENCE_TOKEN_RE.sub("", public)
    public = _PUBLIC_CLOB_ID_ASSIGNMENT_RE.sub("", public)
    public = _PUBLIC_CLOB_ID_TOKEN_RE.sub("", public)
    public = re.sub(r"[ \t]+\n", "\n", public)
    public = re.sub(r"\n{3,}", "\n\n", public)
    public = re.sub(r"[ \t]{2,}", " ", public)
    public = re.sub(r"\s+([,.;:])", r"\1", public)
    public = re.sub(r"\b(in|from|via)\s*:\s*", r"\1 ", public, flags=re.IGNORECASE)
    public = re.sub(r"\(\s*\)", "", public)
    return public.strip()


@dataclass(frozen=True)
class TextConsoleConfig:
    """Runtime context owner for the text console.

    MainComputerConfig remains a legacy/global config. Text-console context is
    rooted by current_directory/context_root/working_directory instead of by the
    legacy MAIN_COMPUTER_WORKSPACE default.
    """

    current_directory: Path
    context_root: Path
    working_directory: Path
    provider: str
    model: str
    ollama_base_url: str
    ollama_timeout_s: float
    ollama_think: bool | str | None = None

    @classmethod
    def from_current_directory(
        cls,
        current_directory: str | Path,
        *,
        provider: str,
        model: str,
        base_url: str,
        timeout: float,
        think: bool | str | None = None,
    ) -> "TextConsoleConfig":
        current = Path(current_directory).resolve()
        return cls(
            current_directory=current,
            context_root=current,
            working_directory=current,
            provider=str(provider or "ollama"),
            model=str(model or "gemma4:26b-a4b-it-q4_K_M"),
            ollama_base_url=str(base_url or "http://127.0.0.1:11434"),
            ollama_timeout_s=float(timeout or 600.0),
            ollama_think=think,
        )

    @classmethod
    def from_repo_root(
        cls,
        *,
        provider: str = "ollama",
        model: str = "gemma4:26b-a4b-it-q4_K_M",
        base_url: str = "http://127.0.0.1:11434",
        timeout: float = 600.0,
        think: bool | str | None = None,
    ) -> "TextConsoleConfig":
        return cls.from_current_directory(
            Path.cwd(),
            provider=provider,
            model=model,
            base_url=base_url,
            timeout=timeout,
            think=think,
        )

    @classmethod
    def from_payload(
        cls,
        payload: dict[str, Any] | None,
        *,
        fallback_current_directory: str | Path,
        base_config: MainComputerConfig | None = None,
    ) -> "TextConsoleConfig":
        data = payload if isinstance(payload, dict) else {}
        fallback = Path(fallback_current_directory).resolve()
        current = Path(str(data.get("current_directory") or fallback)).resolve()
        context_root = Path(str(data.get("context_root") or current)).resolve()
        working_directory = Path(str(data.get("working_directory") or current)).resolve()
        return cls(
            current_directory=current,
            context_root=context_root,
            working_directory=working_directory,
            provider=str(data.get("provider") or getattr(base_config, "provider", "ollama")),
            model=str(data.get("model") or getattr(base_config, "model", "gemma4:26b-a4b-it-q4_K_M")),
            ollama_base_url=str(
                data.get("ollama_base_url")
                or getattr(base_config, "ollama_base_url", "http://127.0.0.1:11434")
            ),
            ollama_timeout_s=float(
                data.get("ollama_timeout_s")
                or getattr(base_config, "ollama_timeout_s", 600.0)
                or 600.0
            ),
            ollama_think=data.get("ollama_think", getattr(base_config, "ollama_think", None)),
        )

    def to_payload(self) -> dict[str, Any]:
        return {
            "current_directory": str(self.current_directory),
            "context_root": str(self.context_root),
            "working_directory": str(self.working_directory),
            "provider": self.provider,
            "model": self.model,
            "ollama_base_url": self.ollama_base_url,
            "ollama_timeout_s": self.ollama_timeout_s,
            "ollama_think": self.ollama_think,
        }

    def validate_repo_root(self) -> list[str]:
        failures: list[str] = []
        if not self.current_directory.exists():
            failures.append(f"current_directory does not exist: {self.current_directory}")
        if not self.context_root.exists():
            failures.append(f"context_root does not exist: {self.context_root}")
        if not self.working_directory.exists():
            failures.append(f"working_directory does not exist: {self.working_directory}")
        if self.current_directory != self.context_root:
            failures.append(
                "current_directory and context_root differ; this smoke/adoption phase assumes the text console "
                f"is run from repo root: current_directory={self.current_directory}, context_root={self.context_root}"
            )
        if self.working_directory != self.context_root:
            failures.append(
                "working_directory and context_root differ; this smoke/adoption phase assumes one repo-root working "
                f"directory: working_directory={self.working_directory}, context_root={self.context_root}"
            )
        if self.context_root.name.lower() == "dsl":
            failures.append(f"context_root is the legacy dsl fallback: {self.context_root}")
        return failures

    def to_legacy_main_computer_config(
        self,
        config_type: type[MainComputerConfig] = MainComputerConfig,
        *,
        base_config: MainComputerConfig | None = None,
    ) -> MainComputerConfig:
        if base_config is not None:
            return replace(
                base_config,
                workspace=self.context_root,
                provider=self.provider,
                model=self.model,
                ollama_base_url=self.ollama_base_url,
                ollama_timeout_s=self.ollama_timeout_s,
                ollama_think=self.ollama_think,
            )
        return config_type(
            workspace=self.context_root,
            provider=self.provider,
            model=self.model,
            ollama_base_url=self.ollama_base_url,
            ollama_timeout_s=self.ollama_timeout_s,
            ollama_think=self.ollama_think,
        )


@dataclass(frozen=True)
class TextConsoleModelInput:
    text_console_config: TextConsoleConfig
    legacy_config: MainComputerConfig
    computer: MainComputer
    context_pack: Any
    web_search_context: dict[str, Any]
    web_search_text: str
    messages: list[ChatMessage]

    @property
    def input_chars(self) -> int:
        return sum(len(str(message.content or "")) for message in self.messages)

    @property
    def request_payload(self) -> dict[str, Any]:
        return text_console_request_payload(
            self.messages,
            model=self.text_console_config.model,
            think=self.text_console_config.ollama_think,
        )

    @property
    def request_sha256(self) -> str:
        return text_console_request_sha256(
            self.messages,
            model=self.text_console_config.model,
            think=self.text_console_config.ollama_think,
        )



@dataclass(frozen=True)
class TextConsoleTargetProfile:
    """Machine-readable contract for a text-console action target.

    The action spec can describe *when* to use a capability, but the target
    profile describes *what the selected runtime actually is*.  Keeping this
    machine-readable lets the prompt, parser, UI, and executor agree on the same
    target semantics instead of treating words like "Terminal" as loose prose.
    """

    target_id: str
    kind: str
    display_name: str
    os: str
    shell: str
    command_language: str
    cwd_default: str
    cwd_policy: str
    execution_policy: str
    endpoint_runner: str
    supports: tuple[str, ...]
    examples: tuple[tuple[str, str], ...]
    forbidden_examples: tuple[tuple[str, str], ...]

    def to_payload(self) -> dict[str, Any]:
        return {
            "id": self.target_id,
            "kind": self.kind,
            "display_name": self.display_name,
            "os": self.os,
            "shell": self.shell,
            "command_language": self.command_language,
            "cwd_default": self.cwd_default,
            "cwd_policy": self.cwd_policy,
            "execution_policy": self.execution_policy,
            "endpoint_runner": self.endpoint_runner,
            "supports": list(self.supports),
            "examples": {key: value for key, value in self.examples},
            "forbidden_examples": {key: value for key, value in self.forbidden_examples},
        }

    def prompt_text(self) -> str:
        return json.dumps(self.to_payload(), indent=2, ensure_ascii=False, sort_keys=True)


def default_terminal_target_profile() -> TextConsoleTargetProfile:
    return TextConsoleTargetProfile(
        target_id="repo-root-powershell-terminal",
        kind="terminal",
        display_name="Repo Terminal",
        os="windows",
        shell="powershell",
        command_language="PowerShell command line",
        cwd_default="repo-root",
        cwd_policy="repo-root-relative; repo-root maps to the local repository root",
        execution_policy="preview_requires_explicit_user_confirmation",
        endpoint_runner="applications_terminal_run",
        supports=("run", "run-in-active", "interrupt-active"),
        examples=(
            ("list_directory", "Get-ChildItem main_computer"),
            ("list_directory_recursive", "Get-ChildItem main_computer -Recurse"),
            ("run_tests", "python -m pytest"),
            ("git_status", "git status"),
            ("find_text_console_files", "Get-ChildItem main_computer -Recurse -Filter *text_console*"),
        ),
        forbidden_examples=(
            ("cmd_recursive_dir", "dir /s main_computer"),
            ("bash_recursive_ls", "ls -R main_computer"),
            ("absolute_windows_path", "Get-ChildItem C:\\Users\\Front\\Desktop\\matt\\main_computer"),
        ),
    )


def text_console_target_profiles() -> dict[str, TextConsoleTargetProfile]:
    terminal = default_terminal_target_profile()
    return {terminal.target_id: terminal}


def text_console_target_profile_catalog_prompt() -> str:
    return (
        "Available text-console action target profiles:\n\n"
        + json.dumps(
            [profile.to_payload() for profile in text_console_target_profiles().values()],
            indent=2,
            ensure_ascii=False,
            sort_keys=True,
        )
    )


def selected_target_profiles_prompt(selected_spec_ids: list[str]) -> str:
    selected = set(selected_spec_ids)
    profiles: list[TextConsoleTargetProfile] = []
    if "terminal" in selected:
        profiles.append(default_terminal_target_profile())
    if not profiles:
        return "No action target profiles were selected."
    return (
        "Selected text-console action target profiles. Use these machine-readable target contracts "
        "when forming structured action artifacts:\n\n"
        + json.dumps([profile.to_payload() for profile in profiles], indent=2, ensure_ascii=False, sort_keys=True)
    )



def text_console_request_payload(
    messages: list[ChatMessage],
    *,
    model: str,
    think: bool | str | None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": model,
        "messages": [{"role": item.role, "content": item.content} for item in messages],
        "stream": True,
    }
    if think is not None:
        payload["think"] = think
    return payload


def text_console_request_sha256(
    messages: list[ChatMessage],
    *,
    model: str,
    think: bool | str | None,
) -> str:
    payload = text_console_request_payload(messages, model=model, think=think)
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def text_console_request_bytes(
    messages: list[ChatMessage],
    *,
    model: str,
    think: bool | str | None,
) -> int:
    payload = text_console_request_payload(messages, model=model, think=think)
    return len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))


def _trim_thread_messages(
    messages: list[ChatMessage],
    *,
    max_messages: int,
    max_chars: int,
) -> list[ChatMessage]:
    """Keep the most recent separate thread messages within safe UI/API bounds."""

    kept_reversed: list[ChatMessage] = []
    total_chars = 0
    for message in reversed(messages):
        content = str(message.content or "")
        next_total = total_chars + len(content)
        if kept_reversed and (len(kept_reversed) >= max_messages or next_total > max_chars):
            break
        kept_reversed.append(message)
        total_chars = next_total
        if len(kept_reversed) >= max_messages or total_chars >= max_chars:
            break
    return list(reversed(kept_reversed))


def coerce_text_console_thread_messages(
    raw_messages: Any,
    *,
    current_prompt: str = "",
    max_messages: int = 18,
    max_chars: int = 14000,
) -> tuple[list[ChatMessage], list[str]]:
    """Normalize UI-supplied text-console thread state into chat messages.

    The UI sends prior turns as separate ChatMessage-shaped objects so the final
    Ollama /api/chat call behaves like a threaded conversation. This function is
    intentionally not a prompt-history packer: the latest user prompt is supplied
    separately and remains the final user message in the actual chat payload.
    """

    notes: list[str] = []
    if raw_messages is None:
        return [], notes
    if not isinstance(raw_messages, list):
        return [], ["thread_messages ignored because it is not a list"]

    out: list[ChatMessage] = []
    allowed_roles = {"system", "user", "assistant"}
    prompt_text = str(current_prompt or "")
    dropped_current_prompt = False

    for index, item in enumerate(raw_messages):
        if isinstance(item, ChatMessage):
            role = str(item.role or "")
            content = str(item.content or "")
        elif isinstance(item, dict):
            role = str(item.get("role") or "")
            content = str(item.get("content") or "")
        else:
            notes.append(f"thread message {index} ignored because it is not an object")
            continue

        if role == "terminal":
            role = "system"
            if "Terminal result from an explicitly executed text-console mount" not in content:
                content = "Terminal result from an explicitly executed text-console mount.\n" + content

        if role not in allowed_roles:
            notes.append(f"thread message {index} ignored because role {role!r} is unsupported")
            continue

        content = content.replace("\r\n", "\n").strip()
        if not content:
            continue

        if role == "user" and prompt_text and content == prompt_text:
            dropped_current_prompt = True
            continue

        out.append(ChatMessage(role=role, content=content))

    if dropped_current_prompt:
        notes.append("thread_messages contained the current prompt; dropped it so the final user message stays raw")

    trimmed = _trim_thread_messages(out, max_messages=max_messages, max_chars=max_chars)
    if len(trimmed) < len(out):
        notes.append(
            f"thread_messages trimmed from {len(out)} to {len(trimmed)} messages "
            f"within max_messages={max_messages} max_chars={max_chars}"
        )
    return trimmed, notes



ACTION_SPEC_DIR = Path("main_computer") / "action_specs"

REPO_EDIT_FENCE_RE = re.compile(
    r"```[ \t]*(?:repo-edit|repo_edit)[^\n]*\n(?P<body>.*?)\n?[ \t]*```",
    re.IGNORECASE | re.DOTALL,
)


STRUCTURED_FENCE_RE = re.compile(
    r"```[ \t]*(?P<language>computer|repo-edit|repo_edit)[^\n]*\n"
    r"(?P<body>.*?)\n?[ \t]*```",
    re.IGNORECASE | re.DOTALL,
)

TERMINAL_RUN_ACT_RE = re.compile(r"^/act\s+terminal\s+run\s+(?P<rest>.+?)\s*$", re.IGNORECASE)
TERMINAL_RUN_IN_ACTIVE_ACT_RE = re.compile(
    r"^/act\s+terminal\s+run-in\s+active\s+(?P<rest>.+?)\s*$",
    re.IGNORECASE,
)
TERMINAL_INTERRUPT_ACTIVE_ACT_RE = re.compile(r"^/act\s+terminal\s+interrupt\s+active\s*$", re.IGNORECASE)
TERMINAL_CWD_SUFFIX_RE = re.compile(
    r"\s+--cwd\s+(?P<cwd>\"[^\"\r\n]*\"|'[^'\r\n]*'|\S+)\s*$",
    re.IGNORECASE,
)
ABSOLUTE_WINDOWS_PATH_RE = re.compile(r"[A-Za-z]:\\|\\Users\\", re.IGNORECASE)
ABSOLUTE_POSIX_PATH_RE = re.compile(r"(^|\s)/(?!/)")
PARENT_DIRECTORY_PATH_RE = re.compile(r"(?:^|[/\\])\.\.(?:[/\\]|$)")


def _artifact_hash(*parts: Any) -> str:
    joined = "\n".join(str(part) for part in parts)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:12]


def _structured_text_block(content: str, start: int, end: int) -> dict[str, Any]:
    return {
        "kind": "text",
        "content": content,
        "source_range": {"start": start, "end": end},
    }


def _unquote_act_token(token: str) -> tuple[str, list[str]]:
    raw = str(token or "").strip()
    if not raw:
        return "", []
    quote = raw[0]
    if quote in {"\"", "'"}:
        if len(raw) < 2 or raw[-1] != quote:
            return raw, ["quoted /act value is missing its closing quote"]
        return raw[1:-1], []
    return raw, []


def _split_terminal_run_rest(rest: str) -> tuple[str, str, list[str]]:
    raw = str(rest or "").strip()
    failures: list[str] = []
    if not raw:
        return "", "repo-root", ["terminal run command is required"]

    cwd = "repo-root"
    cwd_match = TERMINAL_CWD_SUFFIX_RE.search(raw)
    if cwd_match:
        command_part = raw[: cwd_match.start()].strip()
        cwd, cwd_failures = _unquote_act_token(cwd_match.group("cwd"))
        failures.extend(cwd_failures)
    else:
        command_part = raw
        failures.append("terminal run omitted --cwd; defaulting preview policy to repo-root")

    command, command_failures = _unquote_act_token(command_part)
    failures.extend(command_failures)
    if not command.strip():
        failures.append("terminal run command is required")
    return command.strip(), cwd.strip() or "repo-root", failures


def _normalize_terminal_cwd(raw_cwd: str) -> tuple[str, str, list[str]]:
    """Return display cwd, Terminal endpoint cwd, and validation failures.

    The text console parser is intentionally tolerant of repo-relative cwd
    variants. Scope and existence are still enforced by the controlled Terminal
    endpoint before anything runs.
    """

    cwd = str(raw_cwd or "").strip()
    failures: list[str] = []
    if not cwd:
        cwd = "repo-root"

    normalized = cwd.replace("\\", "/").strip()
    lowered = normalized.lower()
    if lowered in {"repo-root", "repo_root", "root", ".", "./"}:
        return "repo-root", ".", failures

    if (
        ABSOLUTE_WINDOWS_PATH_RE.search(cwd)
        or ABSOLUTE_POSIX_PATH_RE.search(cwd)
        or normalized.startswith("/")
        or normalized.startswith("~")
    ):
        failures.append("cwd must be repo-root or a relative path inside the repository")
    if PARENT_DIRECTORY_PATH_RE.search(cwd):
        failures.append("cwd must not contain parent-directory traversal")
    if "\x00" in cwd:
        failures.append("cwd must not contain NUL bytes")

    normalized = normalized.strip("/")
    if not normalized:
        return "repo-root", ".", failures
    return normalized, normalized, failures


def _format_act_cwd(cwd: str) -> str:
    value = str(cwd or "repo-root")
    if value == "repo-root":
        return value
    if re.search(r"\s", value):
        return json.dumps(value, ensure_ascii=False)
    return value


def _terminal_execution_policy(
    *,
    supported: bool,
    target_profile: TextConsoleTargetProfile | None = None,
) -> dict[str, Any]:
    profile = target_profile or default_terminal_target_profile()
    if supported:
        return {
            "mode": "preview",
            "requires_user_confirmation": True,
            "runner": profile.endpoint_runner,
            "target_id": profile.target_id,
            "target_kind": profile.kind,
            "target_shell": profile.shell,
            "target_os": profile.os,
        }
    return {
        "mode": "preview_only",
        "requires_user_confirmation": False,
        "runner": "",
        "target_id": profile.target_id,
        "target_kind": profile.kind,
        "target_shell": profile.shell,
        "target_os": profile.os,
    }


def _terminal_command_validation(
    raw_command: str,
    *,
    target_profile: TextConsoleTargetProfile | None = None,
) -> dict[str, Any]:
    profile = target_profile or default_terminal_target_profile()
    command = str(raw_command or "").strip()
    report: dict[str, Any] = {
        "raw": command,
        "ok": False,
        "action": "",
        "command": "",
        "cwd": "",
        "terminal_cwd": "",
        "supported": False,
        "canonical": command,
        "target_id": profile.target_id,
        "target_kind": profile.kind,
        "target_profile": profile.to_payload(),
        "failures": [],
        "execution_policy": _terminal_execution_policy(supported=False, target_profile=profile),
    }
    if not command.startswith("/act"):
        report["failures"].append("line is not an /act request")
        return report

    if ABSOLUTE_WINDOWS_PATH_RE.search(command):
        report["failures"].append("command contains an absolute Windows path; use repo-root or repo-relative paths")

    run_match = TERMINAL_RUN_ACT_RE.match(command)
    if run_match:
        inner, cwd_token, parse_failures = _split_terminal_run_rest(run_match.group("rest"))
        cwd, terminal_cwd, cwd_failures = _normalize_terminal_cwd(cwd_token)
        blocking_failures = [failure for failure in parse_failures if not failure.startswith("terminal run omitted --cwd")]
        blocking_failures.extend(cwd_failures)
        report.update(
            {
                "ok": not report["failures"] and not blocking_failures,
                "action": "terminal_run",
                "command": inner,
                "cwd": cwd,
                "terminal_cwd": terminal_cwd,
                "supported": True,
                "canonical": f'/act terminal run {json.dumps(inner, ensure_ascii=False)} --cwd {_format_act_cwd(cwd)}',
                "failures": [*report["failures"], *blocking_failures],
                "notes": [failure for failure in parse_failures if failure.startswith("terminal run omitted --cwd")],
                "execution_policy": _terminal_execution_policy(supported=True, target_profile=profile),
            }
        )
        if not inner:
            report["ok"] = False
        return report

    run_in_match = TERMINAL_RUN_IN_ACTIVE_ACT_RE.match(command)
    if run_in_match:
        inner, cwd_token, parse_failures = _split_terminal_run_rest(run_in_match.group("rest"))
        cwd, terminal_cwd, cwd_failures = _normalize_terminal_cwd(cwd_token)
        blocking_failures = [failure for failure in parse_failures if not failure.startswith("terminal run omitted --cwd")]
        blocking_failures.extend(cwd_failures)
        report.update(
            {
                "ok": not report["failures"] and not blocking_failures and bool(inner),
                "action": "terminal_run_in_active",
                "command": inner,
                "cwd": cwd,
                "terminal_cwd": terminal_cwd,
                "supported": False,
                "canonical": f'/act terminal run-in active {json.dumps(inner, ensure_ascii=False)} --cwd {_format_act_cwd(cwd)}',
                "failures": [*report["failures"], *blocking_failures],
                "notes": [failure for failure in parse_failures if failure.startswith("terminal run omitted --cwd")],
                "note": "Active-terminal reuse is previewed here; this text head only executes new terminal runs.",
                "execution_policy": _terminal_execution_policy(supported=False, target_profile=profile),
            }
        )
        return report

    if TERMINAL_INTERRUPT_ACTIVE_ACT_RE.match(command):
        report.update(
            {
                "ok": not report["failures"],
                "action": "terminal_interrupt_active",
                "command": "",
                "cwd": "",
                "terminal_cwd": "",
                "supported": False,
                "canonical": "/act terminal interrupt active",
                "note": "Active-terminal interruption is previewed here; this text head does not interrupt terminal sessions.",
                "execution_policy": _terminal_execution_policy(supported=False, target_profile=profile),
            }
        )
        return report

    report["failures"].append("unsupported terminal /act form; expected terminal run, run-in active, or interrupt active")
    return report


def _computer_mount_artifact(index: int, body: str, start: int, end: int) -> dict[str, Any]:
    commands: list[str] = []
    invalid_lines: list[str] = []
    for line in str(body or "").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("/act "):
            commands.append(stripped)
        else:
            invalid_lines.append(stripped)

    terminal_target_profile = default_terminal_target_profile()
    command_reports = [
        _terminal_command_validation(command, target_profile=terminal_target_profile)
        for command in commands
    ]
    target_profiles = {terminal_target_profile.target_id: terminal_target_profile.to_payload()}
    canonical_commands = [
        str(report.get("canonical") or command)
        for report, command in zip(command_reports, commands, strict=False)
    ]
    failures: list[str] = []
    failures.extend(f"non-/act line inside computer fence: {line!r}" for line in invalid_lines)
    for report in command_reports:
        failures.extend(str(failure) for failure in report.get("failures", []) or [])

    all_valid = bool(commands) and not invalid_lines and all(bool(report.get("ok")) for report in command_reports)
    can_execute = all_valid and all(
        report.get("action") == "terminal_run" and bool(report.get("supported"))
        for report in command_reports
    )
    if can_execute:
        state = "ready"
    elif all_valid:
        state = "preview"
    else:
        state = "preview"

    return {
        "artifact_id": "mount-" + _artifact_hash(index, body, start, end),
        "kind": "computer_mount",
        "language": "computer",
        "surface": "text_console",
        "state": state,
        "historical": False,
        "request_kind": "command_plan" if len(commands) > 1 else ("command" if commands else "empty"),
        "canonical_commands": canonical_commands,
        "invalid_lines": invalid_lines,
        "target_id": terminal_target_profile.target_id,
        "target_kind": terminal_target_profile.kind,
        "target_profile": terminal_target_profile.to_payload(),
        "target_profiles": list(target_profiles.values()),
        "command_reports": command_reports,
        "can_execute": can_execute,
        "validation": {
            "ok": not failures and bool(commands),
            "failures": failures or ([] if commands else ["computer fence did not contain any /act commands"]),
        },
        "raw": body,
        "source_range": {"start": start, "end": end},
        "note": "Preview only until the user explicitly runs this mount request.",
    }


def _repo_edit_validation(payload: Any, raw_body: str) -> dict[str, Any]:
    failures: list[str] = []
    if ABSOLUTE_WINDOWS_PATH_RE.search(raw_body):
        failures.append("repo-edit block contains an absolute Windows path")
    if not isinstance(payload, dict):
        failures.append("repo-edit block did not parse to a JSON object")
    else:
        if payload.get("mode") != "repo_root_edit_request":
            failures.append("repo-edit mode must be repo_root_edit_request")
        if payload.get("target_root") != "repo-root":
            failures.append("repo-edit target_root must be repo-root")
        if payload.get("requires_confirmation") is not True:
            failures.append("repo-edit requires_confirmation must be true")
        blocked_reasons = payload.get("blocked_reasons")
        if not isinstance(blocked_reasons, list):
            failures.append("repo-edit blocked_reasons must be a list")
        request = str(payload.get("request_for_editor") or "").strip()
        if not request:
            failures.append("repo-edit request_for_editor is required")
        if ABSOLUTE_WINDOWS_PATH_RE.search(request):
            failures.append("repo-edit request_for_editor contains an absolute Windows path")
        if re.search(r"(?:^|[/\\])\.\.(?:[/\\]|$)", request):
            failures.append("repo-edit request_for_editor must not target parent directories")
    return {"ok": not failures, "failures": failures}


def _repo_edit_artifact(index: int, body: str, start: int, end: int) -> dict[str, Any]:
    parsed: dict[str, Any] | None = None
    parse_error = ""
    try:
        parsed_payload = parse_jsonish(body)
        parsed = parsed_payload
    except Exception as exc:
        parse_error = repr(exc)

    validation = _repo_edit_validation(parsed, body)
    if parse_error:
        validation = {
            "ok": False,
            "failures": [f"repo-edit JSON parse failed: {parse_error}", *validation["failures"]],
        }

    return {
        "artifact_id": "repo-edit-" + _artifact_hash(index, body, start, end),
        "kind": "repo_edit_handoff",
        "language": "repo-edit",
        "surface": "text_console",
        "state": "ready" if validation["ok"] else "preview",
        "historical": False,
        "target_root": str((parsed or {}).get("target_root") or ""),
        "request_for_editor": str((parsed or {}).get("request_for_editor") or ""),
        "requires_confirmation": bool((parsed or {}).get("requires_confirmation") is True),
        "blocked_reasons": (parsed or {}).get("blocked_reasons") if isinstance((parsed or {}).get("blocked_reasons"), list) else [],
        "parsed": parsed,
        "parse_error": parse_error,
        "validation": validation,
        "raw": body,
        "source_range": {"start": start, "end": end},
        "note": "Repo-root edit handoff only. It is not an applied edit.",
    }


def parse_text_console_response_artifacts(content: str) -> dict[str, Any]:
    """Split a model response into display blocks and structured text-console artifacts.

    This parser intentionally recognizes only explicit fenced `computer` and
    `repo-edit` blocks. It does not execute commands and does not apply edits.
    """

    raw = str(content or "")
    blocks: list[dict[str, Any]] = []
    artifacts: list[dict[str, Any]] = []
    cursor = 0
    artifact_index = 0

    for match in STRUCTURED_FENCE_RE.finditer(raw):
        if match.start() > cursor:
            leading = raw[cursor : match.start()]
            if leading:
                blocks.append(_structured_text_block(leading, cursor, match.start()))

        artifact_index += 1
        language = match.group("language").lower().replace("_", "-")
        body = match.group("body").strip()
        if language == "computer":
            artifact = _computer_mount_artifact(artifact_index, body, match.start(), match.end())
        else:
            artifact = _repo_edit_artifact(artifact_index, body, match.start(), match.end())
        artifacts.append(artifact)
        blocks.append(
            {
                "kind": "artifact",
                "artifact_id": artifact["artifact_id"],
                "artifact_kind": artifact["kind"],
                "source_range": {"start": match.start(), "end": match.end()},
            }
        )
        cursor = match.end()

    if cursor < len(raw):
        trailing = raw[cursor:]
        if trailing:
            blocks.append(_structured_text_block(trailing, cursor, len(raw)))

    return {
        "version": 1,
        "surface": "text_console",
        "artifact_count": len(artifacts),
        "artifacts": artifacts,
        "blocks": blocks or [_structured_text_block(raw, 0, len(raw))],
    }

ACTION_PREFLIGHT_PROMPT = """\
You are the Main Computer text-console action-context preflight.

Your job is to decide which available action specs are relevant to the user's
request. You do not execute commands. You do not create edits. You do not emit
/act lines. You only choose context for a later assistant call.

Return JSON only, with this exact shape:

{
  "needs_mount": false,
  "needs_edit": false,
  "needs_answer_only": true,
  "selected_spec_ids": [],
  "reason": "<brief reason>"
}

Rules:
- Select only spec ids that appear in the available action spec catalog.
- Select terminal when the user asks for Terminal, shell commands, Git, tests,
  file listings, directory listings, command execution, interruption, or active
  terminal reuse.
- Select repo_edit when the user asks to edit, modify, update, create, delete,
  refactor, patch, or otherwise change repository files.
- Select both terminal and repo_edit when the user asks to inspect/run/test and
  prepare an edit in the same request.
- Select no specs for greetings, ordinary explanations, and workspace questions
  that do not ask for a local action or edit.
- Do not infer hidden intent. If the user asks you to explain a command without
  using it, do not select a mount spec.
- Selecting an action spec supplies context only; it does not grant permission,
  prove the action can succeed, or satisfy a dependency.
"""

FINAL_OPERATOR_PROMPT = """\
You are the Main Computer text-console operator.

The previous action-context preflight selected the capability specs provided
below. Treat those specs as the only executable/edit affordance context for this
answer.

Rules:
- It is valid to answer with normal assistant prose only when no action or edit
  is requested.
- If a Terminal preview is requested, use a fenced block tagged exactly
  computer and put only exact /act lines inside it.
- If a repo edit is requested, use a fenced block tagged exactly repo-edit and
  put exactly one JSON object inside it.
- If the user asks for both a mount and an edit, include both blocks in one
  assistant message.
- Preview mounts are not execution. Repo-edit handoffs are not applied edits.
- Do not claim commands ran, files changed, tests passed, or commits happened.
- Do not invent capabilities that were not selected by the preflight.
- If a required affordance is absent, do not fabricate its output or substitute
  an unauthorized action. Preserve useful results or valid proposals from the
  available affordances and identify the remaining limitation.
"""


@dataclass(frozen=True)
class ActionSpec:
    spec_id: str
    app_id: str
    title: str
    keywords: tuple[str, ...]
    output_kinds: tuple[str, ...]
    path: str
    text: str

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()

    @property
    def runtime_context_text(self) -> str:
        runtime = extract_markdown_section(self.text, "Runtime prompt")
        return runtime if runtime else compact_action_spec_text(self.text)

    @property
    def runtime_sha256(self) -> str:
        return hashlib.sha256(self.runtime_context_text.encode("utf-8")).hexdigest()

    def catalog_entry(self) -> dict[str, Any]:
        return {
            "spec_id": self.spec_id,
            "app_id": self.app_id,
            "title": self.title,
            "keywords": list(self.keywords),
            "output_kinds": list(self.output_kinds),
            "path": self.path,
            "sha256": self.sha256,
            "runtime_sha256": self.runtime_sha256,
        }


@dataclass(frozen=True)
class TextConsoleOperatorRun:
    base_model_input: TextConsoleModelInput
    action_specs: dict[str, ActionSpec]
    conversation_messages: list[ChatMessage]
    preflight_messages: list[ChatMessage]
    preflight_content: str
    preflight_metadata: dict[str, Any]
    preflight_payload: dict[str, Any]
    selected_spec_ids: list[str]
    selected_spec_notes: list[str]
    final_messages: list[ChatMessage]
    final_content: str
    final_provider: str
    final_model: str
    final_metadata: dict[str, Any]

    @property
    def final_request_sha256(self) -> str:
        return text_console_request_sha256(
            self.final_messages,
            model=self.base_model_input.text_console_config.model,
            think=self.base_model_input.text_console_config.ollama_think,
        )

    @property
    def preflight_request_sha256(self) -> str:
        return text_console_request_sha256(
            self.preflight_messages,
            model=self.base_model_input.text_console_config.model,
            think=self.base_model_input.text_console_config.ollama_think,
        )


def parse_front_matter(text: str) -> tuple[dict[str, str], str]:
    raw = str(text or "")
    if not raw.startswith("---\n"):
        return {}, raw
    end = raw.find("\n---", 4)
    if end < 0:
        return {}, raw
    header = raw[4:end].strip()
    body = raw[end + len("\n---") :].lstrip("\r\n")
    meta: dict[str, str] = {}
    for line in header.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip()
    return meta, body


def split_csv(value: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in str(value or "").split(",") if item.strip())


def extract_markdown_section(text: str, heading: str) -> str:
    wanted = str(heading or "").strip().lower()
    current: list[str] = []
    in_section = False
    heading_re = re.compile(r"^(#{2,6})\s+(.+?)\s*$")
    for line in str(text or "").splitlines():
        match = heading_re.match(line)
        if match:
            title = match.group(2).strip().lower()
            if in_section:
                break
            in_section = title == wanted
            continue
        if in_section:
            current.append(line)
    return "\n".join(current).strip()


def compact_action_spec_text(text: str, *, limit: int = 1200) -> str:
    _meta, body = parse_front_matter(text)
    body = re.sub(r"```[^`]*```", lambda match: match.group(0)[:400], body, flags=re.DOTALL)
    compact = re.sub(r"\n{3,}", "\n\n", body).strip()
    return compact if len(compact) <= limit else compact[:limit].rstrip() + "\n..."


def load_action_specs(root: Path, *, spec_dir: Path = ACTION_SPEC_DIR) -> dict[str, ActionSpec]:
    directory = root / spec_dir
    if not directory.exists():
        raise RuntimeError(f"Action spec directory does not exist: {directory}")

    specs: dict[str, ActionSpec] = {}
    for path in sorted(directory.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        meta, _body = parse_front_matter(text)
        spec_id = str(meta.get("spec_id") or path.stem).strip()
        app_id = str(meta.get("app_id") or spec_id).strip()
        title = str(meta.get("title") or spec_id).strip()
        spec = ActionSpec(
            spec_id=spec_id,
            app_id=app_id,
            title=title,
            keywords=split_csv(meta.get("keywords", "")),
            output_kinds=split_csv(meta.get("output_kinds", "")),
            path=path.relative_to(root).as_posix(),
            text=text,
        )
        if spec.spec_id in specs:
            raise RuntimeError(f"Duplicate action spec id {spec.spec_id!r}: {path}")
        specs[spec.spec_id] = spec

    if not specs:
        raise RuntimeError(f"No action specs found in {directory}")
    return specs


def action_spec_catalog_prompt(specs: dict[str, ActionSpec]) -> str:
    return (
        "Available text-console action spec catalog:\n\n"
        + json.dumps([spec.catalog_entry() for spec in specs.values()], indent=2, ensure_ascii=False, sort_keys=True)
    )


def selected_action_specs_prompt(specs: dict[str, ActionSpec], selected_spec_ids: list[str]) -> str:
    chunks: list[str] = []
    target_profile_text = selected_target_profiles_prompt(selected_spec_ids)
    for spec_id in selected_spec_ids:
        spec = specs[spec_id]
        chunks.append(
            f"Selected text-console action spec: {spec.spec_id}\n"
            f"title: {spec.title}\n"
            f"path: {spec.path}\n"
            f"spec_sha256: {spec.sha256}\n"
            f"runtime_sha256: {spec.runtime_sha256}\n\n"
            f"{spec.runtime_context_text.strip()}"
        )
    if not chunks:
        return "No action specs were selected. Answer normally without computer or repo-edit blocks unless the user corrects the request."
    return "\n\n---\n\n".join([target_profile_text, *chunks])


def strip_json_code_fence(text: str) -> str:
    raw = str(text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\s*```$", "", raw)
    return raw.strip()


def parse_jsonish(text: str) -> dict[str, Any]:
    raw = strip_json_code_fence(text)
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        start = raw.find("{")
        end = raw.rfind("}")
        if start < 0 or end <= start:
            raise
        payload = json.loads(raw[start : end + 1])
    if not isinstance(payload, dict):
        raise ValueError("Expected a JSON object.")
    return payload


def compact_context_pack_text(text: str, *, max_chars: int = 2200, max_manifest_lines: int = 80) -> str:
    raw = str(text or "")
    if len(raw) <= max_chars:
        return raw

    out: list[str] = []
    manifest_lines = 0
    in_manifest = False
    dropped_sections = {
        "Matched file excerpts:",
        "Pinned guidance excerpts:",
    }

    for line in raw.splitlines():
        stripped = line.strip()
        if stripped in dropped_sections:
            out.append(f"{stripped} [omitted from operator action-RAG compact context]")
            break

        if stripped == "Main computer file manifest:":
            in_manifest = True
            out.append(line)
            continue

        if stripped.endswith(":") and stripped != "Main computer file manifest:":
            in_manifest = False

        if in_manifest and line.startswith("  - "):
            manifest_lines += 1
            if manifest_lines > max_manifest_lines:
                out.append(f"  - ... [{manifest_lines - 1}+ manifest entries truncated]")
                break

        out.append(line)
        if len("\n".join(out)) >= max_chars:
            out.append("... [context truncated for operator action-RAG]")
            break

    compact = "\n".join(out).strip()
    return clip_text(compact or raw, max_chars, suffix="\n... [context truncated for operator action-RAG]")[0]


def compact_model_messages_for_operator(model_input: TextConsoleModelInput) -> list[ChatMessage]:
    messages = list(model_input.messages)
    context_text = str(getattr(model_input.context_pack, "text", "") or "")
    compact_context = compact_context_pack_text(context_text)
    compacted: list[ChatMessage] = []
    replaced_context = False
    for index, message in enumerate(messages):
        if not replaced_context and index == 1 and message.role == "system":
            compacted.append(ChatMessage(role="system", content=compact_context))
            replaced_context = True
        else:
            compacted.append(message)
    return compacted


def build_action_preflight_messages(
    *,
    model_input: TextConsoleModelInput,
    specs: dict[str, ActionSpec],
    request_text: str,
    conversation_messages: list[ChatMessage] | None = None,
) -> list[ChatMessage]:
    config = model_input.text_console_config
    root_hint = (
        "Text-console runtime root hint:\n"
        f"- current_directory: {config.current_directory}\n"
        f"- context_root: {config.context_root}\n"
        f"- working_directory: {config.working_directory}"
    )
    messages = [
        ChatMessage(role="system", content=ai_control_prompt_text("text_console.action_preflight.system", ACTION_PREFLIGHT_PROMPT)),
        ChatMessage(role="system", content=action_spec_catalog_prompt(specs)),
        ChatMessage(role="system", content=text_console_target_profile_catalog_prompt()),
        ChatMessage(role="system", content=root_hint),
    ]
    threaded_context = list(conversation_messages or [])
    if threaded_context:
        messages.append(ChatMessage(role="system", content=ai_control_prompt_text("text_console.thread_terminal_result_context.system", THREAD_TERMINAL_RESULT_CONTEXT_PROMPT)))
        messages.extend(threaded_context)
    messages.append(ChatMessage(role="user", content=str(request_text or "")))
    return messages


def normalize_selected_spec_ids(
    payload: dict[str, Any],
    *,
    available_spec_ids: set[str],
) -> tuple[list[str], list[str]]:
    notes: list[str] = []
    selected = payload.get("selected_spec_ids")
    if not isinstance(selected, list):
        notes.append("preflight selected_spec_ids was not a list; using no selected specs")
        return [], notes

    selected_ids: list[str] = []
    for item in selected:
        spec_id = str(item).strip()
        if not spec_id:
            continue
        if spec_id not in available_spec_ids:
            notes.append(f"preflight selected unknown spec {spec_id!r}; ignoring it")
            continue
        if spec_id not in selected_ids:
            selected_ids.append(spec_id)
    return selected_ids, notes


def build_operator_final_messages(
    *,
    model_input: TextConsoleModelInput,
    specs: dict[str, ActionSpec],
    selected_spec_ids: list[str],
    conversation_messages: list[ChatMessage] | None = None,
) -> list[ChatMessage]:
    base_messages = compact_model_messages_for_operator(model_input)
    threaded_context = list(conversation_messages or [])
    inserted = [
        ChatMessage(role="system", content=ai_control_prompt_text("text_console.final_operator.system", FINAL_OPERATOR_PROMPT)),
        ChatMessage(role="system", content=selected_action_specs_prompt(specs, selected_spec_ids)),
    ]
    if base_messages and base_messages[-1].role == "user":
        return [*base_messages[:-1], *threaded_context, *inserted, base_messages[-1]]
    return [*base_messages, *threaded_context, *inserted]


def run_text_console_operator(
    *,
    text_console_config: TextConsoleConfig,
    prompt: str,
    base_config: MainComputerConfig | None = None,
    conversation_messages: list[ChatMessage] | None = None,
) -> TextConsoleOperatorRun:
    threaded_context = list(conversation_messages or [])
    base_model_input = build_text_console_model_input(
        text_console_config=text_console_config,
        source=prompt,
        base_config=base_config,
    )
    specs = load_action_specs(text_console_config.context_root)
    preflight_messages = build_action_preflight_messages(
        model_input=base_model_input,
        specs=specs,
        request_text=prompt,
        conversation_messages=threaded_context,
    )
    preflight_response = base_model_input.computer.provider.chat(preflight_messages)
    preflight_content = str(getattr(preflight_response, "content", "") or "")
    preflight_metadata = dict(getattr(preflight_response, "metadata", {}) or {})

    selected_notes: list[str] = []
    try:
        preflight_payload = parse_jsonish(preflight_content)
    except Exception as exc:
        preflight_payload = {
            "needs_mount": False,
            "needs_edit": False,
            "needs_answer_only": True,
            "selected_spec_ids": [],
            "reason": f"preflight JSON parse failed: {exc!r}",
        }
        selected_notes.append(f"preflight JSON parse failed: {exc!r}")

    selected_spec_ids, normalize_notes = normalize_selected_spec_ids(
        preflight_payload,
        available_spec_ids=set(specs),
    )
    selected_notes.extend(normalize_notes)

    final_messages = build_operator_final_messages(
        model_input=base_model_input,
        specs=specs,
        selected_spec_ids=selected_spec_ids,
        conversation_messages=threaded_context,
    )
    final_response = base_model_input.computer.provider.chat(final_messages)

    return TextConsoleOperatorRun(
        base_model_input=base_model_input,
        action_specs=specs,
        conversation_messages=threaded_context,
        preflight_messages=preflight_messages,
        preflight_content=preflight_content,
        preflight_metadata=preflight_metadata,
        preflight_payload=preflight_payload,
        selected_spec_ids=selected_spec_ids,
        selected_spec_notes=selected_notes,
        final_messages=final_messages,
        final_content=str(getattr(final_response, "content", "") or ""),
        final_provider=str(getattr(final_response, "provider", base_model_input.computer.provider.name) or ""),
        final_model=str(getattr(final_response, "model", base_model_input.computer.provider.model) or ""),
        final_metadata=dict(getattr(final_response, "metadata", {}) or {}),
    )


def chat_response_from_text_console_operator_run(run: TextConsoleOperatorRun) -> ChatResponse:
    model_input = run.base_model_input
    context_pack = model_input.context_pack
    text_console_artifacts = parse_text_console_response_artifacts(run.final_content)
    return ChatResponse(
        content=run.final_content,
        provider=run.final_provider,
        model=run.final_model,
        metadata={
            **run.final_metadata,
            "workspace_context": {
                "manifest_chars": int(getattr(context_pack, "manifest_chars", 0) or 0),
                "evidence": [asdict(item) for item in list(getattr(context_pack, "evidence", ()) or ())],
            },
            "text_console_artifacts": text_console_artifacts,
            "web_search": model_input.web_search_context,
            "text_console_config": model_input.text_console_config.to_payload(),
            "text_console_targets": {
                "profiles": [profile.to_payload() for profile in text_console_target_profiles().values()],
            },
            "legacy_main_computer_config_adapter": {
                "workspace": str(getattr(model_input.legacy_config, "workspace", "")),
                "provider": str(getattr(model_input.legacy_config, "provider", "")),
                "model": str(getattr(model_input.legacy_config, "model", "")),
                "ollama_base_url": str(getattr(model_input.legacy_config, "ollama_base_url", "")),
                "ollama_timeout_s": getattr(model_input.legacy_config, "ollama_timeout_s", None),
                "ollama_think": getattr(model_input.legacy_config, "ollama_think", None),
            },
            "text_console_model_input": {
                "message_count": len(model_input.messages),
                "message_chars": [len(str(item.content or "")) for item in model_input.messages],
                "input_chars": model_input.input_chars,
                "request_sha256": model_input.request_sha256,
            },
            "text_console_targets": {
                "profiles": [profile.to_payload() for profile in text_console_target_profiles().values()],
            },
            "text_console_operator": {
                "action_specs": [spec.catalog_entry() for spec in run.action_specs.values()],
                "selected_spec_ids": run.selected_spec_ids,
                "selected_spec_notes": run.selected_spec_notes,
                "thread": {
                    "message_count": len(run.conversation_messages),
                    "roles": [item.role for item in run.conversation_messages],
                    "message_chars": [len(str(item.content or "")) for item in run.conversation_messages],
                },
                "preflight": {
                    "content": run.preflight_content,
                    "payload": run.preflight_payload,
                    "message_count": len(run.preflight_messages),
                    "message_chars": [len(str(item.content or "")) for item in run.preflight_messages],
                    "request_sha256": run.preflight_request_sha256,
                    "metadata": run.preflight_metadata,
                },
                "final": {
                    "message_count": len(run.final_messages),
                    "message_chars": [len(str(item.content or "")) for item in run.final_messages],
                    "request_sha256": run.final_request_sha256,
                },
            },
        },
    )



_LOCAL_ACTION_VERB_RE = re.compile(
    r"\b("
    r"act|apply|build|change|check|create|delete|edit|execute|fix|install|launch|modify|move|open|patch|"
    r"refactor|remove|rename|rerun|restart|run|save|start|stop|test|update|write"
    r")\b",
    re.IGNORECASE,
)
_LOCAL_ACTION_SURFACE_RE = re.compile(
    r"\b(/act|bash|cmd|command|computer|mount|powershell|shell|terminal)\b",
    re.IGNORECASE,
)
_LOCAL_TERMINAL_INTENT_RE = re.compile(
    r"\b(?:in|using|use|through|via|with)\s+(?:a\s+|the\s+)?(?:terminal|shell|powershell|bash|cmd)\b",
    re.IGNORECASE,
)
_LOCAL_FILE_LISTING_REQUEST_RE = re.compile(
    r"\b(?:list|show|print|display|enumerate|give\s+me)\b"
    r"(?:(?!\b(?:from|in)\s+(?:that|the)\s+(?:output|terminal\s+output|listing)\b).){0,120}"
    r"\b(?:all\s+)?(?:files?|directories|folders?|repo\s+tree|directory\s+tree|tree)\b"
    r"|\b(?:files?|directories|folders?|repo\s+tree|directory\s+tree|tree)\b"
    r".{0,80}\b(?:recursive|recursively|-recurse|recurse)\b",
    re.IGNORECASE,
)
_LOCAL_EXISTING_OUTPUT_LOOKUP_RE = re.compile(
    r"\b(?:from|in)\s+(?:that|the|previous|available|retrieved)\s+"
    r"(?:terminal\s+)?(?:output|listing|directory\s+listing|clob\s+evidence|evidence)\b"
    r"|\b(?:that|the|previous|available|retrieved)\s+"
    r"(?:terminal\s+)?(?:output|listing|directory\s+listing|clob\s+evidence|evidence)\b",
    re.IGNORECASE,
)


def text_console_prompt_requests_local_action(source: str) -> bool:
    """Return whether a prompt should keep the normal action/operator path.

    Clob lookup follow-ups like "which file mentioned X?" should be answered
    from a tiny evidence-only prompt.  Requests that ask to run commands or edit
    files still need the operator/action-spec scaffolding.
    """

    text = re.sub(r"\s+", " ", str(source or "").strip())
    if not text:
        return False
    lowered = text.lower()
    if "repo-edit" in lowered or "/act" in lowered:
        return True
    terminal_intent = bool(_LOCAL_TERMINAL_INTENT_RE.search(text))
    existing_output_lookup = bool(_LOCAL_EXISTING_OUTPUT_LOOKUP_RE.search(text))
    if terminal_intent:
        return True
    if _LOCAL_FILE_LISTING_REQUEST_RE.search(text) and not existing_output_lookup:
        return True
    if _LOCAL_ACTION_SURFACE_RE.search(text) and _LOCAL_ACTION_VERB_RE.search(text):
        return True
    if re.search(
        r"\b("
        r"apply|change|create|delete|edit|fix|modify|move|patch|refactor|remove|rename|replace|save|update|write"
        r")\b",
        text,
        flags=re.IGNORECASE,
    ):
        return True
    if re.search(
        r"\b(run|execute|rerun|start|stop|restart|launch|install)\b",
        text,
        flags=re.IGNORECASE,
    ):
        return True
    return False


def build_text_console_clob_grounded_answer_messages(
    *,
    text_console_config: TextConsoleConfig,
    prompt: str,
    clob_lookup_text: str,
) -> list[ChatMessage]:
    """Build a minimal clob-RAG answer prompt without operator/preflight bulk."""

    root_hint = (
        "Text-console root hint:\n"
        f"- context_root: {text_console_config.context_root}\n"
        f"- working_directory: {text_console_config.working_directory}"
    )
    return assemble_messages(system_messages=[
        ai_control_prompt_text("text_console.clob_grounded_answer.system", CLOB_GROUNDED_ANSWER_PROMPT),
        root_hint, str(clob_lookup_text or "").strip(),
    ], user_text=str(prompt or ""))


def run_text_console_clob_grounded_answer(
    *,
    text_console_config: TextConsoleConfig,
    prompt: str,
    clob_lookup_text: str,
    base_config: MainComputerConfig | None = None,
) -> ChatResponse:
    """Answer a clob lookup follow-up through an evidence-only model call.

    This intentionally bypasses the regular operator preflight, action spec
    catalog, workspace context pack, and historic thread messages.  Those are
    useful for action routing, but they can consume the whole context window on
    small local models before the retrieved clob evidence can be used.
    """

    legacy_config = text_console_config.to_legacy_main_computer_config(
        MainComputerConfig,
        base_config=base_config,
    )
    computer = MainComputer.build(legacy_config)
    messages = build_text_console_clob_grounded_answer_messages(
        text_console_config=text_console_config,
        prompt=prompt,
        clob_lookup_text=clob_lookup_text,
    )
    provider_response = computer.provider.chat(messages)
    raw_content = str(getattr(provider_response, "content", "") or "")
    content = sanitize_text_console_clob_public_answer(raw_content)
    metadata = dict(getattr(provider_response, "metadata", {}) or {})
    request_bytes = text_console_request_bytes(
        messages,
        model=text_console_config.model,
        think=text_console_config.ollama_think,
    )
    metadata.update(
        {
            "text_console_artifacts": parse_text_console_response_artifacts(content),
            "text_console_config": text_console_config.to_payload(),
            "legacy_main_computer_config_adapter": {
                "workspace": str(getattr(legacy_config, "workspace", "")),
                "provider": str(getattr(legacy_config, "provider", "")),
                "model": str(getattr(legacy_config, "model", "")),
                "ollama_base_url": str(getattr(legacy_config, "ollama_base_url", "")),
                "ollama_timeout_s": getattr(legacy_config, "ollama_timeout_s", None),
                "ollama_think": getattr(legacy_config, "ollama_think", None),
            },
            "text_console_clob_grounded_answer": {
                "message_count": len(messages),
                "message_chars": [len(str(message.content or "")) for message in messages],
                "input_chars": sum(len(str(message.content or "")) for message in messages),
                "request_bytes": request_bytes,
                "request_sha256": text_console_request_sha256(
                    messages,
                    model=text_console_config.model,
                    think=text_console_config.ollama_think,
                ),
                "public_answer_sanitized": raw_content != content,
                "raw_content_sha256": hashlib.sha256(raw_content.encode("utf-8")).hexdigest(),
                "bypassed_operator_preflight": True,
                "bypassed_action_specs": True,
                "bypassed_thread_messages": True,
            },
        }
    )
    return ChatResponse(
        content=content,
        provider=str(getattr(provider_response, "provider", "") or getattr(computer.provider, "name", "")),
        model=str(getattr(provider_response, "model", "") or text_console_config.model),
        metadata=metadata,
    )

def run_text_console_operator_chat(
    *,
    text_console_config: TextConsoleConfig,
    prompt: str,
    base_config: MainComputerConfig | None = None,
    conversation_messages: list[ChatMessage] | None = None,
) -> ChatResponse:
    run = run_text_console_operator(
        text_console_config=text_console_config,
        prompt=prompt,
        base_config=base_config,
        conversation_messages=conversation_messages,
    )
    return chat_response_from_text_console_operator_run(run)


def build_text_console_model_input(
    *,
    text_console_config: TextConsoleConfig,
    source: str,
    base_config: MainComputerConfig | None = None,
) -> TextConsoleModelInput:
    legacy_config = text_console_config.to_legacy_main_computer_config(
        MainComputerConfig,
        base_config=base_config,
    )
    computer = MainComputer.build(legacy_config)
    context_pack = computer.context_pack(source)
    web_search_context, web_search_text = computer._web_search_context(source)
    messages = assemble_messages(system_messages=[
        ai_control_prompt_text("router.system", ROUTER_SYSTEM_PROMPT), context_pack.text,
        *([web_search_text] if web_search_text else []),
        ai_control_prompt_text("text_console.chat.system", TEXT_CONSOLE_AI_SYSTEM_PROMPT),
    ], user_text=str(source or ""))
    return TextConsoleModelInput(
        text_console_config=text_console_config,
        legacy_config=legacy_config,
        computer=computer,
        context_pack=context_pack,
        web_search_context=web_search_context,
        web_search_text=web_search_text,
        messages=messages,
    )


def chat_response_from_text_console_model_input(model_input: TextConsoleModelInput) -> ChatResponse:
    provider_response = model_input.computer.provider.chat(model_input.messages)
    context_pack = model_input.context_pack
    text_console_artifacts = parse_text_console_response_artifacts(provider_response.content)
    return ChatResponse(
        content=provider_response.content,
        provider=provider_response.provider,
        model=provider_response.model,
        metadata={
            **provider_response.metadata,
            "workspace_context": {
                "manifest_chars": int(getattr(context_pack, "manifest_chars", 0) or 0),
                "evidence": [asdict(item) for item in list(getattr(context_pack, "evidence", ()) or ())],
            },
            "text_console_artifacts": text_console_artifacts,
            "web_search": model_input.web_search_context,
            "text_console_config": model_input.text_console_config.to_payload(),
            "text_console_targets": {
                "profiles": [profile.to_payload() for profile in text_console_target_profiles().values()],
            },
            "legacy_main_computer_config_adapter": {
                "workspace": str(getattr(model_input.legacy_config, "workspace", "")),
                "provider": str(getattr(model_input.legacy_config, "provider", "")),
                "model": str(getattr(model_input.legacy_config, "model", "")),
                "ollama_base_url": str(getattr(model_input.legacy_config, "ollama_base_url", "")),
                "ollama_timeout_s": getattr(model_input.legacy_config, "ollama_timeout_s", None),
                "ollama_think": getattr(model_input.legacy_config, "ollama_think", None),
            },
            "text_console_model_input": {
                "message_count": len(model_input.messages),
                "message_chars": [len(str(item.content or "")) for item in model_input.messages],
                "input_chars": model_input.input_chars,
                "request_sha256": model_input.request_sha256,
            },
        },
    )


def run_text_console_chat(
    *,
    text_console_config: TextConsoleConfig,
    prompt: str,
    base_config: MainComputerConfig | None = None,
) -> ChatResponse:
    model_input = build_text_console_model_input(
        text_console_config=text_console_config,
        source=prompt,
        base_config=base_config,
    )
    return chat_response_from_text_console_model_input(model_input)
