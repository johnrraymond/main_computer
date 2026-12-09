"""Compiler root propagation and real arena reclamation at computation boundaries."""
import pytest
from test_python3_to_bend2_service_objects import native_store
from tools.python3_to_bend2.service_continuation_gc import instrument
from tools.python3_to_bend2.service_objects import Compiler


def test_for_while_checkpoint_and_nested_roots():
    source = '''def compute(n):
    acc = 0
    for i in range(n):
        j = 0
        while j < 3:
            acc += i + j
            j += 1
    return acc

def caller():
    return [7, 8], compute(90000)
'''
    raw = Compiler(source, 'probe.py', share_helpers=False).compile(cases=[('caller', [])])
    code = instrument(raw)
    assert 'Service.gc_checkpoint(frame ++ "," ++ it)' in code
    assert 'Service.gc_checkpoint(frame)' in code
    assert code.count('Service.raw("gc_pin",') == code.count('Service.raw("gc_unpin",') > 0
    assert 'Service.raw("gc_needed","")' in code
    assert code.count('Chan.try_recv(') == 1
    assert 'Chan.close(Unit,pause)' in code


def test_pressure_checkpoints_reclaim_and_preserve_iterator_caller_and_aliases(native_store):
    c = native_store
    def v(cmd, *args): return c(cmd, ','.join(args))
    root = c('frame'); assert c('gc_enable', root) == '1'
    frame = v('frame', root)
    caller = c('text', 'caller'); scope = v('gc_pin', caller)
    zero = c('integer', '0'); child = v('list', zero)
    repeated = v('mul', v('list', child), c('integer', '25'))
    v('put:state', frame, repeated)
    it = v('iter', repeated)
    assert c('gc_needed') == '1'
    thread = v('thread:worker', root); v('thread_begin', thread)
    collections = 0
    for i in range(100000):
        # Model each iteration's safe boundary with all live handles.
        if c('gc_needed') == 'n':
            main = v('gc_park', root)
            assert c('gc_resume', main) == 'n'
            assert c('gc_needed') == 'n'
            worker = v('gc_park', frame, it)
            assert c('gc_resume', worker) == c('gc_resume', main) == '1'
            assert c('probe', caller) == 'OK:S6:caller'
            assert v('index', repeated, zero) == child
            collections += 1
        c('integer', str(i))
    assert collections > 10
    assert c('next', it) == child
    v('thread_done', thread, c('none')); c('gc_unpin', scope)
    for i in range(8500): c('integer', str(i))
    ticket = v('gc_park', root); assert c('gc_resume', ticket) == '1'
    with pytest.raises(AssertionError): c('probe', caller)


def test_checkpoint_probe_is_nonallocating(native_store):
    c = native_store
    root = c('frame'); c('gc_enable', root)
    for _ in range(100000): assert c('gc_needed') == '1'
    assert c('probe', c('integer', '123')) == 'OK:I123;'
