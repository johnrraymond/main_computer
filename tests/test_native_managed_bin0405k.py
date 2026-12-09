from tools.native_managed import guest


def test_failed_gate_captures_only_new_exception_metadata(tmp_path,monkeypatch,capsys):
    from types import SimpleNamespace
    monkeypatch.setattr(guest,'OUT',tmp_path)
    monkeypatch.setattr(guest,'REPORT',{'gates':{},'processes':[]})
    p=tmp_path/'hub.stderr';p.write_text('PY3_SERVICE_EXCEPTION old\n')
    proc=SimpleNamespace(name='hub',row={'stderr':p.name})
    marker='PY3_SERVICE_EXCEPTION command=index error_ref=42 class=KeyError argc=2'
    def failed():
        with p.open('a') as f:f.write('unrelated secret\n'+marker+'\n')
        raise RuntimeError('disconnected')
    assert not guest.traced_gate('MSK',failed,[proc])
    row=guest.REPORT['gates']['MSK']
    assert row['status']=='FAIL'
    assert row['native_exception_trace']=={'hub':{'lines':[marker],'truncated':False}}
    out=capsys.readouterr().out
    assert marker in out and 'unrelated secret' not in out and 'EXCEPTION old' not in out
    assert guest.traced_gate('HEALTH',lambda:{'ok':True},[proc])
    assert 'native_exception_trace' not in guest.REPORT['gates']['HEALTH']
