"""OS-owned, nonblocking task lease; process death releases the handle.
Never infer liveness from a PID, timestamp, or process-local ACTIVE set.
"""
from contextlib import contextmanager
import errno
import os
from main_computer import gofer_service as g


def acquire(root, directory):
    path = g._private_folder(g.private_state(root).parent / directory) / 'owner-auth.lock'
    try:
        g._write_new_private(path, b'0')
    except FileExistsError:
        pass
    g._protect(path, directory=False)
    handle = path.open('r+b')
    try:
        if os.name == 'nt':
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        handle.close()
        if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK, 36) or getattr(exc,'winerror',None) in (32,33):
            return None
        raise
    return handle


@contextmanager
def attempt(root, directory):
    handle = acquire(root, directory)
    try:
        yield handle
    finally:
        if handle is not None:
            handle.close()
