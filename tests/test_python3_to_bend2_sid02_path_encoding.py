"""Default Path text reads in the consolidated bounded native service domain."""
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from test_python3_to_bend2_service_objects import native_store


def test_source():
    source = '''from pathlib import Path
def read(path):
    p = Path(path)
    return [p.read_text(), p.read_text(None), p.read_text(encoding=None), p.read_text(encoding='ascii'), p.read_text(encoding='utf-8-sig')]
'''
    code = Compiler(source, 'fixture.py').compile(cases=[])
    assert 'read_text' in code


def test_native_default_and_explicit_encoding(native_store, tmp_path):
    c = native_store
    def path(p): return c('path', c('text', str(p)))
    def read(p, enc): return c('probe', c('read_text', ','.join((path(p), enc))))
    none = c('none')
    encs = [none, *(c('text', name) for name in ('ascii', 'utf-8', 'utf-8-sig'))]
    p = tmp_path / 'text.txt'
    for raw in (b'', b'abc', b'abc\r\ndef\rghi\n'):
        p.write_bytes(raw)
        expected = p.read_text(encoding='ascii')
        for enc in encs:
            assert read(p, enc) == f'OK:S{len(expected)}:{expected}'
    p.write_bytes(b'\xef\xbb\xbfabc\r\n')
    assert read(p, encs[-1]) == 'OK:S4:abc\n'
    for raw in (b'\xef\xbb\xbfabc', b'bad\x00suffix', b'\xff', b'\xc3\xa9'):
        p.write_bytes(raw)
        for enc in encs[:3]:
            # Existing out-of-domain read fails at the native ABI, not via
            # an exception record; the native_store fixture asserts on failure.
            with pytest.raises(AssertionError, match='read_text'):
                read(p, enc)
    p.unlink()
    for enc in encs:
        assert read(p, enc).startswith('ERR:FileNotFoundError:')
    assert read(p, c('integer', '3')).startswith('ERR:TypeError:')
