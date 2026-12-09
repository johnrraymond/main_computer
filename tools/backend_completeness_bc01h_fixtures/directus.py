"""Independent API clients for the incumbent Directus 11.5.1 SQLite fixture."""
import sys,json,pathlib,urllib.request as u,urllib.error
mode,nonce,pw=sys.argv[1:]
p=pathlib.Path('/data/meta.json')
base='http://directus:8055'

def req(path,method='GET',data=None,token=None,expected=(200,)):
    h={'Content-Type':'application/json'}
    if token: h['Authorization']='Bearer '+token
    try:
        with u.urlopen(u.Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers=h,method=method),timeout=15) as r:
            status=r.status; raw=r.read()
    except urllib.error.HTTPError as e:
        status=e.code; raw=e.read()
    assert status in expected,(status,expected)
    # An expected denial need not have a JSON body; never interpret it as data.
    if status>=400 or status==204: return None
    return json.loads(raw or b'{}').get('data')

def admin(): return req('/auth/login','POST',{'email':'admin@example.com','password':pw})['access_token']
def reader(): return req('/auth/login','POST',{'email':'reader@example.com','password':pw})['access_token']
def item(): return '/items/bc_fixture/'+p.read_text()

def verify_admin():
    r=req(item(),token=admin())
    assert r['value']==nonce and r['secret']=='synthetic-hidden'

def verify_reader():
    r=req(item(),token=reader())
    assert r['value']==nonce and 'secret' not in r
    req(item()+'?fields=secret',token=reader(),expected=(403,))

def verify_denied():
    req(item(),'PATCH',{'value':'forbidden'},reader(),expected=(403,))
    req(item(),'PATCH',{'value':'forbidden'},expected=(401,403))
    verify_admin()

if mode=='ready':
    assert admin()
elif mode=='collection_create':
    a=admin()
    req('/collections','POST',{'collection':'bc_fixture','meta':{},'schema':{},'fields':[{'field':'id','type':'integer','meta':{'hidden':True},'schema':{'is_primary_key':True,'has_auto_increment':True}},{'field':'value','type':'string','schema':{}},{'field':'secret','type':'string','schema':{}}]},a)
    role=req('/roles','POST',{'name':'Fixture reader'},a)['id']
    policy=req('/policies','POST',{'name':'Fixture read policy','admin_access':False,'app_access':False},a)['id']
    req('/access','POST',{'role':role,'policy':policy},a)
    req('/permissions','POST',{'policy':policy,'collection':'bc_fixture','action':'read','permissions':{},'fields':['id','value']},a)
    req('/users','POST',{'email':'reader@example.com','password':pw,'role':role,'status':'active'},a)
elif mode=='api_write_read':
    r=req('/items/bc_fixture','POST',{'value':nonce,'secret':'synthetic-hidden'},admin())
    p.write_text(str(r['id']))
    verify_admin()
elif mode=='role_field_permissions':
    verify_reader()
elif mode=='unauthorized_write':
    verify_denied()
elif mode=='restart_read':
    # Separate client, fresh tokens, original identity and both access controls.
    verify_reader()
    verify_denied()
else: raise ValueError(mode)
print('BC01D_PASS')
