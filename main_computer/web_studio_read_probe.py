"""Local Git/Docker read probes: no subprocess pipe reader threads."""
import subprocess
import tempfile

MAX_OUTPUT = 8 * 1024 * 1024


def run_read_probe(args, *, timeout, env=None, check=False):
    # Regular files avoid Windows communicate()/reader-thread joins, including
    # descendants inheriting a stdout handle. The existing child timeout remains
    # in force; oversize/truncated output is never accepted as ownership proof.
    with tempfile.TemporaryFile(mode='w+b') as stdout, tempfile.TemporaryFile(mode='w+b') as stderr:
        result = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=stdout,
                                stderr=stderr, timeout=timeout, env=env, check=False)
        stdout.seek(0)
        stderr.seek(0)
        out, err = stdout.read(MAX_OUTPUT + 1), stderr.read(MAX_OUTPUT + 1)
        if len(out) > MAX_OUTPUT or len(err) > MAX_OUTPUT:
            raise OSError('Runtime inspection output exceeds budget')
        completed = subprocess.CompletedProcess(args, result.returncode, out, err)
        if check:
            completed.check_returncode()
        return completed
