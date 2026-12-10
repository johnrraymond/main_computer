"""Bounded binary repetition through both ordinary and accelerated dispatch."""
from test_python3_to_bend2_service_objects import native_store
from tools.python3_to_bend2.service_http_flush_gate import prepare


def test_binary_repeat_differential(native_store):
    c = native_store
    def check(ref, expected):
        assert c('probe', c('bytes_construct', ref)) == f'OK:Y{len(expected)}:{expected.hex()}'
    for op in ('mul', 'native_int:mul'):
        for data in (b'', b'x', b'\x00\xff\x80\x01'):
            for mutable in (False, True):
                ref = c('bytes', data.hex())
                if mutable:
                    ref = c('bytearray_construct', ref)
                for count in (-9, -1, 0, 1, 2, 3, 130, True, False):
                    num = c('true' if count else 'false') if isinstance(count, bool) else c('integer', str(count))
                    for args in ((ref, num), (num, ref)):
                        result = c(op, ','.join(args))
                        check(result, data * count)
                        if mutable:
                            assert result != ref
                            assert c('probe', c('append', result + ',' + c('integer', '42'))) == 'OK:N;'
                            check(result, data * count + b'*')
                            check(ref, data)
    ref = c('bytes', '00ff')
    for op in ('mul', 'native_int:mul'):
        for bad in (c('text', '2'), ref, c('none')):
            assert c('probe', c(op, ref + ',' + bad)).startswith('ERR:TypeError:')
        for count in (10**20, -10**20, 2**63-1, 4*1024*1024):
            assert c('probe', c(op, ref + ',' + c('integer', str(count)))).startswith('ERR:OverflowError:')
        check(c(op, c('bytes', '') + ',' + c('integer', '9223372036854775807')), b'')


def test_existing_http_gate_retains_binary_multiplication_and_writer_dispatch():
    code = prepare()
    assert 'SOInt.binary(2,"mul",' in code
    assert 'isclass:http_flush_handler._Py3HTTPWriter' in code
    assert 'http_write_poll' in code
    assert 'is_file_handle' in code
