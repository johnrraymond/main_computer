"""Restricted service-runtime filesystem, exception, and Unicode regressions."""
import os
import re
from pathlib import Path
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

@pytest.mark.parametrize('source,token',[
 ('import os\ndef f(x): return getattr(os,"O_DIRECTORY",0)', 'os_const:O_DIRECTORY'),
 ('import os\ndef f(x): os.mkdir(x)', 'os_mkdir_one'),
 ('import os\ndef f(x,y): os.link(x,y)', 'os_link'),
 ('from pathlib import Path\ndef f(x): Path(x).rmdir()', 'path_rmdir'),
 ('from pathlib import Path\ndef f(x): return [p.name for p in Path(x).iterdir()]', 'path_iterdir'),
 ('from pathlib import Path\ndef f(x): return {p for p in Path(x).rglob("*")}', 'path_rglob_all'),
 ('import re\ndef f(x): return re.fullmatch(r"[Oo](\\d+)",x)', 'regex_decimal_capture'),
 ('import re\ndef f(x): return re.fullmatch(r"[\\*\\x95\\u2022Xx]{4,}",x)', 'regex_class_run'),
 ('import re\ndef f(x): return re.split(r"[,;\\s]+",x)', 'regex_split_comma_semicolon_space'),
 ('def f(x): return isinstance(x,(bytes,bytearray,memoryview))', 'isinstance_any:bytes,bytearray,memoryview'),
 ('def f(x): return isinstance(x,LookupError)', 'exception_is:LookupError'),
 ('from __future__ import annotations\nfrom dataclasses import dataclass\nfrom typing import Callable\n@dataclass\nclass R:\n    cb: Callable[[int],int] | None = None\n    def run(self,x): return self.cb(x)', 'callback'),
 ('import tempfile\ndef f(x):\n    with tempfile.NamedTemporaryFile(dir=x,prefix="test-",suffix=".txt",mode="w",encoding="ascii",delete=False) as t:\n        t.write("abc")\n        return t.name','tempfile_ascii'),
 ('from pathlib import Path\ndef f(x):\n    with Path(x).open("a",encoding="utf-8",errors="replace",newline="\\n") as t: t.write("ok")','path_open_mode'),
 ('def f(x): return x.encode("utf-8","surrogatepass")','encode'),
])
def test_source(source,token):
    assert token in Compiler(source,'fixture.py').compile(cases=[])

def test_refusals():
    for source in ('def f(x): return memoryview(x)', 'from pathlib import Path\ndef f(x): return Path(x).rglob("*.txt")','import psutil\ndef f(x): psutil.Process(x).terminate()'):
        with pytest.raises(TranslationError):Compiler(source,'fixture.py').compile(cases=[])

def test_native(native_store,tmp_path):
    c=native_store
    def op(cmd,*refs):return c(cmd,','.join(refs))
    def probe(r):return c('probe',r)
    def t(s):return c('text_hex',str(s).encode().hex())
    def i(x):return c('integer',str(x))
    def path(s):return op('path',t(s))
    def v(cmd,*refs):return probe(op(cmd,*refs))
    base=tmp_path/'dir';assert v('os_mkdir_one',path(base))=='OK:N;'
    assert v('os_mkdir_one',path(base)).startswith('ERR:FileExistsError:')
    src=base/'src';src.write_bytes(b'one');dst=base/'dst';assert v('os_link',path(src),path(dst))=='OK:N;'
    assert src.stat().st_ino==dst.stat().st_ino
    assert v('os_link',path(src),path(dst)).startswith('ERR:FileExistsError:')
    assert dst.read_bytes()==b'one'
    child=base/'child';child.mkdir();(child/'inside').touch();(base/'.hidden').touch();(base/'symlink').symlink_to(child,target_is_directory=True)
    for cmd,expected in [('path_iterdir',list(base.iterdir())),('path_rglob_all',list(base.rglob('*')))]:
        iterator=op(cmd,path(base));items=[]
        while (item:=c('next',iterator))!='n':items.append(item)
        actual=op('set',*items)
        want=op('set',*(path(p) for p in expected))
        assert v('eq',actual,want)=='OK:B1;'
    assert v('path_rmdir',path(child)).startswith('ERR:OSError:')
    empty=base/'empty';empty.mkdir();assert v('path_rmdir',path(empty))=='OK:N;' and not empty.exists()
    assert v('path_iterdir',path(empty)).startswith('ERR:FileNotFoundError:')
    for s in ('','o','o12','O١٢','O𝟘','O²','O1\n','O1\x00','o-1','X12'):
        match=re.fullmatch(r'[Oo](\d+)',s);r=op('regex_decimal_capture',t('Oo'),t(s))
        assert v('truth',r)==('OK:B1;' if match else 'OK:B0;')
        if match:assert v('regex_group',r,i(1))==probe(t(match[1]))
    for s in ('','***','****','*\x95•x','xXxX','•'*8,'****\n','***é'):
        r=op('regex_class_run',t('*\x95•Xx'),i(4),t(s))
        assert v('truth',r)==('OK:B1;' if re.fullmatch(r'[\*\x95\u2022Xx]{4,}',s) else 'OK:B0;')
    for s in ('',',','a,,;b',';a\t\u3000b,','\x1c\u200b,\x00','é;\u0085;'):
        assert v('regex_split_comma_semicolon_space',t(s))==probe(op('list',*(t(x) for x in re.split(r'[,;\s]+',s))))
    err=op('source_error_value:Example',t('message'),t('code'),t('E'))
    assert v('exception_is:Example',err)=='OK:B1;'
    assert v('attr:code',err)==probe(t('E'))
    assert v('attrset:code',err,t('changed'))=='OK:N;'
    assert v('attr:code',err)==probe(t('changed'))
    assert v('erris:Example',op('raise_exception_value',err))=='OK:B1;'
    for cls,base_cls in [('IndexError','LookupError'),('OverflowError','ArithmeticError'),('FileNotFoundError','OSError')]:
        assert v('exception_is:'+base_cls,op('catch',op('error:'+cls,t('test'))))=='OK:B1;'
    assert v('exception_is:LookupError',op('catch',op('error:ValueError',t('test'))))=='OK:B0;'
    handle=op('tempfile_ascii',path(base),t('test-'),t('.txt'))
    assert v('file_write',handle,t('é')).startswith('ERR:UnicodeEncodeError:')
    assert v('file_write',handle,t('hello'))=='OK:I5;'
    assert v('file_close',handle)=='OK:N;'
    assert len(list(base.glob('test-*.txt')))==1

def test_source_exception_value():
    source='''from __future__ import annotations
class Failure(Exception):
    def __init__(self, code: str, status: int = 400):
        super().__init__(code)
        self.code, self.status = code, status

def f():
    e = Failure('bad', 503)
    e.detail = 'extra'
    try: raise e
    except Failure as err: return (err.code,err.status,err.detail,isinstance(err,Failure))
'''
    namespace={};exec(source,namespace);assert namespace['f']()==('bad',503,'extra',True)
    code=Compiler(source,'fixture.py').compile(cases=[])
    for token in ('source_error_value:Failure','attrset:detail','raise_exception_value','exception_is:Failure'):
        assert token in code
