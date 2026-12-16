"""Bounded native source traces, not CPython traceback object emulation."""
import pytest
from tools.python3_to_bend2.service_objects import Compiler, TranslationError
from test_python3_to_bend2_service_objects import native_store

SOURCE = '''import traceback
from traceback import format_exc as diagnostic
def inner():
    raise ValueError('bad')
def outer():
    try:
        inner()
    except ValueError:
        return traceback.format_exc()
def nested():
    try:
        inner()
    except ValueError:
        try:
            raise RuntimeError('nested')
        except RuntimeError:
            note = diagnostic()
        return (note, diagnostic())
'''

def test_source_trace_emission():
    ns={};exec(SOURCE,ns)
    assert 'ValueError: bad' in ns['outer']()
    first, second=ns['nested']()
    assert 'RuntimeError: nested' in first and second.endswith('ValueError: bad\n')
    code=Compiler(SOURCE,'fixture.py').compile(cases=[('outer',[]),('nested',[])])
    for marker in ('trace_at:fixture.py:4 in inner','trace_at:fixture.py:7 in outer','trace_format','__so_active_error_'):
        assert marker in code
    assert 'trace_at:' not in Compiler('def f():\n    return 1\n','plain.py').compile(cases=[('f',[])])

@pytest.mark.parametrize('source',[
    'import traceback\ndef f():\n    return traceback.format_exc()\n',
    'import traceback\ndef f():\n    try:\n        raise ValueError("bad")\n    except ValueError:\n        return traceback.format_exc(limit=1)\n',
    'import traceback\ndef f():\n    return traceback.format_stack()\n',
])
def test_unqualified_traceback_refused(source):
    with pytest.raises(TranslationError):Compiler(source,'fixture.py').compile(cases=[('f',[])])

def test_native_trace_order_identity_and_gc(native_store):
    c=native_store
    root=c('frame');outer=c('frame',root);inner=c('frame',outer)
    err=c('error:ValueError',c('text','bad'))
    assert c('trace_at:fixture.py:4 in inner',err+','+inner)==err
    assert c('trace_at:fixture.py:5 in inner',err+','+inner)==err
    assert c('trace_at:fixture.py:7 in outer',err+','+outer)==err
    c('put:retained',root+','+err)
    assert c('probe',c('collect_quiescent',root))=='OK:B1;'
    formatted=c('probe',c('trace_format',err))
    assert formatted.endswith('  fixture.py:7 in outer\n  fixture.py:4 in inner\nValueError: bad\n')
    assert 'fixture.py:5' not in formatted
    assert c('probe',err)=='ERR:ValueError:bad'
    other=c('error:RuntimeError',c('text','other'))
    assert c('probe',c('trace_format',other)).endswith('RuntimeError: other\n')
    for i in range(70):c('trace_at:recursive.py:1',other+','+c('frame',root))
    text=c('probe',c('trace_format',other))
    assert text.count('recursive.py:1')==64 and '[outer frames omitted]' in text
