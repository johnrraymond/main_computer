import sys,json,urllib.request as u,urllib.error,base64,urllib.parse,pathlib,websocket,time
mode,nonce,pw=sys.argv[1:]; p=pathlib.Path('/data/meta.json'); base='http://nakama:7350'
def req(path,method='GET',data=None,token=None,expected=(200,)):
 h={'Content-Type':'application/json','Authorization':'Bearer '+token if token else 'Basic '+base64.b64encode((pw+':').encode()).decode()}
 try:
  with u.urlopen(u.Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers=h,method=method),timeout=15) as r: status=r.status; raw=r.read()
 except urllib.error.HTTPError as e: status=e.code; raw=e.read()
 assert status in expected,(status,expected); return json.loads(raw or b'{}')
def decode(t): return json.loads(base64.urlsafe_b64decode(t.split('.')[1]+'==='))
def connect(t): return websocket.create_connection('ws://nakama:7350/ws?lang=en&status=true&token='+urllib.parse.quote(t),timeout=20)
def send(w,body): w.send(json.dumps(body))
def read_until(w,key,seconds=25):
 end=time.monotonic()+seconds
 while time.monotonic()<end:
  r=json.loads(w.recv());
  if key in r: return r[key]
  if 'error' in r: raise AssertionError('NAKAMA_UNEXPECTED_ERROR')
 raise AssertionError('NAKAMA_EVENT_TIMEOUT')
def join(w,match): send(w,{'cid':'join','match_join':{'match_id':match}}); return read_until(w,'match')
def val(w): return json.loads(base64.b64decode(read_until(w,'match_data')['data']))['value']
def op(w,m,code): send(w,{'match_data_send':{'match_id':m,'op_code':code,'data':base64.b64encode(b'{}').decode()}})
if mode=='ready': req('/healthcheck')
elif mode=='authenticate_two':
 m={n:req('/v2/account/authenticate/custom?create=true','POST',{'id':nonce+n})['token'] for n in ('alice','bob','other')}; assert len({decode(t)['uid'] for t in m.values()})==3; p.write_text(json.dumps(m))
else:
 m=json.loads(p.read_text()); a=connect(m['alice']); b=connect(m['bob']);
 try:
  if mode=='join_match':
   r=req('/v2/rpc/bcfixture_create','POST',json.dumps({'other':decode(m['bob'])['uid']}),m['alice']); m['match']=json.loads(r['payload'])['matchId']; assert join(a,m['match'])['match_id']==m['match']; assert join(b,m['match'])['match_id']==m['match']; assert val(a)==val(b)==0; p.write_text(json.dumps(m))
  elif mode=='legal_illegal_actions':
   join(a,m['match']); join(b,m['match']); assert val(a)==val(b)==0; op(a,m['match'],1); assert val(a)==val(b)==1; op(b,m['match'],2); assert val(a)==val(b)==1
  elif mode=='independent_state': join(a,m['match']); join(b,m['match']); assert val(a)==val(b)==1
  elif mode=='rejoin':
   join(a,m['match']); join(b,m['match']); assert val(a)==val(b)==1; b.close(); b=connect(m['bob']); join(b,m['match']); assert val(b)==1
  elif mode=='unauthorized_match_denied':
   x=connect(m['other']); send(x,{'cid':'denied','match_join':{'match_id':m['match']}}); deadline=time.monotonic()+20
   while time.monotonic()<deadline:
    r=json.loads(x.recv());
    if 'error' in r: break
    assert 'match' not in r,'NAKAMA_UNAUTHORIZED_JOIN'
   else: raise AssertionError('NAKAMA_DENIAL_MISSING')
   x.close()
  else: raise ValueError(mode)
 finally: a.close(); b.close()
print('BC01D_PASS')
