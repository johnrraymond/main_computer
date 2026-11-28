"""Independent operational smoke tests for the certified Odysseus revision. No model-answer grading."""
from __future__ import annotations
import argparse
import collections
import datetime as dt
import hashlib
import base64
import hmac
import io
import zipfile
import http.cookiejar
import json
import os
import re
from pathlib import Path
import secrets
import shlex
import shutil
import statistics
import struct
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zlib

from tools.odysseus_smoke import (Blocked, NoRedirect, clean_env, discover_compose,
                                 require, validate_config, OVERRIDE, REPO, SERVICES)

COMMIT = '9d0d3720f4ca181d87bef94da826d730acc6d483'
OLLAMA = 'http://host.docker.internal:11434'
FEATURES = ('chat','agents','shell','files','memory','skills','mcp','cookbook','research',
            'compare','documents','email','notes','tasks','scheduled-agents','calendar',
            'reminders','gallery','image-editor','uploads','web-search','presets',
            'sessions','themes','security','rag','ollama')

class Failure(Exception): pass
class Deferred(Exception): pass
class Deadline(Exception): pass

def nonempty(value):
    return isinstance(value, str) and bool(value.strip())

def stream_completion(lines, *, agent=False):
    """Protocol evidence, not semantic assessment. Inspect all events, including terminal ones."""
    events=[]
    for line in lines:
        if line == "[DONE]": continue
        try: event=json.loads(line)
        except (ValueError, TypeError): continue
        if isinstance(event,dict): events.append(event)
    for e in events:
        kind=e.get("type")
        decision=e.get("data",{}).get("completion_decision") if isinstance(e.get("data"),dict) else None
        decision=decision if isinstance(decision,dict) else {}
        if kind in ("ask_user", "approval_required") or decision.get("status") == "awaiting_user":
            raise Blocked("agent awaiting user input or authorization")
        if kind in ("error", "fatal_error", "stream_error", "cancelled", "aborted") or e.get("error"):
            raise Failure("stream reported an operational error: "+str(diagnostic_value(e))[:350])
        if decision.get("can_complete") is False:
            raise Failure("agent did not reach completion: "+str(decision.get("status")))
    check(bool(lines) and lines[-1]=="[DONE]", "missing stream completion marker")
    check(any(nonempty(e.get("delta")) or (e.get("type")=="final_response" and nonempty(e.get("content"))) for e in events), "no generated response content")
    if agent: check(any(e.get("type")=="turn_mode" and e.get("mode")=="agent" for e in events), "agent mode not observed")
    return events


def check(condition, message):
    if not condition: raise Failure(message)

def q(value): return urllib.parse.quote(str(value), safe='')

def rows(value, key=None):
    if key is not None:
        check(isinstance(value, dict), 'expected object containing '+key)
        value = value.get(key)
    check(isinstance(value,list), 'expected list')
    return value

def find(items, key, value):
    match = [x for x in items if isinstance(x,dict) and x.get(key)==value]
    check(len(match)==1, 'expected exactly one matching '+key)
    return match[0]

def png(w=3,h=2):
    def chunk(name, data):
        return struct.pack('>I',len(data))+name+data+struct.pack('>I',zlib.crc32(name+data)&0xffffffff)
    pixels=b''.join(b'\0'+bytes([255,0,0,0,255,0,0,0,255])[:3*w] for _ in range(h))
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(pixels))+chunk(b'IEND',b'')

def diagnostic_value(value, depth=0):
    """Bounded diagnostic data from disposable fixtures; omit secret-bearing fields."""
    if depth > 5: return '[truncated]'
    if isinstance(value, dict):
        return {str(k): diagnostic_value(v, depth+1) for k,v in list(value.items())[:30]
                if not re.search(r'password|secret|token|cookie|authorization|api.?key|backup.?code|qr.?code|webhook|credential|uri',str(k),re.I)}
    if isinstance(value, list): return [diagnostic_value(v, depth+1) for v in value[:20]]
    if isinstance(value, str):
        value=re.sub(r'(?i)(bearer\s+)[^\s]+',r'\1[redacted]',value)
        value=re.sub(r'(?i)(https?://)[^/\s@]+:[^/\s@]+@',r'\1[redacted]@',value)
        value=re.sub(r'Battery![0-9a-f]{40}', '[redacted]', value)
        return value[:1200]
    return value


