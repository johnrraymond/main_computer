import sys,json,pathlib,time,uuid,urllib.request as u,urllib.error,websocket
mode,pw,nonce=sys.argv[1:]; p=pathlib.Path('/data/kernel'); base='http://gateway:8888'; headers={'Authorization':'token '+pw,'Content-Type':'application/json'}
def req(path,method='GET',body=None,auth=True,expected=(200,)):
 h=headers if auth else {'Authorization':'token invalid-fixture'}
 try:
  with u.urlopen(u.Request(base+path,data=json.dumps(body).encode() if body is not None else None,headers=h,method=method),timeout=25) as r: status=r.status; raw=r.read()
 except urllib.error.HTTPError as e: status=e.code; raw=e.read()
 assert status in expected,(status,expected); return json.loads(raw or b'{}')
def connect(): return websocket.create_connection('ws://gateway:8888/api/kernels/'+p.read_text()+'/channels?session_id='+uuid.uuid4().hex,header=['Authorization: token '+pw],timeout=30)
def send(ws,code):
 mid=uuid.uuid4().hex; ws.send(json.dumps({'header':{'msg_id':mid,'username':'fixture','session':uuid.uuid4().hex,'msg_type':'execute_request','version':'5.3'},'parent_header':{},'metadata':{},'content':{'code':code,'silent':False,'store_history':True,'user_expressions':{},'allow_stdin':False,'stop_on_error':True},'channel':'shell','buffers':[]})); return mid
def collect(ws,mid,interrupt=False):
 deadline=time.monotonic()+45; vals=[]; errors=[]
 while time.monotonic()<deadline:
  msg=json.loads(ws.recv());
  if msg.get('parent_header',{}).get('msg_id')!=mid: continue
  typ=msg.get('msg_type',msg.get('header',{}).get('msg_type')); c=msg['content']
  if typ=='execute_result': vals.append(c['data']['text/plain'])
  if typ=='error': errors.append(c['ename'])
  if typ=='status' and c['execution_state']=='idle': break
 else: raise AssertionError('GATEWAY_IDLE_TIMEOUT')
 if interrupt: assert 'KeyboardInterrupt' in errors
 else: assert not errors
 return vals
if mode=='ready': assert 'fixture' in req('/api/kernelspecs')['kernelspecs']
elif mode=='launch_kernel':
 r=req('/api/kernels','POST',{'name':'fixture','env':{'KERNEL_USERNAME':'fixture'}},expected=(201,)); p.write_text(r['id']); assert req('/api/kernels/'+r['id'])['id']==r['id']
elif mode=='remote_execute':
 ws=connect(); assert collect(ws,send(ws,'import socket\nfixture='+repr(nonce)+'\n(6*7, socket.gethostname())'))==["(42, 'gateway')"]; ws.close()
elif mode=='independent_state':
 ws=connect(); assert collect(ws,send(ws,'fixture'))==[repr(nonce)]; ws.close()
elif mode=='interrupt':
 ws=connect(); mid=send(ws,'import time\ntime.sleep(90)');
 while True:
  m=json.loads(ws.recv());
  if m.get('parent_header',{}).get('msg_id')==mid and m.get('content',{}).get('execution_state')=='busy': break
 req('/api/kernels/'+p.read_text()+'/interrupt','POST',{},expected=(204,)); collect(ws,mid,True); assert collect(ws,send(ws,'6*7'))==['42']; ws.close()
elif mode=='delete_and_deny':
 req('/api/kernels',auth=False,expected=(401,403)); req('/api/kernels/'+p.read_text(),'DELETE',expected=(204,)); req('/api/kernels/'+p.read_text(),expected=(404,))
else: raise ValueError(mode)
print('BC01D_PASS')
