"""Regression for effectful flag conversion in linked HTTP and WS cleanup."""
import os
from pathlib import Path
import re
import shutil

import pytest

from tools.python3_to_bend2.build import compile_native
from tools.python3_to_bend2.service_objects import Compiler

FIX = Path(__file__).resolve().parent / 'fixtures/python3_to_bend2'


def linked_source():
    name = 'http_linked_handler.py'
    return Compiler((FIX / name).read_text(encoding='utf8'), name,
                    project_root=FIX).compile(service_entry=True)


def test_http_flag_io_binding():
    code = linked_source()
    for label, argument, target, receiver in (
        ('SOHttpLinked.accept_dispatch', 'flag', 'SOHttpLinked.drain', 'server'),
        ('SOWs.finish_connection', 'raw', 'SOWs.finish_kind', 'conn'),
    ):
        assert 'def ' + label + '(' in code
        pattern = (r'(\w+)\s*:\s*Bool\s*<-\s*Service\.flag\(' + argument
                   + r'\)\s*' + re.escape(target) + r'\(\1,\s*' + receiver + r'\)')
        assert re.search(pattern, code), label
    assert not re.search(r'\b[\w.]+\(Service\.flag\(', code)


def test_linked_http_native_typecheck():
    bend = shutil.which('bend')
    if not bend or os.name != 'posix':
        pytest.skip('POSIX Bend toolchain required')
    compile_native(linked_source(), bend, False, 300)
