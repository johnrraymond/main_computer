from __future__ import annotations

from main_computer.ai.context import chunk_evidence, redact_evidence, clip_text

"""RAG assisted thinking backend v4.

v4 keeps the v2/v3 safety contract but changes the slow defaults:
read-only RAG skips Docker verification, retrieval is one smaller pass by default,
model context is assembled from retrieved chunks instead of whole files, broad RAG
smoke-test query expansion is removed, and inner diagnostics are scrubbed/bounded.
"""

from dataclasses import dataclass, replace
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

from main_computer.providers import LLMProvider
from main_computer.ai.rag import control
from main_computer.ai.rag.control import (
    RagAssistedThinkingV2Result,
    RagAssistedThinkingV2Policy,
    RAG_ASSISTED_THINKING_V2_VERSION,
    RetrievalQualityReport,
    WebSearchFn,
)
from main_computer.ai.rag.activity import (
    ActivityAwareProvider,
    UnifiedRagActivityBus,
    _write_session_log,
)


RAG_ASSISTED_THINKING_V4_VERSION = "4.0"
_PATH_RE = re.compile(r"\b[\w./-]+\.(?:py|js|ts|tsx|json|md|toml|yaml|yml|html|css|txt|ps1|sh)\b", re.I)
_SYMBOL_RE = re.compile(r"\b(?:class|def|function)\s+([A-Za-z_][A-Za-z0-9_]*)|\b([A-Za-z_][A-Za-z0-9_]{3,})\(")


def utc_stamp() -> str:
    return datetime.now(tz=timezone.utc).strftime("%Y%m%d_%H%M%S")


def default_run_id() -> str:
    return f"rag_assisted_thinking_v4_{utc_stamp()}"


RAG_ASSISTED_THINKING_V3_VERSION = "3.0"


@dataclass(frozen=True)
class RagAssistedThinkingV3Policy(RagAssistedThinkingV2Policy):
    """Runtime policy for v3.

    This intentionally matches v2's knobs so route callers can upgrade without
    inventing a second request shape.
    """

    activity_filter: str = "ai"


class RagAssistedThinkingV3Result:
    def __init__(self, delegate: RagAssistedThinkingV2Result) -> None:
        self._delegate = delegate
        self.version = RAG_ASSISTED_THINKING_V3_VERSION
        self.mode = "rag_assisted_thinking_v3"

    def __getattr__(self, name: str) -> Any:
        return getattr(self._delegate, name)

    def as_dict(self) -> dict[str, Any]:
        data = self._delegate.as_dict()
        data["version"] = self.version
        data["previous_version"] = RAG_ASSISTED_THINKING_V2_VERSION
        data["mode"] = self.mode
        data["activity_filter"] = "ai"
        return data


@dataclass(frozen=True)
class RagAssistedThinkingV4Policy(RagAssistedThinkingV3Policy):
    max_retrieval_rounds: int = 1
    max_context_chars: int = 18_000
    max_candidates: int = 12
    max_chunks: int = 8
    max_context_files: int = 0
    max_file_chars: int = 0
    max_repair_prompt_chars: int = 45_000
    min_quality_score: float = 0.35
    skip_docker_for_read_only: bool = True
    use_retrieved_chunks_only: bool = True
    exact_evidence_required: bool = True
    scrub_harness_diagnostics: bool = True


class RagAssistedThinkingV4Result:
    def __init__(self, delegate: RagAssistedThinkingV2Result, *, optimizations: Mapping[str, Any] | None = None) -> None:
        self._delegate = delegate
        self.version = RAG_ASSISTED_THINKING_V4_VERSION
        self.previous_version = control.RAG_ASSISTED_THINKING_V2_VERSION
        self.mode = "rag_assisted_thinking_v4"
        self.optimizations = dict(optimizations or {})

    def __getattr__(self, name: str) -> Any:
        return getattr(self._delegate, name)

    def as_dict(self) -> dict[str, Any]:
        data = self._delegate.as_dict()
        data["version"] = self.version
        data["previous_version"] = self.previous_version
        data["mode"] = self.mode
        data["activity_filter"] = "ai"
        data["optimizations"] = dict(self.optimizations)
        return data


def _safe_rel(path: str) -> str:
    raw = str(path or "").replace("\\", "/").strip()
    while raw.startswith("./"):
        raw = raw[2:]
    parts = [part for part in raw.split("/") if part]
    if not parts or any(part == ".." or ":" in part for part in parts):
        return ""
    return "/".join(parts)


