import sys,json,urllib.request as u,urllib.error
mode,nonce,pw=sys.argv[1:]; base='http://flow:5678'
def req(path,method='GET',body=None,expected=(200,)):
 try:
  with u.urlopen(u.Request(base+path,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json'},method=method),timeout=15) as r: status=r.status; raw=r.read()
 except urllib.error.HTTPError as e: status=e.code; raw=e.read()
 assert status in expected,(status,expected); return json.loads(raw or b'{}')
if mode=='ready': req('/healthz')
elif mode=='setup': req('/rest/owner/setup','POST',{'email':'owner@example.test','firstName':'Fixture','lastName':'Owner','password':pw+'A1'},expected=(200,201))
elif mode=='webhook_transform':
 result=req('/webhook/bc01hfixture','POST',{'nonce':nonce,'n':6}); assert result=={'nonce':nonce,'value':42} or result==[{'nonce':nonce,'value':42}]
elif mode=='unauthorized_admin': req('/rest/workflows',expected=(401,403)); req('/rest/workflows/bc01hfixture','DELETE',expected=(401,403))
else: raise ValueError(mode)
print('BC01D_PASS')
