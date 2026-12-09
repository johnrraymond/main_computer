"""Live, non-semantic build diagnostics; no changes to compilation admission."""
from __future__ import annotations
import json
import os
import sys
import threading
import time
import traceback
from pathlib import Path


class BuildProgress:
    def __init__(self, folder, interval=15):
        if interval <= 0: raise ValueError('heartbeat interval must be positive')
        self.folder = Path(folder)
        self.interval = interval
        self.started = time.monotonic()
        self.cpu = time.process_time()
        self.last = self.started
        self.stage = 'START'
        self.details = {}
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.owner = threading.get_ident()
        self.thread = threading.Thread(target=self._watch, name='b03-build-heartbeat', daemon=True)

    def __enter__(self):
        self._record('START', {'pid':os.getpid(), 'folder':str(self.folder)})
        self.thread.start()
        return self

    def __exit__(self, typ, value, tb):
        self.stop.set()
        self.thread.join()
        self._record('FINISH', {'exception':typ.__name__ if typ else None})

    def _record(self, event, details):
        now = time.monotonic()
        row = dict(event=event, stage=self.stage, elapsed_seconds=round(now-self.started,3),
                   stage_seconds=round(now-self.last,3), cpu_seconds=round(time.process_time()-self.cpu,3), **details)
        line = json.dumps(row, ensure_ascii=True, default=str)
        with (self.folder/'progress.jsonl').open('a', encoding='utf-8') as f:
            f.write(line+'\n')
        print('B03D '+line, flush=True)

    def __call__(self, stage, **details):
        with self.lock:
            previous = self.stage
            duration = round(time.monotonic()-self.last,3)
            self.stage = stage
            self.details = details
            self.last = time.monotonic()
            self._record('PHASE', dict(previous_stage=previous, previous_seconds=duration, **details))

    def _watch(self):
        while not self.stop.wait(self.interval):
            with self.lock:
                self._record('HEARTBEAT', self.details)
                # Capture the actual Python build thread, not the watchdog.
                frame = sys._current_frames().get(self.owner)
                if frame is not None:
                    with (self.folder/'stacks.txt').open('a', encoding='utf-8') as f:
                        f.write(f'\n--- {self.stage} elapsed={time.monotonic()-self.started:.3f}s ---\n')
                        f.writelines(traceback.format_stack(frame, limit=60))
