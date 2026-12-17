"""Observation-only timings for the experimental Space Captain surface."""
from contextlib import contextmanager, nullcontext
from functools import wraps
import json
from threading import Event, Lock, Thread
from time import monotonic, process_time


class Performance:
    def __init__(self, interval=60, emit=None):
        self.interval = interval
        self.emit = emit or self.stdout
        self.started = self.last = monotonic()
        self.cpu_started = process_time()
        self.lock = Lock()
        self.stop_event = Event()
        self.totals = {}; self.window = {}; self.active = {}; self.rollups = []
        self.progress = {}; self.thread = None

    @staticmethod
    def stdout(row):
        # Keep the console compact. Full per-phase interval and lifetime stats are retained.
        phases = sorted(row['interval'].items(), key=lambda item: item[1]['seconds'], reverse=True)
        # Include the underlying bottlenecks, not just inclusive parent spans.
        leaves = [(name, stats) for name, stats in phases if name.startswith(('native.', 'replay.native.', 'capture.', 'policy.', 'report.', 'http.', 'js.'))]
        summary = dict(kind=row['kind'], elapsedSeconds=row['elapsedSeconds'], intervalSeconds=row['intervalSeconds'],
                       pythonCpuSeconds=row['pythonCpuSeconds'], progress=row['progress'], active=row['active'],
                       topPhases={name: stats for name,stats in phases[:5]},
                       topDetail={name: stats for name,stats in leaves[:8]})
        print('SC29J5 PERF '+json.dumps(summary, separators=(',', ':')), flush=True)

    def start(self):
        self.thread = Thread(target=self._loop, name='sc29j5-performance', daemon=True)
        self.thread.start()

    def _loop(self):
        while not self.stop_event.wait(self.interval):
            self.rollup()

    def update(self, **progress):
        with self.lock:
            self.progress.update(progress)

    def _add(self, name, count, seconds, maximum, failures=0, size=0):
        for table in (self.totals, self.window):
            row = table.setdefault(name, dict(count=0, seconds=0., maxSeconds=0., failures=0, bytes=0))
            row['count'] += count; row['seconds'] += seconds
            row['maxSeconds'] = max(row['maxSeconds'], maximum)
            row['failures'] += failures; row['bytes'] += size

    @contextmanager
    def span(self, name):
        start = monotonic(); token = object(); failed = False
        with self.lock:
            self.active[token] = (name, start)
        try:
            yield
        except BaseException:
            failed = True
            raise
        finally:
            elapsed = monotonic()-start
            with self.lock:
                self.active.pop(token, None)
                self._add(name, 1, elapsed, elapsed, int(failed))

    def bytes(self, name, size):
        with self.lock:
            self._add(name, 0, 0., 0., size=size)

    def browser(self, rows):
        # Browser reports completed spans in milliseconds since its previous drain.
        with self.lock:
            for name, row in rows.items():
                self._add('js.'+name, row['count'], row['ms']/1000, row['maxMs']/1000)

    @staticmethod
    def _format(table):
        return {name: dict(count=r['count'], seconds=round(r['seconds'], 6),
                           meanMs=round(1000*r['seconds']/r['count'], 3) if r['count'] else None,
                           maxMs=round(1000*r['maxSeconds'], 3), failures=r['failures'], bytes=r['bytes'])
                for name, r in sorted(table.items())}

    def rollup(self, final=False):
        now = monotonic()
        with self.lock:
            row = dict(kind='FINAL' if final else 'MINUTE', elapsedSeconds=round(now-self.started, 3),
                       intervalSeconds=round(now-self.last, 3), pythonCpuSeconds=round(process_time()-self.cpu_started, 3),
                       progress=dict(self.progress), active=[dict(phase=n, elapsedSeconds=round(now-t, 3)) for n,t in self.active.values()],
                       interval=self._format(self.window), cumulative=self._format(self.totals))
            self.window = {}; self.last = now; self.rollups.append(row)
        # Output outside the measurement lock: a blocked console cannot hold up the game.
        # Inclusive spans overlap; totals are not an additive wall-time decomposition.
        self.emit(row)
        return row

    def finish(self):
        self.stop_event.set()
        if self.thread is not None:
            self.thread.join()
        self.rollup(final=True)
        return dict(schema='sc29j5.performance.v1', intervalSeconds=self.interval,
                    semantics='Inclusive wall durations; nested/concurrent spans overlap. Native timings include IPC; JS timings are client work, not GPU paint. Counts accrue on completion. Python CPU excludes native/Chromium processes.',
                    rollups=self.rollups)


def span(owner, name):
    perf = getattr(owner, 'perf', None)
    return perf.span(name) if perf is not None else nullcontext()


def timed(name, owner=lambda first: first):
    def decorate(fn):
        @wraps(fn)
        def wrapped(first, *args, **kwargs):
            with span(owner(first), name):
                return fn(first, *args, **kwargs)
        return wrapped
    return decorate