def _path_hints(prompt: str, queries: Sequence[str] | str | None = None) -> list[str]:
    text = " ".join([str(prompt or ""), " ".join(queries) if isinstance(queries, list) else str(queries or "")])
    return control._dedupe(_safe_rel(match) for match in _PATH_RE.findall(text) if _safe_rel(match))[:12]


def _symbol_hints(prompt: str) -> list[str]:
    found: list[str] = []
    for match in _SYMBOL_RE.finditer(str(prompt or "")):
        value = (match.group(1) or match.group(2) or "").strip()
        if value and value.lower() not in {"print", "return"}:
            found.append(value)
    return control._dedupe(found)[:8]


def build_v4_retrieval_queries(prompt: str, queries: Sequence[str] | str | None, intent: Any) -> list[str]:
    result: list[str] = []
    if isinstance(queries, str):
        raw_queries = [part.strip() for part in re.split(r"[\n;]+", queries) if part.strip()]
    else:
        raw_queries = [str(item).strip() for item in (queries or []) if str(item).strip()]
    for item in raw_queries:
        if len(item) <= 180:
            result.append(item)
    result.extend(_path_hints(prompt, queries))
    result.extend(_symbol_hints(prompt))

    lowered = str(prompt or "").lower()
    if "rag" in lowered:
        result.extend(
            [
                "run_rag_assisted_thinking_request orchestration",
                "_run_control evaluate_retrieval_quality build_v2_messages",
                "run_rag_harness DeterministicRagRetriever retrieve chunks",
                "viewport_routes_rag_assisted_thinking policy",
                "chat_ai_subprocess rag_assisted_thinking_v4",
            ]
        )
    if getattr(intent, "requires_file_change", False):
        result.append("complete replacement files allowed_write_paths auto_apply")
    if getattr(intent, "requires_execution_or_tests", False):
        result.append("docker verification executor tests")
    if not result and str(prompt or "").strip():
        result.append(str(prompt).strip()[:180])
    return control._dedupe(result)[:8]


def _scrub_text(text: str, *, limit: int = 1200) -> str:
    return clip_text(redact_evidence(text), limit, suffix="…")[0]


def _scrub_json(value: Any) -> Any:
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key, item in value.items():
            if str(key).lower() in {"content", "grounded_prompt"} and isinstance(item, str):
                result[key] = _scrub_text(item)
                if len(item) > 1200:
                    result[f"{key}_scrubbed_by_v4"] = True
            else:
                result[key] = _scrub_json(item)
        return result
    if isinstance(value, list):
        return [_scrub_json(item) for item in value]
    if isinstance(value, str):
        return redact_evidence(value)
    return value


def _scrub_harness_diagnostics(rag_result: Any | None) -> None:
    if rag_result is None:
        return
    root = Path(str(getattr(rag_result, "output_dir", "") or ""))
    if not root.exists():
        return
    for name in ("context_chunks.json", "run.json", "final_plan.json"):
        path = root / name
        if not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload = _scrub_json(payload)
            if isinstance(payload, dict):
                payload["diagnostics_scrubbed_by_v4"] = True
            path.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
        except Exception:
            pass
    grounded = root / "grounded_prompt.txt"
    if grounded.is_file():
        try:
            grounded.write_text(
                "RAG assisted thinking v4 scrubbed the full grounded prompt. "
                "Use context_chunks.json for bounded redacted evidence excerpts.\n",
                encoding="utf-8",
            )
        except Exception:
            pass


def _is_read_only(intent: Any) -> bool:
    return not bool(getattr(intent, "requires_file_change", False) or getattr(intent, "requires_execution_or_tests", False))


