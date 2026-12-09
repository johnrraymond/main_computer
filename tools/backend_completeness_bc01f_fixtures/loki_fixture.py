import sys,json,urllib.request,urllib.parse,urllib.error
mode,nonce,ts=sys.argv[1:]; ts=int(ts)
def request(path,tenant='lab-a',body=None):
    headers={'X-Scope-OrgID':tenant} if tenant else {}
    if body is not None: headers['Content-Type']='application/json'
    with urllib.request.urlopen(urllib.request.Request('http://loki:3100'+path,headers=headers,data=json.dumps(body).encode() if body is not None else None),timeout=10) as r: return r.status,r.read()
def query(tenant='lab-a',start=ts-1,end=ts+4):
    path='/loki/api/v1/query_range?'+urllib.parse.urlencode({'query':'{fixture="'+nonce+'",level="info"}','start':str(start),'end':str(end),'limit':'20','direction':'forward'})
    status,raw=request(path,tenant); data=json.loads(raw); assert status==200 and data['status']=='success'
    return sorted((int(t),v) for row in data['data']['result'] for t,v in row['values'])
if mode=='write':
    assert request('/ready')[0]==200
    streams=[{'stream':{'fixture':nonce,'level':'info'},'values':[[str(ts),nonce+' first'],[str(ts+2),nonce+' second']]},{'stream':{'fixture':nonce,'level':'debug'},'values':[[str(ts+1),'excluded']]}]
    assert request('/loki/api/v1/push',body={'streams':streams})[0]==204
elif mode=='query': assert query()==[(ts,nonce+' first'),(ts+2,nonce+' second')]
elif mode=='time': assert query(start=ts+1)==[(ts+2,nonce+' second')]
elif mode=='tenant':
    assert query('lab-b')==[]
    try: query('')
    except urllib.error.HTTPError as e: assert e.code==401
    else: raise AssertionError('missing tenant accepted')
    assert query()==[(ts,nonce+' first'),(ts+2,nonce+' second')]
else: raise ValueError('mode')
print('BC01D_PASS')
