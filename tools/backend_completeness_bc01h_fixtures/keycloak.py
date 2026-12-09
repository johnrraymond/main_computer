import sys,json,urllib.request as u,urllib.error,urllib.parse,pathlib,time,jwt
mode,pw,nonce=sys.argv[1:]; p=pathlib.Path('/data/token.json'); base='http://idp:8080'; issuer=base+'/realms/bcfixture'; tokenpath='/realms/bcfixture/protocol/openid-connect/token'
def req(path,method='GET',body=None,token=None,expected=(200,),form=False):
 h={'Content-Type':'application/x-www-form-urlencoded' if form else 'application/json'}
 if token: h['Authorization']='Bearer '+token
 raw=(urllib.parse.urlencode(body).encode() if form else json.dumps(body).encode()) if body is not None else None
 try:
  with u.urlopen(u.Request(base+path,headers=h,data=raw,method=method),timeout=15) as r: status=r.status; b=r.read()
 except urllib.error.HTTPError as e: status=e.code; b=e.read()
 assert status in expected,(status,expected); return json.loads(b or b'{}')
def admin(): return req('/realms/master/protocol/openid-connect/token','POST',{'client_id':'admin-cli','grant_type':'password','username':'admin','password':pw},form=True)['access_token']
def login(user='alice',password=pw): return req(tokenpath,'POST',{'client_id':'fixture','grant_type':'password','username':user,'password':password,'scope':'openid'},form=True)
def decode(token,**kwargs):
 key=jwt.PyJWKClient(issuer+'/protocol/openid-connect/certs').get_signing_key_from_jwt(token).key
 return jwt.decode(token,key,algorithms=['RS256'],issuer=issuer,options={'verify_aud':False},**kwargs)
def permits(token,required):
 try: claims=decode(token)
 except jwt.PyJWTError: return False
 return required in claims.get('realm_access',{}).get('roles',[])
if mode=='ready': assert admin()
elif mode=='issue_oidc':
 a=admin()
 req('/admin/realms','POST',{'realm':'bcfixture','enabled':True,'sslRequired':'none','accessTokenLifespan':60,'clients':[{'clientId':'fixture','publicClient':True,'directAccessGrantsEnabled':True,'standardFlowEnabled':False}], 'roles':{'realm':[{'name':'fixture-read'}]},'users':[{'username':'alice','firstName':'Alice','lastName':'Fixture','email':'alice@example.test','emailVerified':True,'enabled':True,'credentials':[{'type':'password','value':pw,'temporary':False}],'realmRoles':['fixture-read']},{'username':'bob','firstName':'Bob','lastName':'Fixture','email':'bob@example.test','emailVerified':True,'enabled':True,'credentials':[{'type':'password','value':pw,'temporary':False}]}]},a,expected=(201,))
 r=login()
 assert r['access_token'] and r['refresh_token'],'KEYCLOAK_TOKEN_MISSING'
 p.write_text(json.dumps(r))
elif mode=='signature_issuer':
 t=json.loads(p.read_text())['access_token']; c=decode(t); assert c['iss']==issuer and c['azp']=='fixture' and c['preferred_username']=='alice'
elif mode=='scope_enforcement':
 assert permits(login()['access_token'],'fixture-read'); assert not permits(login('bob')['access_token'],'fixture-read'); assert not permits(login()['access_token'],'fixture-write')
elif mode=='invalid_expired_denied':
 token=login()['access_token']; assert not permits(token[:-10]+'AAAAAAAAAA','fixture-read'); claims=decode(token); delay=claims['exp']-int(time.time())+1; assert 0<=delay<=65; time.sleep(delay); assert not permits(token,'fixture-read')
elif mode=='revoke_session':
 r=login(); a=admin(); user=req('/admin/realms/bcfixture/users?username=alice&exact=true',token=a)[0]; req('/admin/realms/bcfixture/users/'+user['id']+'/logout','POST',{},a,expected=(204,)); req(tokenpath,'POST',{'client_id':'fixture','grant_type':'refresh_token','refresh_token':r['refresh_token']},expected=(400,401),form=True); assert login()['access_token']
else: raise ValueError(mode)
print('BC01D_PASS')
