"""Read-only Linux process identity; never signal or manage foreign processes."""
import os
import struct
import subprocess
import sys

import psutil
import pytest

from tools.python3_to_bend2.service_objects import Compiler, TranslationError
from test_python3_to_bend2_service_objects import native_store


SOURCE = '''import psutil
from psutil import Process as ObservedProcess, NoSuchProcess, AccessDenied
def observe(pid):
    try:
        proc = psutil.Process(pid)
        return (proc.create_time(), proc.is_running())
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return None
def alias(pid):
    try:
        return ObservedProcess(pid=pid).create_time()
    except (NoSuchProcess, AccessDenied):
        return None
'''


def test_source_lowering():
    code = Compiler(SOURCE, 'process_identity.py').compile(cases=[('observe', [1]), ('alias', [1])])
    for marker in ('os_process_identity', 'os_process_create_time', 'os_process_is_running',
                   'erris:NoSuchProcess', 'erris:AccessDenied'):
        assert marker in code


@pytest.mark.parametrize('source', [
    'import psutil\ndef f(pid):\n    return psutil.Process(pid).terminate()\n',
    'import psutil\ndef f(pid):\n    return psutil.Process(pid).kill()\n',
    'import psutil\ndef f(pid):\n    return psutil.Process(pid).create_time(1)\n',
    'import psutil\ndef f(pid):\n    return psutil.Process(pid, 1)\n',
])
def test_unreviewed_operations_refused(source):
    with pytest.raises(TranslationError):
        Compiler(source, 'process_identity.py').compile(cases=[('f', [1])])


@pytest.mark.skipif(not sys.platform.startswith('linux'), reason='Linux /proc native identity')
def test_native_process_identity(native_store):
    c = native_store
    def construct(pid):
        return c('os_process_identity', c('integer', str(pid)))
    def probe(op, ref):
        return c('probe', c(op, ref))
    def created(ref):
        result = probe('os_process_create_time', ref)
        assert result.startswith('OK:F') and result.endswith(';'), result
        return struct.unpack('>d', bytes.fromhex(result[4:-1]))[0]
    ref = construct(os.getpid())
    assert created(ref) == pytest.approx(psutil.Process(os.getpid()).create_time(), abs=0.001, rel=0)
    assert probe('os_process_is_running', ref) == 'OK:B1;'
    assert probe('os_process_is_running', c('integer', '1')).startswith('ERR:AttributeError:')
    assert c('probe', construct(0)).startswith('ERR:ValueError:')
    assert c('probe', construct(-1)).startswith('ERR:ValueError:')
    # Observe only a child owned by this test. The native primitive never signals it.
    with subprocess.Popen([sys.executable, '-c', 'import sys; sys.stdin.read()'], stdin=subprocess.PIPE) as child:
        child_ref = construct(child.pid)
        epoch = psutil.Process(child.pid).create_time()
        assert created(child_ref) == pytest.approx(epoch, abs=0.001, rel=0)
        assert probe('os_process_is_running', child_ref) == 'OK:B1;'
        child.stdin.close()
        child.wait(timeout=10)
    assert probe('os_process_is_running', child_ref) == 'OK:B0;'
    assert created(child_ref) == pytest.approx(epoch, abs=0.001, rel=0)
    # PID allocation by the OS can race with a new process. Only assert the
    # missing-PID contract if the test's former child PID is still absent.
    if not psutil.pid_exists(child.pid):
        assert c('probe', construct(child.pid)).startswith('ERR:NoSuchProcess:')
