import sys,json,pathlib,urllib.request as u,urllib.error,urllib.parse
from playwright.sync_api import sync_playwright
mode,nonce=sys.argv[1:]; p=pathlib.Path('/data/session.json'); base='http://steel:3000'
def req(path,method='GET',body=None,expected=(200,201,204)):
 try:
  with u.urlopen(u.Request(base+path,data=json.dumps(body).encode() if body is not None else None,method=method,headers={'Content-Type':'application/json'}),timeout=20) as r: status=r.status; raw=r.read()
 except urllib.error.HTTPError as e: status=e.code; raw=e.read()
 assert status in expected,(status,expected); return json.loads(raw or b'{}')
def session(): return json.loads(p.read_text())
def cdp():
 raw=session()['websocketUrl']; v=urllib.parse.urlsplit(raw); assert v.scheme in ('ws','wss'); return urllib.parse.urlunsplit(('ws','steel:'+str(v.port or 3000),v.path,v.query,''))
if mode=='ready': req('/v1/sessions')
elif mode=='create_session':
 s=req('/v1/sessions','POST',{}); assert s['id'] and s['websocketUrl']; p.write_text(json.dumps(s))
elif mode in ('dom_interaction','reconnect_state'):
 with sync_playwright() as pw:
  b=pw.chromium.connect_over_cdp(cdp(),timeout=30000); context=b.contexts[0];
  if mode=='dom_interaction':
   page=context.pages[0] if context.pages else context.new_page(); page.goto('http://source:8000/'); page.locator('#go').click(); assert page.locator('#out').inner_text()==nonce; context.add_cookies([{'name':'fixture','value':nonce,'url':'http://source:8000/'}]); assert page.evaluate('localStorage.getItem("fixture")')==nonce
  else:
   page=next(x for x in context.pages if x.url=='http://source:8000/'); assert page.evaluate('localStorage.getItem("fixture")')==nonce and any(x['name']=='fixture' and x['value']==nonce for x in context.cookies()); assert page.locator('#out').inner_text()==nonce
  # Stop client transport without closing the browser session.
elif mode=='destroy_and_deny':
 sid=session()['id']; req('/v1/sessions/'+sid+'/release','POST',{}); req('/v1/sessions/'+sid+'/release','POST',{},expected=(200,201,204,400,404,409,410));
 with sync_playwright() as pw:
  try:
   b=pw.chromium.connect_over_cdp(cdp(),timeout=7000)
  except Exception: pass
  else: raise AssertionError('STEEL_RELEASED_SESSION_REACHABLE')
 req('/v1/sessions'); fresh=req('/v1/sessions','POST',{}); assert fresh['id']!=sid; req('/v1/sessions/'+fresh['id']+'/release','POST',{})
else: raise ValueError(mode)
print('BC01D_PASS')
