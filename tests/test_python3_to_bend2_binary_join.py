import pytest
from test_python3_to_bend2_service_objects import native_store
from tools.python3_to_bend2.service_binary_join_gate import prepare,CASES

@pytest.mark.parametrize('kind',['list','tuple'])
def test_binary_join(native_store,kind):
    c=native_store
    for sep in (b'',b'\x00\xff',b'abc'):
        for values in ([],[b''],[b'\x00\xff',b'',b'\x80']):
            refs=[c('bytes',v.hex()) for v in values]
            if refs:refs[0]=c('bytearray_construct',refs[0])
            out=c('bytes_join',c('bytes',sep.hex())+','+c(kind,','.join(refs)))
            expected=sep.join(values)
            assert c('probe',out)==f'OK:Y{len(expected)}:{expected.hex()}'
    assert c('probe',c('bytes_join',c('bytes','')+','+c(kind,c('integer','1')))).startswith('ERR:TypeError:')

def test_gate_emits_binary_join_not_thread_join():
    code,expected=prepare()
    assert len(expected)==len(CASES)==36
    assert 'Service.raw("bytes_join"' in code
    assert 'Service.raw("duration_deadline"' not in code
    assert 'OK:S1:é' in expected
    assert 'OK:S9:TypeError' in expected
