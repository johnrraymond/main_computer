import sys,json,pathlib,urllib.request as u,urllib.error,urllib.parse,websocket,time
mode,pw,nonce=sys.argv[1:]; p=pathlib.Path('/data/token'); base='http://ha:8123'; entity='input_boolean.fixture'; client_id=base+'/'
def req(path,method='GET',data=None,token=None,expected=(200,),form=False):
 h={'Content-Type':'application/x-www-form-urlencoded' if form else 'application/json'}
 if token: h['Authorization']='Bearer '+token
 raw=(urllib.parse.urlencode(data).encode() if form else json.dumps(data).encode()) if data is not None else None
 try:
  with u.urlopen(u.Request(base+path,data=raw,headers=h,method=method),timeout=20) as r: status=r.status; b=r.read()
 except urllib.error.HTTPError as e: status=e.code; b=e.read()
 assert status in expected,(status,expected)
 # A proven HTTP denial can have a non-JSON body. Never decode or persist it.
 if status in (401,403): return None
 return json.loads(b or b'{}')
def state(t): return req('/api/states/'+entity,token=t)['state']
def service(t,name): req('/api/services/input_boolean/'+name,'POST',{'entity_id':entity},t)
def ws(t):
 w=websocket.create_connection('ws://ha:8123/api/websocket',timeout=20); assert json.loads(w.recv())['type']=='auth_required'; w.send(json.dumps({'type':'auth','access_token':t})); assert json.loads(w.recv())['type']=='auth_ok';return w
if mode=='ready': assert isinstance(req('/api/onboarding'),list)
elif mode=='simulated_state':
 r=req('/api/onboarding/users','POST',{'client_id':client_id,'name':'Fixture','username':'fixture','password':pw,'language':'en'}); t=req('/auth/token','POST',{'grant_type':'authorization_code','code':r['auth_code'],'client_id':client_id},form=True)['access_token']; p.write_text(t); assert state(t) in ('off','on'); service(t,'turn_off'); assert state(t)=='off'
elif mode=='subscribe_change':
 t=p.read_text(); w=ws(t); w.send(json.dumps({'id':1,'type':'subscribe_events','event_type':'state_changed'})); assert json.loads(w.recv())['success']; service(t,'turn_on'); deadline=time.monotonic()+20
 while time.monotonic()<deadline:
  r=json.loads(w.recv()); data=r.get('event',{}).get('data',{});
  if data.get('entity_id')==entity and data.get('new_state',{}).get('state')=='on': break
 else: raise AssertionError('HA_EVENT_MISSING')
 w.close()
elif mode=='authorized_control':
 t=p.read_text(); service(t,'turn_off'); assert state(t)=='off'; service(t,'turn_on'); assert state(t)=='on'
elif mode=='unauthorized_denied':
 req('/api/services/input_boolean/turn_off','POST',{'entity_id':entity},'wrong-fixture',expected=(401,403)); assert state(p.read_text())=='on'
elif mode=='restart_entity': assert state(p.read_text())=='on'
else: raise ValueError(mode)
print('BC01D_PASS')
