import sys,json,urllib.request as u,urllib.error,base64,datetime,uuid
mode,nonce,pw=sys.argv[1:]; root=str(uuid.uuid5(uuid.NAMESPACE_DNS,nonce)); child=str(uuid.uuid5(uuid.NAMESPACE_DNS,nonce+'-span')); now=datetime.datetime.now(datetime.timezone.utc).isoformat()
def req(path,method='GET',data=None,secret='lf_sk_'+pw,expected=(200,201,207)):
 auth=base64.b64encode(('lf_pk_'+nonce+':'+secret).encode()).decode(); h={'Authorization':'Basic '+auth,'Content-Type':'application/json'}
 try:
  with u.urlopen(u.Request('http://langfuse:3000/api/public'+path,data=json.dumps(data).encode() if data is not None else None,method=method,headers=h),timeout=15) as r: status=r.status; raw=r.read()
 except urllib.error.HTTPError as e: status=e.code; raw=e.read()
 assert status in expected,(status,expected); return json.loads(raw or b'{}')
if mode=='ready': req('/health')
elif mode=='trace_ingestion':
 batch=[{'id':str(uuid.uuid4()),'timestamp':now,'type':'trace-create','body':{'id':root,'name':'fixture','input':{'nonce':nonce}}},{'id':str(uuid.uuid4()),'timestamp':now,'type':'span-create','body':{'id':child,'traceId':root,'name':'child','startTime':now,'endTime':now,'input':{'nonce':nonce}}},{'id':str(uuid.uuid4()),'timestamp':now,'type':'generation-create','body':{'id':str(uuid.uuid5(uuid.NAMESPACE_DNS,nonce+'-gen')),'traceId':root,'parentObservationId':child,'name':'generation','startTime':now,'endTime':now,'model':'fixture','usage':{'input':3,'output':2,'total':5}}}]; r=req('/ingestion','POST',{'batch':batch}); assert not r.get('errors') and len(r.get('successes',[]))==3
elif mode=='independent_parent_child':
 t=req('/traces/'+root); assert t['id']==root and t['input']['nonce']==nonce; s=req('/observations/'+child); assert s['traceId']==root and s['input']['nonce']==nonce; g=req('/observations/'+str(uuid.uuid5(uuid.NAMESPACE_DNS,nonce+'-gen'))); assert g['parentObservationId']==child and g['traceId']==root and g.get('usage',{}).get('total')==5
elif mode=='invalid_project_denied': req('/traces/'+root,secret='invalid-fixture',expected=(401,403))
else: raise ValueError(mode)
print('BC01D_PASS')
