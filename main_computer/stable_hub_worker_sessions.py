from __future__ import annotations

import hashlib
from functools import wraps
import json
import os
import platform
import secrets
import sys
import time
import threading
from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Protocol

from main_computer.foundationdb_native_client_activation import activate_native_client_directory

from main_computer.credit_units import (
    credit_decimal_text_to_wei,
    exact_selection_credit_wei,
    credit_wei_to_decimal_text,
    credit_wei_to_whole_credits_floor,
)
from main_computer.model_execution_contract import (
    ModelContractError, advertised_models, advertised_operations, request_contract,
    market_supports,
)
from main_computer.hub_credit_models import make_worker_commitment, normalize_address, stable_id
from main_computer.hub_credit_indexer import wallet_account_id


STABLE_WORKER_SESSION_STORE_VERSION = "main-computer-stable-hub-worker-live-sessions-v1"
STABLE_WORKER_SESSION_FDB_TRANSACTION_TIMEOUT_MS = int(os.environ.get("MAIN_COMPUTER_STABLE_HUB_FDB_TIMEOUT_MS", "20000"))
STABLE_WORKER_SESSION_FDB_RETRY_LIMIT = int(os.environ.get("MAIN_COMPUTER_STABLE_HUB_FDB_RETRY_LIMIT", "30"))
STABLE_WORKER_SESSION_FDB_VALUE_CHUNK_BYTES = int(
    os.environ.get("MAIN_COMPUTER_STABLE_HUB_FDB_VALUE_CHUNK_BYTES", "60000")
)
STABLE_HUB_DEV_ACCOUNT_CREDITS = Decimal(os.environ.get("MAIN_COMPUTER_STABLE_HUB_DEV_ACCOUNT_CREDITS", "1000"))


from main_computer.worker_market import match_cost_s, suffix_tokens
from main_computer.worker_market_contract import (
    StableHubWorkerSessionError, _normalize_market_token, _normalize_market_tokens,
    _decimal_from_value, _decimal_to_string, normalize_price,
    normalize_worker_market_profile, normalize_request_market_constraints,
    stable_partition_key_for_work,
)


_SHARED_STORE_LOCKS_GUARD = threading.Lock()
_SHARED_STORE_LOCKS: dict[tuple[Any, ...], threading.Lock] = {}


def _shared_store_lock_key(store: Any) -> tuple[Any, ...]:
    cluster_file = getattr(store, "cluster_file", None)
    namespace = str(getattr(store, "namespace", "") or "")
    if cluster_file is not None and namespace:
        return ("foundationdb", str(Path(cluster_file).expanduser()), namespace)
    path = getattr(store, "path", None)
    if path is not None:
        return ("local-json", str(Path(path).expanduser()))
    return ("object", id(store))


def _shared_store_lock(store: Any) -> threading.Lock:
    """Return the process-local mutation lock for one durable Stable Hub store.

    Stable's directories all operate on one underlying backend document.  Each
    directory used to have its own lock, so two directory instances could
    interleave load/mutate/save and overwrite one another.  The shared lock is
    keyed by backend identity, not directory identity, so Stable-native session,
    market, payout, and settlement mutations in one Hub process serialize at the
    same boundary as the persisted document.  FoundationDB still remains the
    durable backend; this closes the in-process stale-save hole without forcing
    Stable's richer session/handoff model into the exp Hub code shape.
    """

    key = _shared_store_lock_key(store)
    with _SHARED_STORE_LOCKS_GUARD:
        lock = _SHARED_STORE_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _SHARED_STORE_LOCKS[key] = lock
        return lock


def _atomic_stable_store_mutation(method: Any) -> Any:
    """Replay a whole Stable directory mutation inside one FDB transaction.

    The callback, not only its final save, must be retried on a read/write
    conflict. Local JSON/in-memory stores retain their existing shared lock.
    """

    @wraps(method)
    def wrapped(self: Any, *args: Any, **kwargs: Any) -> Any:
        atomic = getattr(self.store, "atomic", None)
        if callable(atomic):
            return atomic(lambda: method(self, *args, **kwargs))
        return method(self, *args, **kwargs)

    return wrapped


class StableHubWorkerSessionStore(Protocol):
    def load(self) -> dict[str, Any]:
        ...

    def save(self, data: dict[str, Any]) -> None:
        ...


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_worker_id(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        raise StableHubWorkerSessionError("worker_id is required.")
    if len(text) > 128:
        raise StableHubWorkerSessionError("worker_id must be at most 128 characters.")
    allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._:-")
    if any(ch not in allowed for ch in text):
        raise StableHubWorkerSessionError(
            "worker_id may only contain letters, digits, dot, underscore, colon, and dash."
        )
    return text


def new_connection_id() -> str:
    return "conn_" + secrets.token_urlsafe(24).rstrip("=")


def new_session_id() -> str:
    return "sess_" + secrets.token_urlsafe(24).rstrip("=")


def new_run_id() -> str:
    return "run_" + secrets.token_urlsafe(24).rstrip("=")


def _stable_digest_id(prefix: str, *parts: Any) -> str:
    material = "\0".join(str(part or "") for part in parts)
    return f"{prefix}_" + hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]


def normalize_request_id(value: Any) -> str:
    return _normalize_market_token(value, field_name="request_id", max_length=128)


def normalize_session_id(value: Any) -> str:
    return _normalize_market_token(value, field_name="session_id", max_length=128)


def stable_task_queue_for_partition(partition: Any) -> str:
    partition_key = _normalize_market_token(partition, field_name="partition", max_length=128)
    return f"main-computer-work-{partition_key}"


def stable_temporal_namespace_for_topology(topology: Any) -> str:
    """Return the Temporal namespace for accepted Stable Hub work sessions.

    Temporal begins after a worker accepts an offered work session. The stable Hub
    records the deterministic Temporal path with the accepted session so later
    lifecycle/streaming code can continue from durable state instead of entry-Hub
    memory. The dev topology's network_key maps to the first namespace shape.
    """

    network = getattr(topology, "network", {}) or {}
    network_key = _normalize_market_token(
        network.get("network_key") or "dev",
        field_name="network.network_key",
        max_length=64,
    ).lower()
    return f"main-computer-{network_key}"


def stable_temporal_execution_metadata(
    topology: Any,
    *,
    session_id: str,
    task_queue: str,
) -> dict[str, str]:
    """Build the durable Temporal identity/path for an accepted work session."""

    session_id = normalize_session_id(session_id)
    task_queue = _normalize_market_token(task_queue, field_name="task_queue", max_length=256)
    return {
        "backend": "temporal",
        "namespace": stable_temporal_namespace_for_topology(topology),
        "workflow_type": "WorkSessionWorkflow",
        "workflow_id": session_id,
        "task_queue": task_queue,
        "status": "accepted",
    }


def _price_decimal(price: dict[str, Any]) -> Decimal:
    return _decimal_from_value(price.get("amount", "0"), field_name="price.amount")


def _normalize_store(data: dict[str, Any] | None) -> dict[str, Any]:
    clean = dict(data) if isinstance(data, dict) else {}
    workers = clean.get("workers")
    if not isinstance(workers, dict):
        workers = {}
    market_workers = clean.get("market_workers")
    if not isinstance(market_workers, dict):
        market_workers = {}
    accepted_sessions = clean.get("accepted_sessions")
    if not isinstance(accepted_sessions, dict):
        accepted_sessions = {}
    work_request_index = clean.get("work_request_index")
    if not isinstance(work_request_index, dict):
        work_request_index = {}
    payout_accounts = clean.get("payout_accounts")
    if not isinstance(payout_accounts, dict):
        payout_accounts = {}
    payout_holds = clean.get("payout_holds")
    if not isinstance(payout_holds, dict):
        payout_holds = {}
    payout_charges = clean.get("payout_charges")
    if not isinstance(payout_charges, dict):
        payout_charges = {}
    worker_earnings = clean.get("worker_earnings")
    if not isinstance(worker_earnings, dict):
        worker_earnings = {}
    worker_claims = clean.get("worker_claims")
    if not isinstance(worker_claims, dict):
        worker_claims = {}
    payout_settlements = clean.get("payout_settlements")
    if not isinstance(payout_settlements, dict):
        payout_settlements = {}
    bridge_payouts = clean.get("bridge_payouts")
    if not isinstance(bridge_payouts, dict):
        bridge_payouts = {}
    payout_deposit_intents = clean.get("payout_deposit_intents")
    if not isinstance(payout_deposit_intents, dict):
        payout_deposit_intents = {}
    payout_events = clean.get("payout_events")
    if not isinstance(payout_events, list):
        payout_events = []
    clean["workers"] = {str(key): dict(value) for key, value in workers.items() if isinstance(value, dict)}
    clean["market_workers"] = {
        str(key): dict(value) for key, value in market_workers.items() if isinstance(value, dict)
    }
    worker_reliability = clean.get("worker_reliability")
    if not isinstance(worker_reliability, dict):
        worker_reliability = {}
    clean["worker_reliability"] = {
        str(key): dict(value) for key, value in worker_reliability.items() if isinstance(value, dict)
    }
    _profiles = clean.get("worker_profiles")
    clean["worker_profiles"] = {
        str(key): dict(value) for key, value in (_profiles.items() if isinstance(_profiles, dict) else [])
        if isinstance(value, dict)
    }
    _sessions = {str(k): dict(v) for k, v in accepted_sessions.items() if isinstance(v, dict)}
    # Prune terminal history: replay lives in disk parts, document keeps
    # active + most recent terminal sessions only. Fewer bytes per finalize.
    _terminal = [k for k, v in _sessions.items()
                 if str(v.get("status") or "") in {"succeeded", "failed", "completed", "terminal"}
                 and float(v.get("continuation_expires_at") or 0) <= time.time()]
    _terminal.sort(key=lambda k: str(_sessions[k].get("created_at") or ""))
    for _key in _terminal[:-32]:
        del _sessions[_key]
    for _value in _sessions.values():
        _events = _value.get("stream_events")
        if isinstance(_events, list) and len(_events) > 1:
            _value["stream_events"] = _events[-1:]
        _work = _value.get("work")
        if isinstance(_work, dict) and "work_sha256" not in _work:
            _value["work"] = _work_summary(_work)
    clean["accepted_sessions"] = _sessions
    clean["work_request_index"] = {
        str(key): str(value) for key, value in work_request_index.items() if str(key) and str(value)
    }
    clean["payout_accounts"] = {
        str(key): dict(value) for key, value in payout_accounts.items() if isinstance(value, dict)
    }
    clean["payout_holds"] = {
        str(key): dict(value) for key, value in payout_holds.items() if isinstance(value, dict)
    }
    clean["payout_charges"] = {
        str(key): dict(value) for key, value in payout_charges.items() if isinstance(value, dict)
    }
    clean["worker_earnings"] = {
        str(key): dict(value) for key, value in worker_earnings.items() if isinstance(value, dict)
    }
    clean["worker_claims"] = {
        str(key): dict(value) for key, value in worker_claims.items() if isinstance(value, dict)
    }
    clean["payout_settlements"] = {
        str(key): dict(value) for key, value in payout_settlements.items() if isinstance(value, dict)
    }
    clean["bridge_payouts"] = {
        str(key): dict(value) for key, value in bridge_payouts.items() if isinstance(value, dict)
    }
    clean["payout_deposit_intents"] = {
        str(key): dict(value) for key, value in payout_deposit_intents.items() if isinstance(value, dict)
    }
    clean["payout_events"] = [dict(value) for value in payout_events if isinstance(value, dict)][-256:]
    clean.setdefault("version", STABLE_WORKER_SESSION_STORE_VERSION)
    return clean


def _work_summary(work: dict[str, Any]) -> dict[str, Any]:
    """Durable session record keeps metadata+hash, never prompt bodies."""
    import hashlib as _hashlib
    raw = json.dumps(work, sort_keys=True, default=str).encode("utf-8")
    keep = {}
    for key in ("model", "models", "operation", "capabilities", "required_capabilities",
                "context_tokens", "max_tokens", "session_id",
                "min_reliability", "exclude_wallet_categories", "hard_requirements",
                "max_price", "ring", "partition", "verification_of"):
        if key in work:
            keep[key] = work[key]
    if "input" in work:
        # Input identity without the body: consumers verify the exact
        # input by hash (e.g. lab Economy), never by stored prompt text.
        keep["input_sha256"] = _hashlib.sha256(json.dumps(
            work["input"], sort_keys=True, default=str).encode("utf-8")).hexdigest()
        if isinstance(work["input"], dict) and work["input"].get("kind"):
            keep["input"] = {"kind": work["input"]["kind"]}
    keep["work_sha256"] = _hashlib.sha256(raw).hexdigest()
    keep["work_bytes"] = len(raw)
    return keep


def _event_summary(event: dict[str, Any]) -> dict[str, Any]:
    """Stream replay keeps routing/status metadata, never content bits."""
    import hashlib as _hashlib
    raw = json.dumps(event, sort_keys=True, default=str).encode("utf-8")
    keep = {k: event[k] for k in ("type", "status", "seq", "session_id", "request_id",
            "run_id", "created_at", "hub_received_at", "model", "finish_reason",
            "usage", "error") if k in event}
    keep["event_sha256"] = _hashlib.sha256(raw).hexdigest()
    keep["event_bytes"] = len(raw)
    return keep


_STREAM_PART_ROOT = Path(os.environ.get("MAIN_COMPUTER_STREAM_PART_ROOT", "runtime/stable-hub-stream-parts"))
_STREAM_FLUSH_S = float(os.environ.get("MAIN_COMPUTER_STREAM_FLUSH_S", "1.0"))
_stream_last_flush = 0.0

def _stream_part_path(session_id: str, seq: int) -> Path:
    return _STREAM_PART_ROOT / session_id / f"{seq:08d}.json"

def _write_stream_part(session_id: str, event: dict[str, Any], *, force: bool = False) -> str:
    """Stream parts to disk on timer/completion; doc keeps current part only."""
    global _stream_last_flush
    path = _stream_part_path(session_id, int(event.get("seq") or 0))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(event, default=str), encoding="utf-8")
    now = time.monotonic()
    if force or now - _stream_last_flush >= _STREAM_FLUSH_S:
        _stream_last_flush = now
    return str(path)

def _read_stream_parts(session_id: str, after_seq: int = -1) -> list[dict[str, Any]]:
    root = _STREAM_PART_ROOT / session_id
    if not root.exists():
        return []
    out = []
    for path in sorted(root.glob("*.json")):
        try:
            event = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if int(event.get("seq") or 0) > int(after_seq):
            out.append(event)
    return out


class InMemoryStableWorkerSessionStore:
    """Small shared test/dev store for stable Hub worker owner records."""

    def __init__(self, initial: dict[str, Any] | None = None) -> None:
        self._data = _normalize_store(initial)
        self._lock = threading.Lock()

    def load(self) -> dict[str, Any]:
        with self._lock:
            return json.loads(json.dumps(self._data))

    def save(self, data: dict[str, Any]) -> None:
        with self._lock:
            self._data = _normalize_store(data)


class JsonStableWorkerSessionStore:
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


class _NativeClientTarget:
    def __init__(self, runtime_id: str, library_name: str) -> None:
        self.runtime_id = runtime_id
        self.library_name = library_name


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
    timeout = max(1, int(STABLE_WORKER_SESSION_FDB_TRANSACTION_TIMEOUT_MS))
    retry_limit = max(0, int(STABLE_WORKER_SESSION_FDB_RETRY_LIMIT))
    set_timeout = getattr(options, "set_timeout", None)
    if callable(set_timeout):
        set_timeout(timeout)
    set_retry_limit = getattr(options, "set_retry_limit", None)
    if callable(set_retry_limit):
        set_retry_limit(retry_limit)


def _diagnose_fdb_store_operation(
    namespace: str, operation: str, started: float, *,
    error: BaseException | None = None, **details: Any,
) -> None:
    """Slow/error-only FDB measurements; no ledger document, keys, or secrets."""
    if os.environ.get("MAIN_COMPUTER_STABLE_HUB_FDB_DIAGNOSTICS") != "1":
        return
    elapsed_ms = round((time.monotonic() - started) * 1000, 1)
    threshold = 250.0
    # A retried transaction is operationally significant even when fast.
    if error is None and elapsed_ms < threshold and not (
        operation == "atomic" and int(details.get("callbacks_started") or 0) > 1
    ):
        return
    row = {
        "operation": operation, "elapsed_ms": elapsed_ms,
        "status": "error" if error is not None else "slow",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "process_id": os.getpid(),
        "thread_id": threading.get_ident(),
        "namespace": namespace,
        **details,
    }
    if error is not None:
        row["error_type"] = type(error).__name__
        row["fdb_code"] = getattr(error, "code", None)
    sys.stderr.write("stable-hub-fdb-diagnostic " + json.dumps(row, sort_keys=True) + "\n")
    sys.stderr.flush()


