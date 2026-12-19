"""Muse canon provider: the reference conversion oracle.

Arranges the code so AI functions call into the Muse API through the same
LLMProvider seam as every other provider. The API key is read from the
environment (secure storage in deployment) and is never mixed into channel
payloads; payloads carry scripts and meters, not secrets.

This provider is built to be able to fail, and to say how: missing key,
HTTP error, timeout, and malformed response are distinct CanonError kinds
so the smoke test can read the smoke instead of asserting success.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from collections.abc import Sequence

from main_computer.models import ChatMessage, ChatResponse
from main_computer.providers.base import LLMProvider

DEFAULT_BASE_URL = "https://api.meta.ai/v1"
DEFAULT_MODEL = "muse-wonder-1.0"


def deterministic_api_key(seed: str, *, channel: str = "canon") -> str:
    """Derive the API key deterministically from a seed.

    The smoke test assumes the API key is deterministic: same seed and
    channel always derive the same key, so probes are reproducible and
    the key never needs to be stored or mixed into channel payloads.
    Derivation is HMAC-SHA256 over a domain-separated label.
    """
    material = f"main-computer.muse-canon.v1:{channel}".encode("utf-8")
    return "mc-canon-" + hmac.new(seed.encode("utf-8"), material, hashlib.sha256).hexdigest()


def saved_api_key_path() -> Path:
    """Local saved-key file, gitignored under .main_computer/."""
    override = os.environ.get("MUSE_CANON_API_KEY_FILE")
    if override:
        return Path(override)
    return (Path(__file__).resolve().parents[2]
            / ".main_computer" / "muse_canon_api_key")


def load_saved_api_key() -> str:
    try:
        return saved_api_key_path().read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def save_api_key(api_key: str) -> dict:
    key = str(api_key or "").strip()
    if not key:
        raise ValueError("API key is empty")
    path = saved_api_key_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(key + "\n", encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(path)
    return api_key_status()


def clear_saved_api_key() -> dict:
    try:
        saved_api_key_path().unlink()
    except OSError:
        pass
    return api_key_status()


def api_key_status() -> dict:
    """Presence/source/masked suffix only; never return the key."""
    if os.environ.get("MUSE_CANON_API_KEY"):
        key, source = os.environ["MUSE_CANON_API_KEY"], "MUSE_CANON_API_KEY"
    elif load_saved_api_key():
        key, source = load_saved_api_key(), "saved-file"
    elif os.environ.get("MUSE_CANON_SEED"):
        key, source = deterministic_api_key(os.environ["MUSE_CANON_SEED"]), "MUSE_CANON_SEED"
    else:
        key, source = "", "missing"
    return {"present": bool(key), "source": source,
            "masked": ("..." + key[-4:]) if len(key) >= 4 else "",
            "saved_between_runs": source == "saved-file",
            "path": str(saved_api_key_path())}


class CanonError(RuntimeError):
    def __init__(self, kind: str, detail: str = ""):
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind
        self.detail = detail


class MuseCanonProvider(LLMProvider):
    name = "muse-canon"

    def __init__(self, *, api_key: str | None = None, seed: str | None = None,
                 channel: str = "canon", base_url: str | None = None,
                 model: str | None = None, timeout: float = 30.0):
        if api_key is not None:
            self.api_key = api_key
        elif seed is not None or os.environ.get("MUSE_CANON_SEED"):
            self.api_key = deterministic_api_key(seed or os.environ["MUSE_CANON_SEED"],
                                                 channel=channel)
        else:
            self.api_key = os.environ.get("MUSE_CANON_API_KEY", "") or load_saved_api_key()
        self.base_url = (base_url or os.environ.get("MUSE_CANON_BASE_URL", DEFAULT_BASE_URL)).rstrip("/")
        self.model = model or os.environ.get("MUSE_CANON_MODEL", DEFAULT_MODEL)
        self.timeout = timeout

    def chat(self, messages: Sequence[ChatMessage]) -> ChatResponse:
        if not self.api_key:
            # Missing API key: fall back to Ollama, the local table.
            # The conversion still happens, metered the same, but the
            # metadata says canon=False so deviation/audit never
            # mistakes a fallback answer for the reference.
            from main_computer.providers.ollama import OllamaProvider
            try:
                response = OllamaProvider().chat(messages)
            except Exception as exc:
                raise CanonError(
                    "missing_api_key",
                    f"no canon key and ollama fallback failed: {exc}") from exc
            # ChatResponse is a frozen dataclass: replace, never assign.
            import dataclasses
            return dataclasses.replace(
                response,
                metadata={**response.metadata, "canon": False,
                          "fallback": "ollama",
                          "fallback_reason": "missing_api_key"})
        payload = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self.api_key}"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise CanonError("http_error", f"{exc.code}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise CanonError("unreachable", str(exc)) from exc
        except (ValueError, UnicodeDecodeError) as exc:
            raise CanonError("malformed_response", str(exc)) from exc
        try:
            content = body["choices"][0]["message"]["content"]
            usage = body.get("usage", {})
        except (KeyError, IndexError, TypeError) as exc:
            raise CanonError("malformed_response", "no choices[0].message.content") from exc
        return ChatResponse(content=content, provider=self.name, model=self.model,
                            metadata={"usage": usage, "canon": True})
