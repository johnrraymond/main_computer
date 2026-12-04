"""Direct C-runtime and compiler-emission checks, separate from native Bend."""
import hashlib
import os
import re
from tools.python3_to_bend2.b03lmn_capabilities import PROBE, CASES
from tools.python3_to_bend2.service_objects import Compiler
from test_python3_to_bend2_service_objects import native_store
from test_python3_to_bend2_b03ijk import wire

def test_binary_crypto_filesystem(native_store,tmp_path):
    call,probe,text,num=wire(native_store)
    def assert_bytes(ref,value):
        assert call('probe',call('bytes_construct',ref))==f'OK:Y{len(value)}:{value.hex()}'
    a=call('bytearray_construct');b=bytearray()
    values={i:num(i) for i in range(256)}
    for i in range(8193):
        v=i%256;assert call('probe',call('append',a,values[v]))=='OK:N;';b.append(v)
    assert_bytes(a,b)
    copy=call('bytearray_construct',a)
    assert probe('itemset',a,num(-1),num(99))=='OK:N;';b[-1]=99
    assert_bytes(copy,bytes(i%256 for i in range(8193)))
    assert probe('list_extend',a,a)=='OK:N;';b.extend(b)
    assert_bytes(a,b)
    rhs=call('bytes_construct',call('list',num(0),num(255)))
    assert probe('bytearray_slice_set',a,num(1),num(7),rhs)=='OK:N;';b[1:7]=b'\x00\xff'
    assert_bytes(a,b)
    assert probe('append',a,num(256)).startswith('ERR:ValueError:')
    it=call('iter',rhs)
    assert call('probe',call('next',it))=='OK:I0;'
    assert call('probe',call('next',it))=='OK:I255;'
    assert call('next',it)=='n'
    for x,y,m in [(2,0,1),(2,-1,7),(-2,3,7),(2**256-1,5,2**256-189),(3,-1,11),(2,-1,4),(0,0,17),(-2,-3,13)]:
        got=probe('pow_mod_positive',num(x),num(y),num(m))
        try:expected=pow(x,y,m)
        except ValueError:assert got.startswith('ERR:ValueError:')
        else:assert got==f'OK:I{expected};',(x,y,m,got)
    assert_bytes(call('crypto:sha1_bytes',rhs),hashlib.sha1(b'\x00\xff').digest())
    assert probe('secret_compare_digest',rhs,rhs)=='OK:B1;'
    assert probe('secret_compare_digest',text('abc'),text('abd'))=='OK:B0;'
    assert re.fullmatch('OK:S64:[0-9a-f]{64}',probe('secret_token_hex',num(32)))
    assert probe('os_getpid')==f'OK:I{os.getpid()};'
    for s in ('','123','a1','-1','12\n'):
        assert probe('isdecimal',text(s))==f'OK:B{int(s.isdecimal())};'
    d=tmp_path/'slot'/'runtime'/'library';d.mkdir(parents=True)
    (tmp_path/'other').mkdir()
    path=call('path',text(str(tmp_path)))
    result=call('path_glob_scoped',path,text('*/runtime/library'))
    assert probe('len',result)=='OK:I1;'
    f=tmp_path/'permissions';f.write_text('test')
    p=call('path',text(str(f)))
    assert probe('os_chmod',p,num(0o640))=='OK:N;'
    assert probe('path_stat_mode',p)==f'OK:I{f.stat().st_mode};'

def test_source_emission():
    code=Compiler(PROBE,'lmn.py').compile(cases=CASES)
    for cmd in ('bytearray_construct','bytearray_slice_set','bytes_construct','crypto:sha1_bytes','pow_mod_positive','secret_compare_digest','secret_token_hex','isdecimal'):
        assert cmd in code,cmd
