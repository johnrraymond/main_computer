"""Independent forward compiler regressions; no production acceptance claim."""
import datetime
from pathlib import PurePosixPath
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

@pytest.mark.parametrize('source, tokens', [
    ('def f():\n try: raise EOFError("end")\n except EOFError: return 1\n', ('error:EOFError','erris:EOFError')),
    ('def f():\n try: raise BrokenPipeError("end")\n except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError): return 1\n', ('error:BrokenPipeError','erris:ConnectionResetError','erris:ConnectionAbortedError')),
    ('def f(x): return type(x) in (int,float)\n', ('type_ref:builtins.int','type_ref:builtins.float','type_of')),
    ('def f(x): return type(x) not in (int,float)\n', ('type_ref:builtins.int','type_of')),
    ('def f(x,w): return f"{x:0{w}d}"\n', ('format_decimal_dynamic_width',)),
    ('def f(x): return (x.lstrip(),x.rstrip(),x.lstrip(".") ,x.isspace())\n', ('lstrip','rstrip','isspace')),
    ('def f(x): return x.decode("latin-1", errors="replace")\n', ('decode_latin1',)),
    ('def f(x): return x.removeprefix("a").removesuffix("b")\n', ('removeprefix','removesuffix')),
    ('from pathlib import Path\ndef f(x): return Path(x).with_suffix(".tmp")\n', ('path_with_suffix',)),
    ('from datetime import datetime\ndef f(x): return datetime.fromisoformat(x).isoformat(timespec="seconds")\n', ('isoformat_seconds',)),
    ('def f(xs): return ["a", *map(str,xs), "b"]\n', ('str',)),
    ('import tempfile\ndef f(x):\n with tempfile.NamedTemporaryFile("w", prefix="x", suffix=".tmp", dir=x, encoding="utf-8", delete=False) as stream: return stream.name\n', ('tempfile_text','file_close')),
])
def test_source_lowering(source,tokens):
    code=Compiler(source,'fixture.py').compile(cases=[])
    for token in tokens: assert token in code


def test_listener_admits_reviewed_tls_but_not_compression():
    source='''from websockets.sync.server import serve
class Fixture:
 def handler(self, ws): pass
 def f(self,ctx):
  with serve(self.handler, "127.0.0.1", 0, ssl=ctx, compression=None) as server: pass
'''
    assert 'ws_listen_tls' in Compiler(source,'fixture.py').compile(cases=[])
    with pytest.raises(TranslationError): Compiler(source.replace('compression=None','compression="deflate"'),'fixture.py').compile(cases=[])


def test_native_differential(native_store):
    c=native_store
    def op(cmd,*args): return c(cmd,','.join(args))
    def val(cmd,*args): return c('probe',op(cmd,*args))
    def text(x): return c('text_hex',x.encode().hex())
    def integer(n):return c('integer',str(n))
    for x in ('','  ','\x1c\x1f','\u2000\xa0','\u3000',' a','\0','é','\n\t'):
        t=text(x)
        assert val('isspace',t)==('OK:B1;' if x.isspace() else 'OK:B0;')
        for cmd in ('lstrip','rstrip'):
            assert val(cmd,t)==c('probe',text(getattr(x,cmd)()))
        for y in ('','a','é','\0','\u3000','  '):
            for cmd in ('removeprefix','removesuffix'):
                assert val(cmd,t,text(y))==c('probe',text(getattr(x,cmd)(y)))
    for data in (b'',b'abc',bytes(range(256)),b'\0\xff'):
        assert val('decode_latin1',c('bytes',data.hex()))==c('probe',text(data.decode('latin-1')))
    for data in (b'',b' a ',b'abc',b'\x1c',b'\0\xff'):
        b=c('bytes',data.hex());ba=op('bytearray_construct',b)
        for ref,original in ((b,data),(ba,bytearray(data))):
            assert val('isspace',ref)==('OK:B1;' if original.isspace() else 'OK:B0;')
            for needle in (b'',b'a',b' ',b'\xff'):
                for cmd in ('removeprefix','removesuffix'):
                    r=op(cmd,ref,c('bytes',needle.hex()));expected=getattr(original,cmd)(needle)
                    assert val('bytes_construct',r)==c('probe',c('bytes',bytes(expected).hex()))
                    if isinstance(original,bytearray):
                        op('append',r,integer(7))
                        assert val('bytes_construct',r)==c('probe',c('bytes',(bytes(expected)+b'\x07').hex()))
    for v in (0,-1,42,-123456789012345678901234567890):
        for w in (0,1,5,25):
            assert val('format_decimal_dynamic_width',integer(v),integer(w))==c('probe',text(f'{v:0{w}d}'))
    for s in ('1969-12-31T23:59:59.999Z','2000-01-01T00:00:00','2026-12-31T23:59:59.123+05:30'):
        assert val('isoformat_seconds',op('datetime_parse',text(s)))==c('probe',text(datetime.datetime.fromisoformat(s).isoformat(timespec='seconds')))
    for p in ('a.tar.gz','/a/b','.hidden','a.','..','a/..','..x','/','.'):
        for suffix in ('','.tmp','.', 'bad','/x'):
            path=op('path',text(p));r=op('path_with_suffix',path,text(suffix))
            try: expected=PurePosixPath(p).with_suffix(suffix)
            except ValueError: assert c('probe',r).startswith('ERR:ValueError'),(p,suffix,c('probe',r))
            else: assert c('probe',r)==c('probe',op('path',text(str(expected)))),(p,suffix)
    f=c('frame');types=op('tuple',op('type_ref:builtins.int',f),op('type_ref:builtins.float',f))
    for x,expected in [(integer(3),True),(c('float_bits','3ff0000000000000'),True),(op('true'),False),(text('3'),False)]:
        assert val('in',op('type_of',f,x),types)==('OK:B1;' if expected else 'OK:B0;')
