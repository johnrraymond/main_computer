import sys,json,pathlib,hashlib,urllib.request as u,urllib.error,time
mode,nonce=sys.argv[1:]; p=pathlib.Path('/data/model.gguf'); base='http://ollama:11434'; model='bcfixture:latest'
def req(path,body=None,expected=(200,),raw=None):
 try:
  with u.urlopen(u.Request(base+path,data=raw if raw is not None else json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/octet-stream' if raw is not None else 'application/json'}),timeout=75) as r: status=r.status; b=r.read()
 except urllib.error.HTTPError as e: status=e.code; b=e.read()
 assert status in expected,(status,expected); return json.loads(b or b'{}')
def gen():
 r=req('/api/generate',{'model':model,'prompt':'a b','raw':True,'stream':False,'options':{'temperature':0,'seed':42,'num_predict':4,'num_ctx':64}}); assert r['done'] and r['model']==model and 0<r['eval_count']<=4; return r['response']
if mode=='ready': assert req('/api/version')['version']
elif mode=='model_import_identity':
 digest='sha256:'+hashlib.sha256(p.read_bytes()).hexdigest(); req('/api/blobs/'+digest,raw=p.read_bytes(),expected=(200,201)); r=req('/api/create',{'model':model,'files':{'model.gguf':digest},'stream':False}); assert r['status']=='success'; tags=req('/api/tags')['models']; assert len(tags)==1 and tags[0]['name']==model and tags[0]['digest']; pathlib.Path('/data/digest').write_text(tags[0]['digest']); assert req('/api/show',{'model':model})['model_info']['general.architecture']=='llama'
elif mode=='bounded_generation': pathlib.Path('/data/output').write_text(gen())
elif mode=='independent_inference': assert gen()==pathlib.Path('/data/output').read_text()
elif mode=='embedding_and_unload':
 r=req('/api/embed',{'model':model,'input':'a b','keep_alive':0}); assert len(r['embeddings'])==1 and len(r['embeddings'][0])==32; req('/api/generate',{'model':model,'keep_alive':0,'stream':False});
 for _ in range(20):
  if not req('/api/ps')['models']: break
  time.sleep(.5)
 else: raise AssertionError('OLLAMA_UNLOAD_MISSING')
elif mode=='no_external_pull':
 tags=req('/api/tags')['models']; assert len(tags)==1 and tags[0]['name']==model and tags[0]['digest']==pathlib.Path('/data/digest').read_text()
else: raise ValueError(mode)
print('BC01D_PASS')
