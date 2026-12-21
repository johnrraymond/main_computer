from __future__ import annotations

import json
import os
import re
import secrets
import platform
import sys
import threading
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Protocol

from main_computer.foundationdb_native_client_activation import activate_native_client_directory

from main_computer.stable_hub_ring0 import Ring0Registry, Ring0PassError
from main_computer.hub_credit_indexer import wallet_account_id
from main_computer.multisession_key_signing import (
    normalize_address,
    normalize_chain_id,
    verify_personal_sign_blob,
)


STABLE_MSK_STORE_VERSION = "main-computer-stable-hub-multisession-keys-v1"
STABLE_MSK_SIGNED_REQUEST_MAX_AGE_MINUTES = 15
# Stable bearer keys have a fixed lifetime distinct from the brief wallet
# signature used to issue them. Existing keys use created_at for expiry.
STABLE_MSK_KEY_LIFETIME = timedelta(days=7)
STABLE_MSK_USER_SLUG_MIN_CHARS = 32
STABLE_MSK_USER_SLUG_MAX_CHARS = 256
STABLE_MSK_HUB_SLUG_BYTES = 32
STABLE_MSK_FDB_TRANSACTION_TIMEOUT_MS = int(os.environ.get("MAIN_COMPUTER_STABLE_HUB_FDB_TIMEOUT_MS", "5000"))
STABLE_MSK_FDB_RETRY_LIMIT = int(os.environ.get("MAIN_COMPUTER_STABLE_HUB_FDB_RETRY_LIMIT", "1"))
_STABLE_MSK_SLUG_RE = re.compile(r"^[A-Za-z0-9_-]+$")


class StableHubMultiSessionKeyError(ValueError):
    """Raised when a stable Hub multi-session key request is malformed."""


class StableHubMultiSessionKeyStore(Protocol):
    def load(self) -> dict[str, Any]:
        ...

    def save(self, data: dict[str, Any]) -> None:
        ...


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _without_saved_authorization(record: dict[str, Any]) -> dict[str, Any]:
    """Keep verified MSK facts, never persist the replayable wallet authorization.

    The verified wallet, chain, request hash and key identifier are sufficient
    for key validation and idempotency. Signed blobs and their full messages
    aren't required after the signature has been verified in memory.
    """
    clean = dict(record)
    clean.pop("signed_request", None)
    clean.pop("signed_message", None)
    clean.pop("signature", None)
    return clean


