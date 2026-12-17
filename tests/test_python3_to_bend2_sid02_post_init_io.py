"""Post-init cleanup checks already-evaluated handles, not IO actions."""
import os
import re
import shutil
import subprocess

import pytest

from tools.python3_to_bend2.build import compile_native, unpack_native
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.service_objects_gate import oracle

SOURCE = '''from __future__ import annotations
from dataclasses import dataclass, replace
@dataclass(frozen=True)
class Record:
    x: int
    def __post_init__(self):
        if self.x < 0:
            raise ValueError('negative')
        object.__setattr__(self, 'x', self.x + 1)

def run(mode):
    try:
        if mode == 0:
            return Record(3).x
        if mode == 1:
            return Record(-1).x
        if mode == 2:
            return replace(Record(3), x=9).x
        return replace(Record(3), x=-1).x
    except ValueError as exc:
        return str(exc)
'''
CASES = [('run', [i]) for i in range(4)]


def test_post_init_io_emission():
    ns = {}
    exec(SOURCE, ns)
    assert [ns['run'](i) for i in range(4)] == [4, 'negative', 10, 'negative']
    code = Compiler(SOURCE, 'entry.py').compile(cases=CASES)
    assert 'record_post_init_enter' in code
    assert 'record_post_init_leave' in code
    for name in ('leave', 'post'):
        assert re.search(r'<- IO\.pure\(String,' + name + r'\d+\)', code), name
    assert not re.search(r'<- (?:leave|post)\d+\s*$', code, re.M)


def test_post_init_native_differential(tmp_path):
    bend = shutil.which('bend')
    if not bend or os.name != 'posix':
        pytest.skip('POSIX Bend toolchain required')
    path = tmp_path / 'entry.py'
    path.write_text(SOURCE, encoding='utf8')
    expected = oracle(path, '', CASES, tmp_path, 30)
    compiled = compile_native(Compiler(SOURCE, 'entry.py').compile(cases=CASES), bend, False, 300)
    binary, _, _ = unpack_native(compiled)
    exe = tmp_path / 'program.bin'
    exe.write_bytes(binary)
    exe.chmod(0o700)
    proc = subprocess.run([str(exe)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0 and not proc.stderr and proc.stdout.splitlines() == expected
