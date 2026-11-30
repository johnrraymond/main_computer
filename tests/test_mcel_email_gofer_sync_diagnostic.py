import json
from tools import mcel_email_gofer_sync_diagnostic as d

def test_sync_logs_classify_without_disclosing_raw():
    x=d.summarize_logs('jmap sync account 123: Mailbox/changes forbiddenMethod private@example.test\njmap session 456: context deadline exceeded\nunrelated error',{'sender':'123','recipient':'456'})
    assert x['related_lines']==2
    assert x['categories']['FORBIDDEN_METHOD']==1
    assert x['account_id_text_matches_only']['recipient']['TIMEOUT']==1
    assert 'private@example.test' not in json.dumps(x)

def test_native_opt_in(capsys):
    d.summarize_logs('jmap error secret-text',{},show_native_errors=False)
    assert not capsys.readouterr().out
    d.summarize_logs('jmap error secret-text',{},show_native_errors=True)
    assert 'NATIVE_SYNC_LOG_LOCAL_ONLY' in capsys.readouterr().out

def test_bounded_preview(capsys):
    x=d.summarize_logs('\n'.join(['jmap error']*45),{},show_native_errors=True)
    assert x['related_lines']==45 and x['native_previews']==40

def test_probe_passes_credentials_via_stdin_only(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(d.g,'container_name',lambda _: 'container')
    def fake(args,**kw):
        assert 'private@atomicmail.ai' not in ' '.join(args)
        assert json.loads(kw['input'])=={'slot':'a'*64,'expected':'private@atomicmail.ai','syncOnly':True}
        return SimpleNamespace(returncode=0,stdout='{"Mailbox/get":{"verified":true}}')
    monkeypatch.setattr(d.subprocess,'run',fake)
    assert d.protocol_probe({}, {'slot':'a'*64},'private@atomicmail.ai')['Mailbox/get']['verified']


def test_hydration_summary_is_separate_from_failure_count():
    x=d.summarize_logs('jmap atomic hydration 123: attempted=2 persisted=1 deferred=1\njmap atomic hydration 456: attempted=1 persisted=1 deferred=0\njmap atomic hydration 123: attempted=1 persisted=1 deferred=0',{'sender':'123','recipient':'456'})
    assert x['related_lines']==0
    assert x['hydration_pass_totals']['sender']=={'attempted':3,'persisted':2,'deferred':1}
    assert x['hydration_pass_totals']['recipient']['persisted']==1
