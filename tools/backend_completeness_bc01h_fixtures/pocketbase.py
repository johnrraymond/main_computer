import sys,json,urllib.request as u,urllib.error, pathlib, time
mode,pw,nonce=sys.argv[1:]; p=pathlib.Path('/data/meta.json'); base='http://pb:8090'
def req(path,method='GET',data=None,token=None,expected=(200,),raw=False,content_type='application/json'):
 h={'Content-Type':content_type};
 if token: h['Authorization']=token
 b=json.dumps(data).encode() if isinstance(data,dict) else data
 try:
  with u.urlopen(u.Request(base+path,data=b,headers=h,method=method),timeout=20) as r: status=r.status; body=r.read()
 except urllib.error.HTTPError as e: status=e.code; body=e.read()
 assert status in expected,(status,expected)
 return body if raw else json.loads(body or b'{}')
def auth(c,email): return req('/api/collections/'+c+'/auth-with-password','POST',{'identity':email,'password':pw})['token']
def user(n): return auth('users',n+'@example.test')
def rec(): return json.loads(p.read_text())
def multipart(fields):
 boundary='bcfixture'; parts=[]
 for k,v in fields.items(): parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
 parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="artifact"; filename="fixture.txt"\r\nContent-Type: text/plain\r\n\r\n{nonce}\r\n--{boundary}--\r\n'.encode());return b''.join(parts),'multipart/form-data; boundary='+boundary
if mode=='ready': req('/api/health')
elif mode=='collection_rules':
 a=auth('_superusers','admin@example.test'); users=[]
 for n in ('alice','bob'): users.append(req('/api/collections/users/records','POST',{'email':n+'@example.test','password':pw,'passwordConfirm':pw},a)['id'])
 rule='owner = @request.auth.id && @request.auth.id != ""'; c=req('/api/collections','POST',{'name':'fixtures','type':'base','listRule':rule,'viewRule':rule,'createRule':rule,'updateRule':rule,'deleteRule':rule,'fields':[{'name':'owner','type':'relation','collectionId':'_pb_users_auth_','maxSelect':1,'required':True},{'name':'value','type':'text','required':True},{'name':'artifact','type':'file','maxSelect':1,'protected':True}]},a); p.write_text(json.dumps({'owner':users[0],'collection':c['id']}))
elif mode=='record_file':
 x=rec(); b,ct=multipart({'owner':x['owner'],'value':nonce}); r=req('/api/collections/fixtures/records','POST',b,user('alice'),content_type=ct); x.update(id=r['id'],artifact=r['artifact']); p.write_text(json.dumps(x))
elif mode=='realtime':
 x=rec(); t=user('alice')
 with u.urlopen(base+'/api/realtime',timeout=20) as stream:
  event=None; client=None
  for _ in range(20):
   line=stream.readline().decode().strip()
   if line.startswith('data:'): client=json.loads(line[5:])['clientId']; break
  assert client; req('/api/realtime','POST',{'clientId':client,'subscriptions':['fixtures/'+x['id']]},t,expected=(200,204)); req('/api/collections/fixtures/records/'+x['id'],'PATCH',{'value':nonce+'-updated'},t)
  for _ in range(30):
   line=stream.readline().decode().strip()
   if line.startswith('data:'):
    event=json.loads(line[5:]);
    if event.get('action')=='update': break
  assert event['record']['value']==nonce+'-updated' and event['record']['id']==x['id']
elif mode=='cross_user_denied':
 x=rec(); req('/api/collections/fixtures/records/'+x['id'],token=user('bob'),expected=(404,403))
elif mode=='restart_retrieve':
 x=rec(); t=user('alice'); r=req('/api/collections/fixtures/records/'+x['id'],token=t); assert r['value']==nonce+'-updated'; ft=req('/api/files/token','POST',{},t)['token']; assert req('/api/files/'+x['collection']+'/'+x['id']+'/'+x['artifact']+'?token='+ft,raw=True)==nonce.encode()
else: raise ValueError(mode)
print('BC01D_PASS')