class FoundationDbStableWorkerSessionStore:
    """Shared stable Hub worker owner directory backed by FoundationDB."""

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
            raise StableHubWorkerSessionError("storage.namespace is required for FoundationDB worker session storage.")
        self.repo_root = Path(repo_root)
        self.api_version = int(api_version)
        self.native_client_library: Path | None = None
        self._lock = threading.Lock()
        self._opened = False
        self._fdb: Any = None
        self._db: Any = None
        self._transaction_local = threading.local()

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
                    "Stable Hub worker session storage requires the foundationdb Python package for this topology."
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

    def _legacy_key(self) -> bytes:
        self._open()
        return self._fdb.tuple.pack((self.namespace, "stable-hub", "worker_live_sessions"))

    def _meta_key(self) -> bytes:
        self._open()
        return self._fdb.tuple.pack((self.namespace, "stable-hub", "worker_live_sessions", "chunks", "meta"))

    def _chunk_key(self, index: int) -> bytes:
        self._open()
        return self._fdb.tuple.pack((self.namespace, "stable-hub", "worker_live_sessions", "chunks", int(index)))

    def _section_key(self, section: str) -> bytes:
        self._open()
        return self._fdb.tuple.pack((self.namespace, "stable-hub", "sections", str(section)))

    def _section_chunk_key(self, section: str, index: int) -> bytes:
        self._open()
        return self._fdb.tuple.pack((self.namespace, "stable-hub", "sections", str(section), int(index)))

    def _key(self) -> bytes:
        # Backward-compatible name for older tests/helpers that referenced the
        # original single-value store key.
        return self._legacy_key()

    def atomic(self, action: Any) -> Any:
        """Run and retry one complete read/modify/write in FoundationDB.

        All Stable directories share the same chunked document. Its metadata
        key is read normally (not as a snapshot) and written on every save,
        allowing FDB conflict detection across different Hub processes.
        """
        self._open()
        if getattr(self._transaction_local, "transaction", None) is not None:
            return action()  # Nested operation joins the outer transaction.

        trace = {"attempts": 0, "callbacks_completed": 0,
                 "callback_max_ms": 0.0, "last_phase": "transaction_not_started"}

        @self._fdb.transactional
        def _tx(tr: Any) -> Any:
            trace["attempts"] += 1
            trace["last_phase"] = "callback_running"
            callback_started = time.monotonic()
            _configure_fdb_transaction_safety(tr)
            self._transaction_local.transaction = tr
            self._transaction_local.document_chunks = None
            self._transaction_local.document_cache = None
            self._transaction_local.fdb_phase = None
            self._transaction_local.atomic_attempt = trace["attempts"]
            try:
                result = action()
                trace["callbacks_completed"] += 1
                trace["last_phase"] = "callback_completed_commit_not_confirmed"
                return result
            finally:
                trace["callback_max_ms"] = max(
                    trace["callback_max_ms"],
                    round((time.monotonic() - callback_started) * 1000, 1))
                if trace["last_phase"] != "callback_completed_commit_not_confirmed":
                    trace["last_phase"] = getattr(self._transaction_local, "fdb_phase", "callback_failed")
                self._transaction_local.fdb_phase = None
                self._transaction_local.atomic_attempt = None
                self._transaction_local.document_chunks = None
                self._transaction_local.document_cache = None
                self._transaction_local.transaction = None

        started = time.monotonic()
        error = None
        try:
            return _tx(self._db)
        except BaseException as exc:
            error = exc
            raise
        finally:
            _diagnose_fdb_store_operation(
                self.namespace, "atomic", started, error=error,
                callbacks_started=trace["attempts"],
                callbacks_completed=trace["callbacks_completed"],
                callback_max_ms=trace["callback_max_ms"],
                last_phase=trace["last_phase"],
                configured_timeout_ms=STABLE_WORKER_SESSION_FDB_TRANSACTION_TIMEOUT_MS,
                configured_retry_limit=STABLE_WORKER_SESSION_FDB_RETRY_LIMIT)

    def current_ring0_acceptance_transaction(self, msk_store: Any) -> Any:
        """Only join the active transaction on the identical configured FDB scope."""
        from main_computer.stable_hub_msk import FoundationDbStableMultiSessionKeyStore
        if (not isinstance(msk_store, FoundationDbStableMultiSessionKeyStore)
                or self.namespace != msk_store.namespace
                or self.cluster_file.resolve() != msk_store.cluster_file.resolve()
                or self.api_version != msk_store.api_version):
            return None
        return getattr(self._transaction_local, "transaction", None)

    def _read_document(self, tr: Any, *, legacy_key: bytes, meta_key: bytes) -> dict[str, Any]:
        self._transaction_local.fdb_phase = "read_meta"
        meta_started = time.monotonic()
        meta_error = None
        try:
            meta = _json_loads(tr[meta_key].wait()) or {}
        except BaseException as exc:
            meta_error = exc
            raise
        finally:
            _diagnose_fdb_store_operation(self.namespace, "read_meta", meta_started,
                                          error=meta_error,
                                          atomic_attempt=getattr(self._transaction_local, "atomic_attempt", None))
        if isinstance(meta, dict) and meta.get("format") == "sections-gzip-json-v3":
            import gzip as _gzip
            sections = list(meta.get("sections") or [])
            counts = dict(meta.get("section_chunks") or {})
            payload = {}
            # Issue every section/chunk get before waiting on any: serial
            # waits multiply network round trips per section and chunk.
            pending = {}
            for name in sections:
                count = int(counts.get(name) or 1)
                if count <= 1:
                    pending[name] = [tr[self._section_key(name)]]
                else:
                    pending[name] = [tr[self._section_chunk_key(name, i)] for i in range(count)]
            for name in sections:
                raw = b"".join(_fdb_value_bytes(future.wait()) or b"" for future in pending[name])
                if raw:
                    payload[name] = json.loads(_gzip.decompress(raw).decode("utf-8"))
            normalized = _normalize_store(payload)
            if getattr(self._transaction_local, "transaction", None) is tr:
                import copy as _copy
                self._transaction_local.document_cache = _copy.deepcopy(normalized)
            return normalized
        chunk_count = int(meta.get("chunk_count") or 0) if isinstance(meta, dict) else 0
        if chunk_count > 0:
            parts: list[bytes] = []
            self._transaction_local.fdb_phase = "read_chunks"
            chunks_started = time.monotonic()
            chunk_error = None
            try:
                # Start every FDB read before waiting for a result. Waiting inside
                # the loop serializes network round trips for large documents.
                futures = [tr[self._chunk_key(index)] for index in range(chunk_count)]
                for index, future in enumerate(futures):
                    chunk = _fdb_value_bytes(future.wait())
                    if chunk is None:
                        raise RuntimeError(f"Stable Hub FDB chunk {index} is missing.")
                    parts.append(chunk)
            except BaseException as exc:
                chunk_error = exc
                raise
            finally:
                _diagnose_fdb_store_operation(self.namespace, "read_chunks", chunks_started,
                                              error=chunk_error, chunk_count=chunk_count,
                                              atomic_attempt=getattr(self._transaction_local, "atomic_attempt", None))
            raw = b"".join(parts)
            if meta.get("format") == "chunked-gzip-json-v2":
                import gzip as _gzip
                raw = _gzip.decompress(raw)
            payload = json.loads(raw.decode("utf-8"))
            if getattr(self._transaction_local, "transaction", None) is tr:
                # Only an active atomic mutation may use this snapshot for
                # changed-chunk writes. Reset on every FDB transaction retry.
                self._transaction_local.document_chunks = tuple(parts)
            normalized = _normalize_store(payload if isinstance(payload, dict) else {})
            if getattr(self._transaction_local, "transaction", None) is tr:
                import copy as _copy
                self._transaction_local.document_cache = _copy.deepcopy(normalized)
            return normalized
        # Existing one-key snapshots remain readable and migrate on first save.
        if getattr(self._transaction_local, "transaction", None) is tr:
            self._transaction_local.document_chunks = ()
        self._transaction_local.fdb_phase = "read_legacy_document"
        return _normalize_store(_json_loads(tr[legacy_key].wait()) or {})

    def _write_document(self, tr: Any, data: dict[str, Any], *, legacy_key: bytes, meta_key: bytes) -> None:
        """Per-section keys: write only changed sections, all hubs see same FDB."""
        import gzip as _gzip
        normalized = _normalize_store(data)
        cached = getattr(self._transaction_local, "document_cache", None) or {}
        previous_meta = _json_loads(tr[meta_key].wait()) or {}
        section_chunks = dict(previous_meta.get("section_chunks") or {})
        for section, value in normalized.items():
            if cached.get(section) == value and previous_meta.get("format") == "sections-gzip-json-v3":
                continue
            encoded = _gzip.compress(json.dumps(value, default=str).encode("utf-8"), compresslevel=6)
            chunks = [encoded[i:i+60000] for i in range(0, len(encoded), 60000)] or [b""]
            previous_count = int(section_chunks.get(section) or 0)
            section_chunks[section] = len(chunks)
            for i in range(len(chunks), previous_count):
                del tr[self._section_chunk_key(section, i)]
            if len(chunks) == 1:
                tr[self._section_key(section)] = chunks[0]
            else:
                for i, chunk in enumerate(chunks):
                    tr[self._section_chunk_key(section, i)] = chunk
        tr[meta_key] = _json_dumps({
            "format": "sections-gzip-json-v3",
            "sections": sorted(normalized.keys()),
            "section_chunks": section_chunks,
            "updated_at": utc_now(),
        })
        del tr[legacy_key]

    def load(self) -> dict[str, Any]:
        self._open()
        legacy_key = self._legacy_key()
        meta_key = self._meta_key()
        active = getattr(self._transaction_local, "transaction", None)
        if active is not None:
            cached = getattr(self._transaction_local, "document_cache", None)
            if cached is not None:
                import copy as _copy
                return _copy.deepcopy(cached)
            return self._read_document(active, legacy_key=legacy_key, meta_key=meta_key)

        @self._fdb.transactional
        def _tx(tr: Any) -> dict[str, Any]:
            _configure_fdb_transaction_safety(tr)
            return self._read_document(tr, legacy_key=legacy_key, meta_key=meta_key)

        started = time.monotonic()
        load_error = None
        try:
            return _tx(self._db)
        except Exception as exc:  # pragma: no cover - depends on live FDB timing/state
            load_error = exc
            raise RuntimeError(
                "FoundationDB worker live-session store load failed or timed out. "
                f"cluster_file={self.cluster_file} namespace={self.namespace} "
                f"timeout_ms={STABLE_WORKER_SESSION_FDB_TRANSACTION_TIMEOUT_MS}"
            ) from exc
        finally:
            _diagnose_fdb_store_operation(self.namespace, "load", started, error=load_error)

    def save(self, data: dict[str, Any]) -> None:
        self._open()
        legacy_key = self._legacy_key()
        meta_key = self._meta_key()
        active = getattr(self._transaction_local, "transaction", None)
        if active is not None:
            self._write_document(active, data, legacy_key=legacy_key, meta_key=meta_key)
            import copy as _copy
            self._transaction_local.document_cache = _copy.deepcopy(_normalize_store(data))
            return
        # Deliberately disallow blind, out-of-transaction writes to live FDB:
        # they can overwrite another Hub's account/session changes.
        raise RuntimeError(
            "FoundationDB Stable Hub save requires store.atomic(...); "
            "a detached load/save would risk cross-Hub lost updates."
        )



def stable_worker_session_store_from_topology(
    topology: Any,
    *,
    repo_root: str | Path = ".",
) -> StableHubWorkerSessionStore:
    storage = dict(getattr(topology, "storage", {}) or {})
    backend = str(storage.get("backend") or "").strip().lower()
    if backend == "foundationdb":
        return FoundationDbStableWorkerSessionStore(
            cluster_file=storage.get("cluster_file") or ".foundationdb/docker.cluster",
            namespace=storage.get("namespace") or "",
            repo_root=repo_root,
            api_version=int(storage.get("api_version") or 740),
        )
    if backend == "local-json":
        store_path = storage.get("worker_session_store_path") or storage.get("path")
        if not store_path:
            namespace = str(storage.get("namespace") or "stable-hub-dev").strip() or "stable-hub-dev"
            store_path = Path("runtime") / "stable-hub" / namespace / "worker_live_sessions.json"
        return JsonStableWorkerSessionStore(store_path)
    raise StableHubWorkerSessionError(f"Unsupported stable Hub worker session storage backend: {backend!r}")




