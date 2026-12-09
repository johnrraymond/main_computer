from pathlib import Path
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from test_python3_to_bend2_service_objects import native_store

SOURCE='''from __future__ import annotations
from dataclasses import dataclass, replace

@dataclass(frozen=True)
class Policy:
    a: int = 1
    b: int = 2

class Base:
    def method(self, a, /, b=3, *tail, marker=4, **extra):
        return (a,b,tail,marker,extra)

class Child(Base):
    def method(self, a, /, b=3, *tail, marker=4, **extra):
        return (a,b,tail,marker,extra,True)

def direct(a, /, b=3, *tail, marker=4, **extra):
    return (a,b,tail,marker,extra)

def demo():
    p = Policy(**{'b': 7})
    return (direct(*[2,5,8], **{'a':9,'marker':6}), Child().method(*[2,5,8], **{'a':9,'marker':6}), replace(p, **{'a':5}), tuple([1,*[2,3]]))
'''

def test_source_dispatch(tmp_path):
    code=Compiler(SOURCE,'entry.py',project_root=tmp_path).compile(cases=[('demo',[])])
    for command in ('call_bind','call_pos_extend','call_kw_merge','record_replace_map'):
        assert '"'+command+'"' in code
    ns={};exec(SOURCE,ns)
    a,b,p,tail=ns['demo']()
    assert a==(2,5,(8,),6,{'a':9}) and b==(*a,True) and p.a==5 and p.b==7 and tail==(1,2,3)


def test_native_call_binder(native_store):
    c=native_store
    def call(cmd,*args):return c(cmd,','.join(args))
    text=lambda s:c('text',s)
    num=lambda n:c('integer',str(n))
    def tup(*x):return call('tuple',*x)
    def row(name,mode,default=None):return tup(text(name),text(mode),c('true' if default is not None else 'false'),default or c('none'))
    spec=tup(row('a','P'),row('b','A',num(3)),row('tail','V'),row('marker','K',num(4)),row('extra','D'))
    pos=call('list',num(2));call('call_pos_extend',pos,tup(num(5),num(8)))
    kw=call('dict');call('call_kw_add',kw,text('a'),num(9));call('call_kw_merge',kw,call('dict',text('marker'),num(6)))
    assert c('probe',call('call_bind',pos,kw,spec))=='OK:T[I2;I5;T[I8;]I6;D[S1:aI9;]]'
    assert c('probe',kw)=='OK:D[S1:aI9;S6:markerI6;]'
    assert c('probe',call('call_kw_merge',kw,call('dict',text('a'),num(0)))).startswith('ERR:TypeError:')
    assert c('probe',call('call_kw_merge',call('dict'),call('dict',num(1),num(0)))).startswith('ERR:TypeError:')
    assert c('probe',call('call_bind',call('list'),call('dict'),spec)).startswith('ERR:TypeError:')
    assert c('probe',call('call_bind',call('list',num(2)),call('dict'),spec))=='OK:T[I2;I3;T[]I4;D[]]'
    assert c('probe',call('call_bind',call('list',num(1),num(2)),call('dict',text('b'),num(9)),spec)).startswith('ERR:TypeError:')
    assert c('probe',call('call_bind',call('list',num(1)),call('dict',text('x'),num(9)),tup(row('a','A')))).startswith('ERR:TypeError:')


def test_native_collections_and_bytes(native_store):
    c=native_store
    def call(cmd,*args):return c(cmd,','.join(args))
    text=lambda s:c('text',s)
    num=lambda n:c('integer',str(n))
    raw=call('bytes_fromhex',text('00 ff\t10 0A'))
    assert c('probe',raw)=='OK:Y4:00ff100a'
    assert c('probe',call('bytes_hex',raw))=='OK:S8:00ff100a'
    for s in ('0','a b','gg'):
        assert c('probe',call('bytes_fromhex',text(s))).startswith('ERR:ValueError:')
    assert c('probe',call('splitlines',text('a\r\nb\r\nc\v\n'),c('false')))=='OK:L[S1:aS1:bS1:cS0:]'
    assert c('probe',call('splitlines',text(''),c('true')))=='OK:L[]'
    d=call('dict_fromkeys',call('tuple',text('b'),text('a'),text('b')),num(2))
    assert c('probe',d)=='OK:D[S1:bI2;S1:aI2;]'
    assert c('probe',call('dict_setdefault',d,text('a'),num(9)))=='OK:I2;'
    call('dict_update',d,call('dict',text('a'),num(8)))
    assert c('probe',d)=='OK:D[S1:bI2;S1:aI8;]'
    p=call('record:Policy',text('a'),num(1),text('b'),num(2))
    assert c('probe',call('record_getattr_dynamic',p,text('b')))=='OK:I2;'
    r=call('record_replace_map',call('list',p),call('dict',text('a'),num(7)))
    assert c('probe',call('attr:a',r))=='OK:I7;'
    assert c('probe',call('attr:a',p))=='OK:I1;'


def test_temporal_exclusion_is_explicit_and_source_pinned(tmp_path):
    from tools.python3_to_bend2.service_optional_temporal import PATH
    from tools.python3_to_bend2.syntax import TranslationError
    root=Path(__file__).resolve().parents[1]
    path=tmp_path/PATH
    path.parent.mkdir()
    original=(root/PATH).read_text(encoding='utf-8-sig')
    path.write_text(original,encoding='utf8')
    source='from main_computer.stable_hub_temporal import StableHubTemporalRuntime, TemporalLifecycleUnavailable, temporal_address\ndef main():\n    return None\n'
    rel='main_computer/stable_hub.py'
    (tmp_path/rel).write_text(source,encoding='utf8')
    with pytest.raises(TranslationError,match='asyncio'):
        Compiler(source,rel,project_root=tmp_path).compile(service_entry=True)
    code=Compiler(source,rel,project_root=tmp_path,without_temporal=True).compile(service_entry=True)
    entry=code[code.rindex('def main() -> IO(Unit):'):]
    assert entry.index('temporal_disabled_guard')<entry.index('Service.raw("frame"')
    assert 'Temporal excluded from native deployment profile' in code
    path.write_text(original+'\n# changed\n',encoding='utf8')
    with pytest.raises(TranslationError,match='profile review required'):
        Compiler(source,rel,project_root=tmp_path,without_temporal=True).compile(service_entry=True)


def test_native_temporal_exclusion_refuses_configured_address(native_store,monkeypatch):
    name='MAIN_COMPUTER_STABLE_TEMPORAL_ADDRESS'
    for value in (None,'',' \t\n','temporal.internal:7233','  temporal.internal:7233'):
        if value is None:monkeypatch.delenv(name,raising=False)
        else:monkeypatch.setenv(name,value)
        result=native_store('probe',native_store('temporal_disabled_guard'))
        if value and value.strip():assert result.startswith('ERR:RuntimeError:Temporal configured')
        else:assert result.startswith('OK:N')
