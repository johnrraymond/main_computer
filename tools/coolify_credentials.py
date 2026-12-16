"""Shared Coolify credential reference resolution; no deployment authority."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Mapping

_PLACEHOLDER_PREFIX = "<"
_TOKEN_KEYS = ("api_token", "token", "coolify_token")
_TOKEN_ENV_KEYS = ("api_token_env", "token_env", "coolify_token_env")
_TOKEN_FILE_KEYS = ("api_token_file", "token_file", "coolify_token_file")


class CoolifyTokenResolutionError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _known_text(value: object) -> str:
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if not text or (text.startswith(_PLACEHOLDER_PREFIX) and text.endswith(">")):
        return ""
    return text


def _first_known(payload: Mapping[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = _known_text(payload.get(key))
        if value:
            return value
    return ""


def resolve_token(payload: Mapping[str, Any], prefix: str, *, base_dir: Path | None) -> tuple[str, str]:
    token = _first_known(payload, _TOKEN_KEYS)
    if token:
        key = next(key for key in _TOKEN_KEYS if _known_text(payload.get(key)))
        return token, f"private-state:{prefix}.{key}"

    env_name = _first_known(payload, _TOKEN_ENV_KEYS)
    if env_name:
        value = str(os.environ.get(env_name) or "").strip()
        if not value:
            raise CoolifyTokenResolutionError(
                code="TOKEN_ENV_EMPTY",
                message=f"private token env var {env_name!r} is unset or empty",
            )
        key = next(key for key in _TOKEN_ENV_KEYS if _known_text(payload.get(key)))
        return value, f"private-state:{prefix}.{key}->env:{env_name}"

    raw_file = _first_known(payload, _TOKEN_FILE_KEYS)
    if raw_file:
        path = Path(raw_file)
        if not path.is_absolute() and base_dir is not None:
            path = base_dir / path
        try:
            value = path.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise CoolifyTokenResolutionError(
                code="TOKEN_FILE_UNREADABLE",
                message=f"could not read Coolify token file {path}: {exc}",
            ) from exc
        if not value:
            raise CoolifyTokenResolutionError(
                code="TOKEN_FILE_EMPTY",
                message=f"Coolify token file is empty: {path}",
            )
        key = next(key for key in _TOKEN_FILE_KEYS if _known_text(payload.get(key)))
        return value, f"private-state:{prefix}.{key}->file:{path}"
    return "", ""
