import sys,json,urllib.request as u,urllib.error,pathlib,time
mode,pw,nonce=sys.argv[1:]; meta=pathlib.Path('/meta/ids.json')
def req(host,path,method='GET',body=None,key=pw,expected=(200,)):
 h={'X-API-Key':key,'Content-Type':'application/json'}
 try:
  with u.urlopen(u.Request('http://'+host+':8384/rest/'+path,headers=h,data=json.dumps(body).encode() if body is not None else None,method=method),timeout=10) as r: status=r.status; raw=r.read()
 except urllib.error.HTTPError as e: status=e.code; raw=e.read()
 assert status in expected,(status,expected); return json.loads(raw) if raw.strip().startswith((b'{',b'[')) else raw

def wait(fn):
 deadline=time.monotonic()+80
 while time.monotonic()<deadline:
  if fn(): return
  time.sleep(1)
 raise AssertionError('SYNCTHING_CONVERGENCE_TIMEOUT')
def path(n): return pathlib.Path('/'+n+'/sync/value.txt')
def equal(n,val): return path(n).exists() and path(n).read_text()==val
def configure(n,other,ids):
 d=req(n,'config/defaults/device'); d.update(deviceID=ids[other],name=other,addresses=['tcp://'+other+':22000']); req(n,'config/devices','POST',d,expected=(200,204)); f=req(n,'config/defaults/folder'); f.update(id='bcfixture',label='fixture',path='/var/syncthing/sync',devices=[{'deviceID':ids[n]},{'deviceID':ids[other]}],rescanIntervalS=1,fsWatcherEnabled=True); req(n,'config/folders','POST',f,expected=(200,204))
if mode=='ready':
 for n in ('left','right','stranger'): assert req(n,'system/status')['myID']
elif mode=='pair_peers':
 ids={n:req(n,'system/status')['myID'] for n in ('left','right','stranger')}; assert len(set(ids.values()))==3; meta.write_text(json.dumps(ids)); configure('left','right',ids); configure('right','left',ids)
 # Stranger explicitly tries to pair, but neither authorized peer adds it.
 configure('stranger','left',ids)
 wait(lambda:req('left','system/connections')['connections'].get(ids['right'],{}).get('connected',False))
elif mode=='sync_file':
 path('left').parent.mkdir(exist_ok=True); path('left').write_text(nonce); req('left','db/scan?folder=bcfixture','POST',expected=(200,204)); wait(lambda:equal('right',nonce))
elif mode=='independent_bytes': assert equal('left',nonce) and equal('right',nonce)
elif mode=='offline_change':
 ids=json.loads(meta.read_text()); req('left','system/pause?device='+ids['right'],'POST',expected=(200,204)); wait(lambda:not req('left','system/connections')['connections'].get(ids['right'],{}).get('connected',False)); path('left').write_text(nonce+'-next'); req('left','db/scan?folder=bcfixture','POST',expected=(200,204)); assert equal('right',nonce)
elif mode=='resume_convergence':
 ids=json.loads(meta.read_text()); req('left','system/resume?device='+ids['right'],'POST',expected=(200,204)); wait(lambda:equal('right',nonce+'-next'))
elif mode=='unapproved_peer_denied':
 ids=json.loads(meta.read_text()); assert not req('left','system/connections')['connections'].get(ids['stranger'],{}).get('connected',False); assert ids['stranger'] not in {x['deviceID'] for x in req('left','config/devices')}; assert not path('stranger').exists(); req('left','system/status',key='invalid-fixture-key',expected=(401,403))
else: raise ValueError(mode)
print('BC01D_PASS')
