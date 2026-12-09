import sys,json,pathlib,time,urllib.request as u,urllib.error,urllib.parse
mode,nonce=sys.argv[1:]; p=pathlib.Path('/data'); base='http://wm:8000/api'; path='u/admin/bcfixture'; longpath='u/admin/bclong'
def req(url,method='GET',data=None,token=None,expected=(200,201,204)):
 h={'Content-Type':'application/json'}
 if token: h['Authorization']='Bearer '+token
 try:
  with u.urlopen(u.Request(base+url,data=json.dumps(data).encode() if data is not None else None,headers=h,method=method),timeout=15) as r: status=r.status; raw=r.read()
 except urllib.error.HTTPError as e: status=e.code; raw=e.read()
 assert status in expected,(status,expected)
 try: return json.loads(raw)
 except ValueError: return raw.decode().strip()
def token(): return (p/'token').read_text()
def submit(path,n): return req('/w/bcfixture/jobs/run/p/'+path,'POST',{'n':n},token())
def getjob(id): return req('/w/bcfixture/jobs/get/'+id,token=token())
def completed(id,secs=110):
 deadline=time.monotonic()+secs
 while time.monotonic()<deadline:
  r=getjob(id)
  if r.get('type')=='CompletedJob' or 'success' in r: return r
  time.sleep(2)
 raise AssertionError('WM_JOB_TIMEOUT')
if mode=='ready': req('/version')
elif mode=='setup':
 t=req('/auth/login','POST',{'email':'admin@windmill.dev','password':'changeme'})
 assert isinstance(t,str) and t,'WM_LOGIN_TOKEN'
 (p/'token').write_text(t)
 req('/workspaces/create','POST',{'id':'bcfixture','name':'Fixture','username':'admin'},t)
 for script,content in [(path,'# n: int\nset -e\necho $(( $1 * 7 ))'),(longpath,'# n: int\nset -e\nsleep 30\necho $(( $1 * 7 ))')]: req('/w/bcfixture/scripts/create','POST',{'path':script,'summary':'fixture','description':'','content':content,'language':'bash','kind':'script','schema':{'type':'object','properties':{'n':{'type':'integer'}},'required':['n']}},t)
elif mode=='script_submission':
 id=submit(path,6); assert isinstance(id,str) and id; (p/'job').write_text(id)
elif mode=='independent_result':
 r=completed((p/'job').read_text()); assert r['success'] and str(r['result']).strip()=='42'
elif mode=='start_long': (p/'long').write_text(submit(longpath,6))
elif mode=='wait_running':
 deadline=time.monotonic()+45
 while time.monotonic()<deadline:
  r=getjob((p/'long').read_text())
  if r.get('running'): break
  time.sleep(1)
 else: raise AssertionError('WM_WORKER_NOT_RUNNING')
elif mode=='interruption_result':
 r=completed((p/'long').read_text()); assert ('success' in r and type(r['success']) is bool); assert (str(r.get('result')).strip()=='42') if r['success'] else bool(r.get('result') or r.get('canceled'))
elif mode=='cancel_queued':
 id=submit(path,6); r=getjob(id); assert not r.get('running') and 'success' not in r; req('/w/bcfixture/jobs/queue/cancel/'+id,'POST',{'reason':'fixture'},token()); r=completed(id); assert not r['success'] and r.get('canceled')
elif mode=='unauthorized_denied': req('/w/bcfixture/jobs/run/p/'+path,'POST',{'n':9},'invalid-fixture-token',expected=(401,403))
else: raise ValueError(mode)
print('BC01D_PASS')
