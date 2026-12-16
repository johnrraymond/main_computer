"""Host-owned, bounded-frequency telemetry; readers never run collectors."""
from __future__ import annotations

import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable


class SystemTelemetry:
    def __init__(self, collectors: dict[str, tuple[float, Callable[[], Any]]]):
        self._collectors = collectors
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._records = {key: {"value": None, "at": None, "tick": None,
                               "error": None, "collecting": False}
                         for key in collectors}

    def start(self) -> None:
        with self._lock:
            if self._threads or self._stop.is_set():
                return
            for key in self._collectors:
                thread = threading.Thread(target=self._run, args=(key,),
                                          name=f"system-telemetry-{key}", daemon=True)
                self._threads.append(thread)
                thread.start()

    def stop(self) -> None:
        # No request or shutdown waits on an OS command. In-flight collectors
        # are bounded where the underlying OS interface permits it.
        self._stop.set()

    def _run(self, key: str) -> None:
        interval, collect = self._collectors[key]
        while not self._stop.is_set():
            with self._lock:
                self._records[key]["collecting"] = True
            try:
                value = collect()
                if value is None:
                    raise RuntimeError("collector returned no observation")
                with self._lock:
                    self._records[key].update(value=value, at=datetime.now(timezone.utc).isoformat(),
                                              tick=time.monotonic(), error=None)
            except Exception as exc:
                with self._lock:
                    self._records[key]["error"] = type(exc).__name__
            finally:
                with self._lock:
                    self._records[key]["collecting"] = False
            self._stop.wait(interval)

    def read(self) -> tuple[dict[str, Any], dict[str, Any]]:
        with self._lock:
            now = time.monotonic()
            values, metadata = {}, {}
            for key, record in self._records.items():
                interval = self._collectors[key][0]
                age = None if record["tick"] is None else max(0, now - record["tick"])
                status = ("unavailable" if record["error"] else "pending") if age is None else (
                    "stale" if record["error"] or age > 2 * interval else "current")
                values[key] = record["value"]
                metadata[key] = {"collected_at": record["at"], "age_seconds": age,
                                 "refresh_interval_seconds": interval, "status": status,
                                 "collecting": record["collecting"], "error": record["error"]}
            return values, metadata
