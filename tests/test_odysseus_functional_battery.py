import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
import pytest
from tools import odysseus_functional_battery as b

@pytest.fixture
def api():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_GET(self):
            if self.path=='/denied': self.send_response(403); self.end_headers(); return
            if self.path=='/stream':
                self.send_response(200); self.send_header('Content-Type','text/event-stream'); self.end_headers(); self.wfile.write(b'data: first\n\ndata: second\n\n'); return
            self.send_response(200); self.end_headers(); self.wfile.write(b'{"ok":true}')
        def do_POST(self):
            data=self.rfile.read(int(self.headers['Content-Length'])); self.send_response(200); self.end_headers(); self.wfile.write(data)
    srv=ThreadingHTTPServer(('127.0.0.1',0),Handler); thread=threading.Thread(target=srv.serve_forever,daemon=True); thread.start()
    yield b.API('http://127.0.0.1:'+str(srv.server_port))
    srv.shutdown(); srv.server_close(); thread.join()

def test_http(api):
    assert api.get('/ok')=={'ok':True}
    assert api.post('/echo',{'x':1})=={'x':1}
    assert api.post('/echo',form={'x':'a b'},raw=True)==b'x=a+b'
    assert b'fixture-data' in api.post('/echo',upload=('file','a.txt','text/plain',b'fixture-data'),raw=True)
    api.get('/denied',expected=(403,))
    with pytest.raises(b.Failure): api.get('/denied')
    assert api.get('/stream',stream=True)==['first','second']
    assert api.trace[-1]['first_event_seconds'] is not None
    with pytest.raises(b.Failure): api.get('//other.test')

def test_statuses():
    report={'cases':[]}; persist=[]; runner=b.Battery(SimpleNamespace(trace=[]),None,None,report,lambda:persist.append(1),SimpleNamespace())
    runner.run('chat','pass',lambda:{'checked':True},2)
    def fail(): raise b.Failure('oracle mismatch')
    def blocked(): raise b.Blocked('dependency')
    def deferred(): raise b.Deferred('not implemented')
    runner.run('chat','fail',fail); runner.run('rag','blocked',blocked); runner.run('chat','gap',deferred); runner.run('notes','gap',deferred)
    assert len(persist)==6
    summary=b.summarize(report)
    assert summary['chat']['status']=='DEGRADED'
    assert summary['rag']['status']=='BLOCKED'
    assert summary['notes']['status']=='NOT_TESTED'
    assert len(summary)==len(b.FEATURES)

def test_assistant_oracle():
    data={'messages':[{'role':'user','content':'secret'}]}
    runner=b.Battery(SimpleNamespace(get=lambda p:data),None,None,{},None,None)
    with pytest.raises(b.Failure): runner.assert_assistant('id','secret')
    data['messages'].append({'role':'assistant','content':'secret'})
    runner.assert_assistant('id','secret')

def test_unique_match():
    assert b.find([{'id':1}],'id',1)=={'id':1}
    with pytest.raises(b.Failure): b.find([{'id':1},{'id':1}],'id',1)
    with pytest.raises(b.Failure): b.rows({'missing':[]},'data')

def test_png():
    import struct,zlib
    data=b.png(); assert data[:8]==b'\x89PNG\r\n\x1a\n'; assert struct.unpack('>II',data[16:24])==(3,2)
    cursor=8
    while cursor<len(data):
        size=struct.unpack('>I',data[cursor:cursor+4])[0]; body=data[cursor+4:cursor+8+size]; expected=struct.unpack('>I',data[cursor+8+size:cursor+12+size])[0]
        assert zlib.crc32(body)&0xffffffff==expected; cursor+=12+size
    assert cursor==len(data)

def test_missing_model():
    r=b.Battery(None,None,None,{},None,None)
    with pytest.raises(b.Blocked): r.session(model=True)

def test_invalid_cli():
    with pytest.raises(SystemExit) as e: b.main(['--trials','0'])
    assert e.value.code==2

def test_diagnostic_redaction():
    data=b.diagnostic_value({'status':'running','password':'hidden','nested':{'api_key':'hidden','token':'hidden','message':'Bearer abc123'}})
    assert data=={'status':'running','nested':{'message':'Bearer [redacted]'}}

def test_totp_rfc_vector():
    # RFC 6238 SHA-1 at epoch 59, reduced to six digits.
    assert b.totp_at(b'12345678901234567890',59)=='287082'

def test_focused_execution():
    args=SimpleNamespace(diagnose_failures=True)
    runner=b.Battery(SimpleNamespace(trace=[]),None,None,{},None,args)
    called=[]
    runner.run=lambda feature,name,fn,*args: called.append((feature,name))
    runner.execute()
    assert len(called)==17
    for case in [('research','research-completes'),('skills','eligible-skill-invoke-and-run'),('email','smtp-send-imap-receive'),('reminders','email-notification-delivery'),('rag','ingest-and-retrieve'),('compare','two-pane-execution')]:
        assert case in called
    assert not any(feature in ('documents','calendar','gallery') for feature,name in called)
    assert called.index(('scheduled-agents','unattended-run-completes')) < called.index(('chat','stream-completes'))
    assert called[-1]==('skills','custom-skill-audit-and-run')

