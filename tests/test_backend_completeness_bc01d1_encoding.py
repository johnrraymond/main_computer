"""Exercise the common Docker wrapper with real subprocess pipe decoding."""
import subprocess
import sys
import pytest
from tools import backend_completeness as bc


@pytest.mark.parametrize('include_stderr,expected', [
    (False, 'ready ✓'),
    (True, 'ready ✓\nlog ⚙ \\x81'),
])
def test_docker_unicode_pipe_capture(monkeypatch, include_stderr, expected):
    real_run = subprocess.run
    def run(args, **kwargs):
        assert kwargs['encoding'] == 'utf-8'
        assert kwargs['errors'] == 'backslashreplace'
        return real_run([sys.executable, '-c',
                         "import sys; sys.stdout.buffer.write(b'ready \\xe2\\x9c\\x93'); "
                         "sys.stderr.buffer.write(b'log \\xe2\\x9a\\x99 \\x81')"], **kwargs)
    monkeypatch.setattr(bc.subprocess, 'run', run)
    assert bc.docker(['version'], include_stderr=include_stderr) == expected


def test_failed_unicode_process_keeps_safe_error(monkeypatch):
    real_run = subprocess.run
    def run(args, **kwargs):
        return real_run([sys.executable, '-c',
                         "import sys; sys.stderr.buffer.write(b'private \\x81'); sys.exit(1)"], **kwargs)
    monkeypatch.setattr(bc.subprocess, 'run', run)
    with pytest.raises(bc.Failed, match='^docker version exit 1$'):
        bc.docker(['version'])