def _quality_with_v4_gates(base: RetrievalQualityReport, *, prompt: str, queries: Sequence[str] | str | None, intent: Any, context: Sequence[Mapping[str, Any]]) -> RetrievalQualityReport:
    evidence_paths = control._context_paths(context)
    missing = list(base.missing)
    warnings = list(base.warnings)
    flags = dict(base.flags)
    actions = control._dedupe([*base.retrieval_actions, "v4_exact_chunk_quality"])

    missing_hints = [path for path in _path_hints(prompt, queries) if path not in evidence_paths]
    if missing_hints:
        missing.append("explicit path evidence: " + ", ".join(missing_hints[:6]))
        flags["missing_explicit_path_evidence"] = True

    docs_only = bool(evidence_paths) and all(path.endswith(".md") or path in {"README.md", "ENVIRONMENT.md", "TODO.md"} for path in evidence_paths)
    if docs_only and getattr(intent, "needs_local_repo_context", False) and "rag" in str(prompt or "").lower():
        warnings.append("v4 retrieval evidence is documentation-heavy; source chunks may be needed for code-level claims")
        flags["documentation_heavy_evidence"] = True

    if getattr(intent, "rag_required", False) and not evidence_paths:
        missing.append("local retrieval chunk evidence")
        flags["missing_chunk_evidence"] = True

    score = min(float(base.score), 0.85)
    if evidence_paths:
        score = max(score, min(0.55, 0.25 + len(evidence_paths) / 20.0))
    if docs_only:
        score = min(score, 0.55)

    blocked = bool(base.generation_blocked or missing or score < 0.35)
    if getattr(base, "needs_clarification", False):
        status = "clarify"
    elif blocked:
        status = "retry_or_abstain"
    else:
        status = "sufficient"
    if blocked:
        flags["generation_blocked"] = True
        actions.append("block_generation")
    else:
        flags.pop("generation_blocked", None)
        actions.append("allow_grounded_generation")

    return RetrievalQualityReport(
        status=status,
        score=round(score, 3),
        sufficient=not blocked,
        needs_clarification=base.needs_clarification,
        generation_blocked=blocked,
        missing=control._dedupe(missing),
        warnings=control._dedupe(warnings),
        retrieval_actions=actions,
        searched_scopes=list(base.searched_scopes),
        evidence_paths=evidence_paths,
        dropped_paths=list(base.dropped_paths),
        flags=flags,
    )


def _effective_policy(prompt: str, queries: Sequence[str] | str | None, upload_ids: Sequence[str] | None, policy: RagAssistedThinkingV4Policy) -> RagAssistedThinkingV4Policy:
    intent = control.classify_request_intent(prompt, queries=queries, upload_ids=upload_ids)
    if policy.skip_docker_for_read_only and _is_read_only(intent) and policy.verify_before:
        return replace(policy, verify_before=False)
    return policy


def _optimizations(policy: RagAssistedThinkingV4Policy) -> dict[str, Any]:
    return {
        "chunks_only_context": bool(policy.use_retrieved_chunks_only),
        "skip_docker_for_read_only": bool(policy.skip_docker_for_read_only),
        "exact_evidence_required": bool(policy.exact_evidence_required),
        "scrub_harness_diagnostics": bool(policy.scrub_harness_diagnostics),
        "max_retrieval_rounds": int(policy.max_retrieval_rounds),
    }


