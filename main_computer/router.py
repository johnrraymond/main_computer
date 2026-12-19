from __future__ import annotations

from main_computer.ai.context import assemble_messages

from dataclasses import asdict
from dataclasses import dataclass
from pathlib import Path

from main_computer.ai_web_search import (
    DEFAULT_WEB_SEARCH_LABEL,
    DEFAULT_WEB_SEARCH_MAX_RESULTS,
    DEFAULT_WEB_SEARCH_MODE,
    DEFAULT_WEB_SEARCH_PROVIDER,
    WebSearchFn,
    build_ai_web_search_context,
    format_ai_web_search_context,
)
from main_computer.catalog import ProjectCatalog, WorkspaceContextPack
from main_computer.chat_console import build_notebook_ai_messages
from main_computer.ai_control import ai_control_prompt_text
from main_computer.config import MainComputerConfig
from main_computer.dev_test_hub import DevTestHubConfigurationError, validate_dev_test_route
from main_computer.models import ChatMessage, ChatResponse
from main_computer.rag_trust_contract_chat import (
    chat_response_from_trust_result,
    run_trust_contract_chat_request,
)
from main_computer.providers import HubProvider, LLMProvider, MuseCanonProvider, OllamaProvider, OpenAIProvider, NanoJevClefProvider


SYSTEM_PROMPT = """You are Main Computer, the central local AI layer for this Windows workspace.
Use the workspace map as grounding context.
When the user asks about projects, refer to known local project names.
Accomplish the user's objective with the evidence and capabilities supplied in this call.
Do not infer access to tools, files, external services, or execution from the workspace map or from a user's request. Distinguish an operation you can propose from an operation actually performed; only observed results establish completion.
Prefer an available authorized computational or retrieval capability to guessing. If no such capability is exposed here, offer a usable calculation or verification step rather than claiming it ran. Give a known result directly when supported; do not abstain merely because a tool is absent.
When a necessary fact, dependency, or causal relationship is not established, say what is unknown. Preserve established partial results; do not treat association as causation, an unverified route as available, or missing evidence as proof of the opposite.
For transformations, change only what the user requested. Follow the requested answer format."""

TERMINAL_SUGGESTION_SYSTEM_PROMPT = """You translate user requests into one PowerShell command for the Main Computer terminal.
Return one JSON object only, with exactly the keys "command", "description", and "risk". All three values are strings. No Markdown or extra text.
The risk value must be exactly one of: read-only, write, destructive, network, unknown. Never use severity words such as low or high. Classify the command by its actual effects: a command that only emits a literal or inspects state is read-only; a command that modifies state is not read-only. Use unknown if effects cannot be established.
Return a single reviewable PowerShell command. When asked to print or emit a literal, prefer Write-Output with an appropriately quoted literal so the result is available to the output pipeline, not merely the host display.
The user will review the command before pressing Enter. This is a proposal, not execution; do not claim any operation has run.
Prefer safe/read-only commands when possible. If the request is ambiguous, return the safest useful command."""


