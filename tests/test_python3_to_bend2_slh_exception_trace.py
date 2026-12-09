"""Native exception metadata is distinct from failed primitive dispatch."""
from test_python3_to_bend2_service_objects import native_store


def test_native_exception_trace(native_store, monkeypatch, capfd):
    c=native_store
    secret='never-print-wallet-secret'
    msg=c('text',secret)
    monkeypatch.setenv('PY3_SERVICE_EXCEPTION_TRACE','1')
    c('text','never-print-signed-payload')
    err=c('error:ValueError',msg)
    assert c('probe',err)=='ERR:ValueError:'+secret
    assert c('probe',c('erris:ValueError',err))=='OK:B1;'
    log=capfd.readouterr().err
    assert log.count('PY3_SERVICE_EXCEPTION command=')==1
    assert f'command=error:ValueError error_ref={err[1:]} class=ValueError argc=1' in log
    assert 'PY3_SERVICE_EXCEPTION_CONTEXT ' in log
    assert secret not in log and 'never-print-signed-payload' not in log
    assert 'PY3_SERVICE_PRIMITIVE_FAILURE ' not in log
    # A native-produced error, rather than an explicit source raise.
    d=c('dict');k=c('text','secret-key')
    err2=c('index',d+','+k)
    assert c('probe',err2).startswith('ERR:KeyError:')
    log=capfd.readouterr().err
    assert 'command=index ' in log and 'class=KeyError' in log
    assert 'secret-key' not in log
    monkeypatch.delenv('PY3_SERVICE_EXCEPTION_TRACE')
    c('error:RuntimeError',msg)
    assert not capfd.readouterr().err

    # The process-wide budget prevents unbounded diagnostics even when
    # an isolated probe exercises many ordinary exceptions.
    monkeypatch.setenv('PY3_SERVICE_EXCEPTION_TRACE','1')
    for _ in range(260):
        c('error:RuntimeError',msg)
    log=capfd.readouterr().err
    assert log.count('PY3_SERVICE_EXCEPTION command=')==254
    assert log.count('PY3_SERVICE_EXCEPTION_TRACE_LIMIT reached=256')==1
    assert secret not in log
