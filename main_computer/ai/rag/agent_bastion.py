"""Ring 0 admission for read-only engineering facts (LRA02D–I).

The caller is the trusted mission process, not a Worker endpoint. It supplies a
reviewed public snapshot manifest, host-created task and request identity. No
model, subprocess, mutation, payment or follow-up capability is exposed here.
"""
from __future__ import annotations

import ast
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from typing import Mapping

from main_computer.ai.rag.artifacts import _safe_repo_target
from main_computer.ai.rag import engineering_workload as engineering
from main_computer.ai.rag import requester_workload as requester
from main_computer.rag_trust_contract_chat import (
    TrustCandidate, TrustClaim, TrustContractChatRunner, TrustEvidence,
)

MAX_SOURCE = 128 * 1024
MAX_RESPONSE = 32 * 1024
MAX_FINDINGS = 64
_HASH = re.compile(r"[0-9a-f]{64}\Z")
_PATH = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*\Z")
_REQUEST = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")
COUNTEREXAMPLES = {engineering.KIND: (engineering, "verify_execution_result"),
                   requester.KIND: (requester, "PublicRequests")}
KINDS = {"python_symbol", "python_import", "document_reference", *COUNTEREXAMPLES}


class BastionError(ValueError):
    """A host contract violation; fail closed without admission."""


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise BastionError("duplicate JSON key")
        obj[key] = value
    return obj


def _path(value: str) -> str:
    if (not isinstance(value, str) or not _PATH.fullmatch(value)
            or any(p in {".", ".."} or p.endswith(".") for p in value.split("/"))
            or Path(value).suffix not in {".py", ".md"}):
        raise BastionError("not a canonical approved source path")
    return value


@dataclass(frozen=True)
class WorkPacket:
    revision: str
    manifest_digest: str
    path: str
    source_digest: str
    kind: str
    source: str

    @property
    def packet_id(self) -> str:
        return _sha(_json([self.revision, self.manifest_digest, self.path,
                          self.source_digest, self.kind]).encode())

    def worker_payload(self) -> dict:
        # No filesystem root, configuration, credentials, memory or budget.
        if self.kind in COUNTEREXAMPLES:
            adapter, _ = COUNTEREXAMPLES[self.kind]
            return {"packet_id": self.packet_id, "path": self.path, "kind": self.kind,
                    "source": self.source, "response_contract": adapter.worker_contract(self.packet_id)}
        return {"packet_id": self.packet_id, "path": self.path, "kind": self.kind,
                "source": self.source, "response_contract": {
                    "packet_id": self.packet_id,
                    "findings": [{"line": "one-based integer", "name": "exact source name"}],
                    "max_findings": MAX_FINDINGS,
                    "instructions": "Return only a JSON object with packet_id and findings. "
                    "For python_symbol use top-level class/function names; for python_import "
                    "use top-level imported module names (including relative dots); for "
                    "document_reference use exact backtick-enclosed .py or .md paths. "
                    "No conclusions, executable artifacts, or follow-up instructions."}}


@dataclass(frozen=True)
class Admission:
    status: str
    reason: str
    admitted: int = 0


