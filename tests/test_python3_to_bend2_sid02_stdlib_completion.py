"""Scoped Mother standard-library additions; source and native differentials."""
from pathlib import PureWindowsPath, PurePosixPath
import re
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

SOURCE='''from pathlib import PureWindowsPath
import re
VALUES=frozenset({1,2})
PATTERN=re.compile('[0-9]+')
def run(s):
    a=frozenset([2,1,2])
    return PureWindowsPath(s).is_absolute(),a==VALUES,hash(a)==hash(VALUES),isinstance(a,(set,frozenset)),PATTERN.sub('X',s)
'''

def test_source_emission():
    code=Compiler(SOURCE,'fixture.py').compile(cases=[('run',['C:/123'])])
    for marker in ('windows_path_is_absolute','frozenset_from','regex_sub_compiled','isinstance_any:set,frozenset'):
        assert marker in code


def test_path_parts_and_relative_source():
    code=Compiler('from pathlib import Path\ndef run(x,y):\n    p=Path(x).relative_to(Path(y))\n    return p.parts\n','fixture.py').compile(cases=[('run',['/a/b','/a'])])
    assert 'path_relative_to' in code and 'attr:parts' in code


def test_unsupported_path_object_refused():
    with pytest.raises(TranslationError):
        Compiler('from pathlib import PureWindowsPath\ndef f(x):\n    return PureWindowsPath(x)\n','fixture.py').compile(cases=[('f',['C:/'])])


def test_native_stdlib(native_store):
    c=native_store
    def op(name,*args):return c(name,','.join(args))
    def probe(name,*args):return c('probe',op(name,*args))
    for value in ('','C:/','c:relative','C:\\folder','/foo','\\foo','//host/share','//host/share/file','relative','C:','x/y'):
        assert probe('windows_path_is_absolute',c('text',value))==('OK:B1;' if PureWindowsPath(value).is_absolute() else 'OK:B0;'),value
    assert probe('windows_path_is_absolute',c('text','//?/C:/')).startswith('ERR:ValueError:')
    def path(s):return op('path',c('text',s))
    for a,b in (('/a/b/c','/a'),('/a','/'),('/a','/a'),('foo/bar','foo'),('foo','.'),('a/../b','a'),('//host/share','//'),('..','.')):
        expected=str(PurePosixPath(a).relative_to(b))
        assert probe('path_relative_to',path(a),path(b))==f'OK:P{len(expected)}:{expected}'
    for a,b in (('/ab/c','/a'),('/a','a'),('//a','/'),('/a','/a/b')):
        assert probe('path_relative_to',path(a),path(b)).startswith('ERR:ValueError:')
    for value in ('.','/','//','a/../b','/a/b','//a/b','a//b/.'):
        expected='OK:T['+''.join(f'S{len(part)}:{part}' for part in PurePosixPath(value).parts)+']'
        assert probe('attr:parts',path(value))==expected
    one=c('integer','1');two=c('integer','2')
    a=op('frozenset_from',op('list',one,two,one));b=op('frozenset_from',op('list',two,one))
    assert probe('len',a)=='OK:I2;'
    assert probe('eq',a,b)=='OK:B1;'
    assert probe('eq',a,op('set',two,one))=='OK:B1;'
    assert probe('isinstance:frozenset',a)=='OK:B1;'
    assert probe('isinstance:set',a)=='OK:B0;'
    assert probe('eq',op('hash',a),op('hash',b))=='OK:B1;'
    assert probe('hash',a)==f'OK:I{hash(frozenset({1,2}))};'
    assert probe('index',op('dict',a,two),b)=='OK:I2;'
    assert probe('in',one,a)=='OK:B1;'
    assert probe('list_from',a)=='OK:L[I1;I2;]'
    assert op('frozenset_from',a)==a
    assert probe('itemset',a,one,two).startswith('ERR:TypeError:')
    assert probe('frozenset_from',op('list',op('list',one))).startswith('ERR:TypeError:')
    root=op('frame');op('put:a',root,a);assert c('flag',op('collect_quiescent',root))=='1'
    assert probe('len',op('get:a',root))=='OK:I2;'
    for pattern,repl,text in [('[0-9]+','X','a12 b345'),('ab','!','abab'),('ab','', 'abab'),('abc','X','no match'),('a{2,3}','z','aaaaa')]:
        expected=re.compile(pattern).sub(repl,text)
        assert probe('regex_sub_compiled',op('regex_compile',c('text',pattern)),c('text',repl),c('text',text))==f'OK:S{len(expected)}:{expected}'
    for pattern in ('a*','a+b+','^a'):
        assert probe('regex_sub_compiled',op('regex_compile',c('text',pattern)),c('text','X'),c('text','aaa')).startswith('ERR:ValueError:')
