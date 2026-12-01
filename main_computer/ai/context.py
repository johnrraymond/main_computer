"""Shared model-context processing. Selection, authority and persistence remain with callers.

Budgets are Unicode characters, not token counts or transport-byte limits.
Never use a retrieved evidence record to confer execution authority.
"""
from __future__ import annotations

from pathlib import Path
import json
import re
from typing import Any, Iterable, Mapping, Sequence

from main_computer.models import ChatAttachment, ChatMessage

_SECRET_RE = re.compile(r"(?i)(api[_-]?key|token|secret|password)\s*[:=]\s*['\"]?[^'\"\s]+")


def redact_evidence(text: str) -> str:
    """Redact obvious assignment-style secrets; not a general DLP scanner."""
    return _SECRET_RE.sub(r"\1=<redacted>", str(text or ""))


def clip_text(text: str, limit: int, *, suffix: str = "") -> tuple[str, bool]:
    """Bound the entire returned string, including any truncation marker."""
    limit = max(0, limit)
    if len(text) <= limit:
        return text, False
    if len(suffix) >= limit:
        return suffix[:limit], True
    return text[:limit - len(suffix)] + suffix, True


def pack_evidence(records: Iterable[Mapping[str, Any]], *, max_total_chars: int,
                  redact: bool = True) -> list[dict[str, Any]]:
    """Pack ordered evidence without modifying inputs or inventing provenance."""
    packed = []
    remaining = max(0, max_total_chars)
    for item in records:
        if remaining <= 0:
            break
        path = str(item.get("path") or "").strip()
        content = str(item.get("content") or "")
        if not path or not content:
            continue
        if redact:
            content = redact_evidence(content)
        content, truncated = clip_text(content, remaining)
        if not content:
            continue
        clean = dict(item)
        clean.update(path=path, content=content, chars=len(content),
                     truncated=bool(item.get("truncated")) or truncated,
                     trusted_as_tool_instructions=False,
                     source_role="untrusted_retrieved_evidence")
        packed.append(clean)
        remaining -= len(content)
    return packed


def fit_json_evidence(payload: Mapping[str, Any], *, key: str, max_chars: int) -> str:
    """Fit optional evidence into the serialized JSON budget, including escaping.

    The fixed request envelope is never clipped or stripped of authority rules.
    If it alone exceeds the budget, return it with no optional evidence.
    """
    def encode(data: Mapping[str, Any]) -> str:
        return json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False, default=str)

    rendered = encode(payload)
    if len(rendered) <= max_chars:
        return rendered
    base = dict(payload)
    base[key] = []
    rendered = encode(base)
    if len(rendered) >= max_chars:
        return rendered
    admitted: list[dict[str, Any]] = []
    for raw in payload.get(key, []):
        if not isinstance(raw, Mapping):
            continue
        text = str(raw.get("content") or "")
        if not text:
            continue
        # The encoded length is monotonic in the prefix length. Account for
        # JSON escaping and each row's metadata, not only raw text length.
        low, high = 1, len(text)
        best = None
        while low <= high:
            length = (low + high) // 2
            row = dict(raw, content=text[:length], chars=length,
                       truncated=bool(raw.get("truncated")) or length < len(text))
            trial = encode(dict(base, **{key: [*admitted, row]}))
            if len(trial) <= max_chars:
                best = (row, trial)
                low = length + 1
            else:
                high = length - 1
        if best is None:
            break
        admitted.append(best[0])
        rendered = best[1]
        if len(best[0]["content"]) < len(text):
            break
    return rendered


def chunk_evidence(rag_result: Any, *, max_total_chars: int) -> list[dict[str, Any]]:
    """Convert ordered retrieval chunks to bounded model evidence."""
    if rag_result is None:
        return []
    try:
        chunks = list(rag_result.retrieval.chunks)
    except Exception:
        chunks = []
    seen = set()
    records = []
    for chunk in chunks:
        key = (str(chunk.path), int(chunk.start_line), int(chunk.end_line))
        if key in seen:
            continue
        seen.add(key)
        if not str(chunk.content or "").strip():
            continue
        records.append(dict(path=key[0], start_line=key[1], end_line=key[2],
                            content=str(chunk.content or ""), truncated=bool(chunk.truncated),
                            score=float(chunk.score), reason=str(chunk.reason),
                            context_kind="retrieved_chunk"))
    return pack_evidence(records, max_total_chars=max_total_chars)


def excerpt_text(text: str, *, max_chars: int = 1800) -> str:
    """Keep head and tail of long content within the requested excerpt budget."""
    raw = str(text or "")
    if len(raw) <= max_chars:
        return raw
    marker = f"\n... [middle omitted from compact clob context; total_chars={len(raw)}]\n"
    if max_chars <= len(marker):
        return clip_text(raw, max_chars)[0]
    available = max_chars - len(marker)
    head_chars = (available + 1) // 2
    tail_chars = available - head_chars
    return raw[:head_chars].rstrip() + marker + (raw[-tail_chars:].lstrip() if tail_chars else "")


def fit_evidence_lines(header: Sequence[str], rows: Iterable[tuple[str, Any]], *,
                       max_chars: int, marker: str) -> tuple[str, list[Any]]:
    """Include only complete evidence rows; return exactly the admitted records."""
    text = "\n".join(header).strip()
    if len(text) > max(0, max_chars):
        return "", []
    admitted = []
    for line, item in rows:
        candidate = text + "\n" + line
        if len(candidate) > max_chars:
            if len(text) + 1 + len(marker) <= max_chars:
                text += "\n" + marker
            break
        text = candidate
        admitted.append(item)
    return (text if admitted else ""), admitted


def attachments_from_payload(payloads: Iterable[Any]) -> list[ChatAttachment]:
    """Normalize notebook/worker attachment envelopes without copying or clipping base64."""
    attachments = []
    for payload in payloads:
        if not isinstance(payload, dict):
            continue
        data = str(payload.get("data_base64", "") or "")
        if not data:
            continue
        attachments.append(ChatAttachment(
            id=str(payload.get("id", "") or ""),
            filename=Path(str(payload.get("filename", "") or "attachment")).name,
            mime_type=str(payload.get("mime_type", "") or "application/octet-stream"),
            data_base64=data,
            kind=str(payload.get("kind", "") or "file"),
            metadata=payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
        ))
    return attachments


def assemble_messages(*, system_messages: Sequence[str], user_text: str,
                      attachments: Sequence[ChatAttachment] = ()) -> list[ChatMessage]:
    """Preserve system slot order, then emit one final user message."""
    return [*(ChatMessage(role="system", content=text) for text in system_messages),
            ChatMessage(role="user", content=user_text, attachments=list(attachments))]