class AgentBastion:
    """Trusted, read-only source snapshot + separate quarantine/knowledge stores.

    Snapshot and state directories must be operator-owned and not Worker writable.
    This is a logical data/authority boundary, not an OS sandbox or a public API.
    """
    def __init__(self, *, snapshot: Path, revision: str,
                 approved: Mapping[str, str], state_dir: Path):
        if not isinstance(revision, str) or not _HASH.fullmatch(revision):
            raise BastionError("revision must be a host-assigned SHA-256 snapshot identity")
        self.snapshot = Path(snapshot).resolve(strict=True)
        if not self.snapshot.is_dir():
            raise BastionError("snapshot must be a directory")
        self.revision = revision
        self._approved = dict(approved)
        folded = set()
        for path, digest in self._approved.items():
            _path(path)
            if path.casefold() in folded or not isinstance(digest, str) or not _HASH.fullmatch(digest):
                raise BastionError("ambiguous source manifest or invalid digest")
            folded.add(path.casefold())
        if not self._approved:
            raise BastionError("empty approved manifest")
        self.manifest_digest = _sha(_json(self._approved).encode())
        state_dir = Path(state_dir)
        state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if state_dir.is_symlink():
            raise BastionError("private state directory is symlinked")
        state_dir = state_dir.resolve()
        if os.name == "posix" and (state_dir.stat().st_uid != os.getuid()
                                   or stat.S_IMODE(state_dir.stat().st_mode) & 0o077):
            raise BastionError("private state directory is not owner-only")
        if state_dir == self.snapshot or self.snapshot in state_dir.parents:
            raise BastionError("private state cannot reside inside public snapshot")
        self._quarantine = state_dir / "agent-quarantine.sqlite3"
        self._knowledge = state_dir / "agent-knowledge.sqlite3"
        with self._db(self._quarantine) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS dispatches(
                request_id TEXT PRIMARY KEY, packet_id TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS responses(
                request_id TEXT PRIMARY KEY, packet_id TEXT NOT NULL,
                response_digest TEXT NOT NULL, raw BLOB, size INTEGER NOT NULL)""")
        with self._db(self._knowledge) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS facts(
                packet_id TEXT NOT NULL, line INTEGER NOT NULL, name TEXT NOT NULL,
                record TEXT NOT NULL, request_id TEXT NOT NULL, PRIMARY KEY(packet_id,line,name))""")

    @staticmethod
    @contextmanager
    def _db(path: Path):
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise BastionError("untrusted state path")
        if not path.exists():
            try:
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            except FileExistsError:
                pass
            else:
                os.close(fd)
        if path.is_symlink() or not path.is_file():
            raise BastionError("untrusted state path")
        if os.name == "posix" and (path.stat().st_uid != os.getuid()
                                  or stat.S_IMODE(path.stat().st_mode) & 0o077):
            raise BastionError("private state file is not owner-only")
        db = sqlite3.connect(path, timeout=15)
        try:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def prepare(self, path: str, kind: str) -> WorkPacket:
        path = _path(path)
        if (path not in self._approved or kind not in KINDS
                or (kind == "document_reference") != path.endswith(".md")):
            raise BastionError("source or operation not authorized")
        target = _safe_repo_target(self.snapshot, path)
        # Reject symlink aliases even if they resolve inside the snapshot.
        cursor = self.snapshot
        for part in path.split("/"):
            cursor = cursor / part
            if cursor.is_symlink():
                raise BastionError("symlink in approved source path")
        if not target.is_file():
            raise BastionError("approved source not a regular file")
        with target.open("rb") as stream:
            raw = stream.read(MAX_SOURCE + 1)
        if len(raw) > MAX_SOURCE or _sha(raw) != self._approved[path]:
            raise BastionError("source size or approved byte identity mismatch")
        try:
            source = raw.decode("utf-8")
        except UnicodeError as exc:
            raise BastionError("source is not UTF-8") from exc
        if "\x00" in source:
            raise BastionError("source contains NUL")
        if kind in COUNTEREXAMPLES:
            adapter, _ = COUNTEREXAMPLES[kind]
            if path != adapter.PATH or not adapter.source_matches(_sha(raw)):
                raise BastionError("engineering validator not explicitly reviewed or installed identity differs")
        return WorkPacket(self.revision, self.manifest_digest, path, _sha(raw), kind, source)

    def _check_packet(self, packet: WorkPacket) -> None:
        if not isinstance(packet, WorkPacket) or packet != self.prepare(packet.path, packet.kind):
            raise BastionError("stale or forged work packet")

    @staticmethod
    def _check_request(request_id: str) -> None:
        if not isinstance(request_id, str) or not _REQUEST.fullmatch(request_id):
            raise BastionError("invalid host request identity")

    def prepare_dispatch(self, packet: WorkPacket, *, request_id: str) -> dict:
        """Persist the host's disclosure intent before returning the public payload.

        This is not Hub admission, spending authorization, or proof of dispatch.
        The requester must persist and reconcile its exact paid request separately.
        """
        self._check_packet(packet)
        self._check_request(request_id)
        with self._db(self._quarantine) as db:
            prior = db.execute("SELECT packet_id FROM dispatches WHERE request_id=?", (request_id,)).fetchone()
            if prior is not None and prior != (packet.packet_id,):
                raise BastionError("request identity already bound to another packet")
            db.execute("INSERT OR IGNORE INTO dispatches VALUES(?,?)", (request_id, packet.packet_id))
        return packet.worker_payload()

    def _capture(self, request_id: str, packet: WorkPacket, raw: bytes) -> None:
        self._check_request(request_id)
        if not isinstance(raw, bytes):
            raise BastionError("response must be bytes")
        identity = (packet.packet_id, _sha(raw), len(raw))
        with self._db(self._quarantine) as db:
            if db.execute("SELECT packet_id FROM dispatches WHERE request_id=?", (request_id,)).fetchone() != (packet.packet_id,):
                raise BastionError("response has no matching host dispatch intent")
            prior = db.execute("SELECT packet_id,response_digest,size FROM responses WHERE request_id=?", (request_id,)).fetchone()
            if prior is not None and prior != identity:
                raise BastionError("request replay conflicts with captured response")
            db.execute("INSERT OR IGNORE INTO responses VALUES(?,?,?,?,?)",
                       (request_id, *identity[:2], raw if len(raw) <= MAX_RESPONSE else None, identity[2]))

    @staticmethod
    def _facts(packet: WorkPacket) -> set[tuple[int, str]]:
        if packet.kind == "document_reference":
            found = set()
            for line, text in enumerate(packet.source.splitlines(), 1):
                for candidate in re.findall(r"`([^`\r\n]+)`", text):
                    try:
                        found.add((line, _path(candidate)))
                    except BastionError:
                        pass
            return found
        tree = ast.parse(packet.source, filename="approved-source", mode="exec")
        found = set()
        for node in tree.body:
            if packet.kind == "python_symbol" and isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                found.add((node.lineno, node.name))
            elif packet.kind == "python_import" and isinstance(node, ast.Import):
                found.update((node.lineno, alias.name) for alias in node.names)
            elif packet.kind == "python_import" and isinstance(node, ast.ImportFrom):
                found.add((node.lineno, "." * node.level + (node.module or "")))
        return found

    def admit(self, packet: WorkPacket, *, request_id: str, raw: bytes) -> Admission:
        """Capture before parsing; only host-reconstructed facts cross the boundary."""
        self._check_packet(packet)
        self._capture(request_id, packet, raw)
        if len(raw) > MAX_RESPONSE:
            return Admission("rejected", "response_too_large")
        try:
            payload = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
            if (type(payload) is not dict or set(payload) != {"packet_id", "findings"}
                    or payload["packet_id"] != packet.packet_id
                    or type(payload["findings"]) is not list
                    or not 0 < len(payload["findings"]) <= MAX_FINDINGS):
                return Admission("rejected", "invalid_response_contract")
            if packet.kind in COUNTEREXAMPLES:
                return self._admit_counterexamples(packet, request_id, payload["findings"])
            actual = self._facts(packet)
            proposed = set()
            for item in payload["findings"]:
                if (type(item) is not dict or set(item) != {"line", "name"}
                        or type(item["line"]) is not int or type(item["name"]) is not str):
                    return Admission("rejected", "invalid_finding_contract")
                pair = (item["line"], item["name"])
                if pair not in actual or pair in proposed:
                    return Admission("rejected", "unsupported_or_duplicate_finding")
                proposed.add(pair)
        except (ValueError, UnicodeError, SyntaxError, RecursionError):
            return Admission("rejected", "invalid_or_unverifiable_response")
        records = []
        for line, name in sorted(proposed):
            # Names and locations are taken from the host-derived fact set, not
            # from free-form model prose. Existing trust verifier supplies the
            # literal evidence contract, not a general semantic truth guarantee.
            host_line, host_name = next(pair for pair in actual if pair == (line, name))
            assertion = _json({"kind": packet.kind, "line": host_line, "name": host_name,
                               "path": packet.path, "source_digest": packet.source_digest,
                               "revision": packet.revision, "manifest_digest": packet.manifest_digest})
            eid = _sha(assertion.encode())
            verifier = TrustContractChatRunner(run_id=packet.packet_id, deadline_ms=30_000)
            candidate = TrustCandidate(mode="answer", answer=assertion,
                                       claims=(TrustClaim(assertion, (eid,)),))
            evidence = TrustEvidence(eid, packet.path, assertion)
            if verifier.verify(candidate, [evidence]).mode != "answer":
                return Admission("rejected", "literal_evidence_verifier_rejected")
            records.append((packet.packet_id, host_line, host_name, assertion, request_id))
        # Whole response is atomic; no raw text, recommendations or payment
        # decisions are written to knowledge. Replays cannot duplicate facts.
        self._check_packet(packet)
        with self._db(self._knowledge) as db:
            before = db.total_changes
            db.executemany("INSERT OR IGNORE INTO facts VALUES(?,?,?,?,?)", records)
            inserted = db.total_changes - before
        return Admission("admitted", "verified_source_facts", inserted)

    def _admit_counterexamples(self, packet: WorkPacket, request_id: str, findings: list) -> Admission:
        adapter, symbol = COUNTEREXAMPLES[packet.kind]
        if len(findings) > adapter.MAX_CASES:
            return Admission("rejected", "too_many_counterexamples")
        tree = ast.parse(packet.source, filename="approved-source", mode="exec")
        line = next(node.lineno for node in tree.body
                    if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name == symbol)
        records = []
        seen = set()
        for item in findings:
            witness = adapter.verify_case(item, digest=packet.source_digest)
            if witness is None:
                return Admission("rejected", "counterexample_not_reproduced")
            name = _sha(_json(witness).encode())
            if name in seen:
                return Admission("rejected", "duplicate_counterexample")
            seen.add(name)
            assertion = _json({"kind": packet.kind, "line": line, "name": name,
                               "path": packet.path, "source_digest": packet.source_digest,
                               "revision": packet.revision, "manifest_digest": packet.manifest_digest,
                               "witness": witness})
            records.append((packet.packet_id, line, name, assertion, request_id))
        # The same private knowledge authority and atomic admission as source facts.
        self._check_packet(packet)
        with self._db(self._knowledge) as db:
            before = db.total_changes
            db.executemany("INSERT OR IGNORE INTO facts VALUES(?,?,?,?,?)", records)
            inserted = db.total_changes - before
        return Admission("admitted", "reproduced_contract_counterexamples", inserted)

    def verified(self, packet: WorkPacket) -> tuple[dict, ...]:
        """Read only verified facts for the exact current approved packet."""
        self._check_packet(packet)
        with self._db(self._knowledge) as db:
            rows = db.execute("SELECT record FROM facts WHERE packet_id=? ORDER BY line,name", (packet.packet_id,)).fetchall()
        return tuple(json.loads(row[0]) for row in rows)
