from pathlib import Path
from types import SimpleNamespace
import pytest
from tools.python3_to_bend2.b03_module_lifecycle import module_gate
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

ROOT=Path(__file__).resolve().parents[1]


def test_module_lifecycle_reference_and_emission(tmp_path):
    r=module_gate(ROOT,tmp_path,SimpleNamespace(source_only=True,timeout=60))
    assert r['status']=='MODULE_LIFECYCLE_ABI_EMITTED_NOT_VERIFIED'
    assert r['parent_before_child_guard']==['pkg.child']
    assert len(r['partial_imports'])==4
    assert r['oracle'][0]=='OK:T[I7;I17;I17;I17;B1;I7;]'
    code=(tmp_path/'program.bend').read_text()
    assert 'init:pkg.child' in code and 'record_mutable:left.State' in code
    assert 'record_asdict' in code and 'source_error:ScopedError' in code


@pytest.mark.parametrize('early',['from left import later\n','import left\nvalue = left.later\n'])
def test_invalid_partial_reads_refused(tmp_path,early):
    (tmp_path/'left.py').write_text('import right\nlater = 4\n')
    (tmp_path/'right.py').write_text(early)
    source='import left\ndef main():\n    return left.later\n'
    with pytest.raises(TranslationError,match='unbound local export|unavailable module attribute'):
        Compiler(source,'entry.py',project_root=tmp_path).compile(entry=True)


def test_native_record_copy_and_mutability(native_store):
    c=native_store
    def call(cmd,*args):return c(cmd,','.join(args))
    text=lambda v:c('text',v)
    number=lambda v:c('integer',str(v))
    values=call('list',number(3));r=call('record_mutable:sample.State',text('entries'),values,text('count'),number(0))
    assert c('probe',call('is_dataclass',r))=='OK:B1;'
    call('attrset:count',r,number(4))
    clone=call('record_replace',r,text('count'),number(6))
    assert c('probe',call('attr:count',clone))=='OK:I6;'
    assert call('attr:entries',clone)==values
    d=call('record_asdict',r);copied=call('index',d,text('entries'))
    assert copied!=values
    call('append',copied,number(8))
    assert c('probe',values)=='OK:L[I3;]'
    assert c('probe',d)=='OK:D[S7:entriesL[I3;I8;]S5:countI4;]'
    assert c('probe',call('record_asdict',number(1))).startswith('ERR:TypeError:')
    assert c('probe',call('is_dataclass',number(1)))=='OK:B0;'


def test_native_exception_fields(native_store):
    c=native_store
    def call(cmd,*args):return c(cmd,','.join(args))
    err=call('source_error:ScopedError',c('text','denied'),c('text','status'),c('integer','429'))
    assert c('probe',err)=='ERR:ScopedError:denied'
    caught=call('catch',err)
    assert c('probe',call('attr:status',caught))=='OK:I429;'
    assert c('probe',call('type_name',caught))=='OK:S11:ScopedError'
    assert c('probe',call('str',caught))=='OK:S6:denied'
    raised=call('source_error_from:OtherError',c('text','next'),c('text','status'),c('integer','400'),caught)
    assert c('probe',raised)=='ERR:OtherError:next'
    assert c('probe',call('attr:status',call('catch',raised)))=='OK:I400;'
