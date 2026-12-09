import sys,json,urllib.request as u,urllib.error,concurrent.futures
mode,pw,nonce=sys.argv[1:]; base='http://vllm:8000/v1'
def req(path,body=None,key=pw,expected=(200,)):
 try:
  with u.urlopen(u.Request(base+path,data=json.dumps(body).encode() if body is not None else None,headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'}),timeout=60) as r: status=r.status; raw=r.read()
 except urllib.error.HTTPError as e: status=e.code; raw=e.read()
 assert status in expected,(status,expected);return json.loads(raw or b'{}')
def infer(key=pw):
 r=req('/completions',{'model':'bcfixture','prompt':'a b','temperature':0,'seed':42,'max_tokens':4,'ignore_eos':True},key); assert r['model']=='bcfixture' and r['usage']['completion_tokens']==4 and len(r['choices'])==1; return r['choices'][0]['text']
if mode=='model_load_identity': assert [x['id'] for x in req('/models')['data']]==['bcfixture']
elif mode=='bounded_inference': assert infer()==infer()
elif mode=='concurrent_inference':
 with concurrent.futures.ThreadPoolExecutor(2) as e: a,b=list(e.map(lambda _:infer(),range(2))); assert a==b
elif mode=='invalid_key_denied': req('/completions',{'model':'bcfixture','prompt':'a','max_tokens':2},'wrong-fixture-key',expected=(401,403)); assert isinstance(infer(),str)
else: raise ValueError(mode)
print('BC01D_PASS')
