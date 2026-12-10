import json
import sys
import pytest
from test_python3_to_bend2_service_objects import native_store
from tools.python3_to_bend2.service_http_restart_gate import run_gate


def test_native_join_utf8_document(native_store):
    c=native_store
    for value in ('ascii','é','π','😀','a\0b','\n\t','xé😀'):
        for ensure_ascii in (True,False):
            doc=json.dumps({'worker':value},ensure_ascii=ensure_ascii).encode()
            parts=c('list',','.join(c('bytes',bytes([b]).hex()) for b in doc))
            joined=c('bytes_join',c('bytes')+','+parts)
            assert c('probe',joined)==f'OK:Y{len(doc)}:{doc.hex()}'
            parsed=c('jsonloads',c('decode',joined));v=c('index',parsed+','+c('text','worker'))
            raw=value.encode();assert c('probe',c('encode',v))==f'OK:Y{len(raw)}:{raw.hex()}'
            assert c('probe',c('len',v))==f'OK:I{len(value)};'
    for bad in (b'{}\0{}',b'{"x":"a\0b"}',b'{"x":"\\u00xx"}'):
        v=c('jsonloads',c('decode',c('bytes',bad.hex())))
        assert c('probe',v).startswith('ERR:JSONDecodeError:')
    doc='{"é":1,"\\u00e9":2}'.encode()
    parsed=c('jsonloads',c('decode',c('bytes',doc.hex())))
    key=c('text_hex','c3a9');assert c('probe',c('index',parsed+','+key))=='OK:I2;'

@pytest.mark.skipif(not sys.platform.startswith('linux'),reason='Linux kernel TCP TIME_WAIT gate')
def test_native_linked_http_rebind(tmp_path):
    r=run_gate(tmp_path);assert r['status']=='NATIVE_HTTP_LISTENER_RESTART_PASS',r
