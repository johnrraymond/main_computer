import sys,hashlib,json,time,urllib.request as u,urllib.error
mode,pw,nonce,host=sys.argv[1:]; trace=hashlib.sha256(nonce.encode()).hexdigest()[:32]; parent='1111111111111111'; child='2222222222222222'
def req(url,body=None,headers=None,expected=(200,)):
 try:
  with u.urlopen(u.Request(url,data=json.dumps(body).encode() if body else None,headers=headers or {}),timeout=10) as r: status=r.status; raw=r.read()
 except urllib.error.HTTPError as e: status=e.code; raw=e.read()
 assert status in expected,(status,expected); return raw
if mode=='ready': req('http://jaeger:16686/')
elif mode=='trace_ingestion':
 now=time.time_ns(); spans=[{'traceId':trace,'spanId':parent,'name':'fixture-root','kind':1,'startTimeUnixNano':str(now-10000000),'endTimeUnixNano':str(now)},{'traceId':trace,'spanId':child,'parentSpanId':parent,'name':'fixture-child','kind':1,'startTimeUnixNano':str(now-8000000),'endTimeUnixNano':str(now-1000000)}]; data={'resourceSpans':[{'resource':{'attributes':[{'key':'service.name','value':{'stringValue':'bcfixture'}}]},'scopeSpans':[{'scope':{'name':'bcfixture'},'spans':spans}]}]}; raw=req('http://jaeger:4318/v1/traces',data,{'Content-Type':'application/json'}); assert not json.loads(raw or b'{}').get('partialSuccess',{}).get('rejectedSpans',0)
elif mode=='independent_trace':
 raw=req('http://gateway:8000/api/traces/'+trace,headers={'Authorization':'Bearer '+pw}); spans=json.loads(raw)['data'][0]['spans']; by={s['spanID']:s for s in spans}; assert set(by)=={parent,child}; assert by[parent]['operationName']=='fixture-root' and by[child]['operationName']=='fixture-child'; assert any(x['spanID']==parent and x['refType']=='CHILD_OF' for x in by[child]['references']); assert by[parent]['startTime']<=by[child]['startTime'] and by[child]['duration']>0
elif mode=='boundary_denial': req('http://gateway:8000/api/traces/'+trace,headers={'Authorization':'Bearer wrong-fixture'},expected=(403,)); req('http://gateway:8000/api/traces/'+trace,expected=(403,))
else: raise ValueError(mode)
print('BC01D_PASS')
