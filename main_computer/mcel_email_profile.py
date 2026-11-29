"""Opt-in, bounded timing only. Never record provider arguments/results or exceptions.

All server event offsets share a job monotonic origin. Nested/parallel spans are
not additive. Trace IDs are diagnostic labels, NOT read-job authorization tokens.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
import secrets
import threading
import time

_active = ContextVar('email_profile', default=None)
MAX_EVENTS = 512


def ms(seconds):
    return round(seconds * 1000, 3)


class Trace:
    def __init__(self, start):
        self.id = secrets.token_hex(12)
        self.start = start
        self.events = []
        self.sources = {}
        self.dropped = 0
        self.lock = threading.Lock()

    def record(self, source, stage, start, end, outcome='ok'):
        with self.lock:
            if len(self.events) >= MAX_EVENTS:
                self.dropped += 1
                return
            self.events.append({'source': source, 'stage': stage, 'start_ms': ms(start-self.start),
                                'end_ms': ms(end-self.start), 'duration_ms': ms(end-start), 'outcome': outcome})

    def lane(self, key, kind):
        with self.lock:
            if key not in self.sources:
                self.sources[key] = f'{kind}-{len(self.sources)+1}'
            return self.sources[key]

    def snapshot(self, closed):
        with self.lock:
            return {'trace_id': self.id, 'snapshot_age_ms': ms(time.monotonic()-self.start),
                    'complete_age_ms': ms(closed-self.start) if closed else None,
                    'events': list(self.events), 'dropped': self.dropped}


@contextmanager
def bind(trace, source):
    if trace is None:
        yield
        return
    token = _active.set((trace, source))
    try:
        yield
    finally:
        _active.reset(token)


@contextmanager
def span(stage):
    active = _active.get()
    if active is None:
        yield
        return
    start = time.monotonic()
    outcome = 'ok'
    try:
        yield
    except BaseException:
        outcome = 'error'
        raise
    finally:
        active[0].record(active[1], stage, start, time.monotonic(), outcome)


def timed(stage):
    def decorate(fn):
        @wraps(fn)
        def call(*args, **kwargs):
            if _active.get() is None:
                return fn(*args, **kwargs)
            with span(stage):
                return fn(*args, **kwargs)
        return call
    return decorate


@contextmanager
def measured_lock(lock, stage):
    with span(stage):
        lock.acquire()
    try:
        yield
    finally:
        lock.release()


def active():
    return _active.get() is not None