class StableHubPayoutLedgerDirectory:
    """Stable Hub golden-path credit ledger adapter.

    Stable Hub owns requester routing and live worker sockets, but its credit
    lifecycle should look like the already-proven exp Hub ledger: integer
    credit-wei accounting, hold/charge/release transactions, worker earnings,
    worker claims, settlement batches, bridge payouts, wallet/audit records, and
    idempotent golden-path transitions.  The backing Stable Hub store remains
    the shared Stable Hub store so the lab can run against the same topology,
    but record shapes intentionally carry exp-compatible fields.
    """

    def __init__(self, *, topology: Any, hub_id: str, store: StableHubWorkerSessionStore) -> None:
        self.topology = topology
        self.hub = topology.hub_by_id(hub_id)
        self.store = store
        self._lock = _shared_store_lock(store)

    @property
    def cluster_id(self) -> str:
        return str(getattr(self.topology, "cluster_id", "") or "")

    @property
    def ledger_namespace(self) -> str:
        return str(getattr(self.topology, "fdb_namespace", "") or self.cluster_id or "stable-hub")

    def _event(self, data: dict[str, Any], event_type: str, **fields: Any) -> dict[str, Any]:
        event = {
            "type": event_type,
            "event_type": event_type,
            "event_id": _stable_digest_id("evt", event_type, fields.get("session_id"), fields.get("hold_id"), fields.get("reference_id"), fields.get("at") or utc_now()),
            "hub_id": self.hub.hub_id,
            "cluster_id": self.cluster_id,
            "created_at": utc_now(),
            "metadata": dict(fields.pop("metadata", {}) or {}),
        }
        event.update({key: value for key, value in fields.items() if value is not None})
        data.setdefault("payout_events", []).append(event)
        return event

    def _bridge_audit_event(
        self,
        data: dict[str, Any],
        *,
        event_type: str,
        wallet_address: str = "",
        account_id: str = "",
        worker_id: str = "",
        amount_wei: int | str = 0,
        reference_id: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        clean_wallet = normalize_address(wallet_address)
        clean_account = str(account_id or "").strip()
        clean_worker = normalize_worker_id(worker_id) if str(worker_id or "").strip() else ""
        wei = max(0, int(amount_wei or 0))
        event = {
            "event_id": stable_id(
                "baudit",
                {
                    "event_type": event_type,
                    "wallet_address": clean_wallet,
                    "account_id": clean_account,
                    "worker_node_id": clean_worker,
                    "amount_wei": str(wei),
                    "reference_id": str(reference_id or ""),
                    "created_at": utc_now(),
                },
            ),
            "event_type": str(event_type or "").strip(),
            "wallet_address": clean_wallet,
            "account_id": clean_account,
            "worker_node_id": clean_worker,
            "worker_id": clean_worker,
            "amount_wei": str(wei),
            "amount_display": credit_wei_to_decimal_text(wei),
            "reference_id": str(reference_id or ""),
            "created_at": utc_now(),
            "metadata": dict(metadata or {}),
        }
        data.setdefault("bridge_audit", {})[event["event_id"]] = event
        return event

    def _transaction(
        self,
        data: dict[str, Any],
        *,
        transaction_type: str,
        account_id: str,
        credit_wei: int | str,
        request_id: str = "",
        worker_id: str = "",
        batch_id: str = "",
        deposit_id: str = "",
        hold_id: str = "",
        memo: str = "",
        metadata: dict[str, Any] | None = None,
        transaction_id: str = "",
    ) -> dict[str, Any]:
        wei = max(0, int(credit_wei or 0))
        tx = {
            "transaction_id": transaction_id
            or stable_id(
                "ctx",
                {
                    "type": transaction_type,
                    "account_id": str(account_id or ""),
                    "request_id": str(request_id or ""),
                    "worker_node_id": str(worker_id or ""),
                    "batch_id": str(batch_id or ""),
                    "deposit_id": str(deposit_id or ""),
                    "hold_id": str(hold_id or ""),
                    "credit_wei": str(wei),
                    "created_at": utc_now(),
                },
            ),
            "account_id": str(account_id or ""),
            "transaction_type": str(transaction_type or ""),
            "credits": credit_wei_to_whole_credits_floor(wei),
            "credit_wei": str(wei),
            "credits_display": credit_wei_to_decimal_text(wei),
            "created_at": utc_now(),
            "request_id": str(request_id or ""),
            "worker_node_id": str(worker_id or ""),
            "worker_id": str(worker_id or ""),
            "batch_id": str(batch_id or ""),
            "deposit_id": str(deposit_id or ""),
            "hold_id": str(hold_id or ""),
            "memo": str(memo or ""),
            "metadata": dict(metadata or {}),
        }
        data.setdefault("payout_transactions", {})[tx["transaction_id"]] = tx
        return tx

    def _amount(self, value: Any, *, field_name: str) -> Decimal:
        return _decimal_from_value(value, field_name=field_name)

    def _amount_to_credit_wei(self, amount: Any, *, field_name: str) -> int:
        decimal_amount = self._amount(amount, field_name=field_name)
        wei = credit_decimal_text_to_wei(_decimal_to_string(decimal_amount), minimum_wei=1)
        if wei <= 0:
            raise StableHubWorkerSessionError(f"{field_name} must be positive.")
        return wei

    def _legacy_amount_fields(self, credit_wei: int | str) -> dict[str, Any]:
        wei = max(0, int(credit_wei or 0))
        amount = credit_wei_to_decimal_text(wei)
        return {
            "amount": amount,
            "credits": credit_wei_to_whole_credits_floor(wei),
            "credit_wei": str(wei),
            "credits_display": amount,
        }

    def _account_payload(
        self,
        *,
        account_id: str,
        wallet_address: str = "",
        available_credit_wei: int | str = 0,
        held_credit_wei: int | str = 0,
        spent_credit_wei: int | str = 0,
        earned_credit_wei: int | str = 0,
        bridge_completed_credit_wei: int | str = 0,
        created_at: str = "",
        updated_at: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        now = utc_now()
        available = max(0, int(available_credit_wei or 0))
        held = max(0, int(held_credit_wei or 0))
        spent = max(0, int(spent_credit_wei or 0))
        earned = max(0, int(earned_credit_wei or 0))
        bridged = max(0, int(bridge_completed_credit_wei or 0))
        return {
            "account_id": str(account_id or "").strip(),
            "wallet_address": normalize_address(wallet_address),
            "owner_address": normalize_address(wallet_address),
            "available_credit_wei": str(available),
            "held_credit_wei": str(held),
            "spent_credit_wei": str(spent),
            "earned_credit_wei": str(earned),
            "bridge_completed_credit_wei": str(bridged),
            "available_credits": credit_wei_to_whole_credits_floor(available),
            "held_credits": credit_wei_to_whole_credits_floor(held),
            "spent_credits": credit_wei_to_whole_credits_floor(spent),
            "earned_credits": credit_wei_to_whole_credits_floor(earned),
            "bridge_completed_credits": credit_wei_to_whole_credits_floor(bridged),
            "available_credits_display": credit_wei_to_decimal_text(available),
            "held_credits_display": credit_wei_to_decimal_text(held),
            "spent_credits_display": credit_wei_to_decimal_text(spent),
            "earned_credits_display": credit_wei_to_decimal_text(earned),
            "bridge_completed_credits_display": credit_wei_to_decimal_text(bridged),
            "created_at": created_at or now,
            "updated_at": updated_at or now,
            "cluster_id": self.cluster_id,
            "ledger_version": "stable-hub-exp-compatible-credit-ledger-v1",
            "unit": "compute_credit",
            "metadata": dict(metadata or {}),
        }

    def _ensure_account(
        self,
        data: dict[str, Any],
        *,
        account_id: str,
        wallet_address: str = "",
        default_credits: Decimal | None = None,
    ) -> dict[str, Any]:
        clean_account = str(account_id or "").strip()
        if not clean_account:
            raise StableHubWorkerSessionError("requester account_id is required for payout.")
        accounts = data.setdefault("payout_accounts", {})
        account = accounts.get(clean_account)
        if isinstance(account, dict):
            # Migrate older Stable Hub decimal account records into the exp-compatible
            # integer-credit-wei shape without dropping compatibility aliases.
            if "available_credit_wei" not in account:
                available = credit_decimal_text_to_wei(str(account.get("available_credits", "0")))
                held = credit_decimal_text_to_wei(str(account.get("held_credits", "0")))
                spent = credit_decimal_text_to_wei(str(account.get("spent_credits", "0")))
                earned = credit_decimal_text_to_wei(str(account.get("earned_credits", "0")))
                migrated = self._account_payload(
                    account_id=clean_account,
                    wallet_address=str(account.get("wallet_address") or wallet_address or ""),
                    available_credit_wei=available,
                    held_credit_wei=held,
                    spent_credit_wei=spent,
                    earned_credit_wei=earned,
                    bridge_completed_credit_wei=account.get("bridge_completed_credit_wei", 0),
                    created_at=str(account.get("created_at") or ""),
                    updated_at=utc_now(),
                    metadata=dict(account.get("metadata", {}) or {}),
                )
                accounts[clean_account] = migrated
                return dict(migrated)
            if wallet_address and not account.get("wallet_address") and not account.get("owner_address"):
                account = dict(account)
                account["wallet_address"] = normalize_address(wallet_address)
                account["owner_address"] = normalize_address(wallet_address)
                accounts[clean_account] = account
            return dict(account)
        network = dict(getattr(self.topology, "network", {}) or {})
        live_network = str(network.get("network_key") or "").lower() in {"mainnet", "testnet"}
        # A live network must not mint development credits just because a
        # requester wallet first appears. Actual on-chain funding requires a
        # separate verified bridge adapter; absent that, it starts at zero.
        initial_credits = (Decimal("0") if live_network else STABLE_HUB_DEV_ACCOUNT_CREDITS) if default_credits is None else default_credits
        if initial_credits < Decimal("0"):
            raise StableHubWorkerSessionError("initial payout account credits must be zero or greater.")
        initial_wei = credit_decimal_text_to_wei(_decimal_to_string(initial_credits))
        account = self._account_payload(
            account_id=clean_account,
            wallet_address=wallet_address,
            available_credit_wei=initial_wei,
            metadata={"source": "stable_hub_production_zero" if live_network and default_credits is None else ("stable_hub_dev_default" if default_credits is None else "stable_hub_fund_account")},
        )
        accounts[clean_account] = account
        self._event(data, "stable.work.payout.account_created", account_id=clean_account)
        return dict(account)

    @_atomic_stable_store_mutation
    def prepare_bridge_deposit_completion(
        self,
        *,
        account_id: str,
        wallet_address: str,
        deposit_id: str,
        chain_id: int,
        contract_address: str,
        deposit_amount_units: int,
        chain_completed_credit_wei: int,
        already_completed: bool,
    ) -> dict[str, Any]:
        """Enroll one verified escrow deposit, regardless of older chain totals.

        The chain receipt and deposit record are verified by the completion
        service before this method is called. Intent is persisted before any
        controller transaction; retry after a controller/FDB failure resumes
        this same deposit instead of treating it as new historical money.
        """
        account = str(account_id or "").strip()
        wallet = normalize_address(wallet_address)
        deposit = str(deposit_id or "").strip().lower()
        contract = normalize_address(contract_address)
        amount = int(deposit_amount_units)
        chain = int(chain_id)
        if not account or not wallet or not deposit or not contract or amount <= 0 or chain <= 0:
            raise StableHubWorkerSessionError("bridge_deposit_intent_invalid")
        if wallet_account_id(wallet) != account:
            raise StableHubWorkerSessionError("bridge_account_wallet_mismatch")
        key = f"{chain}:{contract}:{deposit}"
        expected = {
            "account_id": account,
            "wallet_address": wallet,
            "deposit_id": deposit,
            "chain_id": chain,
            "contract_address": contract,
            "deposit_amount_units": str(amount),
        }
        with self._lock:
            data = self.store.load()
            intents = data.setdefault("payout_deposit_intents", {})
            existing = intents.get(key)
            prior = data.setdefault("payout_deposits", {}).get(key)
            if isinstance(prior, dict):
                if any(str(prior.get(field)) != str(value) for field, value in expected.items()):
                    raise StableHubWorkerSessionError("bridge_deposit_intent_conflict")
                return {"idempotent": True, "intent": dict(existing or expected)}
            account_record = data.setdefault("payout_accounts", {}).get(account) or {}
            owner = normalize_address(account_record.get("wallet_address") or account_record.get("owner_address") or "")
            if owner and owner != wallet:
                raise StableHubWorkerSessionError("bridge_account_wallet_mismatch")
            if isinstance(existing, dict):
                if any(str(existing.get(field)) != str(value) for field, value in expected.items()):
                    raise StableHubWorkerSessionError("bridge_deposit_intent_conflict")
                return {"idempotent": True, "intent": dict(existing)}
            intent = {
                **expected,
                "status": "prepared",
                "on_chain_completed_when_prepared": bool(already_completed),
                "created_at": utc_now(),
            }
            intents[key] = intent
            self.store.save(data)
            return {"idempotent": False, "intent": dict(intent)}

    @_atomic_stable_store_mutation
    def record_completed_bridge_deposit(
        self,
        *,
        account_id: str,
        wallet_address: str,
        chain_completed_credit_wei: int | str,
        deposit_id: str,
        deposit_amount_units: int | str | None = None,
        completion_tx_hash: str = "",
        chain_id: int = 0,
        contract_address: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Atomically credit one independently verified completed chain deposit.

        One FDB commit publishes the deposit ID, its accounting transaction,
        and the account balance. The contract's *cumulative* completed total
        is diagnostic only: it must not determine this deposit's credit delta.
        """
        clean_account = str(account_id or "").strip()
        clean_wallet = normalize_address(wallet_address)
        clean_deposit = str(deposit_id or "").strip().lower()
        clean_contract = normalize_address(contract_address)
        chain = int(chain_id)
        if not clean_account or not clean_wallet or not clean_deposit or not clean_contract or chain <= 0:
            raise StableHubWorkerSessionError("bridge_deposit_identity_invalid")
        if wallet_account_id(clean_wallet) != clean_account:
            raise StableHubWorkerSessionError("bridge_account_wallet_mismatch")
        try:
            amount = int(deposit_amount_units)
            chain_completed = int(chain_completed_credit_wei)
        except (TypeError, ValueError) as exc:
            raise StableHubWorkerSessionError("bridge_deposit_amount_invalid") from exc
        if (amount <= 0 or str(deposit_amount_units).strip() != str(amount)
                or chain_completed < 0 or str(chain_completed_credit_wei).strip() != str(chain_completed)):
            raise StableHubWorkerSessionError("bridge_deposit_amount_invalid")
        key = f"{chain}:{clean_contract}:{clean_deposit}"
        expected = {
            "account_id": clean_account,
            "wallet_address": clean_wallet,
            "deposit_id": clean_deposit,
            "chain_id": chain,
            "contract_address": clean_contract,
            "deposit_amount_units": str(amount),
        }
        now = utc_now()
        with self._lock:
            data = self.store.load()
            deposits = data.setdefault("payout_deposits", {})
            previous_deposit = deposits.get(key)
            if isinstance(previous_deposit, dict):
                if any(str(previous_deposit.get(field)) != str(value) for field, value in expected.items()):
                    raise StableHubWorkerSessionError("bridge_deposit_replay_identity_conflict")
                account = data.setdefault("payout_accounts", {}).get(clean_account) or {}
                return {
                    "idempotent": True,
                    "delta_credit_wei": "0",
                    "chain_completed_credit_wei": str(chain_completed),
                    "local_completed_credit_wei": str(account.get("bridge_completed_credit_wei", 0)),
                    "deposit_id": clean_deposit,
                    "account": dict(account),
                }
            intent = data.setdefault("payout_deposit_intents", {}).get(key)
            if not isinstance(intent, dict) or any(
                str(intent.get(field)) != str(value) for field, value in expected.items()
            ):
                raise StableHubWorkerSessionError("bridge_completion_missing_verified_intent")
            account = self._ensure_account(
                data, account_id=clean_account, wallet_address=clean_wallet, default_credits=Decimal("0")
            )
            owner = normalize_address(account.get("wallet_address") or account.get("owner_address") or "")
            if owner and owner != clean_wallet:
                raise StableHubWorkerSessionError("bridge_account_wallet_mismatch")
            local_completed = int(account.get("bridge_completed_credit_wei", 0) or 0)
            updated = self._account_payload(
                account_id=clean_account,
                wallet_address=clean_wallet,
                available_credit_wei=int(account.get("available_credit_wei", "0") or 0) + amount,
                held_credit_wei=account.get("held_credit_wei", 0),
                spent_credit_wei=account.get("spent_credit_wei", 0),
                earned_credit_wei=account.get("earned_credit_wei", 0),
                bridge_completed_credit_wei=local_completed + amount,
                created_at=str(account.get("created_at") or ""),
                updated_at=now,
                metadata={**dict(account.get("metadata") or {}), "funding_model": "verified-individual-escrow-deposits-v1"},
            )
            data.setdefault("payout_accounts", {})[clean_account] = updated
            deposits[key] = {
                **expected,
                "payer_address": clean_wallet,
                "credits_granted": credit_wei_to_whole_credits_floor(amount),
                "credits_granted_wei": str(amount),
                "credits_granted_display": credit_wei_to_decimal_text(amount),
                "status": "bridge_completed",
                "created_at": now,
                "completion_tx_hash": str(completion_tx_hash or "").strip().lower(),
                "funding_tx_hash": str((metadata or {}).get("funding_tx_hash") or "").strip().lower(),
                "chain_completed_credit_wei": str(chain_completed),
                "metadata": dict(metadata or {}),
            }
            transaction = self._transaction(
                data,
                transaction_type="bridge_deposit_completed",
                account_id=clean_account,
                credit_wei=amount,
                deposit_id=clean_deposit,
                memo="verified individual escrow deposit",
                metadata={
                    "completion_tx_hash": str(completion_tx_hash or "").strip().lower(),
                    "chain_completed_credit_wei": str(chain_completed),
                    "chain_id": chain,
                    "contract_address": clean_contract,
                    **dict(metadata or {}),
                },
                transaction_id=stable_id("ctx", {"type": "bridge_deposit_completed", "deposit_key": key}),
            )
            data["payout_deposit_intents"][key] = {
                **intent, "status": "finalized", "finalized_at": now,
                "funding_tx_hash": str((metadata or {}).get("funding_tx_hash") or "").strip().lower(),
            }
            # FDB's store.atomic() wraps this entire load/update/save in one
            # conflict-checked transaction, including the finalized intent,
            # deposit ID, account balance and accounting transaction.
            self.store.save(data)
            return {
                "idempotent": False,
                "delta_credit_wei": str(amount),
                "chain_completed_credit_wei": str(chain_completed),
                "local_completed_credit_wei": str(local_completed + amount),
                "deposit_id": clean_deposit,
                "account": dict(updated),
                "transaction": dict(transaction),
            }

    @_atomic_stable_store_mutation
    def fund_account(
        self,
        *,
        account_id: str,
        wallet_address: str = "",
        credits: Any,
        replace: bool = False,
    ) -> dict[str, Any]:
        amount_wei = self._amount_to_credit_wei(credits, field_name="credits")
        clean_account = str(account_id or "").strip()
        if not clean_account:
            raise StableHubWorkerSessionError("account_id is required.")
        with self._lock:
            data = self.store.load()
            account = self._ensure_account(
                data,
                account_id=clean_account,
                wallet_address=wallet_address,
                default_credits=Decimal("0"),
            )
            available = int(account.get("available_credit_wei", "0") or 0)
            updated = self._account_payload(
                account_id=clean_account,
                wallet_address=wallet_address or account.get("wallet_address") or account.get("owner_address") or "",
                available_credit_wei=amount_wei if replace else available + amount_wei,
                held_credit_wei=account.get("held_credit_wei", 0),
                spent_credit_wei=account.get("spent_credit_wei", 0),
                earned_credit_wei=account.get("earned_credit_wei", 0),
                bridge_completed_credit_wei=account.get("bridge_completed_credit_wei", 0),
                created_at=str(account.get("created_at") or ""),
                updated_at=utc_now(),
                metadata=dict(account.get("metadata", {}) or {}),
            )
            data.setdefault("payout_accounts", {})[clean_account] = updated
            deposit_id = stable_id(
                "dep",
                {
                    "account_id": clean_account,
                    "wallet_address": normalize_address(wallet_address),
                    "credit_wei": str(amount_wei),
                    "replace": bool(replace),
                    "created_at": utc_now(),
                    # A clock tick is not an identity: concurrent grants can
                    # have identical timestamps, especially on Windows.
                    "nonce": secrets.token_hex(16),
                },
            )
            deposit = {
                "deposit_id": deposit_id,
                "account_id": clean_account,
                "payer_address": normalize_address(wallet_address),
                "credits_granted": credit_wei_to_whole_credits_floor(amount_wei),
                "credits_granted_wei": str(amount_wei),
                "credits_granted_display": credit_wei_to_decimal_text(amount_wei),
                "status": "indexed",
                "memo": "stable hub dev account funding",
                "created_at": utc_now(),
                "metadata": {"replace": bool(replace), "stable_hub": True},
            }
            data.setdefault("payout_deposits", {})[deposit_id] = deposit
            self._transaction(
                data,
                transaction_type="deposit_indexed",
                account_id=clean_account,
                credit_wei=amount_wei,
                deposit_id=deposit_id,
                memo="stable hub dev account funding",
                metadata={"replace": bool(replace), "stable_hub": True},
            )
            self._event(
                data,
                "stable.work.payout.account_funded",
                account_id=clean_account,
                credit_wei=str(amount_wei),
                credits=credit_wei_to_decimal_text(amount_wei),
                replace=replace,
            )
            self.store.save(data)
            return dict(updated)

    @_atomic_stable_store_mutation
    def transfer_pinky_reserve(self, *, intent: dict[str, Any], signature: str,
                               configured_reserve_wallet: str) -> dict[str, Any]:
        """Atomically move existing Hub credits into the configured Reserve wallet.

        The signed wallet intent authorizes exactly this recipient, amount and
        sweep ID. A repeated delivery returns the original receipt without a
        second debit. No local JSON file or SLH snapshot can create credits.
        """
        from main_computer.pinky_reserve_transfer import verify_sweep_signature
        verify_sweep_signature(intent, signature)
        source_wallet = normalize_address(intent['wallet_address'])
        reserve_wallet = normalize_address(configured_reserve_wallet)
        if (intent['cluster_id'] != self.cluster_id or
                str(intent['chain_id']) != str(self.topology.network.get('chain_id') or '') or
                intent['reserve_wallet_address'] != reserve_wallet):
            raise StableHubWorkerSessionError('pinky_reserve_identity_mismatch')
        amount = int(intent['credit_wei'])
        if amount <= 0 or amount % (10**17):
            raise StableHubWorkerSessionError('pinky_reserve_amount_invalid')
        sender_id = wallet_account_id(source_wallet)
        reserve_id = wallet_account_id(reserve_wallet)
        sweep_key = intent['sweep_id']
        with self._lock:
            data = self.store.load()
            # A historical receipt may use the old scope-prefixed key.
            # Never replay its sweep_id under the new signature without proof.
            if any(key.endswith(':'+sweep_key) for key in data.get('pinky_reserve_sweeps', {})):
                raise StableHubWorkerSessionError('legacy_pinky_sweep_reconcile_required')
            existing = data.setdefault('pinky_reserve_sweeps', {}).get(sweep_key)
            if existing is not None:
                if (existing['wallet_address'] != source_wallet or
                        existing['reserve_wallet_address'] != reserve_wallet or
                        existing['credit_wei'] != str(amount) or
                        existing['cluster_id'] != intent['cluster_id'] or
                        existing['chain_id'] != intent['chain_id']):
                    raise StableHubWorkerSessionError('pinky_sweep_idempotency_conflict')
                return dict(existing)
            accounts = data.setdefault('payout_accounts', {})
            sender = accounts.get(sender_id)
            if (not isinstance(sender, dict) or
                    normalize_address(sender.get('wallet_address') or '') != source_wallet):
                raise StableHubWorkerSessionError('pinky_source_wallet_not_funded')
            available = int(sender.get('available_credit_wei') or 0)
            if available < amount:
                raise StableHubWorkerSessionError('pinky_insufficient_credits')
            recipient = self._ensure_account(data, account_id=reserve_id,
                                              wallet_address=reserve_wallet,
                                              default_credits=Decimal('0'))
            accounts[sender_id] = self._account_payload(
                account_id=sender_id, wallet_address=source_wallet,
                available_credit_wei=available-amount,
                held_credit_wei=sender.get('held_credit_wei',0),
                spent_credit_wei=int(sender.get('spent_credit_wei',0))+amount,
                earned_credit_wei=sender.get('earned_credit_wei',0),
                bridge_completed_credit_wei=sender.get('bridge_completed_credit_wei',0),
                created_at=str(sender.get('created_at') or ''),
                metadata=dict(sender.get('metadata') or {}))
            accounts[reserve_id] = self._account_payload(
                account_id=reserve_id, wallet_address=reserve_wallet,
                available_credit_wei=int(recipient.get('available_credit_wei',0))+amount,
                held_credit_wei=recipient.get('held_credit_wei',0),
                spent_credit_wei=recipient.get('spent_credit_wei',0),
                earned_credit_wei=recipient.get('earned_credit_wei',0),
                bridge_completed_credit_wei=recipient.get('bridge_completed_credit_wei',0),
                created_at=str(recipient.get('created_at') or ''),
                metadata=dict(recipient.get('metadata') or {}))
            receipt_id=_stable_digest_id('pinkyreceipt',self.cluster_id,sweep_key)
            meta={'sweep_id':intent['sweep_id'],
                  'reserve_account_id':reserve_id,'receipt_id':receipt_id}
            self._transaction(data,transaction_type='pinky_reserve_out',account_id=sender_id,
                              credit_wei=amount, transaction_id=receipt_id+':debit',metadata=meta)
            self._transaction(data,transaction_type='pinky_reserve_in',account_id=reserve_id,
                              credit_wei=amount, transaction_id=receipt_id+':credit',metadata=meta)
            receipt={'ok':True,'status':'confirmed','receipt_id':receipt_id,
                     'sweep_id':intent['sweep_id'],
                     'cluster_id':intent['cluster_id'],'chain_id':intent['chain_id'],
                     'wallet_address':source_wallet,'reserve_wallet_address':reserve_wallet,
                     'credit_wei':str(amount),'confirmed_at':utc_now(),
                     'settlement_rail':'hub_internal_credit_transfer'}
            data['pinky_reserve_sweeps'][sweep_key]=receipt
            self.store.save(data)
            return dict(receipt)

    @_atomic_stable_store_mutation
    def transfer_org_credits(self, *, intent: dict[str, Any], signature: str) -> dict[str, Any]:
        """Debit and credit the same authoritative ledger in one transaction.

        A signed intent is distinct from the Pinky obligation settlement rail.
        An exact retry returns its original receipt, including after expiry.
        """
        from main_computer.org_credit_transfer import verify_transfer_signature
        message = verify_transfer_signature(intent, signature)
        if (intent['cluster_id'] != self.cluster_id or
                intent['chain_id'] != str(self.topology.network.get('chain_id') or '')):
            raise StableHubWorkerSessionError('credit_transfer_scope_mismatch')
        sender_wallet = intent['wallet_address']
        recipient_wallet = intent['recipient_wallet_address']
        sender_id, recipient_id = map(wallet_account_id, (sender_wallet, recipient_wallet))
        amount = int(intent['credit_wei'])
        key = sender_id + ':' + intent['transfer_id']
        digest = hashlib.sha256(message.encode('ascii')).hexdigest()
        with self._lock:
            data = self.store.load()
            transfers = data.setdefault('org_credit_transfers', {})
            existing = transfers.get(key)
            if existing is not None:
                if existing['intent_digest'] != digest:
                    raise StableHubWorkerSessionError('credit_transfer_idempotency_conflict')
                if existing.get('status') == 'expired_not_found':
                    raise StableHubWorkerSessionError('credit_transfer_expired_not_committed')
                return dict(existing)
            now = int(time.time())
            if not now < intent['expires_at'] <= now + 600:
                raise StableHubWorkerSessionError('credit_transfer_expired_or_future')
            accounts = data.setdefault('payout_accounts', {})
            sender = accounts.get(sender_id)
            if not isinstance(sender, dict) or sender.get('wallet_address') != sender_wallet:
                raise StableHubWorkerSessionError('credit_transfer_source_not_funded')
            # Existing held credits are never available to this transfer.
            sender = self._ensure_account(data, account_id=sender_id, wallet_address=sender_wallet)
            if int(sender['available_credit_wei']) < amount:
                raise StableHubWorkerSessionError('credit_transfer_insufficient_available')
            recipient = self._ensure_account(data, account_id=recipient_id,
                                             wallet_address=recipient_wallet, default_credits=Decimal('0'))
            if recipient.get('wallet_address') != recipient_wallet:
                raise StableHubWorkerSessionError('credit_transfer_recipient_mismatch')
            for account, account_id, wallet, delta in ((sender, sender_id, sender_wallet, -amount),
                                                       (recipient, recipient_id, recipient_wallet, amount)):
                accounts[account_id] = self._account_payload(
                    account_id=account_id, wallet_address=wallet,
                    available_credit_wei=int(account['available_credit_wei']) + delta,
                    held_credit_wei=account.get('held_credit_wei', 0),
                    spent_credit_wei=account.get('spent_credit_wei', 0),
                    earned_credit_wei=account.get('earned_credit_wei', 0),
                    bridge_completed_credit_wei=account.get('bridge_completed_credit_wei', 0),
                    created_at=account.get('created_at', ''), metadata=dict(account.get('metadata') or {}))
            receipt_id = _stable_digest_id('orgtransfer', self.cluster_id, key)
            meta = {'transfer_id': intent['transfer_id'], 'receipt_id': receipt_id,
                    'sender_account_id': sender_id, 'recipient_account_id': recipient_id}
            for account_id, direction in ((sender_id, 'out'), (recipient_id, 'in')):
                self._transaction(data, transaction_type='org_credit_transfer_' + direction,
                                  account_id=account_id, credit_wei=amount,
                                  transaction_id=receipt_id + ':' + direction, metadata=meta)
            receipt = {'ok': True, 'status': 'confirmed', 'receipt_id': receipt_id,
                       'intent_digest': digest, **intent, 'confirmed_at': utc_now(),
                       'settlement_rail': 'hub_internal_credit_transfer'}
            transfers[key] = receipt
            self.store.save(data)
            return dict(receipt)

    def get_account(self, account_id: str) -> dict[str, Any] | None:
        clean_account = str(account_id or "").strip()
        if not clean_account:
            return None
        with self._lock:
            data = self.store.load()
            account = data.get("payout_accounts", {}).get(clean_account)
            return dict(account) if isinstance(account, dict) else None

    def get_hold_for_request(self, *, account_id: str, request_id: str) -> dict[str, Any] | None:
        clean_account = str(account_id or "").strip()
        if not clean_account:
            return None
        request_id = normalize_request_id(request_id)
        hold_id = _stable_digest_id("hold", self.cluster_id, clean_account, request_id)
        with self._lock:
            data = self.store.load()
            hold = data.get("payout_holds", {}).get(hold_id)
            return dict(hold) if isinstance(hold, dict) else None

    @_atomic_stable_store_mutation
    def create_hold(
        self, *, account_id: str, wallet_address: str, request_id: str,
        session_id: str, worker_id: str, selected_price: dict[str, Any],
        run_id: str = "", partition: str = "",
        requester_max_price: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Reserve one request's price without earning or charging it.

        The reservation and account debit share an FDB transaction. Another
        Hub cannot spend reserved funds, and a retry cannot reserve twice.
        """
        account_id = str(account_id or "").strip()
        request_id = normalize_request_id(request_id)
        session_id = normalize_session_id(session_id)
        worker_id = normalize_worker_id(worker_id)
        price = normalize_price(selected_price, field_name="selected worker price")
        maximum = None
        amount = self._amount_to_credit_wei(price.get("amount"), field_name="selected worker price.amount")
        if requester_max_price:
            maximum = normalize_price(requester_max_price, field_name="requester max_price")
            if maximum.get("unit") != price.get("unit") or amount > self._amount_to_credit_wei(
                maximum.get("amount"), field_name="requester max_price.amount"
            ):
                raise StableHubWorkerSessionError("selected worker price exceeds requester max_price.")
        if not account_id:
            raise StableHubWorkerSessionError("account_id is required.")
        hold_id = _stable_digest_id("hold", self.cluster_id, account_id, request_id)
        now = utc_now()
        with self._lock:
            data = self.store.load()
            holds = data.setdefault("payout_holds", {})
            existing = holds.get(hold_id)
            if isinstance(existing, dict):
                if (str(existing.get("session_id")) != session_id
                    or str(existing.get("worker_id")) != worker_id
                    or int(existing.get("credit_wei", "0")) != amount
                    or str(existing.get("unit")) != str(price.get("unit"))):
                    raise StableHubWorkerSessionError("request_hold_conflict")
                if (existing.get("wallet_address") != normalize_address(wallet_address)
                    or existing.get("run_id") != str(run_id)
                    or existing.get("partition") != str(partition)
                    or existing.get("requester_max_price") != dict(maximum or {})):
                    raise StableHubWorkerSessionError("request_hold_intent_conflict")
                if existing.get("status") != "held":
                    raise StableHubWorkerSessionError("request_hold_already_finalized")
                return dict(existing)
            account = self._ensure_account(data, account_id=account_id, wallet_address=wallet_address)
            if (normalize_address(account.get("wallet_address") or "")
                and normalize_address(account.get("wallet_address") or "") != normalize_address(wallet_address)):
                raise StableHubWorkerSessionError("request_account_wallet_mismatch")
            available = int(account.get("available_credit_wei", "0"))
            if available < amount:
                raise StableHubWorkerSessionError("requester_funds_unavailable")
            data["payout_accounts"][account_id] = self._account_payload(
                account_id=account_id,
                wallet_address=str(account.get("wallet_address") or wallet_address),
                available_credit_wei=available - amount,
                held_credit_wei=int(account.get("held_credit_wei", "0")) + amount,
                spent_credit_wei=account.get("spent_credit_wei", 0),
                earned_credit_wei=account.get("earned_credit_wei", 0),
                bridge_completed_credit_wei=account.get("bridge_completed_credit_wei", 0),
                created_at=str(account.get("created_at") or ""),
                metadata=dict(account.get("metadata") or {}),
            )
            hold = {
                "hold_id": hold_id, "status": "held", "account_id": account_id,
                "wallet_address": normalize_address(wallet_address),
                "request_id": request_id, "session_id": session_id,
                "run_id": str(run_id), "partition": str(partition),
                "selected_price": dict(price), "requester_max_price": dict(maximum or {}),
                "worker_id": worker_id, "worker_node_id": worker_id,
                "credit_wei": str(amount), "amount": credit_wei_to_decimal_text(amount),
                "unit": price.get("unit"), "created_at": now, "updated_at": now,
            }
            holds[hold_id] = hold
            self._event(data, "stable.work.payout.held", hold_id=hold_id,
                        session_id=session_id, request_id=request_id, account_id=account_id)
            self.store.save(data)
            return dict(hold)

    @_atomic_stable_store_mutation
    def release_hold(self, *, hold_id: str, session_id: str) -> dict[str, Any]:
        """Return reserved funds on failure; never invent a second refund."""
        with self._lock:
            data = self.store.load()
            holds = data.setdefault("payout_holds", {})
            hold = holds.get(hold_id)
            if not isinstance(hold, dict) or str(hold.get("session_id")) != str(session_id):
                raise StableHubWorkerSessionError("request_hold_missing_or_mismatched")
            if hold.get("status") == "released":
                return dict(hold)
            if hold.get("status") != "held":
                raise StableHubWorkerSessionError("request_hold_already_charged")
            account_id = str(hold["account_id"])
            account = data["payout_accounts"][account_id]
            amount = int(hold["credit_wei"])
            held = int(account.get("held_credit_wei", 0))
            if held < amount:
                raise StableHubWorkerSessionError("request_hold_account_inconsistent")
            data["payout_accounts"][account_id] = self._account_payload(
                account_id=account_id,
                wallet_address=str(account.get("wallet_address") or ""),
                available_credit_wei=int(account.get("available_credit_wei", 0)) + amount,
                held_credit_wei=held - amount,
                spent_credit_wei=account.get("spent_credit_wei", 0),
                earned_credit_wei=account.get("earned_credit_wei", 0),
                bridge_completed_credit_wei=account.get("bridge_completed_credit_wei", 0),
                created_at=str(account.get("created_at") or ""),
                metadata=dict(account.get("metadata") or {}),
            )
            hold = dict(hold, status="released", released_at=utc_now(), updated_at=utc_now())
            holds[hold_id] = hold
            self._event(data, "stable.work.payout.released", hold_id=hold_id,
                        session_id=session_id, request_id=hold["request_id"], account_id=account_id)
            self.store.save(data)
            return dict(hold)

    def charge_hold(
        self, *, hold_id: str, session_id: str, request_id: str,
        worker_id: str, result: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Convert exactly one reserved request to a charged worker earning."""
        with self._lock:
            hold = self.store.load().get("payout_holds", {}).get(hold_id)
            if not isinstance(hold, dict):
                raise StableHubWorkerSessionError("request_hold_missing_or_mismatched")
            hold = dict(hold)
        return self.spend_request_credit(
            account_id=str(hold.get("account_id") or ""),
            wallet_address=str(hold.get("wallet_address") or ""),
            request_id=request_id, session_id=session_id,
            run_id=str(hold.get("run_id") or ""), worker_id=worker_id,
            selected_price=dict(hold.get("selected_price") or {
                "amount": hold.get("amount"), "unit": hold.get("unit")
            }), requester_max_price=dict(hold.get("requester_max_price") or {}) or None,
            partition=str(hold.get("partition") or ""), hold_id=hold_id,
            result=result,
        )

    @_atomic_stable_store_mutation
    def spend_request_credit(
        self,
        *,
        account_id: str,
        wallet_address: str,
        request_id: str,
        session_id: str,
        run_id: str,
        worker_id: str,
        selected_price: dict[str, Any],
        requester_max_price: dict[str, Any] | None,
        partition: str,
        worker_account_id: str = "",
        hold_id: str = "",
        result: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        request_id = normalize_request_id(request_id)
        session_id = normalize_session_id(session_id)
        worker_id = normalize_worker_id(worker_id)
        # Paid live sessions pass the wallet-derived account validated by the
        # Hub. worker_id here is only the Hub-created execution/connection slot.
        # Standalone ledger calls without a live socket can name the account
        # directly as worker_id.
        earning_account_id = (
            wallet_account_id(worker_account_id)
            if worker_account_id else worker_id
        )
        clean_account = str(account_id or "").strip()
        if not clean_account:
            raise StableHubWorkerSessionError("account_id is required.")
        price = normalize_price(selected_price, field_name="selected worker price")
        amount_wei = self._amount_to_credit_wei(price.get("amount"), field_name="selected worker price.amount")
        max_price = normalize_price(requester_max_price, field_name="requester max_price") if requester_max_price else None
        if max_price is not None:
            if str(max_price.get("unit")) != str(price.get("unit")):
                raise StableHubWorkerSessionError("selected worker price unit does not match requester max_price unit.")
            max_price_wei = self._amount_to_credit_wei(max_price.get("amount"), field_name="requester max_price.amount")
            if amount_wei > max_price_wei:
                raise StableHubWorkerSessionError("selected worker price exceeds requester max_price.")
        now = utc_now()
        charge_id = stable_id(
            "chg",
            {
                "account_id": clean_account,
                "request_id": request_id,
                "session_id": session_id,
                "worker_id": worker_id,
                "credit_wei": str(amount_wei),
                "direct_spend": not bool(hold_id),
            },
        )
        earning_id = stable_id(
            "earn",
            {
                "worker_account_id": earning_account_id,
                "requester_account_id": clean_account,
                "request_id": request_id,
                "earned_credit_wei": str(amount_wei),
            },
        )
        with self._lock:
            data = self.store.load()
            existing_charge = data.setdefault("payout_charges", {}).get(charge_id)
            existing_earning = data.setdefault("worker_earnings", {}).get(earning_id)
            if isinstance(existing_charge, dict):
                if worker_id and not isinstance(existing_earning, dict):
                    raise StableHubWorkerSessionError("request_charge_earning_inconsistent")
                # The legacy charge ID does not encode the hold, wallet,
                # beneficiary, unit, run or partition. A receipt is not an
                # authorization to substitute any of those fields on replay.
                if existing_charge.get("hold_id") != hold_id:
                    raise StableHubWorkerSessionError("request_charge_conflict")
                expected = {
                    "account_id": clean_account, "request_id": request_id,
                    "session_id": session_id, "run_id": str(run_id),
                    "worker_id": earning_account_id, "worker_account_id": earning_account_id,
                    "worker_node_id": worker_id, "unit": price.get("unit"),
                    "hold_id": hold_id, "amount": credit_wei_to_decimal_text(amount_wei),
                }
                if (existing_charge.get("charge_id") != charge_id
                    or existing_charge.get("status") != "charged"
                    or existing_charge.get("charged_credit_wei") != str(amount_wei)
                    or existing_charge.get("worker_earning_id") != earning_id):
                    raise StableHubWorkerSessionError("request_charge_conflict")
                for field, value in expected.items():
                    if existing_charge.get(field) != value:
                        raise StableHubWorkerSessionError("request_charge_conflict")
                    if existing_earning.get(field) != value:
                        raise StableHubWorkerSessionError("request_charge_earning_inconsistent")
                if (existing_earning.get("earning_id") != earning_id
                    or existing_earning.get("charge_id") != charge_id
                    or existing_earning.get("earned_credit_wei") != str(amount_wei)
                    or existing_earning.get("status") not in {"earned", "paid"}):
                    raise StableHubWorkerSessionError("request_charge_earning_inconsistent")
                # New receipts bind fields not retained in historic charge
                # records. Never backfill a missing historic value from a retry.
                if "intent_version" in existing_charge:
                    if (existing_charge.get("intent_version") != 1
                        or existing_charge.get("partition") != str(partition)
                        or existing_charge.get("requester_max_price") != dict(max_price or {})):
                        raise StableHubWorkerSessionError("request_charge_conflict")
                # The original charge audit is already persisted atomically,
                # including the wallet. Do not trust a mutable account record
                # or caller-controlled metadata as historical wallet evidence.
                charge_audits = [event for event in data.get("bridge_audit", {}).values()
                                 if event.get("event_type") == "hub.request.charged"
                                 and event.get("reference_id") == charge_id]
                if len(charge_audits) != 1:
                    raise StableHubWorkerSessionError("request_charge_audit_inconsistent")
                audit = charge_audits[0]
                if (audit.get("wallet_address") != normalize_address(wallet_address)
                    or audit.get("account_id") != clean_account
                    or audit.get("worker_node_id") != worker_id
                    or audit.get("amount_wei") != str(amount_wei)):
                    raise StableHubWorkerSessionError("request_charge_conflict")
                if hold_id:
                    committed_hold = data.get("payout_holds", {}).get(hold_id)
                    if (not isinstance(committed_hold, dict)
                        or committed_hold.get("status") != "charged"
                        or committed_hold.get("hold_id") != hold_id
                        or committed_hold.get("account_id") != clean_account
                        or committed_hold.get("wallet_address") != normalize_address(wallet_address)
                        or committed_hold.get("request_id") != request_id
                        or committed_hold.get("session_id") != session_id
                        or committed_hold.get("worker_id") != worker_id
                        or committed_hold.get("credit_wei") != str(amount_wei)
                        or committed_hold.get("unit") != price.get("unit")):
                        raise StableHubWorkerSessionError("request_charge_hold_inconsistent")
                if hold_id and "intent_version" in existing_charge:
                    if (committed_hold.get("run_id") != str(run_id)
                        or committed_hold.get("partition") != str(partition)
                        or committed_hold.get("requester_max_price") != dict(max_price or {})):
                        raise StableHubWorkerSessionError("request_charge_hold_inconsistent")
                return {
                    "charge": dict(existing_charge),
                    "worker_earning": dict(existing_earning) if isinstance(existing_earning, dict) else {},
                    "idempotent": True,
                    "direct_spend": not bool(hold_id),
                    "legacy_holds_cancelled": [],
                }

            # The logical request is uniquely charged per requester, even if
            # a retry is routed to a different session or worker. A changed
            # charge identity for the same request is a conflict, not revenue.
            for prior in data.setdefault("payout_charges", {}).values():
                if not isinstance(prior, dict):
                    continue
                if str(prior.get("account_id") or "") != clean_account:
                    continue
                if str(prior.get("request_id") or "") != request_id:
                    continue
                if str(prior.get("charge_id") or "") != charge_id:
                    raise StableHubWorkerSessionError("request_charge_conflict")

            if isinstance(existing_earning, dict):
                raise StableHubWorkerSessionError("request_charge_earning_inconsistent")
            account = self._ensure_account(data, account_id=clean_account, wallet_address=wallet_address)
            if normalize_address(account.get("wallet_address") or account.get("owner_address") or "") != normalize_address(wallet_address):
                raise StableHubWorkerSessionError("request_account_wallet_mismatch")
            available = int(account.get("available_credit_wei", "0") or 0)
            held = int(account.get("held_credit_wei", "0") or 0)
            reservation = data.setdefault("payout_holds", {}).get(hold_id) if hold_id else None
            if hold_id:
                if (not isinstance(reservation, dict)
                    or reservation.get("status") != "held"
                    or str(reservation.get("account_id")) != clean_account
                    or str(reservation.get("session_id")) != session_id
                    or str(reservation.get("request_id")) != request_id
                    or str(reservation.get("worker_id")) != worker_id
                    or int(reservation.get("credit_wei", 0)) != amount_wei
                    or str(reservation.get("unit")) != str(price.get("unit"))
                    or (normalize_address(reservation.get("wallet_address") or "")
                        != normalize_address(wallet_address))
                    or held < amount_wei):
                    raise StableHubWorkerSessionError("request_hold_missing_or_mismatched")
                if (reservation.get("run_id") != str(run_id)
                    or reservation.get("partition") != str(partition)
                    or reservation.get("requester_max_price") != dict(max_price or {})):
                    raise StableHubWorkerSessionError("request_hold_intent_conflict")
            spendable = held if hold_id else available
            if spendable < amount_wei:
                self._event(
                    data,
                    "stable.work.payout.spend_rejected",
                    session_id=session_id,
                    request_id=request_id,
                    account_id=clean_account,
                    worker_id=worker_id,
                    credit_wei=str(amount_wei),
                    amount=credit_wei_to_decimal_text(amount_wei),
                    reason="insufficient_requester_credits",
                )
                self.store.save(data)
                raise StableHubWorkerSessionError("requester_funds_unavailable")

            # Never cancel unrelated reservations. Each accepted session owns
            # exactly one held amount; a direct-spend compatibility call may use
            # only the unreserved available balance.
            collapsed_holds: list[str] = []
            if hold_id:
                data["payout_holds"][hold_id] = dict(
                    reservation, status="charged", charged_at=now, updated_at=now
                )

            updated_account = self._account_payload(
                account_id=account["account_id"],
                wallet_address=account.get("wallet_address") or account.get("owner_address") or wallet_address or "",
                available_credit_wei=available if hold_id else available - amount_wei,
                held_credit_wei=held - amount_wei if hold_id else held,
                spent_credit_wei=int(account.get("spent_credit_wei", "0") or 0) + amount_wei,
                earned_credit_wei=account.get("earned_credit_wei", 0),
                bridge_completed_credit_wei=account.get("bridge_completed_credit_wei", 0),
                created_at=str(account.get("created_at") or ""),
                updated_at=now,
                metadata=dict(account.get("metadata", {}) or {}),
            )

            charge = {
                "charge_id": charge_id,
                "hold_id": hold_id,
                "session_id": session_id,
                "run_id": str(run_id),
                "account_id": clean_account,
                "request_id": request_id,
                "worker_id": earning_account_id,
                "worker_account_id": earning_account_id,
                "worker_node_id": worker_id,
                "amount": credit_wei_to_decimal_text(amount_wei),
                "unit": price.get("unit"),
                "charged_credits": credit_wei_to_whole_credits_floor(amount_wei),
                "charged_credit_wei": str(amount_wei),
                "charged_credits_display": credit_wei_to_decimal_text(amount_wei),
                "released_credits": 0,
                "released_credit_wei": "0",
                "released_credits_display": "0",
                "worker_earning_id": earning_id,
                "intent_version": 1,
                "partition": str(partition),
                "requester_max_price": dict(max_price or {}),
                "status": "charged",
                "created_at": now,
                "metadata": {
                    "direct_spend": not bool(hold_id),
                    "legacy_holds_cancelled": collapsed_holds,
                    **json.loads(json.dumps(metadata or {})),
                },
            }
            earning = {
                "earning_id": earning_id,
                "charge_id": charge_id,
                "hold_id": hold_id,
                "session_id": session_id,
                "run_id": str(run_id),
                "account_id": clean_account,
                "request_id": request_id,
                "worker_id": earning_account_id,
                "worker_account_id": earning_account_id,
                "worker_node_id": worker_id,
                "worker_commitment": make_worker_commitment(
                    worker_node_id=worker_id,
                    request_id=request_id,
                    epoch_salt=self.ledger_namespace,
                ),
                "amount": credit_wei_to_decimal_text(amount_wei),
                "unit": price.get("unit"),
                "credits": credit_wei_to_whole_credits_floor(amount_wei),
                "earned_credit_wei": str(amount_wei),
                "earned_credits_display": credit_wei_to_decimal_text(amount_wei),
                "status": "earned",
                "claim_status": "unclaimed",
                "settlement_status": "not_settled",
                "batch_id": "",
                "created_at": now,
                # A financial earning proves the accounting obligation, not the
                # semantic output. Retain only a canonical digest in the shared
                # financial ledger; the accepted session owns delivery/retention.
                "result_sha256": hashlib.sha256(json.dumps(result or {},
                    sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                    allow_nan=False).encode("utf-8")).hexdigest(),
                "metadata": {"stable_hub": True, "direct_spend": not bool(hold_id), **dict(metadata or {})},
            }
            data.setdefault("payout_accounts", {})[account["account_id"]] = updated_account
            data.setdefault("payout_charges", {})[charge_id] = charge
            data.setdefault("worker_earnings", {})[earning_id] = earning
            self._transaction(
                data,
                transaction_type="request_charged",
                account_id=account["account_id"],
                credit_wei=amount_wei,
                request_id=request_id,
                worker_id=worker_id,
                hold_id=hold_id,
                memo=f"spent credits for stable work request {request_id}",
                metadata={
                    "charge_id": charge_id,
                    "session_id": session_id,
                    "direct_spend": not bool(hold_id),
                    "legacy_holds_cancelled": collapsed_holds,
                    **dict(metadata or {}),
                },
            )
            self._bridge_audit_event(
                data,
                event_type="hub.request.charged",
                wallet_address=wallet_address,
                account_id=clean_account,
                worker_id=worker_id,
                amount_wei=amount_wei,
                reference_id=charge_id,
                metadata={"request_id": request_id, "session_id": session_id, "direct_spend": not bool(hold_id), **dict(metadata or {})},
            )
            self._bridge_audit_event(
                data,
                event_type="hub.worker.earning.recorded",
                worker_id=worker_id,
                amount_wei=amount_wei,
                reference_id=earning_id,
                metadata={"request_id": request_id, "charge_id": charge_id, "account_id": clean_account, "direct_spend": not bool(hold_id), **dict(metadata or {})},
            )
            self._event(
                data,
                "stable.work.payout.spent",
                charge_id=charge_id,
                earning_id=earning_id,
                session_id=session_id,
                request_id=request_id,
                account_id=clean_account,
                worker_id=worker_id,
                amount=charge["amount"],
                credit_wei=charge["charged_credit_wei"],
                unit=price.get("unit"),
                direct_spend=not bool(hold_id),
            )
            self.store.save(data)
            return {
                "charge": dict(charge),
                "worker_earning": dict(earning),
                "idempotent": False,
                "direct_spend": not bool(hold_id),
                "legacy_holds_cancelled": collapsed_holds,
                "selected_price": {**dict(price), "credit_wei": str(amount_wei)},
                "requester_max_price": dict(max_price) if max_price else {},
            }

    @_atomic_stable_store_mutation
    def record_worker_claim(self, *, worker_id: str, earning_ids: list[str] | None = None, idempotency_key: str = "") -> dict[str, Any]:
        worker_id = normalize_worker_id(worker_id)
        key = str(idempotency_key or "").strip()
        with self._lock:
            data = self.store.load()
            earnings = data.setdefault("worker_earnings", {})
            requested_ids = sorted(set(str(item) for item in (earning_ids or []) if str(item)))
            selected_ids = [str(item) for item in (earning_ids or []) if str(item)]
            if key:
                for claim in data.setdefault("worker_claims", {}).values():
                    if isinstance(claim, dict) and claim.get("worker_id") == worker_id and claim.get("idempotency_key") == key:
                        if "claim_intent_version" in claim:
                            if (claim.get("claim_intent_version") != 1
                                or claim.get("requested_earning_ids") != requested_ids):
                                raise StableHubWorkerSessionError("worker_claim_idempotency_conflict")
                        elif requested_ids and requested_ids != sorted(set(claim.get("earning_ids") or [])):
                            # Historic claims did not retain the original selector.
                            # An explicit retry may only name the recorded earnings.
                            raise StableHubWorkerSessionError("worker_claim_idempotency_conflict")
                        return dict(claim)
            if not selected_ids:
                selected_ids = [
                    eid
                    for eid, earning in earnings.items()
                    if isinstance(earning, dict)
                    and earning.get("worker_id") == worker_id
                    and earning.get("claim_status") == "unclaimed"
                    and earning.get("status") == "earned"
                ]
            if not selected_ids:
                return {
                    "claim_id": _stable_digest_id("claim-empty", self.cluster_id, worker_id, key or "no-unclaimed-earnings"),
                    "worker_id": worker_id,
                    "worker_node_id": worker_id,
                    "earning_ids": [],
                    "amount": "0",
                    "unit": "credit",
                    "claimed_credits": 0,
                    "claimed_credit_wei": "0",
                    "claimed_credits_display": "0",
                    "status": "empty",
                    "settlement_status": "not_settled",
                    "idempotency_key": key,
                    "created_at": utc_now(),
                    "empty": True,
                }
            amount_wei = 0
            unit = "credit"
            claimable_ids: list[str] = []
            for earning_id in selected_ids:
                earning = earnings.get(earning_id)
                if not isinstance(earning, dict) or earning.get("worker_id") != worker_id:
                    raise StableHubWorkerSessionError("worker earning is not claimable by this worker.")
                if earning.get("claim_status") != "unclaimed" or earning.get("status") != "earned":
                    continue
                unit = str(earning.get("unit") or unit)
                amount_wei += int(earning.get("earned_credit_wei") or credit_decimal_text_to_wei(str(earning.get("amount", "0"))))
                earning = dict(earning)
                earning["claim_status"] = "claimed"
                earnings[earning_id] = earning
                claimable_ids.append(earning_id)
            if not claimable_ids:
                return {
                    "claim_id": _stable_digest_id("claim-empty", self.cluster_id, worker_id, key or "already-claimed"),
                    "worker_id": worker_id,
                    "worker_node_id": worker_id,
                    "earning_ids": [],
                    "amount": "0",
                    "unit": unit,
                    "claimed_credits": 0,
                    "claimed_credit_wei": "0",
                    "claimed_credits_display": "0",
                    "status": "empty",
                    "settlement_status": "not_settled",
                    "idempotency_key": key,
                    "created_at": utc_now(),
                    "empty": True,
                }
            claim_id = stable_id(
                "wclaim",
                {
                    "worker_node_id": worker_id,
                    "earning_ids": claimable_ids,
                    "claimed_credit_wei": str(amount_wei),
                    "idempotency_key": key,
                },
            )
            claim = {
                "claim_id": claim_id,
                "worker_id": worker_id,
                "worker_node_id": worker_id,
                "earning_ids": claimable_ids,
                "claim_intent_version": 1,
                "requested_earning_ids": requested_ids,
                "amount": credit_wei_to_decimal_text(amount_wei),
                "unit": unit,
                "claimed_credits": credit_wei_to_whole_credits_floor(amount_wei),
                "claimed_credit_wei": str(amount_wei),
                "claimed_credits_display": credit_wei_to_decimal_text(amount_wei),
                "status": "claimed",
                "settlement_status": "not_settled",
                "idempotency_key": key,
                "created_at": utc_now(),
                "metadata": {"stable_hub": True},
            }
            data.setdefault("worker_claims", {})[claim_id] = claim
            self._transaction(
                data,
                transaction_type="worker_claimed",
                account_id=worker_id,
                credit_wei=amount_wei,
                worker_id=worker_id,
                memo=f"worker claimed {len(claimable_ids)} earning(s)",
                metadata={"claim_id": claim_id, "earning_ids": claimable_ids},
            )
            self._event(data, "stable.work.payout.claimed", claim_id=claim_id, worker_id=worker_id, amount=claim["amount"], credit_wei=claim["claimed_credit_wei"], unit=unit)
            self.store.save(data)
            return dict(claim)

    @_atomic_stable_store_mutation
    def create_worker_settlement_batch(self, *, worker_id: str, claim_ids: list[str] | None = None, idempotency_key: str = "") -> dict[str, Any]:
        worker_id = normalize_worker_id(worker_id)
        key = str(idempotency_key or "").strip()
        with self._lock:
            data = self.store.load()
            selected_ids = [str(item) for item in (claim_ids or []) if str(item)]
            if len(selected_ids) != len(set(selected_ids)):
                raise StableHubWorkerSessionError("duplicate_claim_ids")
            batches = data.setdefault("payout_settlements", {})
            if key:
                for batch in batches.values():
                    if isinstance(batch, dict) and batch.get("worker_id") == worker_id and batch.get("idempotency_key") == key:
                        # An idempotency key identifies a financial intention, not
                        # merely a prior response. Claim ordering is immaterial.
                        if selected_ids and set(selected_ids) != set(batch.get("claim_ids") or []):
                            raise StableHubWorkerSessionError("settlement_batch_idempotency_conflict")
                        return dict(batch)
            claims = data.setdefault("worker_claims", {})
            if not selected_ids:
                selected_ids = [
                    cid
                    for cid, claim in claims.items()
                    if isinstance(claim, dict)
                    and claim.get("worker_id") == worker_id
                    and claim.get("settlement_status") == "not_settled"
                    and claim.get("status") == "claimed"
                ]
            if not selected_ids:
                return {
                    "batch_id": _stable_digest_id("settle-empty", self.cluster_id, worker_id, key or "no-unsettled-claims"),
                    "worker_id": worker_id,
                    "worker_node_id": worker_id,
                    "claim_ids": [],
                    "amount": "0",
                    "unit": "credit",
                    "total_credits_exact": 0,
                    "total_credits_published": 0,
                    "total_credit_wei_exact": "0",
                    "total_credit_wei_published": "0",
                    "dust_credit_wei": "0",
                    "status": "empty",
                    "idempotency_key": key,
                    "created_at": utc_now(),
                    "empty": True,
                }
            # Validate the entire intention before changing any claim. A
            # pre-existing batch owns its claims even after being settled; the
            # same earning must never be re-batched under a different key.
            already_batched = {
                str(claim_id)
                for batch in batches.values()
                if isinstance(batch, dict) and str(batch.get("status") or "") != "cancelled"
                for claim_id in batch.get("claim_ids", [])
            }
            amount_wei = 0
            unit = "credit"
            for claim_id in selected_ids:
                claim = claims.get(claim_id)
                if not isinstance(claim, dict) or claim.get("worker_id") != worker_id:
                    raise StableHubWorkerSessionError("worker claim is not settleable by this worker.")
                if claim.get("status") != "claimed":
                    raise StableHubWorkerSessionError("worker claim is not settleable from its current status.")
                if claim_id in already_batched or str(claim.get("settlement_status") or "not_settled") != "not_settled":
                    raise StableHubWorkerSessionError("worker_claim_already_batched")
                unit = str(claim.get("unit") or unit)
                amount_wei += int(claim.get("claimed_credit_wei") or credit_decimal_text_to_wei(str(claim.get("amount", "0"))))
            for claim_id in selected_ids:
                claim = dict(claims[claim_id])
                claim["settlement_status"] = "batched"
                claims[claim_id] = claim
            batch_id = stable_id(
                "batch",
                {
                    "window_start": "",
                    "window_end": utc_now(),
                    "total_credit_wei_published": str(amount_wei),
                    "claim_ids": selected_ids,
                    "worker_node_id": worker_id,
                    "idempotency_key": key,
                },
            )
            batch = {
                "batch_id": batch_id,
                "worker_id": worker_id,
                "worker_node_id": worker_id,
                "claim_ids": selected_ids,
                "amount": credit_wei_to_decimal_text(amount_wei),
                "unit": unit,
                "total_credits_exact": credit_wei_to_whole_credits_floor(amount_wei),
                "total_credits_published": credit_wei_to_whole_credits_floor(amount_wei),
                "dust_credits": 0,
                "total_credit_wei_exact": str(amount_wei),
                "total_credit_wei_published": str(amount_wei),
                "dust_credit_wei": "0",
                "total_credits_exact_display": credit_wei_to_decimal_text(amount_wei),
                "total_credits_published_display": credit_wei_to_decimal_text(amount_wei),
                "dust_credits_display": "0",
                "worker_count": 1,
                "status": "batched",
                "idempotency_key": key,
                "created_at": utc_now(),
                "metadata": {"stable_hub": True, "golden_path": True},
            }
            data.setdefault("payout_settlements", {})[batch_id] = batch
            self._event(data, "stable.work.payout.settlement_batched", batch_id=batch_id, worker_id=worker_id, amount=batch["amount"], credit_wei=batch["total_credit_wei_published"], unit=unit)
            self.store.save(data)
            return dict(batch)

    @_atomic_stable_store_mutation
    def settle_worker_settlement_batch(self, *, batch_id: str, settlement_reference: str = "", idempotency_key: str = "") -> dict[str, Any]:
        clean_batch = str(batch_id or "").strip()
        if not clean_batch:
            raise StableHubWorkerSessionError("batch_id is required.")
        with self._lock:
            data = self.store.load()
            batches = data.setdefault("payout_settlements", {})
            batch = batches.get(clean_batch)
            if not isinstance(batch, dict):
                raise StableHubWorkerSessionError("worker settlement batch does not exist.")
            effective_reference = str(settlement_reference or clean_batch)
            effective_idempotency_key = str(idempotency_key or "")
            if batch.get("status") == "settled":
                existing_reference = str(batch.get("settlement_reference") or clean_batch)
                existing_key = str(batch.get("settlement_idempotency_key") or "")
                if existing_reference != effective_reference:
                    raise StableHubWorkerSessionError("settlement_reference_conflict")
                if effective_idempotency_key and existing_key and existing_key != effective_idempotency_key:
                    raise StableHubWorkerSessionError("settlement_idempotency_key_conflict")
                return dict(batch)
            if batch.get("status") not in {"batched", "opened", "approved"}:
                raise StableHubWorkerSessionError("worker settlement batch is not settleable from its current status.")
            batch = dict(batch)
            batch["status"] = "settled"
            batch["settled_at"] = utc_now()
            batch["settlement_reference"] = effective_reference
            batch["settlement_idempotency_key"] = effective_idempotency_key
            batches[clean_batch] = batch
            # Wallet-backed Worker earnings become spendable at settlement.
            # Historical worker-node IDs are not wallet addresses, and retain
            # their existing payout semantics.
            worker_account = str(batch.get("worker_id") or "")
            if (len(worker_account)==42 and worker_account.startswith("0x") and
                    all(c in "0123456789abcdef" for c in worker_account[2:])):
                amount_wei = int(batch.get("total_credit_wei_published") or 0)
                if amount_wei <= 0:
                    raise StableHubWorkerSessionError("settlement_amount_invalid")
                account = self._ensure_account(data, account_id=worker_account,
                                               wallet_address=worker_account,
                                               default_credits=Decimal("0"))
                data.setdefault("payout_accounts", {})[worker_account] = self._account_payload(
                    account_id=worker_account, wallet_address=worker_account,
                    available_credit_wei=int(account.get("available_credit_wei") or 0)+amount_wei,
                    held_credit_wei=account.get("held_credit_wei", 0),
                    spent_credit_wei=account.get("spent_credit_wei", 0),
                    earned_credit_wei=int(account.get("earned_credit_wei") or 0)+amount_wei,
                    bridge_completed_credit_wei=account.get("bridge_completed_credit_wei", 0),
                    created_at=str(account.get("created_at") or ""),
                    metadata=dict(account.get("metadata") or {}))
                self._transaction(data, transaction_type="worker_settlement_wallet_credit",
                                  account_id=worker_account, credit_wei=amount_wei,
                                  worker_id=worker_account, batch_id=clean_batch,
                                  memo="settled organizational Worker earnings",
                                  metadata={"claim_ids": batch.get("claim_ids", [])})
            for claim_id in batch.get("claim_ids", []):
                claim = data.setdefault("worker_claims", {}).get(str(claim_id))
                if isinstance(claim, dict):
                    claim = dict(claim)
                    claim["settlement_status"] = "settled"
                    claim["status"] = "settled"
                    data["worker_claims"][str(claim_id)] = claim
            self._transaction(
                data,
                transaction_type="batch_settled",
                account_id=str(batch.get("worker_id") or ""),
                credit_wei=int(batch.get("total_credit_wei_published") or 0),
                worker_id=str(batch.get("worker_id") or ""),
                batch_id=clean_batch,
                memo=f"stable worker settlement batch settled {clean_batch}",
                metadata={"settlement_reference": batch["settlement_reference"], "claim_ids": batch.get("claim_ids", [])},
            )
            self._event(data, "stable.work.payout.settled", batch_id=clean_batch, worker_id=batch.get("worker_id"), amount=batch.get("amount"), credit_wei=batch.get("total_credit_wei_published"), unit=batch.get("unit"))
            self.store.save(data)
            return dict(batch)

    @_atomic_stable_store_mutation
    def request_bridge_payout(self, *, worker_id: str, batch_id: str, idempotency_key: str = "") -> dict[str, Any]:
        worker_id = normalize_worker_id(worker_id)
        clean_batch = str(batch_id or "").strip()
        if not clean_batch:
            raise StableHubWorkerSessionError("batch_id is required.")
        with self._lock:
            data = self.store.load()
            batch = data.setdefault("payout_settlements", {}).get(clean_batch)
            if not isinstance(batch, dict):
                raise StableHubWorkerSessionError("worker settlement batch does not exist.")
            if str(batch.get("worker_id") or "") != worker_id:
                raise StableHubWorkerSessionError("worker settlement batch is not bridgeable by this worker.")
            if str(batch.get("status") or "") != "settled":
                raise StableHubWorkerSessionError("worker settlement batch must be settled before bridge payout.")
            # Wallet-backed settlements are already spendable Hub credits.
            # A second legacy bridge payout for this same batch would duplicate
            # the earnings rather than transfer them from the wallet.
            if (len(worker_id) == 42 and worker_id.startswith("0x") and
                    all(c in "0123456789abcdef" for c in worker_id[2:])):
                raise StableHubWorkerSessionError("wallet_settlement_already_credited")
            amount_wei = int(batch.get("total_credit_wei_published") or credit_decimal_text_to_wei(str(batch.get("amount", "0"))))
            if amount_wei <= 0:
                raise StableHubWorkerSessionError("worker settlement batch has no bridgeable credits.")
            earning_ids: list[str] = []
            for claim_id in batch.get("claim_ids", []):
                claim = data.setdefault("worker_claims", {}).get(str(claim_id))
                if isinstance(claim, dict):
                    earning_ids.extend([str(item) for item in claim.get("earning_ids", []) if str(item)])
            clean_key = str(idempotency_key or "").strip()
            payouts = data.setdefault("bridge_payouts", {})
            for existing in payouts.values():
                if not isinstance(existing, dict):
                    continue
                if str(existing.get("batch_id") or "") == clean_batch:
                    # A failed or uncertain payout still owns the batch. A new
                    # key must not create a second possible external payment.
                    if str(existing.get("worker_id") or existing.get("worker_node_id") or "") != worker_id:
                        raise StableHubWorkerSessionError("bridge_payout_batch_conflict")
                    if str(existing.get("idempotency_key") or "").strip() != clean_key:
                        raise StableHubWorkerSessionError("bridge_payout_batch_conflict")
                    if int(existing.get("credit_wei") or 0) != amount_wei:
                        raise StableHubWorkerSessionError("bridge_payout_amount_conflict")
                    return dict(existing)
                if (clean_key and str(existing.get("worker_id") or existing.get("worker_node_id") or "") == worker_id
                        and str(existing.get("idempotency_key") or "").strip() == clean_key):
                    raise StableHubWorkerSessionError("bridge_payout_idempotency_conflict")
            payout_id = stable_id(
                "bpayout",
                {
                    "wallet_address": "",
                    "account_id": worker_id,
                    "worker_node_id": worker_id,
                    "earning_ids": earning_ids,
                    "credit_wei": str(amount_wei),
                    "idempotency_key": clean_key,
                },
            )
            existing = payouts.get(payout_id)
            if isinstance(existing, dict):
                if str(existing.get("batch_id") or "") != clean_batch:
                    raise StableHubWorkerSessionError("bridge_payout_idempotency_conflict")
                return dict(existing)
            payout = {
                "bridge_payout_id": payout_id,
                "payout_id": payout_id,
                "wallet_address": "",
                "account_id": worker_id,
                "worker_id": worker_id,
                "worker_node_id": worker_id,
                "batch_id": clean_batch,
                "earning_ids": earning_ids,
                "amount": credit_wei_to_decimal_text(amount_wei),
                "unit": batch.get("unit"),
                "credit_wei": str(amount_wei),
                "credits": credit_wei_to_whole_credits_floor(amount_wei),
                "credits_display": credit_wei_to_decimal_text(amount_wei),
                "status": "requested",
                "bridge_status": "pending",
                "idempotency_key": clean_key,
                "created_at": utc_now(),
                "confirmed_at": "",
                "failed_at": "",
                "metadata": {"stable_hub": True, "exp_status": "pending"},
            }
            data["bridge_payouts"][payout_id] = payout
            self._bridge_audit_event(
                data,
                event_type="bridge.payout.requested",
                worker_id=worker_id,
                amount_wei=amount_wei,
                reference_id=payout_id,
                metadata={"earning_ids": earning_ids, "batch_id": clean_batch},
            )
            self._event(data, "stable.work.payout.bridge_requested", bridge_payout_id=payout_id, payout_id=payout_id, worker_id=worker_id, batch_id=clean_batch, credit_wei=str(amount_wei), amount=payout["amount"])
            self.store.save(data)
            return dict(payout)

    @_atomic_stable_store_mutation
    def confirm_bridge_payout(self, *, bridge_payout_id: str, settlement_reference: str = "") -> dict[str, Any]:
        payout_id = str(bridge_payout_id or "").strip()
        if not payout_id:
            raise StableHubWorkerSessionError("bridge_payout_id is required.")
        with self._lock:
            data = self.store.load()
            payout = data.setdefault("bridge_payouts", {}).get(payout_id)
            if not isinstance(payout, dict):
                raise StableHubWorkerSessionError("bridge payout does not exist.")
            effective_reference = str(settlement_reference or payout_id)
            if payout.get("status") == "confirmed":
                existing_reference = str(payout.get("settlement_reference") or payout_id)
                if existing_reference != effective_reference:
                    raise StableHubWorkerSessionError("bridge_confirmation_reference_conflict")
                return dict(payout)
            # Stable Hub deliberately permits fail -> confirm recovery because the
            # current lab models a retryable bridge rail.  The exp Hub only allows
            # pending -> confirmed; the recovered path records previous_status.
            if str(payout.get("status") or "") not in {"requested", "failed"}:
                raise StableHubWorkerSessionError("bridge payout is not confirmable from its current status.")
            amount_wei = int(payout.get("credit_wei") or 0)
            payout = dict(payout)
            payout["previous_status"] = str(payout.get("status") or "")
            payout["status"] = "confirmed"
            payout["bridge_status"] = "confirmed"
            payout["confirmed_at"] = utc_now()
            payout["settlement_reference"] = effective_reference
            data["bridge_payouts"][payout_id] = payout
            wallet_address = normalize_address(str(payout.get("wallet_address") or ""))
            if wallet_address:
                wallet = data.setdefault("mock_chain_wallets", {}).get(wallet_address)
                if not isinstance(wallet, dict):
                    wallet = {
                        "wallet_address": wallet_address,
                        "available_credit_wei": "0",
                        "created_at": utc_now(),
                        "updated_at": utc_now(),
                    }
                wallet = {
                    **wallet,
                    "available_credit_wei": str(int(wallet.get("available_credit_wei", 0) or 0) + amount_wei),
                    "available_credits_display": credit_wei_to_decimal_text(int(wallet.get("available_credit_wei", 0) or 0) + amount_wei),
                    "updated_at": utc_now(),
                }
                data.setdefault("mock_chain_wallets", {})[wallet_address] = wallet
            for earning_id in [str(item) for item in payout.get("earning_ids", []) if str(item)]:
                earning = data.setdefault("worker_earnings", {}).get(earning_id)
                if isinstance(earning, dict):
                    earning = dict(earning)
                    earning["status"] = "paid"
                    earning["settlement_status"] = "paid"
                    earning["batch_id"] = payout_id
                    data["worker_earnings"][earning_id] = earning
            self._transaction(
                data,
                transaction_type="withdrawal_released",
                account_id=str(payout.get("account_id") or payout.get("worker_id") or payout_id),
                credit_wei=amount_wei,
                worker_id=str(payout.get("worker_id") or ""),
                batch_id=str(payout.get("batch_id") or ""),
                memo=f"stable bridge payout confirmed {payout_id}",
                metadata={"payout_id": payout_id, "settlement_reference": payout.get("settlement_reference")},
            )
            self._bridge_audit_event(
                data,
                event_type="bridge.payout.confirmed",
                wallet_address=wallet_address,
                account_id=str(payout.get("account_id") or ""),
                worker_id=str(payout.get("worker_id") or ""),
                amount_wei=amount_wei,
                reference_id=payout_id,
                metadata={"settlement_reference": payout.get("settlement_reference")},
            )
            self._event(data, "stable.work.payout.bridge_confirmed", bridge_payout_id=payout_id, payout_id=payout_id, worker_id=payout.get("worker_id"), batch_id=payout.get("batch_id"), credit_wei=str(amount_wei), amount=credit_wei_to_decimal_text(amount_wei))
            self.store.save(data)
            return dict(payout)

    @_atomic_stable_store_mutation
    def fail_bridge_payout(self, *, bridge_payout_id: str, reason: str = "") -> dict[str, Any]:
        payout_id = str(bridge_payout_id or "").strip()
        if not payout_id:
            raise StableHubWorkerSessionError("bridge_payout_id is required.")
        with self._lock:
            data = self.store.load()
            payout = data.setdefault("bridge_payouts", {}).get(payout_id)
            if not isinstance(payout, dict):
                raise StableHubWorkerSessionError("bridge payout does not exist.")
            payout = dict(payout)
            if payout.get("status") == "confirmed":
                return dict(payout)
            if payout.get("status") == "failed":
                return dict(payout)
            if str(payout.get("status") or "") != "requested":
                raise StableHubWorkerSessionError("bridge payout is not failable from its current status.")
            amount_wei = int(payout.get("credit_wei") or 0)
            payout["previous_status"] = str(payout.get("status") or "")
            payout["status"] = "failed"
            payout["bridge_status"] = "failed"
            payout["failed_at"] = utc_now()
            payout["failure_reason"] = str(reason)
            data["bridge_payouts"][payout_id] = payout
            self._bridge_audit_event(
                data,
                event_type="bridge.payout.failed",
                worker_id=str(payout.get("worker_id") or ""),
                amount_wei=amount_wei,
                reference_id=payout_id,
                metadata={"reason": reason},
            )
            self._event(data, "stable.work.payout.bridge_failed", bridge_payout_id=payout_id, payout_id=payout_id, worker_id=payout.get("worker_id"), reason=str(reason), credit_wei=str(amount_wei), amount=credit_wei_to_decimal_text(amount_wei))
            self.store.save(data)
            return dict(payout)

    def status(self) -> dict[str, Any]:
        with self._lock:
            data = self.store.load()
            accounts = list(data.get("payout_accounts", {}).values())
            holds = list(data.get("payout_holds", {}).values())
            charges = list(data.get("payout_charges", {}).values())
            earnings = list(data.get("worker_earnings", {}).values())
            claims = list(data.get("worker_claims", {}).values())
            settlements = list(data.get("payout_settlements", {}).values())
            bridge_payouts = list(data.get("bridge_payouts", {}).values())
            transactions = list(data.get("payout_transactions", {}).values())
            deposits = list(data.get("payout_deposits", {}).values())
            bridge_audit = list(data.get("bridge_audit", {}).values())
            wallets = list(data.get("mock_chain_wallets", {}).values())
            # Report actual committed reservations. Previously this read-only
            # projection hid held funds and relabeled live holds as cancelled,
            # which concealed pending payment obligations from lab diagnostics.
            total_available = sum(
                int(account.get("available_credit_wei", 0) or 0)
                for account in accounts if isinstance(account, dict)
            )
            total_held = sum(
                int(account.get("held_credit_wei", 0) or 0)
                for account in accounts if isinstance(account, dict)
            )
            total_spent = sum(int(account.get("spent_credit_wei", 0) or 0) for account in accounts if isinstance(account, dict))
            total_earned = sum(int(item.get("earned_credit_wei", 0) or 0) for item in earnings if isinstance(item, dict))
            return {
                "ok": True,
                "ledger_version": "stable-hub-exp-compatible-credit-ledger-v1",
                "exp_compatible_golden_path": True,
                "credit_unit": "compute_credit",
                "accounts": accounts,
                "holds": holds,
                "charges": charges,
                "worker_earnings": earnings,
                "worker_claims": claims,
                "settlements": settlements,
                "bridge_payouts": bridge_payouts,
                "transactions": transactions,
                "deposits": deposits,
                "bridge_audit": bridge_audit,
                "mock_chain_wallets": wallets,
                "events": list(data.get("payout_events", [])),
                "totals": {
                    "account_count": len(accounts),
                    "hold_count": len(holds),
                    "charge_count": len(charges),
                    "worker_earning_count": len(earnings),
                    "transaction_count": len(transactions),
                    "bridge_audit_count": len(bridge_audit),
                    "total_available_credit_wei": str(total_available),
                    "total_held_credit_wei": str(total_held),
                    "total_spent_credit_wei": str(total_spent),
                    "total_worker_earned_credit_wei": str(total_earned),
                    "total_available_credits_display": credit_wei_to_decimal_text(total_available),
                    "total_held_credits_display": credit_wei_to_decimal_text(total_held),
                    "total_spent_credits_display": credit_wei_to_decimal_text(total_spent),
                    "total_worker_earned_credits_display": credit_wei_to_decimal_text(total_earned),
                },
            }



def worker_market_identity(record: dict[str, Any]) -> tuple[str, str, int]:
    """Identity of one market lease, not merely its reusable worker ID."""

    return (
        str(record.get("worker_id") or ""),
        str(record.get("connection_id") or ""),
        int(record.get("lease_epoch") or 0),
    )


class StableHubWorkerMarketDirectory:
    """Shared stable Hub market directory for live worker selection.

    Worker socket ownership stays local to the concrete Hub. This directory stores
    the market facts that make a live worker selectable by a requester: ring,
    price, capabilities, capacity, and current owner metadata. It deliberately
    carries only directory/market state, not live work messages.
    """

    def __init__(self, *, topology: Any, hub_id: str, store: StableHubWorkerSessionStore) -> None:
        self.topology = topology
        self.hub = topology.hub_by_id(hub_id)
        self.store = store
        self._lock = _shared_store_lock(store)

    @property
    def cluster_id(self) -> str:
        return str(getattr(self.topology, "cluster_id", "") or "")

    def get_worker(self, worker_id: str) -> dict[str, Any] | None:
        worker_id = normalize_worker_id(worker_id)
        with self._lock:
            data = self.store.load()
            record = data.get("market_workers", {}).get(worker_id)
            return dict(record) if isinstance(record, dict) else None

    def list_workers(self) -> list[dict[str, Any]]:
        with self._lock:
            data = self.store.load()
            records = [
                dict(record)
                for record in data.get("market_workers", {}).values()
                if isinstance(record, dict)
            ]
        return sorted(records, key=lambda record: str(record.get("worker_id") or ""))

    @_atomic_stable_store_mutation
    def record_reliability_outcome(self, *, worker_id: str, context_tokens: int, outcome: float) -> dict[str, Any]:
        from main_computer.worker_reliability import record_outcome, reliability_report
        worker_id = normalize_worker_id(worker_id)
        with self._lock:
            data = self.store.load()
            # Reliability is durable per worker identity (wallet/account),
            # not per connection: conn ids change every reconnect.
            record = data.get("market_workers", {}).get(worker_id) or {}
            key = str(record.get("worker_wallet_address")
                      or record.get("worker_account_id") or worker_id)
            rel = data.setdefault("worker_reliability", {})
            rel[key] = record_outcome(rel.get(key),
                                      context_tokens=context_tokens, outcome=outcome)
            self.store.save(data)
            return reliability_report(rel[key])

    def get_reliability(self, worker_id: str) -> dict[str, Any]:
        from main_computer.worker_reliability import reliability_report
        worker_id = normalize_worker_id(worker_id)
        with self._lock:
            data = self.store.load()
            rel = data.get("worker_reliability", {})
            if worker_id in rel:
                return reliability_report(rel.get(worker_id))
            record = data.get("market_workers", {}).get(worker_id) or {}
            key = str(record.get("worker_wallet_address")
                      or record.get("worker_account_id") or worker_id)
            return reliability_report(rel.get(key))

    def list_reliability_reports(self) -> list[dict[str, Any]]:
        from main_computer.worker_reliability import reliability_report
        with self._lock:
            data = self.store.load()
            rel = data.get("worker_reliability", {})
            return [reliability_report(v) for v in rel.values()]

    def _profile_key(self, data, worker_id):
        record = data.get("market_workers", {}).get(worker_id) or {}
        return str(record.get("worker_wallet_address")
                   or record.get("worker_account_id") or worker_id)

    def get_worker_profile(self, worker_id: str) -> dict[str, Any] | None:
        worker_id = normalize_worker_id(worker_id)
        with self._lock:
            data = self.store.load()
            profiles = data.get("worker_profiles", {})
            prof = profiles.get(worker_id) or profiles.get(self._profile_key(data, worker_id))
            return dict(prof) if isinstance(prof, dict) else None

    def list_worker_profiles(self) -> list[dict[str, Any]]:
        with self._lock:
            data = self.store.load()
            return [dict(p) for p in data.get("worker_profiles", {}).values()
                    if isinstance(p, dict)]

    @_atomic_stable_store_mutation
    def set_worker_profile(self, *, worker_id: str, discount_dial=None,
                           base_price=None) -> dict[str, Any]:
        worker_id = normalize_worker_id(worker_id)
        with self._lock:
            data = self.store.load()
            key = self._profile_key(data, worker_id)
            prof = data.setdefault("worker_profiles", {}).setdefault(key, {})
            if discount_dial is not None:
                if not (0.0 <= float(discount_dial) <= 2.0):
                    raise ValueError("dial_out_of_range")
                prof["discount_dial"] = float(discount_dial)
            if base_price is not None:
                if float(base_price) < 0:
                    raise ValueError("base_price_negative")
                prof["base_price"] = float(base_price)
            prof.update({"source": "hub-published-profile", "updated_at": utc_now()})
            self.store.save(data)
            return dict(prof)

    @_atomic_stable_store_mutation
    def record_worker_live(
        self,
        *,
        worker_id: str,
        owner: dict[str, Any],
        market_profile: dict[str, Any] | None,
        worker_msk_id: str,
        worker_wallet_address: str,
        worker_account_id: str,
        force_active_sessions: bool = False,
        assigned_ring: int | None = None,
    ) -> dict[str, Any]:
        worker_id = normalize_worker_id(worker_id)
        profile = normalize_worker_market_profile(market_profile)
        now = utc_now()
        with self._lock:
            data = self.store.load()
            records = data.setdefault("market_workers", {})
            previous = records.get(worker_id)
            active_sessions = int(profile.get("active_sessions") or 0)
            owner_connection_id = str(owner.get("connection_id") or "")
            if (
                not force_active_sessions
                and isinstance(previous, dict)
                and previous.get("status") == "live"
                and str(previous.get("connection_id") or "") == owner_connection_id
            ):
                active_sessions = min(
                    int(previous.get("active_sessions") or active_sessions),
                    int(profile.get("max_concurrency") or 1),
                )
            record = {
                "worker_id": worker_id,
                "status": "live",
                "rings": list(profile["rings"]),
                "partitions": list(profile["partitions"]),
                "capabilities": list(profile["capabilities"]),
                "models": list(profile["models"]),
                "model": profile["model"],
                "price": dict(profile["price"]),
                "max_concurrency": int(profile["max_concurrency"]),
                "active_sessions": active_sessions,
                "owner_hub_id": str(owner.get("owner_hub_id") or self.hub.hub_id),
                "owner_hub_url": str(owner.get("owner_hub_url") or self.hub.hub_url),
                "connection_id": owner_connection_id,
                "lease_epoch": int(owner.get("lease_epoch") or 0),
                "worker_msk_id": str(worker_msk_id),
                "worker_account_id": str(worker_account_id),
                "worker_wallet_address": str(worker_wallet_address),
                "cluster_id": self.cluster_id,
                "updated_at": now,
                "connected_at": str(owner.get("connected_at") or now),
                "closed_at": "",
            }
            if profile.get("discount_dial") is not None:
                record["discount_dial"] = profile["discount_dial"]
            if profile.get("base_price") is not None:
                record["base_price"] = profile["base_price"]
            if assigned_ring is not None:
                record["assigned_ring"] = assigned_ring
            if profile.get("market_advertisement"):
                record["market_advertisement"] = profile["market_advertisement"]
            records[worker_id] = record
            # Published profile is durable and shared by every Hub in the
            # cluster (same store section), keyed by account identity, not
            # the connection-scoped worker_id.
            if profile.get("discount_dial") is not None or profile.get("base_price") is not None:
                _key = str(worker_wallet_address or worker_account_id or worker_id)
                _prof = data.setdefault("worker_profiles", {}).setdefault(_key, {})
                if profile.get("discount_dial") is not None:
                    _prof["discount_dial"] = profile["discount_dial"]
                if profile.get("base_price") is not None:
                    _prof["base_price"] = profile["base_price"]
                _prof.update({"worker_account_id": str(worker_account_id),
                              "source": "hub-published-profile", "updated_at": now})
            self.store.save(data)
            return dict(record)

    @_atomic_stable_store_mutation
    def record_worker_closed(
        self,
        *,
        worker_id: str,
        connection_id: str,
        reason: str = "socket_closed",
    ) -> dict[str, Any] | None:
        worker_id = normalize_worker_id(worker_id)
        now = utc_now()
        with self._lock:
            data = self.store.load()
            records = data.setdefault("market_workers", {})
            record = records.get(worker_id)
            if not isinstance(record, dict):
                return None
            if str(record.get("connection_id") or "") != str(connection_id):
                return dict(record)
            if str(record.get("owner_hub_id") or "") != self.hub.hub_id:
                return dict(record)
            record = dict(record)
            record["status"] = "closed"
            record["closed_at"] = now
            record["close_reason"] = str(reason)
            records[worker_id] = record
            self.store.save(data)
            return dict(record)

    @_atomic_stable_store_mutation
    def reserve_worker_capacity(
        self,
        *,
        worker_id: str,
        connection_id: str,
        lease_epoch: int | None = None,
    ) -> dict[str, Any]:
        """Atomically reserve one live worker capacity slot before an offer is sent.

        The previous flow selected a worker using a read-only scan and only
        incremented active_sessions after worker acceptance.  Concurrent requesters
        could therefore all observe the same free slot and send multiple offers to
        a max_concurrency=1 worker.  This Stable-native reservation is intentionally
        tied to the selected connection_id and lease_epoch so stale handoff/owner
        observations cannot consume capacity on a newer worker connection.
        """

        worker_id = normalize_worker_id(worker_id)
        with self._lock:
            data = self.store.load()
            records = data.setdefault("market_workers", {})
            record = records.get(worker_id)
            if not isinstance(record, dict):
                raise StableHubWorkerSessionError("worker_not_live")
            if str(record.get("status") or "") != "live":
                raise StableHubWorkerSessionError("worker_not_live")
            if str(record.get("connection_id") or "") != str(connection_id):
                raise StableHubWorkerSessionError("worker_owner_changed")
            if lease_epoch is not None and int(record.get("lease_epoch") or 0) != int(lease_epoch):
                raise StableHubWorkerSessionError("worker_owner_changed")
            # Owner validation and capacity update must read the SAME FDB document
            # in the SAME transaction. Selection's earlier read can be stale.
            owner = data.get("workers", {}).get(worker_id)
            if not isinstance(owner, dict) or owner.get("status") != "live":
                raise StableHubWorkerSessionError("worker_not_live")
            if (
                str(owner.get("connection_id") or "") != str(connection_id)
                or int(owner.get("lease_epoch") or 0) != int(record.get("lease_epoch") or 0)
                or str(owner.get("owner_hub_id") or "") != str(record.get("owner_hub_id") or "")
                or str(owner.get("owner_hub_url") or "") != str(record.get("owner_hub_url") or "")
            ):
                raise StableHubWorkerSessionError("worker_owner_changed")
            max_concurrency = int(record.get("max_concurrency") or 1)
            active_sessions = int(record.get("active_sessions") or 0)
            if active_sessions >= max_concurrency:
                raise StableHubWorkerSessionError("worker_capacity_unavailable")
            record = dict(record)
            record["active_sessions"] = active_sessions + 1
            record["updated_at"] = utc_now()
            records[worker_id] = record
            self.store.save(data)
            return dict(record)

    @_atomic_stable_store_mutation
    def record_session_accepted(
        self,
        *,
        worker_id: str,
        connection_id: str,
    ) -> dict[str, Any] | None:
        """Increment a live worker's active session count after socket acceptance."""

        worker_id = normalize_worker_id(worker_id)
        with self._lock:
            data = self.store.load()
            records = data.setdefault("market_workers", {})
            record = records.get(worker_id)
            if not isinstance(record, dict):
                return None
            if str(record.get("status") or "") != "live":
                return dict(record)
            if str(record.get("connection_id") or "") != str(connection_id):
                return dict(record)
            record = dict(record)
            max_concurrency = int(record.get("max_concurrency") or 1)
            active_sessions = int(record.get("active_sessions") or 0)
            record["active_sessions"] = min(active_sessions + 1, max_concurrency)
            record["updated_at"] = utc_now()
            records[worker_id] = record
            self.store.save(data)
            return dict(record)

    @_atomic_stable_store_mutation
    def record_session_finished(
        self,
        *,
        worker_id: str,
        connection_id: str,
    ) -> dict[str, Any] | None:
        """Decrement a live worker's active session count after terminal work state."""

        worker_id = normalize_worker_id(worker_id)
        with self._lock:
            data = self.store.load()
            records = data.setdefault("market_workers", {})
            record = records.get(worker_id)
            if not isinstance(record, dict):
                return None
            if str(record.get("connection_id") or "") != str(connection_id):
                return dict(record)
            record = dict(record)
            active_sessions = int(record.get("active_sessions") or 0)
            record["active_sessions"] = max(0, active_sessions - 1)
            record["updated_at"] = utc_now()
            records[worker_id] = record
            self.store.save(data)
            return dict(record)

    @staticmethod
    def meets_worker_balance(data: dict[str, Any], wallet: str, minimum: int) -> bool:
        if minimum == 0:
            return True
        try:
            account_id = wallet_account_id(wallet)
            account = data.get("payout_accounts", {}).get(account_id)
            if not isinstance(account, dict) or normalize_address(account.get("wallet_address") or "") != account_id:
                return False
            raw = account.get("available_credit_wei")
            if type(raw) is int:
                return raw >= minimum
            return isinstance(raw, str) and raw.isascii() and raw.isdecimal() and int(raw) >= minimum
        except (ValueError, TypeError):
            return False

    @staticmethod
    def worker_wallet_category(data: dict[str, Any], wallet: str) -> str:
        """Low/medium/high by bridged credits; unknown wallet = low."""
        from main_computer.worker_market_contract import wallet_category
        try:
            account_id = wallet_account_id(wallet)
            account = data.get("payout_accounts", {}).get(account_id)
            if not isinstance(account, dict):
                return "low"
            raw = account.get("available_credit_wei")
            wei = raw if type(raw) is int else int(raw) if isinstance(raw, str) and raw.isdecimal() else 0
            return wallet_category(wei / 10**18)
        except (ValueError, TypeError):
            return "low"

    @_atomic_stable_store_mutation
    def touch_worker(self, *, worker_id: str, market_advertisement=None) -> None:
        worker_id = normalize_worker_id(worker_id)
        with self._lock:
            data = self.store.load()
            record = data.get("market_workers", {}).get(worker_id)
            if isinstance(record, dict):
                record["updated_at"] = utc_now()
                if isinstance(market_advertisement, dict):
                    from main_computer.worker_market import normalize_advertisement
                    record["market_advertisement"] = normalize_advertisement(market_advertisement)
                    print(f"HUB SLOT advertisement worker={worker_id} "
                          f"slots={len(record['market_advertisement']['slots'])} "
                          f"open={record['market_advertisement']['open_slots']}", flush=True)
                self.store.save(data)

    def _record_fresh(self, record, *, max_age_s=600):
        try:
            updated = datetime.fromisoformat(str(record.get("updated_at") or ""))
            if updated.tzinfo is None:
                updated = updated.replace(tzinfo=timezone.utc)
            return (datetime.now(timezone.utc) - updated).total_seconds() <= max_age_s
        except Exception:
            return False

    def closest_matches_for_work(self, work, *, limit=3):
        """Beam closest-match over live stable when exact selection fails."""
        from main_computer.closest_match import beam_closest_matches
        from main_computer.worker_reliability import context_bucket, reliability_report
        constraints = normalize_request_market_constraints(work)
        with self._lock:
            data = self.store.load()
        rel_data = data.get("worker_reliability", {})
        bucket = context_bucket(int(constraints.get("context_tokens") or 0))
        workers = []
        for record in data.get("market_workers", {}).values():
            if not isinstance(record, dict) or record.get("status") != "live":
                continue
            if not self._record_fresh(record):
                continue  # stale live record from a dead connection
            _rkey = str(record.get("worker_wallet_address")
                        or record.get("worker_account_id") or record.get("worker_id") or "")
            report = reliability_report(rel_data.get(_rkey))
            price = dict(record.get("price") or {})
            _amt = float(_price_decimal(price)) if price else 0.0
            if record.get("discount_dial") is not None:
                _score = report["buckets"][bucket]["score"]
                _amt = round(_amt * max(0.0, 1.0 - float(record["discount_dial"]) * (1.0 - _score)), 10)
            workers.append(dict(
                worker_id=record.get("worker_id"), rings=record.get("rings", []),
                models=record.get("models", []),
                price_credits=_amt,
                reliability=report["buckets"][bucket]["score"],
                backfill_suffix_tokens=None))
        req = dict(ring=constraints["ring"], model=constraints["model"],
                   max_price=(float(_price_decimal(dict(constraints["max_price"])))
                              if constraints.get("max_price") else None),
                   min_reliability=constraints.get("min_reliability"),
                   hard=list(work.get("hard_requirements") or ["ring", "model"])
                        if isinstance(work, dict) else ["ring", "model"])
        return beam_closest_matches(workers, req, limit=limit, beam_width=512)

    def select_worker_for_work(
        self,
        work: Any,
        *,
        excluded_connections: set[tuple[str, str, int]] | None = None,
    ) -> dict[str, Any] | None:
        """Select by market constraints, optionally excluding rejected leases."""
        excluded = excluded_connections or set()
        constraints = normalize_request_market_constraints(work)
        required_ring = str(constraints["ring"])
        required_capabilities = set(str(value) for value in constraints["capabilities"])
        max_price = constraints.get("max_price")
        required_model = constraints["model"]
        required_operations = set(constraints["required_operations"])
        candidates: list[dict[str, Any]] = []
        minimum = constraints["min_worker_bridge_credit_wei"]
        # One authoritative snapshot for balance and market selection; no exact
        # wallet balance is attached to the selected record.
        with self._lock:
            data = self.store.load()
        records = [dict(r) for r in data.get("market_workers", {}).values() if isinstance(r, dict)]
        for record in records:
            if not self.meets_worker_balance(data, record.get("worker_wallet_address", ""), minimum):
                continue
            if worker_market_identity(record) in excluded:
                continue
            if record.get("status") != "live":
                continue
            if not self._record_fresh(record):
                continue  # stale live record from a dead connection
            if required_ring not in [str(value) for value in record.get("rings", [])]:
                continue
            worker_capabilities = set(str(value) for value in record.get("capabilities", []))
            if not required_capabilities.issubset(worker_capabilities):
                continue
            # Old directory rows lacking models fail closed instead of silently
            # restoring market eligibility after a database upgrade.
            if required_model not in record.get("models", []):
                continue
            if not required_operations.issubset(worker_capabilities):
                continue
            max_concurrency = int(record.get("max_concurrency") or 1)
            active_sessions = int(record.get("active_sessions") or 0)
            if active_sessions >= max_concurrency:
                continue
            worker_price = dict(record.get("price") or normalize_price(None))
            # Effective price: published discount dial applied to the
            # advertised price by bucket reliability. Candidate price is
            # the effective price, so hold/settlement charge it directly.
            _pricing = None
            if record.get("discount_dial") is not None:
                from main_computer.worker_reliability import context_bucket, reliability_report
                _rel = data.get("worker_reliability", {}) if isinstance(data, dict) else {}
                _rkey = str(record.get("worker_wallet_address")
                            or record.get("worker_account_id") or record.get("worker_id") or "")
                _bucket = context_bucket(int(constraints.get("context_tokens") or 0))
                _score = reliability_report(_rel.get(_rkey))["buckets"][_bucket]["score"]
                _factor = max(0.0, 1.0 - float(record["discount_dial"]) * (1.0 - _score))
                _base_amt = _price_decimal(worker_price)
                _eff_amt = (_base_amt * Decimal(str(_factor))).quantize(Decimal("0.0000000001"))
                _pricing = {"source": "hub-effective-price",
                            "base_amount": str(_base_amt),
                            "discount_dial": float(record["discount_dial"]),
                            "base_price": record.get("base_price"),
                            "reliability_bucket": _bucket,
                            "reliability_score": _score,
                            "effective_amount": str(_eff_amt.normalize())}
                worker_price = {**worker_price, "amount": _pricing["effective_amount"]}
            if max_price is not None:
                max_price = dict(max_price)
                if str(worker_price.get("unit") or "credit") != str(max_price.get("unit") or "credit"):
                    continue
                if _price_decimal(worker_price) > _price_decimal(max_price):
                    continue
            # Minimum reliability requirement: bucket score for this
            # workload's context must meet requester's floor.
            _min_rel = constraints.get("min_reliability")
            if _min_rel is not None:
                from main_computer.worker_reliability import context_bucket, reliability_report
                _rel_data = data.get("worker_reliability", {}) if isinstance(data, dict) else {}
                _rkey2 = str(record.get("worker_wallet_address")
                             or record.get("worker_account_id") or record.get("worker_id") or "")
                _report = reliability_report(_rel_data.get(_rkey2))
                _bucket = context_bucket(int(constraints.get("context_tokens") or 0))
                if _report["buckets"][_bucket]["score"] < float(_min_rel):
                    continue
            _wallet_category = self.worker_wallet_category(
                data, record.get("worker_wallet_address", ""))
            if _wallet_category in (constraints.get("exclude_wallet_categories") or []):
                continue
            candidate = dict(record)
            candidate["price"] = worker_price
            if _pricing is not None:
                candidate["pricing"] = _pricing
            candidate["wallet_category"] = _wallet_category
            candidate["partition"] = required_ring
            _adv = record.get("market_advertisement") or {}
            _ctx = int(constraints.get("context_tokens") or 0)
            _sid = str(constraints.get("session_id") or "")
            candidate["backfill_suffix_tokens"] = (
                suffix_tokens(_adv, _sid, _ctx) if _adv and _ctx else None)
            candidate["selection"] = {
                "mode": "suffix-cost-then-price" if _adv and _ctx else "deterministic-price-worker-id",
                "partition": required_ring,
                "required_capabilities": sorted(required_capabilities),
                "model": required_model,
                "operation": constraints["operation"],
            }
            candidates.append(candidate)

        if not candidates:
            return None

        def _suffix_cost(record):
            adv = record.get("market_advertisement") or {}
            ctx = int(constraints.get("context_tokens") or 0)
            if not adv or not ctx:
                return float("inf")
            cost = match_cost_s(adv, str(constraints.get("session_id") or ""), ctx)
            return float("inf") if cost is None else cost
        candidates.sort(
            key=lambda record: (
                _suffix_cost(record),
                str((record.get("price") or {}).get("unit") or "credit"),
                _price_decimal(dict(record.get("price") or normalize_price(None))),
                str(record.get("worker_id") or ""),
            )
        )
        return dict(candidates[0])




class StableHubAcceptedWorkSessionDirectory:
    """Shared durable records for work sessions accepted by a stable owner Hub.

    Worker ownership and market selectability answer where live workers are.
    Accepted work sessions answer which requester work was actually accepted by a
    worker over that owner's live connection. Temporal lifecycle execution begins
    after acceptance; this directory records the durable Temporal identity/path
    alongside the accepted session facts.
    """

    def __init__(self, *, topology: Any, hub_id: str, store: StableHubWorkerSessionStore) -> None:
        self.topology = topology
        self.hub = topology.hub_by_id(hub_id)
        self.store = store
        self._lock = _shared_store_lock(store)

    @property
    def cluster_id(self) -> str:
        return str(getattr(self.topology, "cluster_id", "") or "")

    @_atomic_stable_store_mutation
    def purge_expired_terminal_payloads(self, *, now: datetime | None = None) -> int:
        """Bound content retention without deleting financial/idempotency facts.

        Only terminal sessions beyond the 24-hour continuation interval can be
        scrubbed. Request/account IDs, status, charges and economic receipts
        remain for exactly-once recovery and audits. Not a ledger deletion.
        """
        instant = now or datetime.now(timezone.utc)
        if instant.tzinfo is None:
            raise ValueError("retention sweep requires timezone-aware UTC")
        cutoff = instant - timedelta(hours=24)
        count = 0
        with self._lock:
            data = self.store.load()
            sessions = data.get("accepted_sessions")
            if not isinstance(sessions, dict):
                return 0
            for sid, value in list(sessions.items()):
                if not isinstance(value, dict) or value.get("status") not in (
                        "succeeded", "failed", "cancelled"):
                    continue
                timestamp = value.get("completed_at")
                if not isinstance(timestamp, str) or not timestamp:
                    continue  # Missing terminal clock must be fixed, not guessed.
                try:
                    completed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
                except ValueError:
                    continue
                if completed.tzinfo is None or completed > cutoff or value.get("payload_purged_at"):
                    continue
                row = dict(value)
                for name in (
                    "work", "worker_result", "worker_failure", "worker_acceptance",
                    "stream_events", "continuation_token", "requester_msk_id",
                    "requester_wallet_address", "worker_connection_id", "owner_hub_url",
                ):
                    row.pop(name, None)
                row["payload_purged_at"] = instant.isoformat()
                sessions[sid] = row
                count += 1
            if count:
                self.store.save(data)
        return count

    def get_session(self, session_id: str) -> dict[str, Any] | None:
        session_id = normalize_session_id(session_id)
        with self._lock:
            data = self.store.load()
            record = data.get("accepted_sessions", {}).get(session_id)
            return dict(record) if isinstance(record, dict) else None

    @_atomic_stable_store_mutation
    def get_session_for_request(self, *, requester_account_id: str, request_id: str) -> dict[str, Any] | None:
        clean_account = str(requester_account_id or "").strip()
        if not clean_account:
            return None
        request_id = normalize_request_id(request_id)
        index_key = _stable_digest_id("request-index", self.cluster_id, clean_account, request_id)
        with self._lock:
            data = self.store.load()
            indexed_session_id = str(data.get("work_request_index", {}).get(index_key) or "")
            if indexed_session_id:
                indexed_record = data.get("accepted_sessions", {}).get(indexed_session_id)
                if isinstance(indexed_record, dict):
                    return dict(indexed_record)
            matches = [
                dict(record)
                for record in data.get("accepted_sessions", {}).values()
                if isinstance(record, dict)
                and str(record.get("requester_account_id") or "") == clean_account
                and str(record.get("request_id") or "") == request_id
            ]
            if not matches:
                return None
            matches.sort(key=lambda record: str(record.get("created_at") or ""), reverse=True)
            winner = matches[0]
            data.setdefault("work_request_index", {})[index_key] = str(winner.get("session_id") or "")
            self.store.save(data)
            return winner

    def list_open_sessions_for_worker_connection(
        self,
        *,
        worker_id: str,
        connection_id: str | None = None,
        exclude_connection_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return non-terminal accepted/running sessions for a worker connection.

        Live-session work is tied to an exact websocket connection generation.  A
        reconnect must not leave older accepted sessions invisible forever, and a
        closed socket must not keep capacity busy after the worker is gone.
        """

        clean_worker_id = str(worker_id or "").strip()
        if clean_worker_id:
            clean_worker_id = normalize_worker_id(clean_worker_id)
        clean_connection_id = str(connection_id or "").strip()
        clean_exclude_connection_id = str(exclude_connection_id or "").strip()
        with self._lock:
            data = self.store.load()
            matches = []
            for record in data.get("accepted_sessions", {}).values():
                if not isinstance(record, dict):
                    continue
                if clean_worker_id and str(record.get("worker_id") or "") != clean_worker_id:
                    continue
                if str(record.get("status") or "") not in {"accepted", "running"}:
                    continue
                record_connection_id = str(record.get("worker_connection_id") or "")
                if clean_connection_id and record_connection_id != clean_connection_id:
                    continue
                if clean_exclude_connection_id and record_connection_id == clean_exclude_connection_id:
                    continue
                matches.append(dict(record))
        matches.sort(key=lambda record: str(record.get("created_at") or ""))
        return matches

    @_atomic_stable_store_mutation
    def record_accepted(
        self,
        *,
        session_id: str,
        run_id: str,
        request_id: str,
        requester_msk_id: str,
        requester_account_id: str,
        requester_wallet_address: str,
        worker_id: str,
        worker_connection_id: str,
        owner_hub_id: str,
        owner_hub_url: str,
        partition: str,
        task_queue: str,
        work: dict[str, Any],
        worker_acceptance: dict[str, Any],
        payout: dict[str, Any] | None = None,
        temporal_intent: bool = False,
        continuation_token: str = "",
    ) -> dict[str, Any]:
        session_id = normalize_session_id(session_id)
        request_id = normalize_request_id(request_id)
        worker_id = normalize_worker_id(worker_id)
        now = utc_now()
        execution = stable_temporal_execution_metadata(
            self.topology,
            session_id=session_id,
            task_queue=str(task_queue),
        )
        if temporal_intent:
            execution["temporal_mode"] = "enabled"
        record = {
            "session_id": session_id,
            "run_id": str(run_id),
            "request_id": request_id,
            "requester_msk_id": str(requester_msk_id),
            "requester_account_id": str(requester_account_id),
            "requester_wallet_address": str(requester_wallet_address),
            "worker_id": worker_id,
            "worker_connection_id": str(worker_connection_id),
            "owner_hub_id": str(owner_hub_id),
            "owner_hub_url": str(owner_hub_url),
            "partition": str(partition),
            "task_queue": str(task_queue),
            "status": "accepted",
            # Session-scoped secret. NEVER include this field in public projections.
            "continuation_token": str(continuation_token),
            "continuation_expires_at": time.time() + 24 * 3600 if continuation_token else 0,
            "created_at": now,
            "accepted_at": now,
            "cluster_id": self.cluster_id,
            "execution": execution,
            "work": _work_summary(work),
            "worker_acceptance": json.loads(json.dumps(worker_acceptance)),
            "payout": json.loads(json.dumps(payout or {})),
            "stream_events": [
                {
                    "type": "accepted",
                    "seq": 0,
                    "session_id": session_id,
                    "request_id": request_id,
                    "run_id": str(run_id),
                    "status": "accepted",
                    "hub_received_at": now,
                    "created_at": now,
                }
            ],
            "completed_at": "",
            "failed_at": "",
        }
        index_key = _stable_digest_id("request-index", self.cluster_id, str(requester_account_id), request_id)
        with self._lock:
            data = self.store.load()
            sessions = data.setdefault("accepted_sessions", {})
            request_index = data.setdefault("work_request_index", {})
            existing_session_id = str(request_index.get(index_key) or "")
            if existing_session_id and existing_session_id != session_id:
                existing = sessions.get(existing_session_id)
                if isinstance(existing, dict):
                    if json.loads(json.dumps(existing.get("work", {}))) != json.loads(json.dumps(work)):
                        raise StableHubWorkerSessionError("duplicate_request_id_work_mismatch")
                    return dict(existing)
                raise StableHubWorkerSessionError("duplicate_request_id_index_points_to_missing_session")
            existing_record = sessions.get(session_id)
            if isinstance(existing_record, dict):
                return dict(existing_record)
            sessions[session_id] = record
            request_index[index_key] = session_id
            self.store.save(data)
            return dict(record)

    @_atomic_stable_store_mutation
    def ensure_continuation_token(self, session_id: str) -> str:
        """Upgrade a legacy accepted session only after requester MSK validation.

        Idempotent retries by the authenticated original requester can recover
        a continuation capability without duplicating charges or executions.
        """
        session_id = normalize_session_id(session_id)
        with self._lock:
            data = self.store.load()
            record = data.get("accepted_sessions", {}).get(session_id)
            if not isinstance(record, dict):
                raise StableHubWorkerSessionError("accepted work session does not exist.")
            token = str(record.get("continuation_token") or "")
            if not token or float(record.get("continuation_expires_at") or 0) <= time.time():
                token = secrets.token_urlsafe(32)
                record["continuation_token"] = token
                record["continuation_expires_at"] = time.time() + 24 * 3600
                self.store.save(data)
            return token

    @_atomic_stable_store_mutation
    def append_stream_event(self, session_id: str, event: dict[str, Any]) -> dict[str, Any]:
        """Append a requester-visible session stream event.

        The accepted-session record is the owner Hub's durable-ish replay buffer for
        exp live-session streaming.  Events stored here must be session/request
        scoped and must not rely on worker ids, socket ids, or wallet addresses as
        public routing facts.
        """

        session_id = normalize_session_id(session_id)
        now = utc_now()
        with self._lock:
            data = self.store.load()
            sessions = data.setdefault("accepted_sessions", {})
            record = sessions.get(session_id)
            if not isinstance(record, dict):
                raise StableHubWorkerSessionError("accepted work session does not exist.")
            events = record.get("stream_events")
            if not isinstance(events, list):
                events = []
            next_seq = 0
            for existing in events:
                if not isinstance(existing, dict):
                    continue
                try:
                    next_seq = max(next_seq, int(existing.get("seq") or 0) + 1)
                except (TypeError, ValueError):
                    continue
            clean_event = json.loads(json.dumps(dict(event), default=str))
            clean_event["seq"] = next_seq
            clean_event["session_id"] = session_id
            clean_event.setdefault("request_id", str(record.get("request_id") or ""))
            clean_event.setdefault("run_id", str(record.get("run_id") or ""))
            clean_event.setdefault("hub_received_at", now)
            clean_event.setdefault("created_at", now)
            if not clean_event.get("type"):
                clean_event["type"] = "event"
            record = dict(record)
            part = _write_stream_part(session_id, clean_event)
            record["stream_events"] = [clean_event]
            record["stream_current_part"] = part
            record["stream_next_seq"] = next_seq + 1
            sessions[session_id] = record
            self.store.save(data)
            return dict(clean_event)

    def list_stream_events(self, session_id: str, *, after_seq: int = -1) -> list[dict[str, Any]]:
        session_id = normalize_session_id(session_id)
        with self._lock:
            data = self.store.load()
            record = data.get("accepted_sessions", {}).get(session_id)
            if not isinstance(record, dict):
                raise StableHubWorkerSessionError("accepted work session does not exist.")
            parts = _read_stream_parts(session_id, after_seq)
            if parts:
                return parts
            events = record.get("stream_events")
            if not isinstance(events, list):
                return []
            result: list[dict[str, Any]] = []
            for event in events:
                if not isinstance(event, dict):
                    continue
                try:
                    seq = int(event.get("seq") or 0)
                except (TypeError, ValueError):
                    seq = 0
                if seq > int(after_seq):
                    result.append(dict(event))
            return result

    def _append_terminal_stream_event_unlocked(self, record: dict[str, Any], event: dict[str, Any]) -> dict[str, Any]:
        events = record.get("stream_events")
        if not isinstance(events, list):
            events = []
        next_seq = 0
        for existing in events:
            if not isinstance(existing, dict):
                continue
            try:
                next_seq = max(next_seq, int(existing.get("seq") or 0) + 1)
            except (TypeError, ValueError):
                continue
        clean_event = json.loads(json.dumps(dict(event), default=str))
        clean_event["seq"] = next_seq
        clean_event.setdefault("session_id", str(record.get("session_id") or ""))
        clean_event.setdefault("request_id", str(record.get("request_id") or ""))
        clean_event.setdefault("run_id", str(record.get("run_id") or ""))
        clean_event.setdefault("hub_received_at", utc_now())
        clean_event.setdefault("created_at", clean_event.get("hub_received_at") or utc_now())
        part = _write_stream_part(str(record.get("session_id") or ""), clean_event, force=True)
        record["stream_events"] = [clean_event]
        record["stream_current_part"] = part
        record["stream_next_seq"] = next_seq + 1
        return clean_event

    @_atomic_stable_store_mutation
    def record_succeeded(
        self,
        *,
        session_id: str,
        worker_connection_id: str,
        worker_result: dict[str, Any],
        payout: dict[str, Any],
    ) -> dict[str, Any]:
        session_id = normalize_session_id(session_id)
        now = utc_now()
        with self._lock:
            data = self.store.load()
            sessions = data.setdefault("accepted_sessions", {})
            record = sessions.get(session_id)
            if not isinstance(record, dict):
                raise StableHubWorkerSessionError("accepted work session does not exist.")
            if str(record.get("worker_connection_id") or "") != str(worker_connection_id):
                raise StableHubWorkerSessionError("worker result connection_id does not match accepted session.")
            if str(record.get("status") or "") == "succeeded":
                return dict(record)
            if str(record.get("status") or "") not in {"accepted", "running"}:
                raise StableHubWorkerSessionError("accepted work session is already terminal.")
            record = dict(record)
            record["status"] = "succeeded"
            record["completed_at"] = now
            record["worker_result"] = json.loads(json.dumps(worker_result))
            record["payout"] = json.loads(json.dumps(payout))
            result_payload = worker_result.get("result") if isinstance(worker_result.get("result"), dict) else {}
            response_payload = result_payload.get("response") if isinstance(result_payload.get("response"), dict) else {}
            terminal_event: dict[str, Any] = {
                "type": "result",
                "status": "succeeded",
                "content": str(response_payload.get("content") or ""),
                "response": {
                    key: value
                    for key, value in response_payload.items()
                    if key in {"content", "provider", "model", "role"}
                },
            }
            self._append_terminal_stream_event_unlocked(record, terminal_event)
            execution = dict(record.get("execution") or {})
            execution["status"] = "succeeded"
            record["execution"] = execution
            sessions[session_id] = record
            self.store.save(data)
            return dict(record)

    @_atomic_stable_store_mutation
    def record_failed(
        self,
        *,
        session_id: str,
        worker_connection_id: str,
        worker_failure: dict[str, Any],
        payout: dict[str, Any],
    ) -> dict[str, Any]:
        session_id = normalize_session_id(session_id)
        now = utc_now()
        with self._lock:
            data = self.store.load()
            sessions = data.setdefault("accepted_sessions", {})
            record = sessions.get(session_id)
            if not isinstance(record, dict):
                raise StableHubWorkerSessionError("accepted work session does not exist.")
            if str(record.get("worker_connection_id") or "") != str(worker_connection_id):
                raise StableHubWorkerSessionError("worker failure connection_id does not match accepted session.")
            if str(record.get("status") or "") in {"succeeded", "failed", "cancelled"}:
                return dict(record)
            record = dict(record)
            record["status"] = "failed"
            record["failed_at"] = now
            record["worker_failure"] = json.loads(json.dumps(worker_failure))
            record["payout"] = json.loads(json.dumps(payout))
            error_text = str(worker_failure.get("error") or worker_failure.get("message") or "worker_failed")
            self._append_terminal_stream_event_unlocked(
                record,
                {
                    "type": "failed",
                    "status": "failed",
                    "error": error_text,
                },
            )
            execution = dict(record.get("execution") or {})
            execution["status"] = "failed"
            record["execution"] = execution
            sessions[session_id] = record
            self.store.save(data)
            return dict(record)


class StableHubWorkerSessionDirectory:
    """FDB/shared owner directory for live worker connections.

    It records where the real long-lived connection lives. The socket/stream
    itself remains owned by the concrete Hub process that accepted it.
    """

    def __init__(self, *, topology: Any, hub_id: str, store: StableHubWorkerSessionStore) -> None:
        self.topology = topology
        self.hub = topology.hub_by_id(hub_id)
        self.store = store
        self._lock = _shared_store_lock(store)

    @property
    def cluster_id(self) -> str:
        return str(getattr(self.topology, "cluster_id", "") or "")

    def get_owner(self, worker_id: str) -> dict[str, Any] | None:
        worker_id = normalize_worker_id(worker_id)
        with self._lock:
            data = self.store.load()
            record = data.get("workers", {}).get(worker_id)
            return dict(record) if isinstance(record, dict) else None

    @_atomic_stable_store_mutation
    def record_connected(
        self,
        *,
        worker_id: str,
        connection_id: str,
        multisession_key_id: str,
        wallet_address: str,
        account_id: str,
    ) -> dict[str, Any]:
        worker_id = normalize_worker_id(worker_id)
        now = utc_now()
        with self._lock:
            data = self.store.load()
            workers = data.setdefault("workers", {})
            previous = workers.get(worker_id)
            previous_epoch = int(previous.get("lease_epoch") or 0) if isinstance(previous, dict) else 0
            record = {
                "worker_id": worker_id,
                "status": "live",
                "owner_hub_id": self.hub.hub_id,
                "owner_hub_url": self.hub.hub_url,
                "connection_id": connection_id,
                "multisession_key_id": str(multisession_key_id),
                "wallet_address": str(wallet_address),
                "account_id": str(account_id),
                "cluster_id": self.cluster_id,
                "connected_at": now,
                "last_pong_at": now,
                "closed_at": "",
                "lease_epoch": previous_epoch + 1,
            }
            workers[worker_id] = record
            self.store.save(data)
            return dict(record)

    @_atomic_stable_store_mutation
    def record_pong(self, *, worker_id: str, connection_id: str) -> dict[str, Any]:
        worker_id = normalize_worker_id(worker_id)
        now = utc_now()
        with self._lock:
            data = self.store.load()
            workers = data.setdefault("workers", {})
            record = workers.get(worker_id)
            if not isinstance(record, dict):
                raise StableHubWorkerSessionError("worker owner record does not exist.")
            if record.get("connection_id") != connection_id:
                raise StableHubWorkerSessionError("worker connection_id does not match owner record.")
            if record.get("status") != "live":
                raise StableHubWorkerSessionError("worker_owner_lease_fenced")
            if record.get("owner_hub_id") != self.hub.hub_id:
                raise StableHubWorkerSessionError("worker owner record belongs to a different Hub.")
            record = dict(record)
            record["status"] = "live"
            record["last_pong_at"] = now
            workers[worker_id] = record
            self.store.save(data)
            return dict(record)

    @_atomic_stable_store_mutation
    def record_closed(self, *, worker_id: str, connection_id: str, reason: str = "socket_closed") -> dict[str, Any] | None:
        worker_id = normalize_worker_id(worker_id)
        now = utc_now()
        with self._lock:
            data = self.store.load()
            workers = data.setdefault("workers", {})
            record = workers.get(worker_id)
            if not isinstance(record, dict):
                return None
            if record.get("connection_id") != connection_id:
                return dict(record)
            if record.get("owner_hub_id") != self.hub.hub_id:
                return dict(record)
            record = dict(record)
            record["status"] = "closed"
            record["closed_at"] = now
            record["close_reason"] = str(reason)
            workers[worker_id] = record
            self.store.save(data)
            return dict(record)
