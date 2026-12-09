"""Focused core/numerical/regex compiler checks; no native Bend claim."""
import ast
import math
import re
import struct
from pathlib import Path
import pytest
from tools.python3_to_bend2.service_objects import Compiler, reviewed_regex
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

ROOT=Path(__file__).resolve().parents[1]
FILES=('contract_config','stable_hub','wallet_portfolio','hub_credit_ledger','stable_hub_msk','model_execution_contract','org_credit_transfer','worker_earnings_settlement','pinky_reserve_transfer','stable_hub_topology')

def patterns():
    return sorted({n.args[0].value for module in FILES for n in ast.walk(ast.parse((ROOT/'main_computer'/f'{module}.py').read_text(encoding='utf8'))) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr in ('compile','fullmatch') and n.args and isinstance(n.args[0],ast.Constant) and type(n.args[0].value) is str})

def wire(c):
    def call(cmd,*a):return c(cmd,','.join(a))
    def probe(cmd,*a):return call('probe',call(cmd,*a))
    return call,probe,lambda s:c('text',s),lambda i:c('integer',str(i))

def test_production_regex(native_store):
    call,probe,text,num=wire(native_store)
    patterns_=patterns(); assert len(patterns_)>=12
    # Derive positive witnesses for every reviewed pattern. Boundary and
    # adversarial mutations exercise both strict fullmatch and prefix matching.
    from re import _parser,_constants as K
    def witness(pattern):
        out=''
        for op,a in _parser.parse(pattern,0):
            if op==K.AT:continue
            def atom(op,a):
                if op==K.LITERAL:return chr(a)
                if op==K.IN:
                    k,v=a[0];return chr(v[0] if k==K.RANGE else v)
                raise AssertionError((op,a))
            if op==K.MAX_REPEAT:
                lo,hi,body=a;out+=''.join(atom(k,v) for k,v in body)*max(lo,1)
            else:out+=atom(op,a)
        return out
    for pattern in patterns_:
        assert reviewed_regex(pattern),pattern
        regex=re.compile(pattern);r=call('regex_compile',text(pattern));w=witness(pattern)
        assert regex.fullmatch(w),(pattern,w)
        inputs={w,'',w+'\n','\n'+w,w+'!',w[:-1],w+'0','!'+w,w.upper(),w.lower(),w*2,'0'*77,'a'*129,'0x'+'a'*130}
        for value in inputs:
            for method in ('match','fullmatch'):
                match=getattr(regex,method)(value)
                got=call('regex_'+method+'_compiled',r,text(value))
                assert probe('truth',got)==('OK:B1;' if match else 'OK:B0;'),(pattern,method,value)
                assert probe('isnone',got)==('OK:B0;' if match else 'OK:B1;')
                if match:assert probe('regex_group',got,num(0))==f'OK:S{len(match[0])}:{match[0]}'
                if method=='fullmatch':assert probe('truth',call('regex_fullmatch',text(pattern),text(value)))==('OK:B1;' if match else 'OK:B0;')
    for p in ('(?=a)a','(a)','a|b',r'\d+', '[a-z]{2,1}'):
        assert not reviewed_regex(p)
        assert probe('regex_compile',text(p)).startswith('ERR:ValueError:')

def test_numeric_exact(native_store):
    call,probe,text,num=wire(native_store)
    for n in [0,1,-1,255,-255,2**64-1,2**256-1,-2**256,10**127]:
        h=hex(n);assert probe('int_hex',num(n))==f'OK:S{len(h)}:{h}'
        for w in (1,16,64,128,999):
            h=format(n,f'0{w}x');assert probe('format_hex_width',num(n),num(w))==f'OK:S{len(h)}:{h}'
    floats=[0.,-0.,0.05,-0.05,1.25,1.35,2.675,0.15,-1.25,1e-308,1.2345678901234567,1e308,math.nextafter(.05,0),math.nextafter(.05,1)]
    for f in floats:
        r=native_store('float_bits',struct.pack('>d',f).hex())
        for d in range(16):
            exp=struct.pack('>d',round(f,d)).hex()
            assert probe('round_digits',r,num(d))=='OK:F'+exp+';',(f,d)
    for value in ('','abc','a0'):
        for width in (-2,0,1,64):
            for fill in (' ','0','-'):
                for method in ('ljust','rjust'):
                    out=getattr(value,method)(width,fill)
                    assert probe('str_'+method,text(value),num(width),text(fill))==f'OK:S{len(out)}:{out}'

def test_collection_and_type_operations(native_store):
    call,probe,text,num=wire(native_store)
    one,two,three=map(num,(1,2,3));a,b=text('a'),text('b')
    d=call('dict',a,one);kw=call('dict',a,two,b,three)
    assert probe('dict_construct_packed',call('list',d),kw)=='OK:D[S1:aI2;S1:bI3;]'
    assert probe('dict_update',d,kw)=='OK:N;'
    assert call('probe',d)=='OK:D[S1:aI2;S1:bI3;]'
    l=call('list',one,two);assert probe('list_extend',l,l)=='OK:N;';assert call('probe',l)=='OK:L[I1;I2;I1;I2;]'
    x=call('set',one,two);z=call('set_intersection',x,call('list',two,three));assert probe('in',two,z)=='OK:B1;';assert probe('len',z)=='OK:I1;'
    assert probe('isinstance:Mapping',d)=='OK:B1;';assert probe('isinstance:Sequence',l)=='OK:B1;'
    assert probe('isinstance_any:str,int',one)=='OK:B1;';assert probe('isinstance_any:str,int',d)=='OK:B0;'
    e=call('catch',call('error:MyError',text('bad')));assert probe('exception_is:MyError,Other',e)=='OK:B1;'

from tools.python3_to_bend2.b03ijk_capabilities import PROBE, CASES

def test_source_emission():
    code=Compiler(PROBE,'ijk.py').compile(cases=CASES)
    for cmd in ('regex_compile','regex_fullmatch','regex_match_compiled','regex_group','int_hex','format_hex_width','round_digits','str_rjust','str_ljust','dict_construct_packed','dict_update','list_extend','set_intersection','exception_is:MyError','isinstance_any:','erris:AttributeError'):
        assert cmd in code,cmd

@pytest.mark.parametrize('s',['import re\nP=re.compile(r"(?=a)a")\ndef f():return 1','def f():return round(1.2,-1)'])
def test_unreviewed_source_refused(s):
    with pytest.raises(TranslationError):Compiler(s,'bad.py').compile(cases=[('f',[])])