def run_rag_assisted_thinking_request(
    *,
    prompt: str,
    repo_dir: Path | str = ".",
    provider: LLMProvider | None = None,
    rag_provider: LLMProvider | None = None,
    activity_bus: Any | None = None,
    queries: list[str] | str | None = None,
    upload_ids: list[str] | None = None,
    run_id: str | None = None,
    output_root: Path | str | None = None,
    policy: RagAssistedThinkingV3Policy | RagAssistedThinkingV4Policy | None = None,
    web_search_fn: WebSearchFn | None = None,
    mode: str = "rag_assisted_thinking_v4",
) -> RagAssistedThinkingV3Result | RagAssistedThinkingV4Result:
    if mode not in {"rag_assisted_thinking_v3", "rag_assisted_thinking_v4"}:
        raise ValueError(f"Unsupported RAG mode: {mode}")
    is_v4 = mode == "rag_assisted_thinking_v4"
    version = "v4" if is_v4 else "v3"
    if provider is None:
        raise ValueError(f"provider is required for RAG-assisted thinking {version}")
    run_id = run_id or (default_run_id() if is_v4 else f"rag_assisted_thinking_v3_{utc_stamp()}")
    if is_v4:
        if policy is not None and not isinstance(policy, RagAssistedThinkingV4Policy):
            raise TypeError("v4 requires RagAssistedThinkingV4Policy")
        requested_policy = policy or RagAssistedThinkingV4Policy()
        policy = _effective_policy(prompt, queries, upload_ids, requested_policy)
        docker_before_skipped_for_read_only = bool(
            requested_policy.docker_enabled and requested_policy.verify_before
            and not policy.verify_before and requested_policy.skip_docker_for_read_only
        )
        opts = _optimizations(policy)
    else:
        policy = policy or RagAssistedThinkingV3Policy()
        docker_before_skipped_for_read_only = False
        opts = {}
    option_data = {"optimizations": opts} if is_v4 else {}
    repo_path = Path(repo_dir).resolve()
    base_output = Path(output_root).resolve() if output_root else repo_path / "diagnostics_output" / ("rag_assisted_thinking_v4_runs" if is_v4 else "rag_assisted_thinking_v2_runs")
    log_file = str(base_output / f"{run_id}.session.jsonl")
    _write_session_log(
        log_file,
        {
            "event": "prompt",
            "run_id": run_id,
            "mode": mode,
            "prompt": prompt,
            "queries": queries,
            "upload_ids": upload_ids,
            "repo_dir": str(repo_path),
            "provider": getattr(provider, "name", ""),
            "model": getattr(provider, "model", ""),
            "policy": policy.as_dict(),
            **option_data,
        },
    )

    unified_activity = UnifiedRagActivityBus(
        activity_bus,
        run_id=run_id,
        log_file=log_file,
        activity_tag=f"rag-assisted-thinking-{version}",
    )
    wrapped_provider = ActivityAwareProvider(provider, unified_activity, run_id=run_id)
    wrapped_rag_provider = ActivityAwareProvider(rag_provider, unified_activity, run_id=run_id) if rag_provider is not None else None

    unified_activity.record(
        source=f"rag-assisted-thinking-{version}",
        kind="ai",
        time_model="parallel",
        severity="info",
        title=f"AI RAG backend {version} started",
        message=control._preview(prompt),
        status="running",
        tags=["ai", "rag", "thinking", "local-ai", "run", version],
        data={
            "run_id": run_id,
            "mode": mode,
            "activity_filter": "ai",
            "log_file": log_file,
            "output_dir": str(base_output / run_id),
            "docker_enabled": bool(policy.docker_enabled),
            "raw_thinking_exposed": False,
            "running_text": f"RAG-assisted thinking {version} backend running",
            "rag_type": "run",
            **option_data,
        },
    )

    def refine_quality(base: RetrievalQualityReport, *, prompt: str, intent: Any, retrieved_context: Sequence[Mapping[str, Any]]) -> RetrievalQualityReport:
        if not policy.exact_evidence_required or policy.self_contained_benchmark_mode or control.is_self_contained_recreation_benchmark(prompt):
            return base
        return _quality_with_v4_gates(base, prompt=prompt, queries=queries, intent=intent, context=retrieved_context)

    result = control._run_control(
        prompt=prompt, repo_dir=repo_dir, provider=wrapped_provider,
        rag_provider=wrapped_rag_provider, activity_bus=unified_activity,
        queries=queries, upload_ids=upload_ids, run_id=run_id,
        output_root=output_root, policy=policy, web_search_fn=web_search_fn,
        build_queries=build_v4_retrieval_queries if is_v4 else None,
        context_from_result=chunk_evidence if is_v4 and policy.use_retrieved_chunks_only else None,
        transform_result=_scrub_harness_diagnostics if is_v4 and policy.scrub_harness_diagnostics else None,
        refine_quality=refine_quality if is_v4 else None,
    )

    if docker_before_skipped_for_read_only and not any("skipped Docker before verification" in str(item) for item in result.warnings):
        result.warnings.append("v4 skipped Docker before verification for read-only RAG")
    wrapped = RagAssistedThinkingV4Result(result, optimizations=opts) if is_v4 else RagAssistedThinkingV3Result(result)
    unified_activity.record(
        source=f"rag-assisted-thinking-{version}",
        kind="ai",
        time_model="parallel",
        severity="info" if result.ok else "error",
        title=f"AI RAG backend {version} finished",
        message=f"status={result.status}; proposed={len(result.proposed_paths)}; written={len(result.written_paths)}",
        status=result.status,
        tags=["ai", "rag", "thinking", "local-ai", "run", version, "completed" if result.ok else "failed"],
        data={
            "run_id": run_id,
            "mode": mode,
            "activity_filter": "ai",
            "ok": result.ok,
            "status": result.status,
            "output_dir": result.output_dir,
            "log_file": log_file,
            "proposed_paths": result.proposed_paths,
            "written_paths": result.written_paths,
            "docker_before_ok": result.docker_before.ok if result.docker_before else None,
            "docker_after_ok": result.docker_after.ok if result.docker_after else None,
            "raw_thinking_exposed": False,
            "ran_text": f"RAG-assisted thinking {version} finished with status={result.status}",
            "rag_type": "run",
            **option_data,
        },
    )
    return wrapped

