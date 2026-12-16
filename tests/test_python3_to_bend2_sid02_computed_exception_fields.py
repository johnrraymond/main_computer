"""Reviewed computed exception fields: lexical helper, order and subtype."""
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

SOURCE = '''LIMIT = 3
class Failure(RuntimeError):
    def __init__(self, message, *, partial='', thinking=''):
        super().__init__(message)
        self.partial = partial
        self.count = len(partial)
        self.thinking_count = len(thinking)
        self.preview = partial[:LIMIT]
class Child(Failure):
    pass
def run(partial, thinking):
    try:
        raise Child('bad', thinking=thinking, partial=partial)
    except Failure as e:
        return (type(e).__name__, str(e), e.partial, e.count, e.thinking_count, e.preview)
def invalid():
    try:
        raise Child('bad', partial=7)
    except TypeError:
        return True
'''


def test_computed_fields_and_inheritance():
    ns={};exec(SOURCE,ns)
    assert ns['run']('abcdef','xy')==('Child','bad','abcdef',6,2,'abc')
    assert ns['run']('','')==('Child','bad','',0,0,'')
    assert ns['invalid']()
    c=Compiler(SOURCE,'fixture.py');out=c.compile(cases=[('run',['abcdef','xy']),('run',['','']),('invalid',[])])
    assert set(c.module.error_field_helpers)=={'Failure'}
    assert c.label(c.module,'Failure.@error_fields') in out
    assert c.label(c.module,'Child.@error_fields') not in out
    for marker in ('source_error:Child','getg:fixture.LIMIT','"len"','"slice"','"index"','erris:TypeError'):
        assert marker in out,marker


def test_cross_module_lexical_bound_and_cause(tmp_path):
    (tmp_path/'errors.py').write_text(SOURCE.split('def run(')[0],encoding='utf8')
    source='''from errors import Child, Failure
LIMIT = 1
def run():
    try:
        raise ValueError('original')
    except ValueError as original:
        try:
            raise Child('bad', partial='abcdef') from original
        except Failure as e:
            return (e.preview, e.count, e.__cause__ is original)
'''
    out=Compiler(source,'entry.py',project_root=tmp_path).compile(cases=[('run',[])])
    assert 'getg:errors.LIMIT' in out and 'source_error_from:Child' in out


def test_guarded_formatted_computed_constructor():
    source=SOURCE.replace('        super().__init__(message)',"        if not message:\n            raise ValueError('empty')\n        super().__init__(f'error: {message}')")
    ns={};exec(source,ns)
    assert ns['run']('abcdef','xy')[1]=='error: bad'
    with pytest.raises(ValueError,match='empty'):ns['Child']('',partial=7)
    c=Compiler(source,'fixture.py');out=c.compile(cases=[('run',['abcdef','xy']),('invalid',[])])
    assert 'error: ' in out and 'empty' in out
    assert set(c.module.error_field_helpers)=={'Failure'} and not c.module.error_validators


@pytest.mark.parametrize('expr',['other(partial)','self.partial[:LIMIT]','len(partial, thinking)','partial[:other()]','partial[0]'])
def test_unsupported_field_effects_rejected(expr):
    with pytest.raises(TranslationError,match='exception field'):
        Compiler(SOURCE.replace('partial[:LIMIT]',expr),'fixture.py').compile(cases=[])


def test_native_existing_operations(native_store):
    c=native_store
    def op(cmd,*args):return c(cmd,','.join(args))
    partial=c('text','abcdef');limit=c('integer','3');none=op('none')
    count=op('len',partial);preview=op('slice',partial,none,limit,none)
    err=op('source_error:Child',c('text','bad'),c('text','count'),count,c('text','preview'),preview)
    obj=op('catch',err)
    assert c('probe',op('attr:count',obj))=='OK:I6;'
    assert c('probe',op('attr:preview',obj))=='OK:S3:abc'
    assert c('probe',op('len',limit)).startswith('ERR:TypeError:')
