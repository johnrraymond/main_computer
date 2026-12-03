from dataclasses import asdict, is_dataclass, replace
import pkg.child
from pkg import child as alias, read_final
from left import State, ScopedError, fail
from right import completed
import socket

# CPython package initializer imports child before the outer import returns.
# Repeated imports share objects; a from-import snapshots the current value.
def probe():
    return (pkg.child.observed, alias.read_final(), read_final(), pkg.final, alias.snapshot(), completed())

def records():
    a = State()
    b = State()
    a.entries.append({'key': [3]})
    a.count = 4
    c = replace(a, count=6)
    view = asdict(a)
    view['entries'][0]['key'].append(8)
    return (a.count, b.entries, c.count, c.entries is a.entries, a.entries, view, is_dataclass(a), is_dataclass(State), is_dataclass(4))

def errors(status):
    try:
        fail(status)
    except ScopedError as exc:
        return (exc.status, exc.reason, str(exc), type(exc).__name__)
    return None

def base_error():
    try:
        fail(403)
    except ValueError as exc:
        return (exc.status, str(exc))
    return None

def socket_constants():
    return (socket.SHUT_RD, socket.SHUT_WR, socket.SHUT_RDWR)
