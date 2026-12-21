"""HCE01 B1/B2: durable chat directory + lease management.

B1: independently keyed conversational records, requester-scoped
ownership, immutable revisions with history digests, durable worker
association and lease records, atomic revision advancement with
conflict rejection, idempotent replay.
B2: retention renewal, expiration/voluntary release, worker ownership
fencing by lease generation, premature-departure breach recording.

Placement (user design correction 2026-12-20): this SQLite directory
is AGENT-side state -- history, revisions, digests, single writer.
The Hub holds only the small coordination record (ownership, lease,
digest) in FoundationDB; see coordination_record() / verify_coordination().
The Hub never holds the conversation.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from pathlib import Path


class ChatDirectoryError(Exception):
    pass


def _digest(history):
    return hashlib.sha256(json.dumps(
        history, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class ChatDirectory:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(self.path), check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=FULL")
        self._db.executescript("""
        CREATE TABLE IF NOT EXISTS chats(
          chat_id TEXT PRIMARY KEY, owner TEXT NOT NULL,
          revision INTEGER NOT NULL, history TEXT NOT NULL,
          digest TEXT NOT NULL, worker_id TEXT, lease_id TEXT,
          lease_generation INTEGER NOT NULL DEFAULT 0,
          retention_until_tick INTEGER, released INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS breaches(
          id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT NOT NULL,
          worker_id TEXT, kind TEXT NOT NULL, tick INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS applied(
          request_id TEXT PRIMARY KEY, chat_id TEXT NOT NULL,
          revision INTEGER NOT NULL);
        """)
        self._db.commit()

    def close(self):
        with self._lock:
            self._db.close()

    def _row(self, chat_id):
        cur = self._db.execute(
            "SELECT chat_id,owner,revision,history,digest,worker_id,"
            "lease_id,lease_generation,retention_until_tick,released "
            "FROM chats WHERE chat_id=?", (chat_id,))
        r = cur.fetchone()
        if r is None:
            return None
        keys = ("chat_id", "owner", "revision", "history", "digest",
                "worker_id", "lease_id", "lease_generation",
                "retention_until_tick", "released")
        out = dict(zip(keys, r))
        out["history"] = json.loads(out["history"])
        out["released"] = bool(out["released"])
        return out

    def create(self, chat_id, owner, history, *, worker_id=None,
               lease_id=None, retention_until_tick=None, request_id=None):
        with self._lock:
            if request_id:
                seen = self._db.execute(
                    "SELECT revision FROM applied WHERE request_id=?",
                    (request_id,)).fetchone()
                if seen:
                    return {**self._row(chat_id), "idempotent_replay": True}
            if self._row(chat_id) is not None:
                raise ChatDirectoryError(f"chat exists: {chat_id}")
            self._db.execute(
                "INSERT INTO chats VALUES (?,?,?,?,?,?,?,?,?,0)",
                (chat_id, owner, 1, json.dumps(history), _digest(history),
                 worker_id, lease_id, 1 if lease_id else 0,
                 retention_until_tick))
            if request_id:
                self._db.execute("INSERT INTO applied VALUES (?,?,1)",
                                 (request_id, chat_id))
            self._db.commit()
            return self._row(chat_id)

    def get(self, chat_id, owner):
        with self._lock:
            row = self._row(chat_id)
            if row is None or row["owner"] != owner:
                raise ChatDirectoryError("chat not found for owner")
            return row

    def advance(self, chat_id, owner, expected_revision, history, *,
                request_id=None):
        """Atomic revision advancement; stale revision is a conflict."""
        with self._lock:
            if request_id:
                seen = self._db.execute(
                    "SELECT revision FROM applied WHERE request_id=?",
                    (request_id,)).fetchone()
                if seen:
                    return {**self.get(chat_id, owner),
                            "idempotent_replay": True}
            row = self.get(chat_id, owner)
            if row["released"]:
                raise ChatDirectoryError("chat released")
            if row["revision"] != expected_revision:
                raise ChatDirectoryError(
                    f"revision conflict: have {row['revision']}, "
                    f"expected {expected_revision}")
            new_rev = expected_revision + 1
            self._db.execute(
                "UPDATE chats SET revision=?,history=?,digest=? "
                "WHERE chat_id=? AND revision=?",
                (new_rev, json.dumps(history), _digest(history),
                 chat_id, expected_revision))
            if request_id:
                self._db.execute("INSERT INTO applied VALUES (?,?,?)",
                                 (request_id, chat_id, new_rev))
            self._db.commit()
            return self._row(chat_id)

    # B2 lease management -------------------------------------------------
    def renew_lease(self, chat_id, owner, lease_generation,
                    retention_until_tick):
        with self._lock:
            row = self.get(chat_id, owner)
            if row["lease_generation"] != lease_generation:
                raise ChatDirectoryError("lease fence: stale generation")
            self._db.execute(
                "UPDATE chats SET retention_until_tick=? WHERE chat_id=?",
                (retention_until_tick, chat_id))
            self._db.commit()
            return self._row(chat_id)

    def release(self, chat_id, owner, lease_generation):
        with self._lock:
            row = self.get(chat_id, owner)
            if row["lease_generation"] != lease_generation:
                raise ChatDirectoryError("lease fence: stale generation")
            self._db.execute(
                "UPDATE chats SET released=1,lease_generation="
                "lease_generation+1 WHERE chat_id=?", (chat_id,))
            self._db.commit()
            return self._row(chat_id)

    def expire(self, now_tick):
        """Expire leases past retention; record breach if worker held."""
        with self._lock:
            rows = self._db.execute(
                "SELECT chat_id,worker_id FROM chats WHERE released=0 "
                "AND retention_until_tick IS NOT NULL "
                "AND retention_until_tick < ?", (now_tick,)).fetchall()
            for chat_id, worker_id in rows:
                self._db.execute(
                    "UPDATE chats SET released=1,lease_generation="
                    "lease_generation+1 WHERE chat_id=?", (chat_id,))
                if worker_id:
                    self._db.execute(
                        "INSERT INTO breaches(chat_id,worker_id,kind,tick) "
                        "VALUES (?,?,?,?)",
                        (chat_id, worker_id, "retention_expired", now_tick))
            self._db.commit()
            return [r[0] for r in rows]

    def record_departure(self, chat_id, worker_id, tick):
        """Premature worker departure before retention: breach."""
        with self._lock:
            row = self._row(chat_id)
            if row is None:
                raise ChatDirectoryError("chat not found")
            if row["worker_id"] != worker_id:
                raise ChatDirectoryError("worker does not hold chat")
            if not row["released"] and row["retention_until_tick"] \
                    and tick < row["retention_until_tick"]:
                self._db.execute(
                    "INSERT INTO breaches(chat_id,worker_id,kind,tick) "
                    "VALUES (?,?,?,?)",
                    (chat_id, worker_id, "premature_departure", tick))
                self._db.commit()
                return True
            return False

    def breaches(self, chat_id=None):
        with self._lock:
            q = "SELECT chat_id,worker_id,kind,tick FROM breaches"
            args = ()
            if chat_id:
                q += " WHERE chat_id=?"
                args = (chat_id,)
            return [{"chat_id": r[0], "worker_id": r[1], "kind": r[2],
                     "tick": r[3]}
                    for r in self._db.execute(q, args).fetchall()]


    def coordination_record(self, chat_id, owner):
        """The small Hub-side record: no history, only coordination.

        This is what gets published to FoundationDB so any Hub can
        verify ownership, lease fence, and history digest without
        holding the conversation itself.
        """
        row = self.get(chat_id, owner)
        return {"chat_id": row["chat_id"], "owner": row["owner"],
                "revision": row["revision"], "digest": row["digest"],
                "worker_id": row["worker_id"], "lease_id": row["lease_id"],
                "lease_generation": row["lease_generation"],
                "retention_until_tick": row["retention_until_tick"],
                "released": row["released"]}

    def verify_coordination(self, record):
        """Agent-side check that a Hub coordination record matches local
        state; digest mismatch means Hub and agent disagree on history."""
        try:
            local = self.coordination_record(record["chat_id"],
                                             record["owner"])
        except ChatDirectoryError:
            return False
        return all(local[k] == record.get(k) for k in
                   ("revision", "digest", "lease_generation", "released"))
