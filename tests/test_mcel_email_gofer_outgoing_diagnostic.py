from types import SimpleNamespace
import json
import pytest
from tools import mcel_email_gofer_outgoing_diagnostic as d

class Client:
    def __init__(self, rows, detail=None):self.rows=rows;self.detail=detail;self.paths=[]
    def obj(self,path):
        self.paths.append(path)
        if path.endswith('/active'):return self.rows
        return self.detail


def test_exact_job_and_detail_redaction():
    subject='MCEL functional '+ 'a'*24
    rows={'sends':[{'id':'job-1','account_id':'a','subject':subject,'status':'failed','last_error':'jmap: upload HTTP 404 bearer abc123 user@private.test','attempt_count':1}, {'id':'job-2','account_id':'b','subject':subject,'status':'sent'}, {'id':'job-3','account_id':'a','subject':'private subject','status':'pending'}]}
    c=Client(rows,{'send':{'id':'job-1','account_id':'a','status':'failed','last_error':'Email/import unknownMethod'}})
    result,ids,candidates=d.probe_queue(c,'a',subject)
    assert ids==['job-1'] and result['exact_account_subject_matches']==1 and result['sender_active']==2
    assert result['exact_jobs'][0]['error_categories']==['HTTP_404','UPLOAD']
    assert result['exact_jobs'][0]['detail']['error_categories']==['IMPORT','PROTOCOL']
    assert c.paths==['/api/outgoing-sends/active','/api/outgoing-sends/job-1']
    for private in ('job-1','abc123','user@private.test',subject,'private subject'):assert private not in json.dumps(result)


def test_unrelated_jobs_never_attributed():
    result,ids,candidates=d.probe_queue(Client([{'id':'one','account_id':'a','status':'failed'},{'id':'two','account_id':'b','subject':'target','status':'failed'}]),'a','target')
    assert ids==[] and result['exact_account_subject_matches']==0 and result['sender_active']==1
    assert result['sender_rows_with_subject']==0
    assert candidates==['one'] and len(result['failed_sender_candidates'])==1


def test_wrong_detail_binding_refused():
    result,_,_=d.probe_queue(Client([{'id':'one','account_id':'a','subject':'target'}],{'id':'different','status':'sent'}),'a','target')
    assert result['exact_jobs'][0]['detail_error']=='OUTGOING_DETAIL_BINDING_MISMATCH'
    assert 'detail' not in result['exact_jobs'][0]


@pytest.mark.parametrize('bad',[{},None,{'sends':[1]},{'sends':[],'items':[]}])
def test_unknown_contract_is_not_empty(bad):
    with pytest.raises(ValueError):d.active_rows(bad)


def test_operations_are_account_wide():
    c=Client(None,{'operations':[{'account_id':'a','type':'sent_copy','state':'sent_copy_failed','last_error':'timeout'}, {'account_id':'b','state':'failed'}]})
    result=d.operations(c,'a');assert result['sender_operations']==1 and result['sent_copy_operations']==1
    assert result['sender_error_categories']=={'TRANSPORT':1}


def test_logs_only_allowlisted_categories(monkeypatch):
    monkeypatch.setattr(d.g,'container_name',lambda _: 'gofer')
    monkeypatch.setattr(d.subprocess,'run',lambda *a,**k:SimpleNamespace(returncode=0,stdout='outgoing-send: retry job-1 upload HTTP 404 token secret\noutgoing-send: retry job-12 HTTP 401\njmap sync failed timeout\n',stderr=''))
    result=d.log_summary({},['job-1']);assert result['exact_job_error_lines']==1
    assert result['exact_job_categories']=={'HTTP_404':1,'UPLOAD':1}
    assert result['related_error_lines']==3 and 'secret' not in json.dumps(result)


def test_invalid_id_not_queried():
    c=Client([{'id':'../../secret','account_id':'a','subject':'target'}]);r,ids,_=d.probe_queue(c,'a','target')
    assert ids==[] and len(c.paths)==1 and r['exact_account_subject_matches']==1


def test_failed_candidate_detail_and_optional_native_errors(capsys):
    c=Client([{'id':'failed-a','account_id':'a','status':'failed','last_error':'send failed'},
              {'id':'failed-b','account_id':'b','status':'failed'}],
             {'send':{'id':'failed-a','account_id':'a','last_error':'unexpected status: private@example.test'}})
    report,exact,candidates=d.probe_queue(c,'a','target',show_native_errors=True)
    assert exact==[] and candidates==['failed-a']
    assert c.paths==['/api/outgoing-sends/active','/api/outgoing-sends/failed-a']
    assert 'private@example.test' in capsys.readouterr().out
    assert 'private@example.test' not in json.dumps(report)
    assert 'failed-a' not in json.dumps(report)
    d.probe_queue(c,'a','target')
    assert capsys.readouterr().out==''


def test_candidate_logs_correlate_without_exact_claim(monkeypatch,capsys):
    monkeypatch.setattr(d.g,'container_name',lambda _: 'gofer')
    monkeypatch.setattr(d.subprocess,'run',lambda *a,**k:SimpleNamespace(returncode=0,stdout='failed job-1 upload HTTP 404\nfailed job-12 private\n',stderr=''))
    result=d.log_summary({},[],['job-1'],show_native_errors=True)
    assert result['candidate_job_error_lines']==1 and result['exact_job_error_lines']==0
    assert 'job-12' not in capsys.readouterr().out
    assert result['candidate_job_categories']=={'HTTP_404':1,'UPLOAD':1}


def test_attachment_run_routes_subject_and_draft_scan(tmp_path,monkeypatch):
    tag='a'*24
    path=tmp_path/'runtime'/'reports'/'mcel_email_gofer_functional'/tag/'report.json';path.parent.mkdir(parents=True)
    path.write_text(json.dumps({'schema':'mcel.email.gofer-functional.v1','run_id':tag,'suite':'attachments','mutations':{'attachments':'UI_ACKNOWLEDGED'}}))
    subject='MCEL attachment '+tag
    client=Client([{'id':'attachment-job','account_id':'a','subject':subject,'state':'failed','last_error':'Blob/upload refused'}],{'id':'attachment-job','account_id':'a','state':'failed'})
    client.sending_accounts=lambda:[]
    monkeypatch.setattr(d.g,'state',lambda root: ({},{}))
    monkeypatch.setattr(d,'require_blob_image',lambda record:None)
    monkeypatch.setattr(d.g,'authenticated',lambda *args:client)
    monkeypatch.setattr(d.migration,'load',lambda path:{})
    monkeypatch.setattr(d.migration,'journal_path',lambda root:root/'unused.json')
    monkeypatch.setattr(d,'migrated_pair',lambda *args:[('a','a@example.test',{}),('b','b@example.test',{})])
    def local(*args,subject):
        assert subject=='MCEL attachment '+tag
        return {}
    monkeypatch.setattr(d,'local_scan',local)
    monkeypatch.setattr(d,'operations',lambda *args:{})
    monkeypatch.setattr(d,'log_summary',lambda *args,**kw:{})
    assert d.run(tmp_path,tag)==0
    result=json.loads(path.with_name('outgoing-diagnostic.json').read_text())
    assert result['outgoing-queue']['exact_account_subject_matches']==1
    assert result['outgoing-queue']['exact_jobs'][0]['error_categories']==['UPLOAD']
