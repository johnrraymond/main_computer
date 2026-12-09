import json,sys,urllib.request,urllib.parse,time,hashlib
mode,pw,nonce,raw=sys.argv[1:]; acquired=json.loads(raw)
source='http://source:8000/'
def req(url,method='GET',data=None,headers=None,expected=(200,)):
    headers=dict(headers or {})
    if isinstance(data,(dict,list)): data=json.dumps(data).encode(); headers['Content-Type']='application/json'
    elif isinstance(data,str): data=data.encode()
    with urllib.request.urlopen(urllib.request.Request(url,data=data,headers=headers,method=method),timeout=30) as r:
        assert r.status in expected; body=r.read(); return json.loads(body) if body else None
m='http://meili:7700'; q='http://qdrant:6333'; mh={'Authorization':'Bearer '+pw}; qh={'api-key':pw}
def identity(doc): return hashlib.sha256((doc['source']+'\n'+doc['text']).encode()).hexdigest()
def valid(doc): return doc['source']==source and doc['id']==identity(doc)
def require_identity(doc):
    if not valid(doc): raise ValueError('FIXTURE_IDENTITY_MISMATCH')
    return doc
def embed(text):
    words=text.split(); return [words.count('quasar'),words.count('astronomy'),words.count('botany')]
def search():
    hit=req(m+'/indexes/bc_fixture/search','POST',{'q':nonce},mh)['hits']; assert len(hit)==1 and valid(hit[0]) and hit[0]==acquired
    points=req(q+'/collections/bc_fixture/points/search','POST',{'vector':embed(hit[0]['text']),'limit':1,'with_payload':True},qh)['result']
    assert len(points)==1 and points[0]['id']==1 and points[0]['payload']==hit[0] and valid(points[0]['payload']); return hit[0]
if mode=='ready':
    req(m+'/indexes',headers=mh); req(q+'/collections',headers=qh)
    # Functional browser readiness, not a health page.
    code='export default async ({page}) => { await page.goto('+json.dumps(source)+'); return {text: await page.$eval("#source", el => el.textContent), source: page.url()}; };'
    doc=req('http://browser:3000/chromium/function?'+urllib.parse.urlencode({'token':pw}),'POST',code,{'Content-Type':'application/javascript'}); assert doc=={'text':'quasar astronomy '+nonce,'source':source}
elif mode=='acquire':
    code='export default async ({page}) => { await page.goto('+json.dumps(source)+'); return {text: await page.$eval("#source", el => el.textContent), source: page.url()}; };'
    doc=req('http://browser:3000/chromium/function?'+urllib.parse.urlencode({'token':pw}),'POST',code,{'Content-Type':'application/javascript'}); assert doc=={'text':'quasar astronomy '+nonce,'source':source}; doc['id']=identity(doc); print(json.dumps(doc)); sys.exit(0)
elif mode=='index':
    require_identity(acquired); other={'source':source,'text':'botany tree'}; other['id']=identity(other)
    task=req(m+'/indexes/bc_fixture/documents?primaryKey=id','POST',[acquired,other],mh,(202,))['taskUid']
    for _ in range(50):
        status=req(m+'/tasks/'+str(task),headers=mh)['status']; assert status not in ('failed','canceled')
        if status=='succeeded': break
        time.sleep(.2)
    else: raise AssertionError('index timeout')
    req(q+'/collections/bc_fixture','PUT',{'vectors':{'size':3,'distance':'Cosine'}},qh)
    req(q+'/collections/bc_fixture/points?wait=true','PUT',{'points':[{'id':1,'vector':embed(acquired['text']),'payload':acquired},{'id':2,'vector':embed(other['text']),'payload':other}]},qh)
elif mode=='retrieve': search()
elif mode=='mismatch':
    # Actual retrieved record mutated by fixture, not a backend authorization test.
    doc=search(); altered={**doc,'source':'http://source:8000/wrong'}
    try: require_identity(altered)
    except ValueError as e: assert str(e)=='FIXTURE_IDENTITY_MISMATCH'
    else: raise AssertionError('mismatched identity accepted')
    assert search()==doc
else: raise ValueError('mode')
print('BC01D_PASS')