def test_integrations_only():
    runner=b.Battery(SimpleNamespace(trace=[]),None,None,{},None,SimpleNamespace(integrations_only=True))
    called=[]
    runner.run=lambda feature,name,fn,*args: called.append((feature,name,fn))
    runner.execute()
    assert ('rag','ingest-and-retrieve') in [(x[0],x[1]) for x in called]
    assert not any(name=='two-pane-execution' for _,name,_ in called)
    assert all(name=='model-workflow' for _,name,_ in called[4:])

def test_stream_completion_no_semantic_grade():
    lines=[json.dumps({'type':'turn_mode','mode':'agent'}),json.dumps({'delta':'An incorrect answer.'}),json.dumps({'type':'metrics','data':{'completion_decision':{'can_complete':True,'status':'unverified'}}}),'[DONE]']
    assert len(b.stream_completion(lines,agent=True))==3
    with pytest.raises(b.Failure): b.stream_completion(lines[:-1],agent=True)
    with pytest.raises(b.Failure): b.stream_completion([json.dumps({'delta':'hello'}),json.dumps({'type':'error','error':'server disconnected'}),'[DONE]'])
    with pytest.raises(b.Blocked): b.stream_completion([json.dumps({'type':'ask_user','data':{'kind':'tool_approval'}}),'[DONE]'],agent=True)
    with pytest.raises(b.Failure): b.stream_completion([json.dumps({'type':'metrics','data':{'completion_decision':{'can_complete':False}}}),'[DONE]'])
    with pytest.raises(b.Failure): b.stream_completion(['[DONE]'])

def test_timeout_distinct_from_failure():
    runner=b.Battery(SimpleNamespace(trace=[]),None,None,{'cases':[]},lambda:None,SimpleNamespace())
    def deadline(): raise b.Deadline('deadline')
    runner.run('chat','timeout',deadline)
    assert runner.report['cases'][0]['status']=='TIMEOUT'
    assert b.summarize(runner.report)['chat']['status']=='TIMEOUT'

def test_compare_uses_same_model_and_two_real_sessions():
    calls=[]
    class API:
        def post(self,path,body=None,**kw):
            calls.append((path,kw))
            if path.endswith('/start'): return {'id':'cmp','session_left':'left','session_right':'right'}
            return {'winner':'tie'}
    runner=b.Battery(API(),None,'installed',{},None,SimpleNamespace())
    runner.fixtures['endpoint']='ep'
    runner.complete_stream=lambda sid,prompt: calls.append((sid,prompt))
    assert runner.compare()['panes_completed']==2
    assert calls[0][1]['form']['model_a']==calls[0][1]['form']['model_b']=='installed'
    assert [c[0] for c in calls]==['/api/compare/start','left','right','/api/compare/cmp/vote']

def test_email_requires_real_delivery_and_imap_read():
    calls=[]
    class API:
        def post(self,path,body=None,**kw):
            calls.append((path,body)); return {'success':True,'queued':False}
        def get(self,path,**kw):
            calls.append((path,None)); return {'emails':[{'uid':'7','subject':'fixture'}]} if '/list' in path else {'body':'fixture message'}
    runner=b.Battery(API(),None,None,{},None,SimpleNamespace())
    runner.fixtures['mail']=('local','battery@localhost'); runner.marker=lambda:'fixture'
    assert runner.email()=={'smtp_delivered':True,'received_uid':'7'}
    assert calls[0][1]['wait_for_delivery'] is True and calls[0][1]['to']=='battery@localhost'
    assert calls[-1][0].startswith('/api/email/read/7?')
    runner.api.post=lambda *args,**kw: {'success':True,'queued':True}
    with pytest.raises(b.Failure): runner.email()

def test_scheduled_agent_observation_is_passive(monkeypatch):
    calls=[]
    class API:
        def get(self,path,**kw):
            calls.append(path)
            if path=='/api/tasks/onboarding': return {'enabled':True}
            if path.startswith('/api/tasks/runs/recent'): return {'runs':[{'task_id':'tid','finished_at':'now','status':'success','result':'Any generated text'}]}
            raise AssertionError(path)
        def post(self,path,body=None,**kw):
            calls.append(path)
            return {'id':'tid','next_run':'later'} if path=='/api/tasks' else {'ok':True}
    runner=b.Battery(API(),None,'installed',{},None,SimpleNamespace(model_timeout=1))
    runner.fixtures.update(endpoint='ep',endpoint_url='http://host')
    assert runner.scheduled_agent()['passive_polling'] is True
    assert '/api/tasks/tid/runs' not in calls
    assert '/api/tasks/runs/recent?limit=50' in calls

def test_rag_retrieval_without_answer_oracle():
    class API:
        trace=[{'http':200}]
        def post(self,path,**kw):
            assert path=='/api/personal/upload'; return {'success':True,'indexed_count':1}
    runner=b.Battery(API(),lambda *args,**kw: json.dumps({'healthy':True,'results':[{'document':'fixture'}]}),None,{},None,SimpleNamespace(model_timeout=1))
    runner.marker=lambda:'fixture'
    assert runner.rag()['backend_retrieval'] is True
    assert 'rag' in runner.fixtures


def test_agent_run_and_tool_execution_are_distinct():
    runner=b.Battery(None,None,None,{},None,SimpleNamespace())
    with pytest.raises(b.Blocked): runner.agent_tool()
    runner.fixtures['agent_run']={'completed':True,'successful_tools':[]}
    with pytest.raises(b.Failure): runner.agent_tool()
    runner.fixtures['agent_run']['successful_tools']=['manage_notes']
    assert runner.agent_tool()=={'successful_tools':['manage_notes']}
