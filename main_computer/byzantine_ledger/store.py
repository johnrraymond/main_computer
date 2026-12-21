"""SQLite Byzantine Ledger store.

Single database, WAL, synchronous=FULL, atomic append, dedup with conflict
rejection, ordered replay, backup through SQLite backup API. The scheduler
runs in a single container and need not itself be Byzantine; no FDB.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .contracts import canonical_dumps, digest_of


class ConflictError(ValueError):
    pass


class StaleRevisionError(ValueError):
    pass


class LedgerStore:
    def __init__(self, path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        # Threaded hosts (agent smoke) serve the ledger from handler
        # threads; callers serialize access (lab lock / single writer).
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS events("
            "seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT UNIQUE NOT NULL,"
            "canonical TEXT NOT NULL, digest TEXT NOT NULL)")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS projection("
            "id INTEGER PRIMARY KEY CHECK(id=1), canonical TEXT NOT NULL)")
        self.db.commit()

    def revision(self) -> int:
        return self.db.execute("SELECT COALESCE(MAX(seq),0) FROM events").fetchone()[0]

    def append(self, events, *, expected_revision=None) -> int:
        """Atomically append; exact repeats idempotent, conflicts rejected."""
        with self.db:  # transaction: all or nothing
            if expected_revision is not None and expected_revision != self.revision():
                raise StaleRevisionError(
                    f"expected revision {expected_revision}, at {self.revision()}")
            for event in events:
                canonical = canonical_dumps(event)
                row = self.db.execute(
                    "SELECT canonical FROM events WHERE event_id=?",
                    (event["event_id"],)).fetchone()
                if row is not None:
                    if row[0] == canonical:
                        continue  # idempotent duplicate
                    raise ConflictError(
                        f"event_id {event['event_id']} already recorded with different content")
                self.db.execute(
                    "INSERT INTO events(event_id, canonical, digest) VALUES(?,?,?)",
                    (event["event_id"], canonical, digest_of(event)))
        return self.revision()

    def events(self):
        rows = self.db.execute("SELECT canonical FROM events ORDER BY seq").fetchall()
        return [json.loads(r[0]) for r in rows]

    def save_projection(self, projection):
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO projection(id, canonical) VALUES(1,?)",
                (canonical_dumps(projection),))

    def load_projection(self):
        row = self.db.execute("SELECT canonical FROM projection WHERE id=1").fetchone()
        return json.loads(row[0]) if row else None

    def delete_projection(self):
        with self.db:
            self.db.execute("DELETE FROM projection")

    def backup(self, dest_path):
        dest = sqlite3.connect(str(dest_path))
        try:
            self.db.backup(dest)
        finally:
            dest.close()

    def close(self):
        self.db.close()
