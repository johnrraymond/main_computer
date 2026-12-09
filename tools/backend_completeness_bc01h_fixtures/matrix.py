import sys,json,pathlib,urllib.request as u,urllib.error,urllib.parse
mode,nonce,pw=sys.argv[1:]; p=pathlib.Path('/data/meta.json'); base='http://matrix:8008/_matrix/client/v3'
def req(path,method='GET',data=None,token=None,expected=(200,)):
 h={'Content-Type':'application/json'}
 if token: h['Authorization']='Bearer '+token
 try:
  with u.urlopen(u.Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers=h,method=method),timeout=20) as r: status=r.status; raw=r.read()
 except urllib.error.HTTPError as e: status=e.code; raw=e.read()
 assert status in expected,(status,expected); return json.loads(raw or b'{}')
def meta(): return json.loads(p.read_text())
def room(m): return '/rooms/'+urllib.parse.quote(m['room'],safe='')
def events(m):
 data=req(room(m)+'/messages?dir=b&limit=20',token=m['bob']['access_token']); return [x for x in data['chunk'] if x['type']=='m.room.message']
if mode=='ready': req('/login')
elif mode=='register_users':
 m={n:req('/register','POST',{'username':n,'password':pw,'auth':{'type':'m.login.dummy'}}) for n in ('alice','bob','other')}; assert len({x['user_id'] for x in m.values()})==3; p.write_text(json.dumps(m))
elif mode=='room_event_sync':
 m=meta(); a=m['alice']['access_token']; b=m['bob']['access_token']; m['room']=req('/createRoom','POST',{'preset':'private_chat','invite':[m['bob']['user_id']]},a)['room_id']; req('/join/'+urllib.parse.quote(m['room'],safe=''),'POST',{},b); m['event']=req(room(m)+'/send/m.room.message/'+nonce,'PUT',{'msgtype':'m.text','body':nonce},a)['event_id']; sync=req('/sync?timeout=0',token=b); ev=sync['rooms']['join'][m['room']]['timeline']['events']; assert any(x['event_id']==m['event'] and x['content']['body']==nonce for x in ev); p.write_text(json.dumps(m))
elif mode=='outsider_denied':
 m=meta(); req(room(m)+'/messages?dir=b',token=m['other']['access_token'],expected=(403,404)); assert any(x['event_id']==m['event'] and x['content']['body']==nonce for x in events(m))
elif mode=='restart_history':
 m=meta(); assert any(x['event_id']==m['event'] and x['content']['body']==nonce for x in events(m))
else: raise ValueError(mode)
print('BC01D_PASS')
