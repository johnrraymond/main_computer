"""Compiler closure regressions; C primitives are not Bend ELF proof."""
import hashlib
import hmac
import json
import random
from pathlib import Path
from tools.python3_to_bend2.service_objects import Compiler
from test_python3_to_bend2_service_objects import native_store


def test_financial_json_option_dispatch(native_store):
    c = native_store
    data = c('jsonloads', c('text', '{"z":2,"a":[1,true,null]}'))
    args = ','.join((data, c('integer','0'), c('true'), c('true')))
    for a in 'au':
        for s in 'sn':
            value = c('probe',c('jsondumps_opts:'+a+s,args))
            expected = json.dumps({'z':2,'a':[1,True,None]},sort_keys=True,separators=(',',':'))
            assert value == f'OK:S{len(expected)}:{expected}'


def test_sentinel_identity_and_source(native_store):
    c = native_store
    a = c('object:builtins.object'); b = c('object:builtins.object')
    assert c('probe',c('is',a+','+a)) == 'OK:B1;'
    for v in (b,c('none'),c('integer','1'),c('true')):
        for args in (a+','+v,v+','+a):
            assert c('probe',c('is',args)) == 'OK:B0;'
    src = '''_MISSING = object()
def f(*, x=_MISSING):
    return x is _MISSING
def main():
    return (f(), f(x=None), f(x=3), f(**{}))
'''
    code = Compiler(src,'entry.py').compile(cases=[('main',[])])
    assert 'putg:entry.__so_sentinel_default_' in code
    assert code.count('getg:entry.__so_sentinel_default_') >= 2


def test_bytes_and_hmac_differential(native_store):
    c = native_store
    def b(data): return c('bytes_fromhex',c('text',data.hex()))
    rng = random.Random(938)
    for n in (0,1,2,8,16,32,53):
        for data in (bytes(n),bytes([255])*n,rng.randbytes(n)):
            for order in ('little','big'):
                for signed in (False,True):
                    actual = c('probe',c('int_from_bytes',','.join((b(data),c('text',order),c('true' if signed else 'false')))))
                    assert actual == f'OK:I{int.from_bytes(data,order,signed=signed)};'
    key = b'\x00\xffkey'; message = b'\x00\x01message\xff'
    assert c('probe',c('crypto:hmac_sha256',b(key)+','+b(message))) == 'OK:S64:'+hmac.new(key,message,hashlib.sha256).hexdigest()


def test_path_differential(native_store,tmp_path,monkeypatch):
    c = native_store
    def p(s): return c('path',c('text',str(s)))
    def s(r): return c('probe',c('str',r))
    def expected(path): return f'OK:S{len(str(path))}:{path}'
    target=tmp_path/'actual';target.mkdir();alias=tmp_path/'alias';alias.symlink_to('actual',target_is_directory=True)
    for path in (alias,alias/'missing',alias/'..'/'missing'):
        assert s(c('path_resolve',p(path)+','+c('false'))) == expected(path.resolve())
    assert s(c('path_resolve',p(alias)+','+c('true'))) == expected(alias.resolve(strict=True))
    assert c('probe',c('path_resolve',p(alias/'missing')+','+c('true'))).startswith('ERR:FileNotFoundError:')
    assert c('probe',c('exists',p(alias))) == 'OK:B1;'
    assert c('probe',c('exists',p(alias/'missing'))) == 'OK:B0;'
    assert c('probe',c('is_absolute',p(alias))) == 'OK:B1;'
    monkeypatch.setenv('HOME',str(tmp_path))
    assert s(c('path_expanduser',p('~/actual'))) == expected(Path('~/actual').expanduser())


def test_lowering_numeric_crypto_path_and_reraise():
    src = '''import hmac, hashlib
from pathlib import Path
def main():
    return (divmod(-9,2),int.from_bytes(b"\\xff", "big",signed=True),hmac.new(b"a", b"b", hashlib.sha256).hexdigest(),str(Path(".").resolve()))
def reraised():
    try:
        raise ValueError("original")
    except ValueError:
        raise
'''
    code = Compiler(src,'entry.py').compile(cases=[('main',[]),('reraised',[])])
    for marker in ('SOInt.binary(3,','SOInt.binary(4,','int_from_bytes','crypto:hmac_sha256','path_resolve','put:__so_active_error_','get:__so_active_error_','del:__so_active_error_'):
        assert marker in code, marker


def test_keyboard_interrupt_type_not_exception(native_store):
    c = native_store
    err = c('error:KeyboardInterrupt', c('text', 'stop'))
    for kind, expected in [('KeyboardInterrupt', 'OK:B1;'), ('BaseException', 'OK:B1;'), ('Exception', 'OK:B0;'), ('ValueError', 'OK:B0;')]:
        assert c('probe', c('erris:'+kind, err)) == expected
    src = "def run():\n    try:\n        raise KeyboardInterrupt('stop')\n    except Exception:\n        return 1\n    except KeyboardInterrupt:\n        return 2\n"
    code = Compiler(src,'entry.py').compile(cases=[('run',[])])
    assert 'erris:KeyboardInterrupt' in code


def test_generator_quantifier_match_order():
    source = Path(__file__).resolve().parents[1]/'tools/python3_to_bend2/service_generators.bend'
    body = source.read_text().split('def SOGenerator.quant_test(',1)[1].split('\ndef ',1)[0]
    assert body.startswith('yes: Bool,all: Bool,it: String)')
    assert body.splitlines()[1].strip() == 'match yes:'
    assert body.count('match all:') == 2


def test_generator_consumer_ownership_in_emitted_source(tmp_path):
    # A handle token is read for error classification and passed onward.
    # Every such continuation needs a duplicable binder, not a duplicate
    # Python object or a replayed generator advancement.
    import re
    from types import SimpleNamespace
    from tools.python3_to_bend2.b03d_generator_import import generator_import_gate
    row = generator_import_gate(Path.cwd(), tmp_path, SimpleNamespace(source_only=True, timeout=60, wsl=False, bend='bend'))
    assert row['status'] == 'GENERATOR_IMPORT_SOURCE_EMITTED_NOT_VERIFIED'
    assert row['cases'] == 10
    code = (tmp_path/'program.bend').read_text()
    for name in ('collect_end', 'sum_end', 'quant_end'):
        block = re.search(r'^(?:@unsafe )?def SOGenerator\.'+name+r'\(([^\n]+)\n((?:[ \t]+[^\n]*\n)+)',code,re.M)
        assert block, name
        assert '+item: String' in block[1], name
        assert 'Service.is_error(item)' in block[2], name
        assert block[2].count('item)') == 2, name


def test_incremental_only_gate_preserves_failure_status(tmp_path, monkeypatch):
    from tools.python3_to_bend2 import b03_incremental as cli
    monkeypatch.setattr(cli, 'ROOT', tmp_path)
    def forbidden(*args):
        raise AssertionError('unselected gate executed')
    monkeypatch.setattr(cli, 'records_gate', forbidden)
    monkeypatch.setattr(cli, 'compiler_gate', forbidden)
    monkeypatch.setattr(cli, 'generator_import_gate', lambda *args: {'status':'GENERATOR_IMPORT_NATIVE_DIFFERENTIAL_PASS'})
    assert cli.main(['--only','generator_import']) == 0
    monkeypatch.setattr(cli, 'generator_import_gate', lambda *args: {'status':'ERROR'})
    assert cli.main(['--only','generator_import']) == 1
    import json
    reports=list(tmp_path.rglob('report.json'))
    assert len(reports)==2
    for report in reports:
        assert list(json.loads(report.read_text())['gates']) == ['generator_import']
