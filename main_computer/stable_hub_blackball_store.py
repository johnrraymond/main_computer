"""Persistent blackball registry, SQLite WAL FULL.

Endpoint, rollup, force-check are only as real as registry
survival and matching enforcement. This store survives restart,
dedupe by filer/target/proof hash, whitelist absolute records,
behavioral cleanup counts.
"""
import hashlib, json, sqlite3, threading
from pathlib import Path


class PersistentBlackballRegistry:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS blackballs(
            filer TEXT, worker TEXT, proof_json TEXT, proof_hash TEXT,
            realized INTEGER, PRIMARY KEY(filer, worker, proof_hash))""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS whitelist(
            wallet TEXT PRIMARY KEY, pass_id TEXT)""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS confiscated(
            wallet TEXT, reason TEXT)""")
        self.db.commit()

    @property
    def blacklist(self):
        with self._lock:
            return self._blacklist_locked()
    def _blacklist_locked(self):
        rows = self.db.execute(
            "SELECT filer, worker, proof_json FROM blackballs "
            "WHERE realized=1").fetchall()
        return {(f, w): json.loads(p) if p else None
                for f, w, p in rows}

    @property
    def whitelist(self):
        return {row[0] for row in self.db.execute(
            "SELECT wallet FROM whitelist")}

    def add_whitelist(self, wallet, pass_id=None):
        self.db.execute(
            "INSERT OR REPLACE INTO whitelist VALUES (?,?)",
            (wallet, pass_id))
        self.db.commit()

    def file_blackball(self, user, worker, proof=None, ring=3,
                       target_ring=None):
        if ring == 0 and target_ring == 0:
            return {"realized": False,
                    "reason": "ring0_cannot_blackball_ring0",
                    "remedy": "harness_revoke_cert"}
        if worker in self.whitelist:
            self.db.execute(
                "INSERT INTO confiscated VALUES (?,?)",
                (user, "whitelist_absolute"))
            self.db.commit()
            return {"realized": False, "reason": "whitelist_absolute",
                    "confiscated": user}
        if ring != 0 and not proof:
            return {"realized": False, "reason": "proof_required"}
        proof_json = json.dumps(proof, sort_keys=True) if proof else None
        proof_hash = hashlib.sha256(
            (proof_json or "ring0").encode()).hexdigest()
        cur = self.db.execute(
            "INSERT OR IGNORE INTO blackballs VALUES (?,?,?,?,1)",
            (user, worker, proof_json, proof_hash))
        self.db.commit()
        return {"realized": True, "duplicate": cur.rowcount == 0,
                "forced_closeout": ring == 0}

    def allowed(self, user, worker):
        if worker in self.whitelist:
            return True
        return (user, worker) not in self.blacklist

    @property
    def confiscated(self):
        return [row[0] for row in self.db.execute(
            "SELECT wallet FROM confiscated")]