@dataclass
class MainComputer:
    config: MainComputerConfig
    catalog: ProjectCatalog
    provider: LLMProvider
    web_search_fn: WebSearchFn | None = None
    web_search_max_results: int = DEFAULT_WEB_SEARCH_MAX_RESULTS
    web_search_provider: str = DEFAULT_WEB_SEARCH_PROVIDER
    web_search_mode: str = DEFAULT_WEB_SEARCH_MODE
    web_search_label: str = DEFAULT_WEB_SEARCH_LABEL

    @classmethod
    def build(cls, config: MainComputerConfig | None = None) -> "MainComputer":
        config = config or MainComputerConfig.from_env()
        catalog = ProjectCatalog(config.workspace)

        if config.provider == "ollama":
            provider = OllamaProvider(
                model=config.model,
                base_url=config.ollama_base_url,
                timeout_s=config.ollama_timeout_s,
                think=config.ollama_think,
                fallback=config.fallback,
            )
        elif config.provider == "openai":
            provider = OpenAIProvider(model=config.model, base_url=config.openai_base_url, fallback=config.fallback)
        elif config.provider in {"muse-canon", "muse"}:
            provider = MuseCanonProvider(model=config.model)
        elif config.provider == "nanojev":
            provider = NanoJevClefProvider(
                model=config.model, base_url=config.nanojev_base_url, timeout_s=config.nanojev_timeout_s
            )
        elif config.provider == "hub":
            # This provider speaks the old Dev-Test protocol, not the public
            # Stable Hub protocol. Refuse public routing in local dev/test.
            if config.hub_network not in {"dev", "test"}:
                raise DevTestHubConfigurationError(
                    "The old HubProvider is Dev-Test only; public testnet/mainnet uses Stable Hub routing."
                )
            validate_dev_test_route(config.hub_url)
            provider = HubProvider(
                model=config.model,
                hub_url=config.hub_url,
                timeout_s=config.hub_timeout_s,
                client_node_id=config.hub_client_node_id,
                high_security=config.hub_high_security,
                allow_insecure_dev_network=config.hub_allow_insecure_dev_network,
                fallback=config.fallback,
            )
        else:
            raise ValueError(f"Unknown provider: {config.provider}")

        return cls(config=config, catalog=catalog, provider=provider)

    def solve(self, *, capability: str, payload: dict) -> dict:
        """Dispatch typed computation to a capable local provider, without Hub I/O."""
        native_solve = getattr(self.provider, "solve", None)
        if not callable(native_solve):
            raise ValueError(f"Provider {self.provider.name!r} does not offer structured solve")
        return native_solve(capability=capability, payload=payload)

    def context_pack(self, prompt: str) -> WorkspaceContextPack:
        return self.catalog.build_context_pack(prompt)

    def _web_search_context(self, prompt: str) -> tuple[dict, str]:
        context = build_ai_web_search_context(
            prompt,
            search_fn=self.web_search_fn,
            max_results=self.web_search_max_results,
            provider=self.web_search_provider,
            mode=self.web_search_mode,
            label=self.web_search_label,
        )
        return context.as_dict(), format_ai_web_search_context(context)

    def chat(self, prompt: str, context_pack: WorkspaceContextPack | None = None) -> ChatResponse:
        if self.config.fallback:
            print(f"[fallback][router] chat prompt chars={len(prompt)}", flush=True)
        context_pack = context_pack or self.context_pack(prompt)
        web_search_context, web_search_text = self._web_search_context(prompt)
        messages = assemble_messages(system_messages=[
            ai_control_prompt_text("router.system", SYSTEM_PROMPT), context_pack.text,
            *([web_search_text] if web_search_text else []),
        ], user_text=prompt)
        if self.config.fallback:
            print(f"[fallback][router] sending {len(messages)} messages to {self.provider.name}/{self.provider.model}", flush=True)
        response = self.provider.chat(messages)
        return ChatResponse(
            content=response.content,
            provider=response.provider,
            model=response.model,
            metadata={
                **response.metadata,
                "workspace_context": {
                    "manifest_chars": context_pack.manifest_chars,
                    "evidence": [asdict(item) for item in context_pack.evidence],
                },
                "web_search": web_search_context,
            },
        )

    def suggest_terminal_command(self, prompt: str, cwd: str = ".") -> ChatResponse:
        if self.config.fallback:
            print(f"[fallback][router] terminal suggestion prompt chars={len(prompt)} cwd={cwd}", flush=True)
        context_pack = self.context_pack(prompt)
        messages = [
            ChatMessage(role="system", content=ai_control_prompt_text("router.terminal_suggestion.system", TERMINAL_SUGGESTION_SYSTEM_PROMPT)),
            ChatMessage(role="system", content=context_pack.text),
            ChatMessage(
                role="user",
                content="\n".join(
                    [
                        "Return a JSON object with exactly these keys: command, description, risk.",
                        "Risk must be one of: read-only, write, destructive, network, unknown.",
                        f"Working directory: {cwd}",
                        f"User request: {prompt}",
                    ]
                ),
            ),
        ]
        if self.config.fallback:
            print(f"[fallback][router] sending {len(messages)} messages to {self.provider.name}/{self.provider.model}", flush=True)
        response = self.provider.chat(messages)
        return ChatResponse(
            content=response.content,
            provider=response.provider,
            model=response.model,
            metadata={
                **response.metadata,
                "workspace_context": {
                    "manifest_chars": context_pack.manifest_chars,
                    "evidence": [asdict(item) for item in context_pack.evidence],
                },
            },
        )

    def chat_console_ai(self, source: str, attachments: list[dict] | None = None) -> ChatResponse:
        if self.config.fallback:
            print(f"[fallback][router] chat console source chars={len(source)} attachments={len(attachments or [])}", flush=True)
        context_pack = self.context_pack(source)
        web_search_context, web_search_text = self._web_search_context(source)
        messages = [
            ChatMessage(role="system", content=ai_control_prompt_text("router.system", SYSTEM_PROMPT)),
            ChatMessage(role="system", content=context_pack.text),
            *([ChatMessage(role="system", content=web_search_text)] if web_search_text else []),
            *build_notebook_ai_messages(source, attachments or []),
        ]
        if self.config.fallback:
            print(f"[fallback][router] sending {len(messages)} messages to {self.provider.name}/{self.provider.model}", flush=True)
        response = self.provider.chat(messages)
        return ChatResponse(
            content=response.content,
            provider=response.provider,
            model=response.model,
            metadata={
                **response.metadata,
                "workspace_context": {
                    "manifest_chars": context_pack.manifest_chars,
                    "evidence": [asdict(item) for item in context_pack.evidence],
                },
                "web_search": web_search_context,
            },
        )

    def rag_trust_contract_chat(self, source: str, attachments: list[dict] | None = None, *, deadline_ms: int = 30_000) -> ChatResponse:
        if self.config.fallback:
            print(f"[fallback][router] trust-contract chat source chars={len(source)} attachments={len(attachments or [])}", flush=True)
        context_pack = self.context_pack(source)
        messages = [
            ChatMessage(role="system", content=ai_control_prompt_text("router.system", SYSTEM_PROMPT)),
            *build_notebook_ai_messages(source, attachments or []),
        ]
        evidence: list[dict] = []
        if context_pack.text:
            evidence.append({
                "evidence_id": "workspace_context",
                "source": "workspace_context_pack",
                "text": context_pack.text,
                "trust": "workspace_context",
            })
        for index, item in enumerate(context_pack.evidence):
            evidence.append({
                "evidence_id": f"workspace_file_{index + 1}",
                "source": item.path,
                "text": f"{item.path}\n{item.reason}".strip(),
                "trust": item.kind,
            })
        result = run_trust_contract_chat_request(
            prompt=source,
            messages=messages,
            evidence=evidence,
            provider=self.provider,
            deadline_ms=deadline_ms,
        )
        response = chat_response_from_trust_result(result)
        return ChatResponse(
            content=response.content,
            provider=response.provider,
            model=response.model,
            metadata={
                **response.metadata,
                "workspace_context": {
                    "manifest_chars": context_pack.manifest_chars,
                    "evidence": [asdict(item) for item in context_pack.evidence],
                },
            },
        )
