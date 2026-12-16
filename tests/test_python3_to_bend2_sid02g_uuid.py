"""Shared UUIDv4 source-emission and native object ABI qualification."""
import os
import shutil
import subprocess
import uuid

import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.native_scalar import assets
from tools.python3_to_bend2.syntax import TranslationError
from tools.python3_to_bend2.service_objects_gate import oracle
from tools.python3_to_bend2.build import compile_native, unpack_native
from test_python3_to_bend2_service_objects import native_store

SOURCE = '''import uuid as ids
from uuid import uuid4 as new_id

def make_id():
    return ids.uuid4().hex[:16]

def validate():
    u = new_id()
    h = u.hex
    return [len(h), u.version, u.variant, len(u.bytes), str(u).replace('-', '') == h,
            repr(u) == "UUID('" + str(u) + "')", h[12] == '4', h[16] in '89ab',
            u == u, u != new_id(), u != h, type(u).__name__]
'''


def test_uuid_source_emission():
    code = Compiler(SOURCE, 'uuid_fixture.py').compile(cases=[])
    for op in ('uuid4', 'attr:hex', 'attr:version', 'attr:bytes', 'attr:variant', 'type_name'):
        assert op in code
    asset = assets(code)['native_scalar_effects.c']
    assert b'so_uuid4(void)' in asset and b'so_entropy(bytes,sizeof bytes)' in asset
    assert b'#include "service_integer_bits_random.h"' not in asset


@pytest.mark.parametrize('source', [
    'import uuid\ndef f():\n    return uuid.uuid4(1)\n',
    'from uuid import uuid4\ndef f():\n    return uuid4(version=4)\n',
    'from uuid import uuid1\ndef f():\n    return uuid1()\n',
    'import uuid\ndef f():\n    return uuid.UUID("0" * 32)\n',
])
def test_unimplemented_uuid_calls_refused(source):
    with pytest.raises(TranslationError):
        Compiler(source, 'uuid_fixture.py').compile(cases=[])


def test_native_uuid_contract(native_store):
    c = native_store
    def op(name, *refs): return c(name, ','.join(refs))
    def probe(name, *refs): return op('probe', op(name, *refs))
    seen = set()
    first = None
    for _ in range(128):
        r = op('uuid4')
        assert r.startswith('v')
        h = op('attr:hex', r)
        encoded = op('probe', h)
        assert encoded.startswith('OK:S32:')
        value = encoded.removeprefix('OK:S32:')
        assert len(value) == 32 and value == value.lower()
        parsed = uuid.UUID(hex=value)
        assert parsed.version == 4 and parsed.variant == uuid.RFC_4122
        assert value not in seen
        seen.add(value)
        assert probe('attr:bytes', r) == 'OK:Y16:' + parsed.bytes.hex()
        assert probe('str', r) == 'OK:S36:' + str(parsed)
        assert probe('repr', r) == f'OK:S{len(repr(parsed))}:' + repr(parsed)
        assert probe('attr:version', r) == 'OK:I4;'
        assert probe('attr:variant', r) == f'OK:S{len(parsed.variant)}:' + parsed.variant
        assert probe('type_name', r) == 'OK:S4:UUID'
        assert probe('eq', r, r) == 'OK:B1;'
        assert probe('eq', r, h) == 'OK:B0;'
        if first is not None: assert probe('eq', r, first) == 'OK:B0;'
        else: first = r
    assert op('probe', op('attrset:hex', first, c('text', 'bad'))).startswith('ERR:AttributeError:')
    assert op('probe', op('attr:missing', first)).startswith('ERR:AttributeError:')
    d = op('dict')
    op('itemset', d, first, c('integer','42'))
    assert probe('index', d, first) == 'OK:I42;'
    root = op('frame')
    op('put:uuid_map', root, d)
    assert op('flag', op('collect_quiescent', root)) == '1'
    assert probe('index', d, first) == 'OK:I42;'
    assert probe('attr:version', first) == 'OK:I4;'


def test_native_bend_when_available(tmp_path):
    bend = shutil.which('bend')
    if not bend or os.name != 'posix': pytest.skip('POSIX Bend toolchain required')
    source = tmp_path/'uuid_fixture.py'
    source.write_text(SOURCE, encoding='utf8')
    cases = [('validate', [])]
    expected = oracle(source, '', cases, tmp_path, 30)
    code = Compiler(SOURCE, 'uuid_fixture.py').compile(cases=cases)
    binary, _, _ = unpack_native(compile_native(code, bend, False, 300))
    exe = tmp_path/'program.bin'
    exe.write_bytes(binary)
    exe.chmod(0o700)
    proc = subprocess.run([str(exe)], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0 and not proc.stderr
    assert proc.stdout.splitlines() == expected
