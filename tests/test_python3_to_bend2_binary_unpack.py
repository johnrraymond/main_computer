import pytest
from test_python3_to_bend2_service_objects import native_store
from tools.python3_to_bend2.service_binary_unpack_gate import prepare,CASES

@pytest.mark.parametrize('mutable',[False,True])
def test_binary_unpack_exact_count_and_unsigned_values(native_store,mutable):
    c=native_store
    for values in (b'',b'\x00',b'\x00\xff',b'\x80\xfe',b'abc'):
        b=c('bytes',values.hex())
        if mutable:b=c('bytearray_construct',b)
        count=c('integer','2');r=c('unpack',b+','+count)
        if len(values)!=2:assert c('probe',r).startswith('ERR:ValueError:')
        else:
            assert r==b
            for i,v in enumerate(values):assert c('probe',c('index',r+','+c('integer',str(i))))==f'OK:I{v};'
        assert c('unpack',b+','+c('integer',str(len(values))))==b

def test_existing_unpack_contract(native_store):
    c=native_store;one=c('integer','1');two=c('integer','2')
    for kind in ('list','tuple'):
        v=c(kind,one+','+two);assert c('unpack',v+','+two)==v
        assert c('probe',c('unpack',v+','+one)).startswith('ERR:ValueError:')
    assert c('probe',c('unpack',one+','+two)).startswith('ERR:TypeError:')

def test_gate_emits():
    code,expected=prepare();assert len(expected)==len(CASES)==19
    assert 'Service.raw("unpack"' in code
    assert 'OK:T[I0;I255;]' in expected and 'OK:T[B1;I1;B1;I5;]' in expected