def _redact_saved_authorizations_document(data: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Remove obsolete wallet signature material without touching MSK authority."""
    clean = dict(data)
    keys = data.get("keys")
    removed = 0
    if isinstance(keys, dict):
        cleaned_keys = dict(keys)
        for key_id, record in keys.items():
            if not isinstance(record, dict):
                continue
            cleaned = _without_saved_authorization(record)
            if cleaned != record:
                removed += 1
                cleaned_keys[key_id] = cleaned
        clean["keys"] = cleaned_keys
    return clean, removed


def _normalize_store(data: dict[str, Any] | None) -> dict[str, Any]:
    clean = dict(data) if isinstance(data, dict) else {}
    keys = clean.get("keys")
    if not isinstance(keys, dict):
        keys = {}
    clean["keys"] = {str(key): _without_saved_authorization(value) for key, value in keys.items() if isinstance(value, dict)}
    clean.setdefault("version", STABLE_MSK_STORE_VERSION)
    return clean


class InMemoryStableMultiSessionKeyStore:
    """Small shared test/dev store for stable Hub MSK records."""

    def __init__(self, initial: dict[str, Any] | None = None) -> None:
        self._data = _normalize_store(initial)
        self._lock = threading.Lock()
        self._ring0_records = {}

    def ring0_transaction(self, scope, action):
        with self._lock:
            staged = dict(self._ring0_records)
            def get(kind, key):
                value = staged.get((*scope, kind, key))
                return dict(value) if value else None
            def put(kind, key, value):
                k = (*scope, kind, key)
                if value is None:
                    staged.pop(k, None)
                else:
                    staged[k] = dict(value)
            result = action(get, put)
            self._ring0_records = staged
            return result

    def load(self) -> dict[str, Any]:
        with self._lock:
            return json.loads(json.dumps(self._data))

    def save(self, data: dict[str, Any]) -> None:
        with self._lock:
            self._data = _normalize_store(data)

    def revoke_key_record(self, *, key_id: str, wallet_address: str) -> dict[str, Any] | None:
        with self._lock:
            record = self._data["keys"].get(key_id)
            if not isinstance(record, dict) or record.get("wallet_address") != wallet_address:
                return None
            record = dict(record)
            record["status"] = "revoked"
            record["revoked_at"] = record.get("revoked_at") or _utc_now()
            self._data["keys"][key_id] = record
            return dict(record)


class JsonStableMultiSessionKeyStore:
    """File-backed store used only when a topology explicitly asks for local-json."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    def load(self) -> dict[str, Any]:
        with self._lock:
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                raw = {}
            return _normalize_store(raw if isinstance(raw, dict) else {})

    def save(self, data: dict[str, Any]) -> None:
        clean = _normalize_store(data)
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(clean, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


    def redact_stored_authorizations(self, *, execute: bool = False) -> dict[str, Any]:
        """Explicit one-time cleanup; preview by default, never print signatures."""
        with self._lock:
            if not self.path.exists():
                return {"backend": "local-json", "records_scanned": 0, "records_redacted": 0, "executed": execute}
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise StableHubMultiSessionKeyError("MSK JSON store must contain an object")
            cleaned, count = _redact_saved_authorizations_document(raw)
            if execute and count:
                # Replace atomically without exposing signature-bearing content
                # in logs or temporary plaintext copies of the new document.
                import tempfile
                temp_path: Path | None = None
                try:
                    with tempfile.NamedTemporaryFile(
                        mode="w", encoding="utf-8", dir=self.path.parent,
                        prefix=".msk-redacted-", suffix=".tmp", delete=False,
                    ) as temp:
                        temp_path = Path(temp.name)
                        temp.write(json.dumps(cleaned, ensure_ascii=False, sort_keys=True, indent=2))
                        temp.flush()
                        os.fsync(temp.fileno())
                    os.chmod(temp_path, self.path.stat().st_mode)
                    os.replace(temp_path, self.path)
                finally:
                    if temp_path is not None:
                        temp_path.unlink(missing_ok=True)
            return {
                "backend": "local-json",
                "records_scanned": len(raw.get("keys", {})) if isinstance(raw.get("keys"), dict) else 0,
                "records_redacted": count,
                "executed": execute,
            }


@dataclass(frozen=True)
class _NativeClientTarget:
    runtime_id: str
    library_name: str


def _native_client_target() -> _NativeClientTarget | None:
    machine = platform.machine().lower()
    if sys.platform == "win32":
        if sys.maxsize <= 2**32:
            return None
        if machine in {"amd64", "x86_64"} or machine.endswith("64"):
            return _NativeClientTarget("win-x64", "fdb_c.dll")
        return None
    if sys.platform.startswith("linux"):
        if machine in {"amd64", "x86_64"}:
            return _NativeClientTarget("linux-x64", "libfdb_c.so")
        if machine in {"aarch64", "arm64"}:
            return _NativeClientTarget("linux-arm64", "libfdb_c.so")
        return None
    if sys.platform == "darwin":
        if machine in {"aarch64", "arm64"}:
            return _NativeClientTarget("osx-arm64", "libfdb_c.dylib")
        return None
    return None


def _activate_cached_foundationdb_native_client(repo_root: Path) -> Path | None:
    target = _native_client_target()
    if target is None:
        return None

    base = repo_root.resolve() / ".foundationdb" / "native-client"
    if not base.exists():
        return None

    candidates = sorted(base.glob(f"*/{target.runtime_id}/{target.library_name}"), reverse=True)
    if not candidates:
        return None

    library = candidates[0]
    native_dir = str(library.parent)
    activate_native_client_directory(native_dir)
    return library


def _fdb_value_bytes(value: Any) -> bytes | None:
    if value is None:
        return None
    raw = getattr(value, "value", value)
    if raw is None:
        return None
    if isinstance(raw, bytes):
        return raw
    try:
        return bytes(raw)
    except TypeError:
        return None


def _json_dumps(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _json_loads(raw: Any) -> dict[str, Any] | None:
    data = _fdb_value_bytes(raw)
    if data is None:
        return None
    payload = json.loads(data.decode("utf-8"))
    return payload if isinstance(payload, dict) else None


def _configure_fdb_transaction_safety(tr: Any) -> None:
    options = getattr(tr, "options", None)
    if options is None:
        return
    timeout = max(1, int(STABLE_MSK_FDB_TRANSACTION_TIMEOUT_MS))
    retry_limit = max(0, int(STABLE_MSK_FDB_RETRY_LIMIT))
    set_timeout = getattr(options, "set_timeout", None)
    if callable(set_timeout):
        set_timeout(timeout)
    set_retry_limit = getattr(options, "set_retry_limit", None)
    if callable(set_retry_limit):
        set_retry_limit(retry_limit)


class FoundationDbStableMultiSessionKeyStore:
    """Shared stable Hub MSK store backed by the topology's FoundationDB cluster.

    MSK issuance is on the hot path for long Stable Hub lab runs.  The first
    implementation stored every MSK in one logical JSON document, and the
    follow-up chunked that document.  Chunking fixed the single-value ceiling,
    but issuing one new key still had to load/rewrite the whole historical MSK
    document.  Store new keys as independent FDB records plus a signed-request
    hash index so issuing or validating one MSK stays bounded as the namespace
    grows.
    """

    def __init__(
        self,
        *,
        cluster_file: str | Path,
        namespace: str,
        repo_root: str | Path = ".",
        api_version: int = 740,
    ) -> None:
        self.cluster_file = Path(cluster_file)
        self.namespace = str(namespace or "").strip()
        if not self.namespace:
            raise StableHubMultiSessionKeyError("storage.namespace is required for FoundationDB MSK storage.")
        self.repo_root = Path(repo_root)
        self.api_version = int(api_version)
        self.native_client_library: Path | None = None
        self._lock = threading.Lock()
        self._opened = False
        self._fdb: Any = None
        self._db: Any = None

    @property
    def backend_name(self) -> str:
        return "foundationdb"

    def _open(self) -> None:
        if self._opened:
            return

        with self._lock:
            if self._opened:
                return

            self.native_client_library = _activate_cached_foundationdb_native_client(self.repo_root)
            try:
                import fdb  # type: ignore
            except Exception as exc:  # pragma: no cover - depends on local FDB install
                raise RuntimeError(
                    "Stable Hub MSK storage requires the foundationdb Python package for this topology."
                ) from exc

            try:
                fdb.api_version(self.api_version)
            except Exception as exc:  # pragma: no cover - depends on local FDB process state
                message = str(exc).lower()
                if "api version" not in message or "already" not in message:
                    raise RuntimeError(f"Could not activate FoundationDB API version {self.api_version}.") from exc

            import fdb.tuple  # type: ignore  # noqa: F401

            try:
                self._db = fdb.open(cluster_file=str(self.cluster_file))
            except Exception as exc:  # pragma: no cover - depends on local FDB install
                raise RuntimeError(f"Could not open FoundationDB cluster file {self.cluster_file}.") from exc

            self._fdb = fdb
            self._opened = True

    def ring0_transaction(self, scope, action, *, transaction=None):
        self._open()
        def key(kind, identity):
            return self._fdb.tuple.pack((self.namespace, "stable-hub", "ring0-passes", *scope, kind, identity))
        def apply(tr):
            def get(kind, identity):
                return _json_loads(tr[key(kind, identity)].wait())
            def put(kind, identity, value):
                if value is None:
                    del tr[key(kind, identity)]
                else:
                    tr[key(kind, identity)] = _json_dumps(value)
            return action(get, put)
        if transaction is not None:
            return apply(transaction)
        @self._fdb.transactional
        def _tx(tr):
            _configure_fdb_transaction_safety(tr)
            return apply(tr)
        return _tx(self._db)

    def _legacy_key(self) -> bytes:
        self._open()
        return self._fdb.tuple.pack((self.namespace, "stable-hub", "multisession_keys"))

    def _legacy_chunk_meta_key(self) -> bytes:
        self._open()
        return self._fdb.tuple.pack((self.namespace, "stable-hub", "multisession_keys", "chunks", "meta"))

    def _legacy_chunk_key(self, index: int) -> bytes:
        self._open()
        return self._fdb.tuple.pack((self.namespace, "stable-hub", "multisession_keys", "chunks", int(index)))

    def _record_key(self, key_id: str) -> bytes:
        self._open()
        return self._fdb.tuple.pack((self.namespace, "stable-hub", "multisession_keys", "records", str(key_id)))

    def _hash_key(self, signed_request_hash: str) -> bytes:
        self._open()
        return self._fdb.tuple.pack(
            (self.namespace, "stable-hub", "multisession_keys", "signed_request_hash", str(signed_request_hash))
        )

    def _records_range(self) -> Any:
        self._open()
        return self._fdb.tuple.range((self.namespace, "stable-hub", "multisession_keys", "records"))

    def _key(self) -> bytes:
        # Backward-compatible name for older tests/helpers that referenced the
        # original single-value store key.
        return self._legacy_key()

    def redact_stored_authorizations(self, *, execute: bool = False) -> dict[str, Any]:
        """Explicit and resumable cleanup of old FDB MSK signature copies.

        Indexed records are processed in bounded transactions. Legacy whole-
        document and chunked records are also redacted without changing the
        record-index or any authorization, wallet, key or revocation fields.
        Preview performs reads only. No raw request or signature is logged.
        """
        self._open()
        key_range = self._records_range()
        records_scanned = 0
        records_redacted = 0
        start = key_range.start

        @self._fdb.transactional
        def _record_batch(tr: Any, begin: bytes) -> tuple[int, bytes | None, int]:
            _configure_fdb_transaction_safety(tr)
            entries = list(tr.get_range(begin, key_range.stop, limit=20))
            changed = 0
            for entry in entries:
                record = _json_loads(entry.value)
                if not isinstance(record, dict):
                    raise StableHubMultiSessionKeyError("malformed indexed MSK record")
                clean = _without_saved_authorization(record)
                if clean != record:
                    changed += 1
                    if execute:
                        tr[entry.key] = _json_dumps(clean)
            return len(entries), bytes(entries[-1].key) if entries else None, changed

        while True:
            count, last, changed = _record_batch(self._db, start)
            records_scanned += count
            records_redacted += changed
            if not last or count < 20:
                break
            start = last + b"\x00"  # Lexicographically after last FDB key.

        @self._fdb.transactional
        def _legacy_cleanup(tr: Any) -> dict[str, int]:
            _configure_fdb_transaction_safety(tr)
            counts = {"legacy_records_redacted": 0, "legacy_chunks_redacted": 0}
            legacy_key = self._legacy_key()
            raw = _fdb_value_bytes(tr[legacy_key].wait())
            if raw is not None:
                document = json.loads(raw.decode("utf-8"))
                if not isinstance(document, dict):
                    raise StableHubMultiSessionKeyError("malformed legacy MSK document")
                clean, changed = _redact_saved_authorizations_document(document)
                counts["legacy_records_redacted"] = changed
                if execute and changed:
                    tr[legacy_key] = _json_dumps(clean)

            meta_key = self._legacy_chunk_meta_key()
            meta = _json_loads(tr[meta_key].wait()) or {}
            count = int(meta.get("chunk_count") or 0)
            if count < 0 or count > 10000:
                raise StableHubMultiSessionKeyError("invalid legacy MSK chunk count")
            if count:
                chunks = []
                for index in range(count):
                    chunk = _fdb_value_bytes(tr[self._legacy_chunk_key(index)].wait())
                    if chunk is None:
                        raise StableHubMultiSessionKeyError("missing legacy MSK chunk")
                    chunks.append(chunk)
                document = json.loads(b"".join(chunks).decode("utf-8"))
                if not isinstance(document, dict):
                    raise StableHubMultiSessionKeyError("malformed chunked MSK document")
                clean, changed = _redact_saved_authorizations_document(document)
                counts["legacy_chunks_redacted"] = changed
                if execute and changed:
                    raw_clean = _json_dumps(clean)
                    new_chunks = [raw_clean[i:i+60000] for i in range(0, len(raw_clean), 60000)]
                    for index, chunk in enumerate(new_chunks):
                        tr[self._legacy_chunk_key(index)] = chunk
                    for index in range(len(new_chunks), count):
                        del tr[self._legacy_chunk_key(index)]
                    tr[meta_key] = _json_dumps({**meta, "chunk_count": len(new_chunks)})
            return counts

        legacy = _legacy_cleanup(self._db)
        return {
            "backend": "foundationdb",
            "records_scanned": records_scanned,
            "records_redacted": records_redacted,
            **legacy,
            "executed": execute,
        }

    def _decode_key_id(self, raw: Any) -> str:
        data = _fdb_value_bytes(raw)
        if data is None:
            return ""
        return data.decode("utf-8")

    def _load_legacy_document_in_transaction(self, tr: Any) -> dict[str, Any]:
        """Read the old one-document MSK formats for manual migration/status only.

        Hot issue/validate paths do not call this.  It remains here so a lab with
        pre-record-store data can still be inspected or manually rewritten with
        save(load()) if needed.
        """

        meta = _json_loads(tr[self._legacy_chunk_meta_key()].wait()) or {}
        chunk_count = int(meta.get("chunk_count") or 0) if isinstance(meta, dict) else 0
        if chunk_count > 0:
            parts: list[bytes] = []
            for index in range(chunk_count):
                chunk = _fdb_value_bytes(tr[self._legacy_chunk_key(index)].wait())
                if chunk is None:
                    raise RuntimeError(f"Stable Hub MSK FDB legacy chunk {index} is missing.")
                parts.append(chunk)
            payload = json.loads(b"".join(parts).decode("utf-8"))
            return _normalize_store(payload if isinstance(payload, dict) else {})

        return _normalize_store(_json_loads(tr[self._legacy_key()].wait()) or {})

    def get_key_record(self, key_id: str) -> dict[str, Any] | None:
        self._open()
        clean_key_id = str(key_id or "").strip()
        if not clean_key_id:
            return None

        @self._fdb.transactional
        def _tx(tr: Any) -> dict[str, Any] | None:
            _configure_fdb_transaction_safety(tr)
            record = _json_loads(tr[self._record_key(clean_key_id)].wait())
            if isinstance(record, dict):
                return _without_saved_authorization(record)
            return None

        try:
            return _tx(self._db)
        except Exception as exc:  # pragma: no cover - depends on live FDB timing/state
            raise RuntimeError(
                "FoundationDB MSK record lookup failed or timed out. "
                f"cluster_file={self.cluster_file} namespace={self.namespace} "
                f"timeout_ms={STABLE_MSK_FDB_TRANSACTION_TIMEOUT_MS} key_id={clean_key_id}"
            ) from exc

    def create_key_record_if_absent(
        self,
        *,
        signed_request_hash: str,
        record: dict[str, Any],
    ) -> dict[str, Any]:
        self._open()
        clean_hash = str(signed_request_hash or "").strip()
        key_id = str(record.get("id") or "").strip()
        if not clean_hash:
            raise StableHubMultiSessionKeyError("signed_request_hash is required.")
        if not key_id:
            raise StableHubMultiSessionKeyError("multi-session key id is required.")

        payload = _without_saved_authorization(record)
        payload["signed_request_hash"] = clean_hash

        @self._fdb.transactional
        def _tx(tr: Any) -> dict[str, Any]:
            _configure_fdb_transaction_safety(tr)

            existing_key_id = self._decode_key_id(tr[self._hash_key(clean_hash)].wait())
            if existing_key_id:
                existing = _json_loads(tr[self._record_key(existing_key_id)].wait())
                if isinstance(existing, dict):
                    return {"record": _without_saved_authorization(existing), "idempotent": True}

            existing_same_id = _json_loads(tr[self._record_key(key_id)].wait())
            if isinstance(existing_same_id, dict):
                if existing_same_id.get("signed_request_hash") == clean_hash:
                    return {"record": _without_saved_authorization(existing_same_id), "idempotent": True}
                raise StableHubMultiSessionKeyError("multi-session key id collision.")

            tr[self._record_key(key_id)] = _json_dumps(payload)
            tr[self._hash_key(clean_hash)] = key_id.encode("utf-8")
            tr[
                self._fdb.tuple.pack((self.namespace, "stable-hub", "multisession_keys", "records_meta"))
            ] = _json_dumps(
                {
                    "format": "record-indexed-json-v1",
                    "updated_at": _utc_now(),
                }
            )
            return {"record": dict(payload), "idempotent": False}

        try:
            return _tx(self._db)
        except StableHubMultiSessionKeyError:
            raise
        except Exception as exc:  # pragma: no cover - depends on live FDB timing/state
            raise RuntimeError(
                "FoundationDB MSK record save failed or timed out. "
                f"cluster_file={self.cluster_file} namespace={self.namespace} "
                f"timeout_ms={STABLE_MSK_FDB_TRANSACTION_TIMEOUT_MS} key_id={key_id}"
            ) from exc

    def revoke_key_record(self, *, key_id: str, wallet_address: str) -> dict[str, Any] | None:
        """Atomic, wallet-bound revocation across every Stable Hub process."""
        self._open()
        @self._fdb.transactional
        def _tx(tr: Any) -> dict[str, Any] | None:
            _configure_fdb_transaction_safety(tr)
            record = _json_loads(tr[self._record_key(key_id)].wait())
            if not isinstance(record, dict) or record.get("wallet_address") != wallet_address:
                return None
            record = _without_saved_authorization(record)
            if record.get("status") == "active":
                record["status"] = "revoked"
                record["revoked_at"] = _utc_now()
                tr[self._record_key(key_id)] = _json_dumps(record)
            return dict(record)
        return _tx(self._db)

    def load(self) -> dict[str, Any]:
        self._open()

        @self._fdb.transactional
        def _tx(tr: Any) -> dict[str, Any]:
            _configure_fdb_transaction_safety(tr)
            records: dict[str, dict[str, Any]] = {}
            key_range = self._records_range()
            for item in tr.get_range(key_range.start, key_range.stop):
                payload = json.loads(bytes(item.value).decode("utf-8"))
                if isinstance(payload, dict):
                    key_id = str(payload.get("id") or "")
                    if key_id:
                        records[key_id] = payload
            if records:
                return _normalize_store({"version": STABLE_MSK_STORE_VERSION, "keys": records})

            # Compatibility path only.  The hot request/validate methods use
            # record/index methods above and never scan the old whole-document
            # store.
            return self._load_legacy_document_in_transaction(tr)

        try:
            return _tx(self._db)
        except Exception as exc:  # pragma: no cover - depends on live FDB timing/state
            raise RuntimeError(
                "FoundationDB MSK store load failed or timed out. "
                f"cluster_file={self.cluster_file} namespace={self.namespace} "
                f"timeout_ms={STABLE_MSK_FDB_TRANSACTION_TIMEOUT_MS}"
            ) from exc

    def save(self, data: dict[str, Any]) -> None:
        self._open()
        clean = _normalize_store(data)
        keys = clean.get("keys", {}) if isinstance(clean.get("keys"), dict) else {}

        @self._fdb.transactional
        def _tx(tr: Any) -> None:
            _configure_fdb_transaction_safety(tr)
            for key_id, value in keys.items():
                if not isinstance(value, dict):
                    continue
                record = _without_saved_authorization(value)
                record["id"] = str(record.get("id") or key_id)
                signed_hash = str(record.get("signed_request_hash") or "").strip()
                tr[self._record_key(record["id"])] = _json_dumps(record)
                if signed_hash:
                    tr[self._hash_key(signed_hash)] = str(record["id"]).encode("utf-8")
            tr[
                self._fdb.tuple.pack((self.namespace, "stable-hub", "multisession_keys", "records_meta"))
            ] = _json_dumps(
                {
                    "format": "record-indexed-json-v1",
                    "updated_at": _utc_now(),
                    "record_count_hint": len(keys),
                }
            )

        try:
            _tx(self._db)
        except Exception as exc:  # pragma: no cover - depends on live FDB timing/state
            raise RuntimeError(
                "FoundationDB MSK record-index save failed or timed out. "
                f"cluster_file={self.cluster_file} namespace={self.namespace} "
                f"timeout_ms={STABLE_MSK_FDB_TRANSACTION_TIMEOUT_MS} records={len(keys)}"
            ) from exc


def stable_multisession_store_from_topology(
    topology: Any,
    *,
    repo_root: str | Path = ".",
) -> StableHubMultiSessionKeyStore:
    storage = dict(getattr(topology, "storage", {}) or {})
    backend = str(storage.get("backend") or "").strip().lower()
    if backend == "foundationdb":
        return FoundationDbStableMultiSessionKeyStore(
            cluster_file=storage.get("cluster_file") or ".foundationdb/docker.cluster",
            namespace=storage.get("namespace") or "",
            repo_root=repo_root,
            api_version=int(storage.get("api_version") or 740),
        )
    if backend == "local-json":
        store_path = storage.get("multisession_key_store_path") or storage.get("path")
        if not store_path:
            namespace = str(storage.get("namespace") or "stable-hub-dev").strip() or "stable-hub-dev"
            store_path = Path("runtime") / "stable-hub" / namespace / "multisession_keys.json"
        return JsonStableMultiSessionKeyStore(store_path)
    raise StableHubMultiSessionKeyError(f"Unsupported stable Hub MSK storage backend: {backend!r}")


def _canonical_hash(payload: dict[str, Any]) -> str:
    import hashlib

    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _normalize_msk_slug(value: Any, *, field_name: str) -> str:
    slug = str(value or "").strip()
    if not slug:
        raise StableHubMultiSessionKeyError(f"{field_name} is required.")
    if len(slug) < STABLE_MSK_USER_SLUG_MIN_CHARS:
        raise StableHubMultiSessionKeyError(
            f"{field_name} must be at least {STABLE_MSK_USER_SLUG_MIN_CHARS} characters."
        )
    if len(slug) > STABLE_MSK_USER_SLUG_MAX_CHARS:
        raise StableHubMultiSessionKeyError(
            f"{field_name} must be at most {STABLE_MSK_USER_SLUG_MAX_CHARS} characters."
        )
    if not _STABLE_MSK_SLUG_RE.match(slug):
        raise StableHubMultiSessionKeyError(
            f"{field_name} may only contain letters, digits, underscore, and dash."
        )
    return slug


def _new_hub_slug() -> str:
    # token_urlsafe(32) provides 256 bits from the Hub side. The signed
    # user_slug contributes independent user-side entropy.
    return secrets.token_urlsafe(STABLE_MSK_HUB_SLUG_BYTES).rstrip("=")


def _multisession_key_id(*, user_slug: str, hub_slug: str) -> str:
    return f"msk_{user_slug}_{hub_slug}"


def _public_verification(verification: dict[str, Any]) -> dict[str, Any]:
    payload = dict(verification)
    payload.pop("signature", None)
    payload.pop("message", None)
    return payload


def _public_key_record(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(record.get("id") or ""),
        "status": str(record.get("status") or ""),
        "wallet_address": str(record.get("wallet_address") or ""),
        "account_id": str(record.get("account_id") or ""),
        "chain_id": str(record.get("chain_id") or ""),
        "created_at": str(record.get("created_at") or ""),
        "expires_at": str(record.get("key_expires_at") or ""),
        "revoked_at": str(record.get("revoked_at") or ""),
        "replaced_by": str(record.get("replaced_by") or ""),
        "request_id": str(record.get("request_id") or ""),
        "user_slug": str(record.get("user_slug") or ""),
        "hub_slug": str(record.get("hub_slug") or ""),
        "origin": str(record.get("origin") or ""),
        "cluster_id": str(record.get("cluster_id") or ""),
        "issued_by_hub_id": str(record.get("issued_by_hub_id") or ""),
        "signed_request_hash": str(record.get("signed_request_hash") or ""),
        "has_signed_request": False,
    }


def _authorization_from_body(body: dict[str, Any]) -> dict[str, Any]:
    metadata = body.get("metadata") if isinstance(body.get("metadata"), dict) else {}
    for key in ("multisession_authorization", "payment_authorization"):
        value = body.get(key)
        if isinstance(value, dict):
            return dict(value)
        value = metadata.get(key) if isinstance(metadata, dict) else None
        if isinstance(value, dict):
            return dict(value)
    # Readiness calls commonly pass fields at top level.
    if any(key in body for key in ("wallet_address", "multisession_key_id", "key_id")):
        return dict(body)
    return {}


class StableHubMultiSessionKeyService:
    """Stable Hub MSK issue/validate service.

    This is intentionally limited to the production contract surface:
    issue a wallet-signed MSK and validate bearer-style MSK authorization.
    It does not perform credit holds, worker registration, dispatch, or legacy
    heartbeat behavior.
    """

    def __init__(
        self,
        *,
        topology: Any,
        hub_id: str,
        store: StableHubMultiSessionKeyStore,
    ) -> None:
        self.topology = topology
        self.hub_id = str(hub_id)
        self.store = store
        self.ring0_registry = Ring0Registry(topology, store)
        self._lock = threading.Lock()

    @property
    def expected_chain_id(self) -> str:
        network = dict(getattr(self.topology, "network", {}) or {})
        return normalize_chain_id(network.get("chain_id"))

    @property
    def cluster_id(self) -> str:
        return str(getattr(self.topology, "cluster_id", "") or "")

    def request_key(self, body: dict[str, Any]) -> dict[str, Any]:
        signed_request = body.get("signed_request")
        if not isinstance(signed_request, dict):
            raise StableHubMultiSessionKeyError("signed_request object is required.")

        verification = verify_personal_sign_blob(
            signed_request,
            expected_chain_id=self.expected_chain_id,
            max_age_minutes=STABLE_MSK_SIGNED_REQUEST_MAX_AGE_MINUTES,
        )
        message = verification.get("message")
        if not isinstance(message, dict):
            raise StableHubMultiSessionKeyError("signed_request message is required.")
        # A wallet-signed revocation message is NOT consent to issue a new
        # bearer key. Strictly separate the signing domain of these actions.
        if message.get("action") not in (None, "", "request_multi_session_key"):
            raise StableHubMultiSessionKeyError("signed_request is not a key-issuance intent")
        user_slug = _normalize_msk_slug(message.get("user_slug"), field_name="user_slug")

        wallet_address = normalize_address(verification["wallet_address"])
        chain_id = normalize_chain_id(verification.get("chain_id"))
        request_id = str(verification.get("request_id") or "")
        account_id = wallet_account_id(wallet_address)
        # A pass must be expressly authorized in the wallet-signed intent.
        # Never save or echo the credential or put it inside the signed blob.
        supplied_pass = body.get("ring0_pass")
        signed_pass_id = message.get("ring0_pass_id")
        if supplied_pass is not None or signed_pass_id is not None:
            if not isinstance(supplied_pass, dict) or not isinstance(signed_pass_id, str) or supplied_pass.get("pass_id") != signed_pass_id:
                raise StableHubMultiSessionKeyError("Ring 0 pass requires matching wallet-signed pass ID")
            try:
                self.ring0_registry.redeem(supplied_pass, authenticated_wallet=wallet_address)
            except Ring0PassError as exc:
                raise StableHubMultiSessionKeyError(str(exc)) from None
        signed_request_hash = _canonical_hash(signed_request)
        now = _utc_now()
        key_expires_at = (datetime.now(timezone.utc) + STABLE_MSK_KEY_LIFETIME).isoformat()

        create_record = getattr(self.store, "create_key_record_if_absent", None)
        if callable(create_record):
            # FDB-backed stores use this bounded record/index path.  Issuing one
            # MSK must not load or rewrite every historical MSK in the namespace.
            with self._lock:
                result: dict[str, Any] | None = None
                for _ in range(8):
                    hub_slug = _new_hub_slug()
                    key_id = _multisession_key_id(user_slug=user_slug, hub_slug=hub_slug)
                    candidate = {
                        "id": key_id,
                        "status": "active",
                        "created_at": now,
                        "key_expires_at": key_expires_at,
                        "revoked_at": "",
                        "replaced_by": "",
                        "wallet_address": wallet_address,
                        "account_id": account_id,
                        "chain_id": chain_id,
                        "request_id": request_id,
                        "user_slug": user_slug,
                        "hub_slug": hub_slug,
                        "origin": str(verification.get("origin") or ""),
                        "cluster_id": self.cluster_id,
                        "issued_by_hub_id": self.hub_id,
                        "signed_request_hash": signed_request_hash,
                        "verified": {
                            "wallet_address": wallet_address,
                            "account_id": account_id,
                            "chain_id": chain_id,
                            "request_id": request_id,
                            "user_slug": user_slug,
                            "origin": str(verification.get("origin") or ""),
                            "issued_at": verification.get("issued_at"),
                            "expires_at": verification.get("expires_at"),
                            "recovered_address": verification.get("recovered_address"),
                        },
                    }
                    try:
                        result = create_record(signed_request_hash=signed_request_hash, record=candidate)
                    except StableHubMultiSessionKeyError as exc:
                        if "collision" in str(exc).lower():
                            continue
                        raise
                    break
                if result is None:  # pragma: no cover - practically unreachable with 256-bit hub slug
                    raise StableHubMultiSessionKeyError("could not allocate a unique multi-session key id.")
                key_payload = dict(result.get("record") or {})
                idempotent = bool(result.get("idempotent"))
        else:
            with self._lock:
                data = self.store.load()
                keys = data.setdefault("keys", {})
                existing = self._key_for_signed_request_hash(data, signed_request_hash)
                if existing:
                    key_payload = existing
                    idempotent = True
                else:
                    # The user contributes signed entropy through user_slug; the Hub
                    # contributes independent entropy through hub_slug. The MSK id is
                    # the combination, so neither side is solely responsible for the
                    # bearer identifier entropy.
                    for _ in range(8):
                        hub_slug = _new_hub_slug()
                        key_id = _multisession_key_id(user_slug=user_slug, hub_slug=hub_slug)
                        if key_id not in keys:
                            break
                    else:  # pragma: no cover - practically unreachable with 256-bit hub slug
                        raise StableHubMultiSessionKeyError("could not allocate a unique multi-session key id.")

                    key_payload = {
                        "id": key_id,
                        "status": "active",
                        "created_at": now,
                        "key_expires_at": key_expires_at,
                        "revoked_at": "",
                        "replaced_by": "",
                        "wallet_address": wallet_address,
                        "account_id": account_id,
                        "chain_id": chain_id,
                        "request_id": request_id,
                        "user_slug": user_slug,
                        "hub_slug": hub_slug,
                        "origin": str(verification.get("origin") or ""),
                        "cluster_id": self.cluster_id,
                        "issued_by_hub_id": self.hub_id,
                        "signed_request_hash": signed_request_hash,
                        "verified": {
                            "wallet_address": wallet_address,
                            "account_id": account_id,
                            "chain_id": chain_id,
                            "request_id": request_id,
                            "user_slug": user_slug,
                            "origin": str(verification.get("origin") or ""),
                            "issued_at": verification.get("issued_at"),
                            "expires_at": verification.get("expires_at"),
                            "recovered_address": verification.get("recovered_address"),
                        },
                    }
                    keys[key_id] = key_payload
                    self.store.save(data)
                    idempotent = False

        key_id = str(key_payload.get("id") or "")
        authorization = {
            "kind": "multisession_key",
            "multisession_key_id": key_id,
            "key_id": key_id,
            "chain_id": chain_id,
            "cluster_id": self.cluster_id,
        }
        return {
            "ok": True,
            "idempotent": idempotent,
            "hub_id": self.hub_id,
            "cluster_id": self.cluster_id,
            "verification": _public_verification(verification),
            "assigned_ring": self.ring0_registry.assigned_ring(wallet_address),
            "key": _public_key_record(key_payload),
            "multisession_authorization": authorization,
        }

    def validate_key(self, body: dict[str, Any], *, allow_blackballed: bool = False) -> dict[str, Any]:
        authorization = _authorization_from_body(body)
        if not authorization:
            return self._invalid(
                reason_code="missing_multisession_authorization",
                user_message="A multi-session key authorization is required.",
            )

        key_id = str(authorization.get("multisession_key_id") or authorization.get("key_id") or "").strip()
        if not key_id:
            return self._invalid(
                reason_code="missing_multisession_key_id",
                user_message="An active multi-session key id is required before this Hub can validate authorization.",
            )

        expected_chain_id = self.expected_chain_id
        requested_chain_id = normalize_chain_id(authorization.get("chain_id") or body.get("chain_id") or "")
        if requested_chain_id and expected_chain_id and requested_chain_id != expected_chain_id:
            return self._invalid(
                reason_code="unsupported_chain_id",
                user_message="The multi-session key authorization targets a different chain than this stable Hub topology.",
                multisession_key_id=key_id,
                chain_id=requested_chain_id,
                expected_chain_id=expected_chain_id,
            )

        get_record = getattr(self.store, "get_key_record", None)
        if callable(get_record):
            with self._lock:
                record = get_record(key_id)
                record = dict(record) if isinstance(record, dict) else None
        else:
            with self._lock:
                data = self.store.load()
                record = data.get("keys", {}).get(key_id)
                record = dict(record) if isinstance(record, dict) else None

        if not record or record.get("status") != "active":
            return self._invalid(
                reason_code="key_not_active",
                user_message="The saved multi-session key is not active on this Hub. Request a new multi-session key for this network's Hub before proceeding.",
                multisession_key_id=key_id,
                chain_id=requested_chain_id or expected_chain_id,
            )

        try:
            created = datetime.fromisoformat(str(record.get("created_at") or "").replace("Z", "+00:00"))
            if created.tzinfo is None:
                raise ValueError("created_at must have timezone")
            expires = created + STABLE_MSK_KEY_LIFETIME
            stored_expiry = record.get("key_expires_at")
            if stored_expiry:
                stated = datetime.fromisoformat(str(stored_expiry).replace("Z", "+00:00"))
                if stated.tzinfo is None:
                    raise ValueError("expiry must have timezone")
                expires = min(expires, stated)
            now = datetime.now(timezone.utc)
            if created > now + timedelta(minutes=5):
                raise ValueError("key issuance is in the future")
        except (TypeError, ValueError, OverflowError):
            return self._invalid(reason_code="key_lifetime_invalid",
                                 user_message="The stored multi-session key lifetime is invalid.",
                                 multisession_key_id=key_id)
        if datetime.now(timezone.utc) >= expires:
            return self._invalid(reason_code="key_expired",
                                 user_message="The multi-session key expired; issue a new wallet-signed key.",
                                 multisession_key_id=key_id)

        try:
            wallet_address = normalize_address(record.get("wallet_address"))
        except ValueError:
            return self._invalid(
                reason_code="stored_key_wallet_invalid",
                user_message="The selected multi-session key record is malformed on this Hub.",
                multisession_key_id=key_id,
            )
        account_id = str(record.get("account_id") or wallet_account_id(wallet_address))

        supplied_wallet = authorization.get("wallet_address")
        if supplied_wallet:
            try:
                supplied_wallet_address = normalize_address(supplied_wallet)
            except ValueError:
                return self._invalid(
                    reason_code="bad_wallet_address",
                    user_message="The supplied wallet address is malformed.",
                    multisession_key_id=key_id,
                )
            if supplied_wallet_address != wallet_address:
                return self._invalid(
                    reason_code="key_wallet_mismatch",
                    user_message="The selected multi-session key belongs to a different wallet.",
                    wallet_address=supplied_wallet_address,
                    stored_wallet_address=wallet_address,
                    multisession_key_id=key_id,
                    chain_id=requested_chain_id or expected_chain_id,
                )

        record_chain_id = normalize_chain_id(record.get("chain_id"))
        if record_chain_id and expected_chain_id and record_chain_id != expected_chain_id:
            return self._invalid(
                reason_code="record_chain_id_mismatch",
                user_message="The selected multi-session key was issued for a different chain.",
                wallet_address=wallet_address,
                multisession_key_id=key_id,
                record_chain_id=record_chain_id,
                expected_chain_id=expected_chain_id,
            )
        if requested_chain_id and record_chain_id and requested_chain_id != record_chain_id:
            return self._invalid(
                reason_code="chain_id_mismatch",
                user_message="The selected multi-session key authorization does not match the key's chain.",
                wallet_address=wallet_address,
                multisession_key_id=key_id,
                chain_id=requested_chain_id,
                record_chain_id=record_chain_id,
            )

        assigned_ring = self.ring0_registry.assigned_ring(wallet_address)
        if assigned_ring == -1 and not allow_blackballed:
            return self._invalid(reason_code="wallet_blackballed", user_message="Wallet excluded from computational participation.")
        return {
            "ok": True,
            "valid": True,
            "ready": True,
            "hub_reachable": True,
            "reason_code": "active",
            "user_message": "The selected multi-session key is active on this stable Hub cluster.",
            "hub_id": self.hub_id,
            "cluster_id": self.cluster_id,
            "wallet_address": wallet_address,
            "account_id": account_id,
            "assigned_ring": assigned_ring,
            "multisession_key_id": key_id,
            "chain_id": requested_chain_id or record_chain_id,
            "key": _public_key_record(record),
            "authorization": {
                "kind": "multisession_key",
                "multisession_key_id": key_id,
                "key_id": key_id,
                "chain_id": requested_chain_id or record_chain_id,
                "cluster_id": self.cluster_id,
            },
        }

    def ring_entitlement(self, body: dict[str, Any]) -> dict[str, Any]:
        """Ring entitlement for the MSK-authenticated wallet.

        This is the read model behind the worker app ring selector: the
        dropdown populates from available_rings once the user has an MSK.
        Entitlement is derived server-side from the registry; the client
        only chooses within it.
        """
        validation = self.validate_key(body, allow_blackballed=True)
        if not validation.get("valid"):
            return {**validation, "entitled_ring": None, "available_rings": []}
        entitlement = self.ring0_registry.entitlement(validation["wallet_address"])
        return {
            "ok": True,
            "valid": True,
            "hub_id": self.hub_id,
            "cluster_id": self.cluster_id,
            **entitlement,
        }

    def revoke_key(self, body: dict[str, Any]) -> dict[str, Any]:
        """Revoke a single bearer key using a short-lived, wallet-signed intent.

        The signed message includes purpose, action, key_id, wallet_address,
        cluster_id, chain_id, request_id, issued_at and expires_at. Merely
        possessing an MSK or knowing another user's key ID cannot revoke it.
        """
        signed_request = body.get("signed_request")
        if not isinstance(signed_request, dict):
            raise StableHubMultiSessionKeyError("signed_request is required")
        verified = verify_personal_sign_blob(
            signed_request, expected_chain_id=self.expected_chain_id,
            max_age_minutes=STABLE_MSK_SIGNED_REQUEST_MAX_AGE_MINUTES)
        message = verified.get("message") or {}
        key_id = str(message.get("key_id") or "").strip()
        if (message.get("action") != "revoke_multisession_key"
                or not key_id or len(key_id) > 512
                or message.get("cluster_id") != self.cluster_id
                or not message.get("issued_at") or not message.get("expires_at")):
            raise StableHubMultiSessionKeyError("invalid wallet-signed key revocation intent")
        wallet = normalize_address(verified["wallet_address"])
        revoke = getattr(self.store, "revoke_key_record", None)
        if callable(revoke):
            with self._lock:
                record = revoke(key_id=key_id, wallet_address=wallet)
        else:
            with self._lock:
                data = self.store.load()
                record = data.get("keys", {}).get(key_id)
                if not isinstance(record, dict) or record.get("wallet_address") != wallet:
                    record = None
                elif record.get("status") == "active":
                    record = dict(record)
                    record["status"] = "revoked"
                    record["revoked_at"] = _utc_now()
                    data["keys"][key_id] = record
                    self.store.save(data)
        if not isinstance(record, dict):
            raise StableHubMultiSessionKeyError("key not found for signing wallet")
        return {"ok": True, "revoked": record.get("status") == "revoked",
                "key": _public_key_record(record), "hub_id": self.hub_id,
                "cluster_id": self.cluster_id}

    def _key_for_signed_request_hash(
        self,
        data: dict[str, Any],
        signed_request_hash: str,
    ) -> dict[str, Any] | None:
        for record in data.get("keys", {}).values():
            if not isinstance(record, dict):
                continue
            if record.get("signed_request_hash") == signed_request_hash:
                return dict(record)
        return None

    def _invalid(self, *, reason_code: str, user_message: str, **extra: Any) -> dict[str, Any]:
        payload = {
            "ok": True,
            "valid": False,
            "ready": False,
            "hub_reachable": True,
            "reason_code": reason_code,
            "user_message": user_message,
            "hub_id": self.hub_id,
            "cluster_id": self.cluster_id,
        }
        payload.update(extra)
        if "wallet_address" in payload:
            try:
                payload["account_id"] = wallet_account_id(str(payload["wallet_address"]))
            except Exception:
                pass
        return payload