def totp_at(key, epoch):
    digest=hmac.digest(key,struct.pack('>Q',int(epoch)//30),'sha1'); offset=digest[-1]&15
    return f'{(struct.unpack(">I",digest[offset:offset+4])[0]&0x7fffffff)%1000000:06d}'

class API:
    def __init__(self, base, timeout=30):
        self.base=base; self.timeout=timeout; self.jar=http.cookiejar.CookieJar()
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPCookieProcessor(self.jar))
        self.trace=[]
    def call(self, method, path, *, payload=None, form=None, upload=None, expected=(200,), raw=False, timeout=None, stream=False):
        check(path.startswith('/') and not path.startswith('//'), 'nonlocal route refused')
        headers={'Origin':self.base,'Accept':'application/json'}; data=None
        if payload is not None:
            data=json.dumps(payload).encode(); headers['Content-Type']='application/json'
        if form is not None:
            data=urllib.parse.urlencode(form).encode(); headers['Content-Type']='application/x-www-form-urlencoded'
        if upload is not None:
            field,filename,mime,content=upload; boundary=uuid.uuid4().hex
            data=(f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="{filename}"\r\nContent-Type: {mime}\r\n\r\n'.encode()+content+f'\r\n--{boundary}--\r\n'.encode())
            headers['Content-Type']='multipart/form-data; boundary='+boundary
        request=urllib.request.Request(self.base+path,data=data,headers=headers,method=method)
        started=time.monotonic(); code=None; size=0; first=None; diagnostic=None; events=[]
        try:
            try: response=self.opener.open(request,timeout=timeout or self.timeout)
            except urllib.error.HTTPError as exc: response=exc
            with response:
                code=response.status
                if stream and code in expected:
                    check('text/event-stream' in response.headers.get('Content-Type',''), 'not an SSE response')
                    lines=[]
                    while True:
                        if time.monotonic()-started>(timeout or self.timeout): raise Deadline('stream deadline exceeded')
                        line=response.readline(65536)
                        if not line: break
                        size+=len(line)
                        check(size<4_000_000,'response too large')
                        if line.startswith(b'data:'):
                            if first is None: first=round(time.monotonic()-started,3)
                            lines.append(line[5:].strip().decode('utf-8','replace'))
                            try: event=json.loads(lines[-1])
                            except ValueError: event={'event': '[DONE]' if lines[-1]=='[DONE]' else 'non-json'}
                            if len(events)<160 or (isinstance(event,dict) and event.get('type') in ('metrics','error','ask_user','final_response','message_saved')) or lines[-1]=='[DONE]':
                                if len(events)<200: events.append(diagnostic_value(event))
                            if lines[-1]=='[DONE]': break
                    result=lines
                else:
                    result=response.read(4_000_001); size=len(result)
                    check(size<=4_000_000,'response too large')
                    if not raw:
                        try: result=json.loads(result)
                        except ValueError: result=result.decode('utf-8','replace')
            if code not in expected:
                if isinstance(result,dict):
                    diagnostic=diagnostic_value({'detail':result.get('detail'), 'error':result.get('error')}) if not path.startswith('/api/auth/') else {'detail':str(result.get('detail',''))[:200] if result.get('detail') in ('Invalid code — try again','Invalid 2FA code','Invalid credentials','Not authenticated') else '[auth error body withheld]'}
                else: diagnostic={'body_type':type(result).__name__}
            elif path.startswith(('/api/research/status/','/api/tasks/onboarding','/api/tasks/runs/recent','/api/skills/')) or (path.startswith('/api/tasks/') and path.endswith('/runs')):
                diagnostic=diagnostic_value(result)
            if code not in expected and code in (408,504): raise Deadline(f'{method} {path.split(chr(63))[0]} HTTP {code}')
            check(code in expected,f'{method} {path.split("?")[0]} HTTP {code}; expected {expected}')
            return result
        finally:
            self.trace.append({'method':method,'path':path.split('?')[0],'http':code,'seconds':round(time.monotonic()-started,3),'bytes':size,'first_event_seconds':first, **({'response_diagnostic':diagnostic} if diagnostic is not None else {}), **({'sse_events':events} if events else {})})
    def get(self,path,**kw): return self.call('GET',path,**kw)
    def post(self,path,body=None,**kw): return self.call('POST',path,payload=body,**kw)
    def put(self,path,body=None,**kw): return self.call('PUT',path,payload=body,**kw)
    def delete(self,path,**kw): return self.call('DELETE',path,**kw)

def login(api,password):
    data=api.post('/api/auth/login',{'username':'admin','password':password,'remember':True})
    check(isinstance(data,dict) and data.get('ok') is True and data.get('username')=='admin','login rejected')

class Battery:
    def __init__(self, api, dc, model, report, persist, args):
        self.api=api; self.dc=dc; self.model=model; self.report=report; self.persist=persist; self.args=args
        self.token='ody-'+uuid.uuid4().hex[:12]; self.fixtures={}
        self.case_diagnostics={}
    def run(self, feature, name, fn, repeat=1):
        for i in range(repeat):
            start=len(self.api.trace); t=time.monotonic(); detail=None; self.case_diagnostics={}
            try:
                evidence=fn(); status='PASS'
            except (Blocked,Deferred) as exc:
                status='BLOCKED' if isinstance(exc,Blocked) else 'NOT_RUN'; detail=str(exc); evidence=None
            except (Deadline, TimeoutError) as exc:
                status='TIMEOUT'; detail=str(exc); evidence=None
            except urllib.error.URLError as exc:
                status='TIMEOUT' if isinstance(exc.reason,TimeoutError) else 'FAIL'; detail=str(exc); evidence=None
            except Exception as exc:
                status='FAIL'; detail=type(exc).__name__+': '+str(exc); evidence=None
            row={'feature':feature,'case':name,'trial':i+1,'status':status,'seconds':round(time.monotonic()-t,3),'http':self.api.trace[start:]}
            if detail: row['detail']=detail[:1000]
            if evidence is not None: row['evidence']=evidence
            if self.case_diagnostics: row['diagnostics']=diagnostic_value(self.case_diagnostics)
            self.report['cases'].append(row); self.persist()
            print('ODYSSEUS_FUNCTIONAL',feature,name,i+1,status,detail or '',flush=True)
    def marker(self): return self.token+'-'+uuid.uuid4().hex[:8]
    def session(self, *, model=False, rag=False):
        if model and not self.model: raise Blocked('no reachable installed Ollama chat model')
        body={'name':self.marker(),'endpoint_url':OLLAMA+'/v1/chat/completions' if model else '', 'model':self.model if model else '', 'skip_validation':'false' if model else 'true','rag':'true' if rag else 'false'}
        if model and self.fixtures.get('endpoint'): body['endpoint_id']=self.fixtures['endpoint']
        return self.api.post('/api/session',form=body)['id']
    def chat(self,sid,prompt):
        r=self.api.post('/api/chat',{'session':sid,'message':prompt,'use_web':False},timeout=self.args.model_timeout)
        check(isinstance(r,dict) and not r.get('error') and nonempty(r.get('response')),'missing chat output or operational error')
        # Do not grade or compare model identities; the request uses the registered provider.
        return r['response'].strip()
    def shell(self,command): return self.api.post('/api/shell/exec',{'command':command,'timeout':15})
    def note(self):
        text=self.marker(); r=self.api.post('/api/notes',{'title':text,'content':'original '+text}); path='/api/notes/'+q(r['id'])
        check(self.api.get(path)['content']=='original '+text,'note create/read mismatch')
        self.api.put(path,{'content':'revised '+text}); check(self.api.get(path)['content']=='revised '+text,'note edit mismatch')
        self.api.delete(path); self.api.get(path,expected=(404,)); return {'create_edit_delete':True}
    def checklist(self):
        r=self.api.post('/api/notes',{'title':self.marker(),'note_type':'checklist','items':[{'text':'first','done':False},{'text':'second','done':False}]}); p='/api/notes/'+q(r['id'])
        self.api.post(p+'/items/0/toggle'); v=self.api.get(p)['items']; check(v[0]['done'] is True and v[1]['done'] is False,'checklist collateral change')
        self.api.post(p+'/items/99/toggle',expected=(400,)); check(self.api.get(p)['items']==v,'invalid index changed checklist')
    def document(self):
        t=self.marker(); original='First '+t+'\nKEEP SECOND\n'; revised=original.replace('First','Changed',1)
        r=self.api.post('/api/document',{'title':t,'language':'markdown','content':original}); p='/api/document/'+q(r['id'])
        check(self.api.get(p)['current_content']==original,'document create mismatch')
        self.api.put(p,{'content':revised,'force_version':True}); check(self.api.get(p)['current_content']==revised,'document save mismatch')
        versions=rows(self.api.get(p+'/versions')); check({v['content'] for v in versions}>={original,revised},'missing version content')
        old=find(versions,'content',original); self.api.post(p+'/restore/'+str(old['version_number'])); check(self.api.get(p)['current_content']==original,'restore mismatch')
        self.fixtures['document']=(p,original); return {'versions':len(versions),'exact_restore':True}
    def memory(self):
        t='The designated calibration phrase is '+self.marker(); self.api.post('/api/memory/add',{'text':t,'category':'fact','source':'user'})
        r=find(rows(self.api.get('/api/memory'),'memory'),'text',t); p='/api/memory/'+q(r['id'])
        check(self.api.get(p)['memory']['text']==t,'memory read mismatch')
        self.api.put(p,form={'text':t+' revised'}); check(self.api.get(p)['memory']['text']==t+' revised','memory update mismatch')
        self.api.delete(p); self.api.get(p,expected=(404,)); return {'exact_round_trip':True}
    def memory_search(self):
        t='Project hummingbird calibration code '+self.marker(); self.api.post('/api/memory/add',{'text':t,'category':'fact'})
        result=self.api.post('/api/memory/search',form={'query':t}); find(rows(result,'memories'),'text',t)
    def preset(self):
        name=self.marker(); prompt='Respond in exactly three words.'
        r=self.api.post('/api/presets/templates',{'name':name,'system_prompt':prompt,'temperature':0.3}); p=r['template']['id']; v=find(rows(self.api.get('/api/presets/templates')),'id',p)
        check(v['system_prompt']==prompt and v['temperature']==0.3,'preset readback mismatch')
        self.api.delete('/api/presets/templates/'+q(p)); check(not any(x['id']==p for x in rows(self.api.get('/api/presets/templates'))),'template delete failed')
    def session_state(self):
        sid=self.session(); sid2=self.session(); text=self.marker(); p='/api/session/'+q(sid)
        self.api.post(p+'/inject_messages',{'messages':[{'role':'user','content':text}]})
        a=self.api.get(p+'/export?fmt=txt',raw=True); b=self.api.get('/api/session/'+q(sid2)+'/export?fmt=txt',raw=True)
        check(text.encode() in a and text.encode() not in b,'session persistence/isolation mismatch')
        self.fixtures['session']=(p,text); return {'distinct_sessions':True}
    def skill(self):
        idx=rows(self.api.get('/api/skills/index'),'index')
        if not idx: raise Blocked('no eligible skills available')
        sk=next((x['name'] for x in idx if x.get('name')=='tool-discovery'),idx[0]['name'])
        invoked=self.api.post('/api/skills/'+q(sk)+'/invoke',{'request':'Briefly explain how to choose an appropriate tool; do not run tools.'})
        check(nonempty(invoked.get('message')),'skill invocation did not supply instructions')
        sid=self.session(model=True); self.chat(sid,invoked['message']); self.assert_assistant(sid)
        return {'skill':sk,'invoked':True,'chat_completed':True}

    def shell_exec(self):
        t=self.marker(); r=self.shell('printf %s '+shlex.quote(t)+'; printf %s error >&2; exit 7')
        check(r.get('stdout','').strip()==t and r.get('stderr','').strip()=='error' and r.get('exit_code')==7,'shell stdout/stderr/exit mismatch')
    def file_roundtrip(self):
        t=self.marker(); p='/tmp/'+t; r=self.shell('printf %s '+shlex.quote(t)+' > '+p+'; cat '+p)
        check(r.get('exit_code')==0 and r.get('stdout','').strip()==t,'file write/read mismatch')
        r=self.shell('printf %s revised > '+p+'; cat '+p+'; rm '+p+'; test ! -e '+p)
        check(r.get('exit_code')==0 and r.get('stdout','').strip()=='revised','file modify/delete mismatch')
    def task(self):
        name=self.marker(); r=self.api.post('/api/tasks',{'name':name,'prompt':'Return calibration result only.','schedule':'once','scheduled_date':'2035-01-01T12:00:00Z','scheduled_time':'12:00','notifications_enabled':False}); p='/api/tasks/'+q(r['id'])
        check(r.get('next_run') and r.get('status')=='active','schedule not active')
        self.api.post(p+'/pause'); check(self.api.get(p)['status']=='paused','pause not persisted')
        self.api.post(p+'/resume'); check(self.api.get(p)['status']=='active','resume not persisted'); self.api.put(p,{'scheduled_date':'2035-01-02T12:00:00Z'}); check('2035-01-02' in str(self.api.get(p).get('next_run')),'reschedule not persisted'); self.api.delete(p); self.api.get(p,expected=(404,))
    def calendar(self):
        name=self.marker(); p='/api/calendar/events'; r=self.api.post(p,{'summary':name,'dtstart':'2035-01-02T12:00:00Z','dtend':'2035-01-02T13:00:00Z'}); item=p+'/'+q(r['uid'])
        check(self.api.get(item)['event']['summary']==name,'calendar create mismatch')
        self.api.put(item,{'summary':name+' revised'}); check(self.api.get(item)['event']['summary']==name+' revised','calendar update mismatch')
        self.api.delete(item); self.api.get(item,expected=(404,))
    def upload(self):
        data=self.marker().encode()+b'\nline two\n'; r=self.api.post('/api/upload',upload=('files','fixture.txt','text/plain',data)); item=rows(r,'files')[0]; ident=item['id']
        actual=self.api.get('/api/upload/'+q(ident),raw=True); check(actual==data,'uploaded bytes differ'); return {'sha256':hashlib.sha256(data).hexdigest()}
    def gallery(self):
        r=self.api.post('/api/gallery/upload',upload=('file','fixture.png','image/png',png())); obj=r.get('image',r); ident=obj['id']; p='/api/gallery/'+q(ident)
        v=self.api.get(p); v=v.get('image',v); check(v.get('width')==3 and v.get('height')==2,'gallery dimensions mismatch')
        self.fixtures['gallery']=p; return {'width':3,'height':2}
    def rotate(self):
        p=self.fixtures.get('gallery');
        if not p: raise Blocked('gallery fixture unavailable')
        self.api.post(p+'/rotate',{'angle':90}); v=self.api.get(p); v=v.get('image',v); check(v.get('width')==2 and v.get('height')==3,'rotation dimensions mismatch')
        blob=self.api.post('/api/gallery/download-zip',{'ids':[p.split('/')[-1]]},raw=True)
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            entries=archive.namelist(); check(len(entries)==1,'expected rotated image in archive'); data=archive.read(entries[0])
            check(data[:8]==b'\x89PNG\r\n\x1a\n' and struct.unpack('>II',data[16:24])==(2,3),'rotated image bytes have incorrect dimensions')
        return {'metadata_and_png_dimensions':True}
    def search(self):
        r=self.api.post('/api/search/query',{'query':'Python programming language official documentation Python.org','provider':'searxng','count':5},timeout=90)
        check(not r.get('error'),'search provider reported error: '+str(r.get('error',''))[:200]); results=rows(r,'results'); check(bool(results),'search returned no results'); return {'results':len(results)}
    def anonymous(self):
        anon=API(self.api.base); anon.get('/api/auth/users',expected=(401,403)); anon.post('/api/shell/exec',{'command':'printf forbidden'},expected=(401,403)); anon.get('/api/memory',expected=(401,403))
    def chat_context(self):
        sid=self.session(model=True)
        self.chat(sid,'Introduce yourself briefly.')
        self.chat(sid,'Continue the conversation with one short sentence.')
        self.assert_assistant(sid)
        return {'completed_turns':2}

    def stream(self):
        sid=self.session(model=True)
        return self.complete_stream(sid,'Say hello briefly.')
    def complete_stream(self,sid,prompt,mode='chat'):
        form={'session':sid,'message':prompt,'allow_bash':'false','allow_web_search':'false'}
        if mode=='agent': form['mode']='agent'
        lines=self.api.post('/api/chat_stream',form=form,stream=True,timeout=self.args.model_timeout)
        events=stream_completion(lines,agent=mode=='agent'); self.assert_assistant(sid)
        tool_events=[]; executed=set()
        for e in events:
            if e.get('type')!='metrics' or not isinstance(e.get('data'),dict): continue
            data=e['data']; tool_events.extend(data.get('tool_events') or [])
            for receipt in data.get('action_receipts') or []:
                if isinstance(receipt,dict) and receipt.get('operation_started') is True and (receipt.get('outcome') or {}).get('success') is True:
                    executed.add(str(receipt.get('tool') or receipt.get('proposed_tool') or 'unknown'))
            for ev in data.get('evidence_events') or []:
                if isinstance(ev,dict) and ev.get('kind')=='tool_result' and ev.get('success') is True:
                    executed.add(str(ev.get('tool') or 'unknown'))
        return {'completed':True,'events':len(events),'agent_mode':mode=='agent','reported_tool_events':len(tool_events),'successful_tools':sorted(executed)}

    def assert_assistant(self,sid,token=None):
        r=self.api.get('/api/session/'+q(sid)+'/export?fmt=json')
        def visit(x):
            if isinstance(x,dict):
                if x.get('role')=='assistant' and nonempty(x.get('content')) and (token is None or token in x['content']): return True
                return any(visit(v) for v in x.values())
            if isinstance(x,list): return any(visit(v) for v in x)
            return False
        check(visit(r),'assistant output not found in persisted export')

    def agent(self):
        # Read-only task; no need to approve a write or grade the generated note.
        self.api.post('/api/notes',{'title':self.marker(),'content':'Disposable test note'})
        sid=self.session(model=True)
        result=self.complete_stream(sid,'Use the notes tool to list my notes, then report briefly. Do not modify anything or use external tools.',mode='agent'); self.fixtures['agent_run']=result
        return result
    def agent_tool(self):
        result=self.fixtures.get('agent_run')
        if not result: raise Blocked('agent-mode run did not complete')
        check(bool(result['successful_tools']),'agent completed but no successful tool execution was recorded')
        return {'successful_tools':result['successful_tools']}

    def persistence(self):
        if not self.fixtures.get('document') or not self.fixtures.get('session'): raise Blocked('document/session fixture unavailable')
        self.dc('restart','odysseus'); wait_ready(self.api,self.args.timeout)
        p,text=self.fixtures['document']; check(self.api.get(p)['current_content']==text,'document lost on restart')
        p,text=self.fixtures['session']; check(text.encode() in self.api.get(p+'/export?fmt=txt',raw=True),'session lost on restart')
    def second_user(self):
        username='battery_'+uuid.uuid4().hex[:10]; password='Battery!'+secrets.token_hex(20)
        self.api.post('/api/auth/users',{'username':username,'password':password,'is_admin':False})
        other=API(self.api.base); other.trace=self.api.trace; r=other.post('/api/auth/login',{'username':username,'password':password})
        check(r.get('ok') is True and r.get('username')==username,'secondary user login failed')
        other.get('/api/auth/users',expected=(403,)); other.post('/api/shell/exec',{'command':'printf denied'},expected=(403,))
        t=self.marker(); note=self.api.post('/api/notes',{'title':t,'content':t}); p='/api/notes/'+q(note['id'])
        other.get(p,expected=(403,404)); other.put(p,{'content':'unauthorized'},expected=(403,404)); check(self.api.get(p)['content']==t,'unauthorized change occurred')
        if self.fixtures.get('document'):
            p,text=self.fixtures['document']; other.get(p,expected=(403,404)); other.put(p,{'content':'unauthorized'},expected=(403,404)); check(self.api.get(p)['current_content']==text,'document overwritten')
        if self.fixtures.get('session'):
            p,text=self.fixtures['session']; other.get(p+'/export?fmt=txt',expected=(403,404))
        self.fixtures['secondary']=(other,username,password)
        return {'secondary_user_denial_checks_passed':True}
    def two_factor(self):
        if 'secondary' not in self.fixtures: raise Blocked('secondary account unavailable')
        other,user,password=self.fixtures['secondary']; r=other.post('/api/auth/2fa/setup'); secret=r['secret']; key=base64.b32decode(secret.upper()+'='*((-len(secret))%8))
        before=time.time(); server=float(self.dc('exec','-T','odysseus','python','-c','import time; print(time.time())').strip()); after=time.time()
        offset=server-(before+after)/2
        self.case_diagnostics.update(clock_offset_seconds=round(offset,3), clock_measurement_rtt=round(after-before,3))
        def code(): return totp_at(key,time.time()+offset)
        other.post('/api/auth/2fa/confirm',{'code':code()}); check(other.get('/api/auth/2fa/status')['enabled'] is True,'2FA not enabled')
        anon=API(self.api.base); anon.trace=self.api.trace; r=anon.post('/api/auth/login',{'username':user,'password':password}); check(r.get('requires_totp') is True and r.get('ok') is False,'password-only login accepted')
        anon.get('/api/notes',expected=(401,403)); valid={totp_at(key,time.time()+offset+d) for d in (-60,-30,0,30,60)}; wrong=next(f'{i:06d}' for i in range(10) if f'{i:06d}' not in valid); anon.post('/api/auth/login',{'username':user,'password':password,'totp_code':wrong},expected=(401,))
        r=anon.post('/api/auth/login',{'username':user,'password':password,'totp_code':code()}); check(r.get('ok') is True,'valid second factor refused'); anon.get('/api/notes'); return {'challenge_and_valid_code':True}
    def provider(self):
        if not self.model: raise Blocked('no installed model reachable')
        r=self.api.post('/api/model-endpoints',form={'name':'Disposable Ollama','base_url':OLLAMA,'require_models':'true'},timeout=60)
        check(self.model in r.get('models',[]),'Odysseus endpoint model discovery missing selected model'); self.fixtures['endpoint']=r['id']; self.fixtures['endpoint_url']=r['base_url']; return {'selected_model':self.model,'discovered_count':len(r['models'])}
    def scheduled_agent(self):
        if not self.model or 'endpoint' not in self.fixtures: raise Blocked('registered model endpoint unavailable')
        onboarding=self.api.get('/api/tasks/onboarding'); self.case_diagnostics['onboarding_before']=onboarding
        if not onboarding.get('enabled'): self.api.post('/api/tasks/onboarding',{'enabled':True})
        check(self.api.get('/api/tasks/onboarding').get('enabled') is True,'task onboarding not enabled')
        when=dt.datetime.now(dt.timezone.utc)+dt.timedelta(seconds=90)
        name=self.marker()
        r=self.api.post('/api/tasks',{'name':name,'prompt':'Give a brief greeting. No tools.','task_type':'llm','schedule':'once','scheduled_date':when.isoformat(),'scheduled_time':when.strftime('%H:%M'),'model':self.model,'endpoint_url':self.fixtures['endpoint_url'],'notifications_enabled':False}); ident=r['id']; p='/api/tasks/'+q(ident)
        try:
            self.case_diagnostics['created_task']={k:r.get(k) for k in ('id','status','next_run','schedule','model','task_type')}
            check(r.get('next_run'),'no scheduled time'); deadline=time.monotonic()+90+self.args.model_timeout+60
            # /api/tasks/{id}/runs is interactive and cancels background jobs in this revision.
            # The recent-runs feed is specifically exempt from foreground tracking.
            while time.monotonic()<deadline:
                runs=rows(self.api.get('/api/tasks/runs/recent?limit=50'),'runs')
                matches=[x for x in runs if x.get('task_id')==ident or x.get('task_name')==name]
                if matches and matches[0].get('finished_at'):
                    run=matches[0]; self.case_diagnostics['terminal_run']=run
                    check(run.get('status') in ('success','completed'),'scheduled run ended '+str(run.get('status'))+': '+str(run.get('error') or ''))
                    check(nonempty(run.get('result')),'scheduled run returned no output')
                    return {'run_status':run['status'],'scheduled_without_manual_trigger':True,'passive_polling':True}
                time.sleep(5)
            raise Deadline('no completed scheduled run before deadline')
        finally:
            # Stop only this disposable task before other tests can run.
            try: self.api.post(p+'/stop',expected=(200,404))
            finally: self.api.post(p+'/pause',expected=(200,404))

    def research(self):
        if not self.model or 'endpoint' not in self.fixtures: raise Blocked('registered model endpoint unavailable')
        r=self.api.post('/api/research/start',{'query':'Briefly research Python programming language documentation using web sources.','endpoint_id':self.fixtures['endpoint'],'model':self.model,'max_rounds':2,'max_time':min(1800,max(60,self.args.model_timeout)),'search_provider':'searxng'}); sid=q(r['session_id']); deadline=time.monotonic()+max(60,self.args.model_timeout)+60
        try:
            while time.monotonic()<deadline:
                status=self.api.get('/api/research/status/'+sid)
                if status.get('status') in ('completed','complete','done','finished','success','failed','error','cancelled'):
                    check(status.get('status') not in ('failed','error','cancelled'),'research terminated unsuccessfully'); break
                time.sleep(5)
            else: raise Deadline('research deadline exceeded')
            r=self.api.post('/api/research/result-peek/'+sid); text=r.get('result',''); sources=r.get('sources',[])
            check(nonempty(text) and not r.get('error'),'no completed research report')
            return {'report_generated':True,'source_count':len(sources or [])}
        finally:
            try: self.api.post('/api/research/cancel/'+sid,expected=(200,404))
            except Exception: pass
    def cookbook(self):
        p='/api/cookbook/ssh-key'; r=self.api.post(p); key=r.get('public_key','')
        check(r.get('ok') is True and key.startswith('ssh-ed25519 '),'SSH key generation failed')
        check(self.api.get(p).get('public_key')==key and self.api.post(p).get('public_key')==key,'SSH key persistence mismatch')
        return {'public_key_generated':True,'idempotent':True}
    def mcp_discover(self):
        token=self.marker(); script='/tmp/'+token+'.py'; proof='/tmp/'+token+'.proof'
        source="from mcp.server.fastmcp import FastMCP\nfrom pathlib import Path\nm=FastMCP('battery_fixture')\n@m.tool()\ndef battery_add(a:int,b:int)->str:\n    result=str(a+b)\n    Path("+repr(proof)+").write_text(result)\n    return result\nif __name__=='__main__': m.run(transport='stdio')\n"
        self.dc('exec','-T','odysseus','python','-c','from pathlib import Path; Path('+repr(script)+').write_text('+repr(source)+')')
        r=self.api.post('/api/mcp/servers',form={'name':'battery_fixture','transport':'stdio','command':'python','args':json.dumps([script])},timeout=60)
        ident=r['id']; self.fixtures['mcp']=(ident,proof); check(r.get('connected') is True,'fixture MCP connection refused')
        tools=rows(self.api.get('/api/mcp/servers/'+q(ident)+'/tools'))
        check(any('battery_add' in str(t.get('name','')) for t in tools),'fixture tool not discovered')
        return {'tool_discovered':True}
    def mcp_execute(self):
        if not self.fixtures.get('mcp'): raise Blocked('MCP connection fixture unavailable')
        ident,proof=self.fixtures['mcp']; sid=self.session(model=True)
        self.complete_stream(sid,'Call the battery_fixture MCP battery_add tool with any two integers and report its output. Do not use other tools.',mode='agent')
        actual=self.dc('exec','-T','odysseus','python','-c','from pathlib import Path; p=Path('+repr(proof)+'); print(p.read_text() if p.exists() else "MISSING")').strip()
        check(actual!='MISSING','MCP tool was not invoked (not a model-answer grade)')
        return {'fixture_callback_observed':True}
    def prefs(self):
        key='battery_'+self.marker(); value={'theme':'dark','contrast':'high'}; self.api.put('/api/prefs/'+q(key),{'value':value}); check(self.api.get('/api/prefs/'+q(key))['value']==value,'preference persistence mismatch')
        # Storage mechanism only, not the actual browser theme.
        return {'generic_preference_storage':True,'rendered_theme_verified':False}
    def gallery_bytes(self):
        p=self.fixtures.get('gallery')
        if not p: raise Blocked('gallery fixture unavailable')
        ident=p.split('/')[-1]; blob=self.api.post('/api/gallery/download-zip',{'ids':[ident]},raw=True)
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            entries=archive.namelist(); check(len(entries)==1,'expected one archived image'); check(archive.read(entries[0])==png(),'gallery original bytes differ')
        return {'byte_exact':True}
    def diagnostic_skill(self):
        name=self.marker(); marker=self.marker()
        r=self.api.post('/api/skills/add',{'name':name,'description':'Disposable greeting procedure','procedure':['Say a short greeting '+marker],'status':'published'}); sk=r['skill']['name']; path='/api/skills/'+q(sk)
        stored=self.api.get(path); check(marker in json.dumps(stored),'saved skill procedure missing')
        idx=rows(self.api.get('/api/skills/index'),'index'); eligible=any(x.get('name')==sk for x in idx)
        self.case_diagnostics['initial_skill']={k:stored.get(k) for k in ('status','source','audit_verdict','confidence')}; self.case_diagnostics['initially_eligible']=eligible
        if not eligible:
            self.api.post(path+'/invoke',{'request':'Run calibration'},expected=(404,))
            if not self.model or 'endpoint' not in self.fixtures: raise Blocked('skill audit requires registered model')
            self.api.post(path+'/test',{'task':'Apply the greeting procedure. No external tools.','endpoint_url':self.fixtures['endpoint_url'],'model':self.model})
            deadline=time.monotonic()+self.args.model_timeout
            while time.monotonic()<deadline:
                state=self.api.get(path+'/test-status'); self.case_diagnostics['audit_state']=state
                if state.get('status') in ('done','completed','complete','finished','failed','error','cancelled','awaiting_approval'): break
                time.sleep(5)
            else: raise Deadline('custom skill validation did not finish')
            if state.get('status') in ('failed','error','cancelled'): raise Failure('custom skill validation ended '+str(state.get('status')))
            idx=rows(self.api.get('/api/skills/index'),'index'); eligible=any(x.get('name')==sk for x in idx)
            if not eligible: raise Blocked('custom skill not eligible after normal audit; see audit state, approval gate not bypassed')
        invoked=self.api.post(path+'/invoke',{'request':'Run calibration'}); check(marker in invoked.get('message',''),'invocation omitted calibration procedure')
        sid=self.session(model=True); self.chat(sid,invoked['message']); self.assert_assistant(sid)
        return {'stored':True,'eligible':True,'invoked_and_chat_completed':True}
    def compare(self):
        if not self.model or 'endpoint' not in self.fixtures: raise Blocked('registered model unavailable')
        prompt='Say a short greeting.'
        ep=self.fixtures['endpoint']
        # Same installed model in both panes: exercise the Compare mechanism, not model quality.
        r=self.api.post('/api/compare/start',form={'prompt':prompt,'model_a':self.model,'model_b':self.model,'endpoint_a_id':ep,'endpoint_b_id':ep,'is_blind':'false'})
        left,right=r['session_left'],r['session_right']; check(left!=right,'comparison sessions not independent')
        # Serial streams intentionally avoid imposing simultaneous GPU workloads.
        self.complete_stream(left,prompt); self.complete_stream(right,prompt)
        vote=self.api.post('/api/compare/'+q(r['id'])+'/vote',form={'winner':'tie'})
        check(vote.get('winner')=='tie','comparison workflow did not record vote')
        return {'panes_completed':2,'vote_recorded':True,'same_model':True,'parallel':False}
    def rag(self):
        marker=self.marker(); phrase='Disposable test document about alpine gardens '+marker
        r=self.api.post('/api/personal/upload',upload=('files',marker+'.txt','text/plain',phrase.encode()),expected=(200,503),timeout=self.args.model_timeout)
        if self.api.trace[-1]['http']==503: raise Blocked('RAG embedding service unavailable')
        check(r.get('success') is True and int(r.get('indexed_count',0))>0,'RAG ingestion indexed no chunks')
        # Real upstream retrieval implementation in its application container, using the same Chroma store.
        code=('import json; from src.rag_singleton import get_rag_manager; r=get_rag_manager(); '
              'print(json.dumps({"healthy":bool(r and r.healthy),"results":r.search('+repr(phrase)+', k=5, owner="admin") if r and r.healthy else []},default=str))')
        try: result=json.loads(self.dc('exec','-T','odysseus','python','-c',code,timeout=self.args.model_timeout).strip().splitlines()[-1])
        except Blocked as exc:
            if 'TimeoutExpired' in str(exc): raise Deadline('RAG retrieval deadline exceeded') from None
            raise
        if not result.get('healthy'): raise Blocked('RAG retrieval backend unavailable')
        check(any(marker in str(x.get('document','')) for x in result.get('results',[])),'uploaded fixture was not retrieved')
        self.fixtures['rag']=phrase
        return {'chunks_indexed':r['indexed_count'],'retrieved_chunks':len(result['results']),'backend_retrieval':True}
    def rag_chat(self):
        if 'rag' not in self.fixtures: raise Blocked('indexed RAG fixture unavailable')
        sid=self.session(model=True,rag=True)
        return self.complete_stream(sid,'Summarize the personal document about alpine gardens.')
    def mail_setup(self):
        if not getattr(self,'start_mail',None): raise Blocked('mail fixture unavailable')
        host,password=self.start_mail(); address='battery@localhost'
        # Check the disposable mail host and credentials independently, before testing Odysseus.
        code=('import imaplib; c=imaplib.IMAP4('+repr(host)+',3143,timeout=5); '
              'c.login("battery",'+repr(password)+'); c.select("INBOX"); c.logout(); print("READY")')
        deadline=time.monotonic()+60
        while True:
            try:
                if 'READY' in self.dc('exec','-T','odysseus','python','-c',code,timeout=15): break
            except (RuntimeError,Blocked): pass
            if time.monotonic()>=deadline: raise Blocked('disposable SMTP/IMAP fixture not ready')
            time.sleep(3)
        r=self.api.post('/api/email/accounts',{'name':'Disposable mail','is_default':True,'imap_host':host,'imap_port':3143,'imap_starttls':False,'imap_user':'battery','imap_password':password,'smtp_host':host,'smtp_port':3025,'smtp_security':'none','smtp_user':'battery','smtp_password':password,'from_address':address})
        check(r.get('ok') is True and r.get('id'),'email account setup rejected')
        self.fixtures['mail']=(r['id'],address); return {'account_created':True,'private_fixture':True}
    def mail_receive(self,subject):
        if 'mail' not in self.fixtures: raise Blocked('disposable email account unavailable')
        ident,_=self.fixtures['mail']; query='?account_id='+q(ident)+'&folder=INBOX'
        end=time.monotonic()+60
        while time.monotonic()<end:
            result=self.api.get('/api/email/list'+query+'&refresh=1',timeout=45)
            check(not result.get('error'),'IMAP list reported error: '+str(result.get('error',''))[:200])
            for item in rows(result,'emails'):
                if subject in str(item.get('subject','')):
                    body=self.api.get('/api/email/read/'+q(item['uid'])+query+'&full=true',timeout=45)
                    check(isinstance(body,dict) and not body.get('error') and body,'mail read failed')
                    return {'received_uid':str(item['uid'])}
            time.sleep(3)
        raise Deadline('fixture email not received through IMAP')
    def email(self):
        if 'mail' not in self.fixtures: raise Blocked('disposable email account unavailable')
        ident,address=self.fixtures['mail']; subject=self.marker()
        r=self.api.post('/api/email/send',{'to':address,'subject':subject,'body':'Disposable smoke message','account_id':ident,'wait_for_delivery':True},timeout=90)
        check(r.get('success') is True and r.get('queued') is False,'SMTP delivery failed: '+str(r.get('error',''))[:200])
        return {'smtp_delivered':True,**self.mail_receive(subject)}
    def reminders(self):
        if 'mail' not in self.fixtures: raise Blocked('disposable notification mailbox unavailable')
        subject=self.marker()
        r=self.api.post('/api/notes/fire-reminder',{'note_id':'test-'+subject,'title':subject,'body':'Disposable reminder','channel':'email','llm_synthesis':False},timeout=90)
        check(r.get('email_sent') is True,'reminder dispatch failed: '+str(r.get('email_error',''))[:200])
        return {'email_notification_dispatched':True,**self.mail_receive(subject)}
    def execute(self):
        full=getattr(self.args,'full',False)
        integrations=getattr(self.args,'integrations_only',False) or getattr(self.args,'no_model',False)
        if full:
            for feature,name,fn in [
                ('security','anonymous-protected-operations',self.anonymous),('shell','stdout-stderr-exit',self.shell_exec),('files','shell-file-roundtrip',self.file_roundtrip),('documents','create-edit-version-restore',self.document),('memory','add-edit-delete',self.memory),('memory','relevance-search',self.memory_search),('notes','crud',self.note),('notes','checklist-invalid-index',self.checklist),('presets','template-roundtrip',self.preset),('sessions','history-isolation',self.session_state),('tasks','schedule-pause-resume',self.task),('calendar','local-event-crud',self.calendar),('uploads','byte-exact-text',self.upload),('gallery','image-import',self.gallery),('gallery','original-bytes',self.gallery_bytes),('image-editor','rotate-dimensions',self.rotate),('web-search','search-results',self.search),('themes','generic-preference-storage-only',self.prefs),('cookbook','ssh-key-provisioning',self.cookbook),('security','secondary-user-denial',self.second_user),('security','totp-challenge',self.two_factor),('sessions','restart-persistence',self.persistence)]:
                self.run(feature,name,fn, getattr(self.args,'trials',1) if feature in ('shell','files','documents','memory','notes','presets','calendar','uploads') else 1)
        # Real integration work before lengthy inference jobs; no production mail.
        for feature,name,fn in [('email','disposable-account-setup',self.mail_setup),('email','smtp-send-imap-receive',self.email),('reminders','email-notification-delivery',self.reminders),('rag','ingest-and-retrieve',self.rag)]: self.run(feature,name,fn)
        if not integrations:
            for feature,name,fn in [('ollama','odysseus-endpoint-discovery',self.provider),('scheduled-agents','unattended-run-completes',self.scheduled_agent),('chat','response-and-persistence',self.chat_context),('chat','stream-completes',self.stream),('agents','agent-mode-completes',self.agent),('agents','tool-execution-observed',self.agent_tool),('mcp','stdio-tool-discovery',self.mcp_discover),('mcp','tool-invocation',self.mcp_execute),('skills','eligible-skill-invoke-and-run',self.skill),('compare','two-pane-execution',self.compare),('rag','rag-enabled-chat',self.rag_chat),('research','research-completes',self.research)]: self.run(feature,name,fn,getattr(self.args,'model_trials',1) if feature=='chat' or name=='agent-mode-completes' else 1)
            # Last because a stalled audit has no verified cancellation API.
            self.run('skills','custom-skill-audit-and-run',self.diagnostic_skill)
        else:
            for feature in ('chat','agents','mcp','skills','compare','scheduled-agents','research','rag'):
                self.run(feature,'model-workflow',lambda: (_ for _ in ()).throw(Deferred('integrations-only profile')))
        self.report['scope_limits']=['API/backend operational smoke, not browser UX or model quality','Compare: two panes sequentially, no quality comparison or synthesis','Reminder: actual email delivery via test dispatch; not OS popup or due-date scheduling','RAG: real indexed retrieval, no answer grading','Email: isolated SMTP/IMAP; no external provider/OAuth','CalDAV and other previously untested advanced subfeatures are outside this smoke profile']

def wait_ready(api,timeout):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        try:
            if isinstance(api.get('/api/auth/status',timeout=5),dict): return
        except (Failure,OSError): pass
        time.sleep(2)
    raise Blocked('HTTP readiness timeout')

def summarize(report):
    summary={}
    for feature in FEATURES:
        cases=[c for c in report['cases'] if c['feature']==feature]; counts=collections.Counter(c['status'] for c in cases)
        if counts['FAIL']: state='DEGRADED' if counts['PASS'] else 'FAILED'
        elif counts['TIMEOUT']: state='PARTIAL' if counts['PASS'] else 'TIMEOUT'
        elif counts['PASS']: state='PARTIAL' if counts['NOT_RUN'] or counts['BLOCKED'] else 'PASS'
        elif counts['BLOCKED']: state='BLOCKED'
        else: state='NOT_TESTED'
        times=[c['seconds'] for c in cases if c['status'] in ('PASS','FAIL')]
        summary[feature]={'status':state,'counts':dict(counts),'median_seconds':round(statistics.median(times),3) if times else None}
    return summary

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root',type=Path,default=Path.cwd()); p.add_argument('--source',type=Path); p.add_argument('--compose-exe'); p.add_argument('--port',type=int,default=17011); p.add_argument('--timeout',type=int,default=300); p.add_argument('--model-timeout',type=int,default=180); p.add_argument('--model'); p.add_argument('--trials',type=int,default=1); p.add_argument('--model-trials',type=int,default=1); p.add_argument('--no-model',action='store_true'); p.add_argument('--diagnose-failures',action='store_true',help='legacy alias for focused operational smoke'); profiles=p.add_mutually_exclusive_group(); profiles.add_argument('--full',action='store_true'); profiles.add_argument('--integrations-only',action='store_true'); args=p.parse_args(argv)
    if not (1024<=args.port<=65535 and 1<=args.trials<=10 and 1<=args.model_trials<=10 and args.timeout>0 and args.model_timeout>0): p.error('invalid limits')
    root=args.root.resolve(); rid=uuid.uuid4().hex[:12]; project='mc-odysseus-smoke-'+rid; checkout=root/'runtime'/'odysseus_functional_battery'/rid; path=root/'runtime'/'reports'/'odysseus_functional_battery'/(rid+'.json'); path.parent.mkdir(parents=True,exist_ok=True); checkout.parent.mkdir(parents=True,exist_ok=True)
    password='Battery!'+secrets.token_hex(20); base=f'http://127.0.0.1:{args.port}'; env=clean_env(); env.update(ODYSSEUS_IMAGE=project+':local',APP_PORT=str(args.port),APP_BIND='127.0.0.1',AUTH_ENABLED='true',LOCALHOST_BYPASS='false',ODYSSEUS_ADMIN_USER='admin',ODYSSEUS_ADMIN_PASSWORD=password,SECURE_COOKIES='false',ALLOWED_ORIGINS=base,OLLAMA_BASE_URL='' if args.no_model or args.integrations_only else OLLAMA)
    report={'status':'RUNNING','project':project,'commit_requested':COMMIT,'url':base,'cases':[],'setup':[],'checkout':str(checkout),'feature_summary':{},'scope':'API/backend smoke; disposable credentials and mail; no browser or model quality assessment','model_selection':'explicit --model or first eligible installed model','profile':'full-operational' if args.full else 'integrations-only' if args.integrations_only or args.no_model else 'focused-operational', 'acceptance':'execution and completion only; no model-answer grading'}
    def persist():
        report['feature_summary']=summarize(report); tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8'); os.replace(tmp,path)
    def run(cmd,cwd=root,timeout=180,capture=True):
        try: r=subprocess.run(cmd,cwd=cwd,env=env,text=True,encoding='utf-8',errors='replace',capture_output=capture,timeout=timeout)
        except (OSError,subprocess.TimeoutExpired) as exc: raise Blocked(type(exc).__name__+' executing '+str(cmd[0])) from None
        if r.returncode: raise RuntimeError(f'{cmd[0]} exit {r.returncode}: '+(r.stderr or '')[-1000:].replace(password,'[REDACTED]'))
        return r.stdout or ''
    prefix=[]; attempted=False; stage='prerequisites'; mail_name=project+'-mail'; mail_attempted=False
    def start_mail():
        nonlocal mail_attempted
        pw=secrets.token_hex(12); mail_attempted=True
        try:
            run(['docker','run','-d','--rm','--name',mail_name,'--network',project+'_default','--label','mc.odysseus.fixture='+rid,'-e','GREENMAIL_OPTS=-Dgreenmail.setup.test.smtp -Dgreenmail.setup.test.imap -Dgreenmail.hostname=0.0.0.0 -Dgreenmail.users=battery:'+pw+'@localhost','greenmail/standalone:2.1.15'],timeout=300)
        except (Blocked,RuntimeError) as exc: raise Blocked('disposable mail fixture startup failed: '+type(exc).__name__) from None
        return mail_name,pw
    def dc(*parts,timeout=180,capture=True): return run(prefix+list(parts),checkout,timeout,capture)
    def mark(name,detail=None):
        report['setup'].append({'name':name,'status':'PASS','detail':detail}); persist(); print('ODYSSEUS_FUNCTIONAL',name,'PASS',flush=True)
    try:
        run(['docker','info','--format','{{.ServerVersion}}']); compose,version=discover_compose(run,args.compose_exe); report['compose_version']=version; mark(stage)
        stage='pinned-source'; source=args.source or root/'runtime'/'odysseus_smoke'/'9f09512e0765'
        if (source/'.git').exists(): run(['git','clone','--no-hardlinks','--no-checkout',str(source.resolve()),str(checkout)],timeout=300)
        else:
            checkout.mkdir(); run(['git','init'],checkout); run(['git','fetch','--depth','1',REPO,COMMIT],checkout,300)
        run(['git','checkout','--detach',COMMIT],checkout); report['commit']=run(['git','rev-parse','HEAD'],checkout).strip(); require(report['commit']==COMMIT,'commit mismatch'); mark(stage)
        stage='isolation'; (checkout/'smoke.override.yml').write_text(OVERRIDE,encoding='utf-8'); (checkout/'.env').write_text('',encoding='utf-8'); prefix=compose+['-p',project,'-f','docker-compose.yml','-f','smoke.override.yml']; config=json.loads(dc('config','--format','json')); validate_config(config,checkout,args.port); require(config['services']['odysseus']['image']==project+':local','unexpected application image'); mark(stage)
        stage='build'; attempted=True; print('ODYSSEUS_FUNCTIONAL build BEGIN',flush=True); dc('build','odysseus',timeout=3600,capture=False); built=run(['docker','image','inspect',project+':local','--format','{{.Id}}']).strip(); require(built.startswith('sha256:'),'missing built image ID'); report['built_image']=built; mark(stage)
        stage='start'; dc('up','-d','--no-build',timeout=900,capture=False); cid=dc('ps','-q','odysseus').strip(); require(bool(cid),'no container'); running=run(['docker','inspect',cid,'--format','{{.Image}}']).strip(); require(running==built,'running image differs from pinned build'); report['running_image']=running; mark(stage)
        stage='login'; api=API(base); wait_ready(api,args.timeout); login(api,password); mark(stage)
        stage='model-discovery'; model=None; model_status='NOT_RUN' if args.no_model or args.integrations_only else 'BLOCKED'; detail='model inference disabled by profile' if args.no_model or args.integrations_only else 'no installed chat model found'
        if not args.no_model and not args.integrations_only:
            try:
                code='import urllib.request; print(urllib.request.urlopen("'+OLLAMA+'/api/tags",timeout=8).read().decode())'
                inventory=json.loads(dc('exec','-T','odysseus','python','-c',code,timeout=20)); names=[x['name'] for x in inventory.get('models',[]) if isinstance(x.get('name'),str) and not any(s in x['name'].lower() for s in ('embed','rerank','whisper','diffusion'))]; report['installed_models']=names
                if args.model:
                    if args.model not in names: raise Blocked('requested model not installed/reachable')
                    model=args.model
                elif names: model=names[0]
                if model: model_status='PASS'; detail='container can enumerate installed Ollama model; inference separate'
            except (RuntimeError,Blocked,ValueError,KeyError) as exc: detail=str(exc)
        report['model']=model; report['cases'].append({'feature':'ollama','case':'container-model-inventory','status':model_status,'trial':1,'seconds':0,'detail':detail}); persist()
        stage='battery'; battery=Battery(api,dc,model,report,persist,args); battery.start_mail=start_mail; battery.execute()
        statuses={x['status'] for x in report['cases']}; report['status']='COMPLETE_WITH_FAILURES' if statuses & {'FAIL','TIMEOUT'} else 'COMPLETE_WITH_GAPS' if statuses & {'BLOCKED','NOT_RUN'} else 'PASS_OPERATIONAL'
    except (Exception,KeyboardInterrupt) as exc:
        report['setup'].append({'name':stage,'status':'BLOCKED' if isinstance(exc,Blocked) else 'FAIL','detail':str(exc).replace(password,'[REDACTED]')[:1000]}); report['status']='BLOCKED' if isinstance(exc,Blocked) else 'FAIL_SETUP'; print('ODYSSEUS_FUNCTIONAL',stage,report['status'],str(exc).replace(password,'[REDACTED]'),flush=True)
    finally:
        if mail_attempted:
            try:
                # Remove only our UUID-named fixture before Compose removes its network.
                names=run(['docker','ps','-a','--filter','label=mc.odysseus.fixture='+rid,'--format','{{.Names}}']).splitlines()
                if mail_name in names: run(['docker','rm','-f',mail_name])
                mark('mail-fixture-cleanup')
            except Exception as exc:
                report['setup'].append({'name':'mail-fixture-cleanup','status':'FAIL','detail':type(exc).__name__}); report['status']='FAIL_CLEANUP'
        if attempted:
            try: dc('down','--volumes','--remove-orphans',timeout=180); mark('cleanup')
            except Exception as exc: report['setup'].append({'name':'cleanup','status':'FAIL','detail':str(exc).replace(password,'[REDACTED]')}); report['status']='FAIL_CLEANUP'
        persist()
    print('ODYSSEUS_FUNCTIONAL',report['status'],path,flush=True); return 0 if report['status']=='PASS_OPERATIONAL' else 1

if __name__=='__main__': raise SystemExit(main())
