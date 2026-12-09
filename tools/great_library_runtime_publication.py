"""GLR02–04 isolated HTTP acceptance using disposable Main Computer wallet keys."""
from __future__ import annotations

import argparse
import base64
import concurrent.futures
import hashlib
import json
import secrets
import uuid
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request

from tools import great_library_runtime_smoke as smoke
from tools import great_library_runtime_persistence as persistence
from tools.great_library_compose import Stack

REPO=Path(__file__).resolve().parents[1]


def need(value, message):
    smoke.require(value,message)


class Client:
    def __init__(self,base):
        self.base=smoke.validate_base_url(base)

    def call(self,method,path,data=None,token=None,expect=200,raw=False):
        headers={'Accept':'application/json' if not raw else '*/*'}
        if token:
            headers['Authorization']='Bearer '+token
        payload=None
        if data is not None:
            headers['Content-Type']='application/json'
            payload=json.dumps(data,separators=(',',':')).encode()
        req=Request(self.base+'/api/v1'+path,data=payload,headers=headers,method=method)
        try:
            r=smoke.HTTP.open(req,timeout=25)
        except HTTPError as e:
            r=e
        with r:
            status=r.code
            body=r.read(12*1024*1024+1)
            need(len(body)<=12*1024*1024,'Oversized response')
            if expect is not None:
                need(status==expect,f'{method} {path}: expected {expect}, got {status}')
            if expect is None:
                return status
            if raw:
                need(r.headers.get('X-Content-Type-Options')=='nosniff','Missing download isolation')
                need('attachment' in r.headers.get('Content-Disposition',''),'Unsafe content disposition')
                return body
            return json.loads(body) if body else None


def asset(role,data,media='text/plain'):
    return {'role':role,'media_type':media,'sha256':hashlib.sha256(data).hexdigest(),'data_base64':base64.b64encode(data).decode()}


def verify_reader_after_restart(client, revoked_token, login_reader, reader_address, content_path, access):
    """Distinguish invalid authentication from a valid identity without entitlement."""
    client.call('GET','/auth/me',token=revoked_token,expect=401)
    client.call('GET',content_path,token=revoked_token,expect=401)
    fresh = login_reader()
    need(fresh != revoked_token,'Reauthentication reused a revoked credential')
    try:
        need(client.call('GET','/auth/me',token=fresh)['wallet_address']==reader_address,'Reauthenticated reader mismatch')
        access(fresh)
    finally:
        client.call('POST','/auth/logout',token=fresh)
    client.call('GET','/auth/me',token=fresh,expect=401)
    client.call('GET',content_path,token=revoked_token,expect=401)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-root',required=True,type=Path)
    parser.add_argument('--timeout',type=int,default=120)
    parser.add_argument('--build-timeout',type=int,default=900)
    args=parser.parse_args(argv)
    if min(args.timeout,args.build_timeout)<1:
        parser.error('Positive timeouts required')
    run=uuid.uuid4().hex
    report={'schema':'mc.glr04.publication.v1','status':'FAIL','run_id':run,'checks':{},'not_run':['live_wallet_ui','hub_membership_attestation','energy_credit_commerce','website_builder','coolify','production_load_and_security']}
    path=REPO/'runtime/reports/great_library_runtime'/run/'report.json'
    path.parent.mkdir(parents=True,exist_ok=True)
    stacks=[]

    def check(name,fn):
        print('GLR04 '+name+' BEGIN',flush=True)
        try:
            result=fn()
        except Exception as exc:
            report['checks'][name]={'status':'FAIL','reason':str(exc)}
            print('GLR04 '+name+' FAIL '+str(exc),flush=True)
            raise
        # Explicitly never place challenge messages, signatures or bearer tokens in reports.
        report['checks'][name]={'status':'PASS'}
        print('GLR04 '+name+' PASS',flush=True)
        return result

    try:
        root=args.runtime_root.resolve()
        need(not root.is_relative_to(REPO),'Runtime source must remain external')
        manifest=check('external-manifest',lambda:smoke.read_manifest(root))
        schema_version=manifest.get('schema_version')
        need(schema_version in (2,3,4,5) and manifest['deployment'].get('mode')=='compose','GLR02–04 runtime required')
        from main_computer.multisession_key_signing import private_key_to_address, sign_personal_message
        from main_computer.container_runtime import podman_command_cwd, resolve_container_runtime
        engine=resolve_container_runtime(cwd=REPO,require_compose=True)
        cwd=podman_command_cwd(REPO) if engine.runtime=='podman' else REPO
        keys=[secrets.randbelow(2**255-1)+1 for _ in range(2)]
        addresses=[private_key_to_address(k) for k in keys]
        def stack(suffix=''):
            # Project names are unique; no incumbent services or real wallets are accessed.
            s=Stack(engine,root,'mc-glr04-'+run+suffix,cwd,build_timeout=args.build_timeout,operators=[addresses[0]])
            stacks.append(s)
            return s
        source=stack()
        check('compose-clean-install',source.up)
        client=Client('http://127.0.0.1:'+str(check('loopback-binding',source.port)))
        smoke.verify_http(client.base,manifest,check,args.timeout)
        check('publication-schema-ready',lambda:persistence.poll(lambda:persistence.ready(client.base,True,schema_version),args.timeout))
        caps=client.call('GET','/runtime')['capabilities']
        need(all(caps.get(k) is True for k in ('identity_authorization','publication','catalogue')) and caps.get('energy_credit_commerce') is False,'Wrong capability declaration')
        scope=client.call('GET','/auth/scope')
        need(scope['network_scope']=='disposable-test','Wrong configured network')

        def challenge(i):
            return client.call('POST','/auth/challenge',{'wallet_address':addresses[i]})

        def proof(c,k):
            return {'challenge_id':c['challenge_id'],'signature':sign_personal_message(c['message'],k)}

        def login(i):
            c=challenge(i)
            parsed=json.loads(c['message'])
            need(all(parsed.get(k)==v for k,v in scope.items()) and parsed['wallet_address']==addresses[i] and parsed['purpose']=='authenticate-great-library','Challenge domain mismatch')
            body=client.call('POST','/auth/verify',proof(c,keys[i]))
            need(body['wallet_address']==addresses[i],'Wrong recovered identity')
            return body['access_token']

        check('anonymous-author-denied',lambda:client.call('PUT','/authors/me',{'display_name':'Anonymous'},expect=401))
        c=challenge(0)
        check('wrong-wallet-refused',lambda:client.call('POST','/auth/verify',proof(c,keys[1]),expect=401))
        changed=json.loads(c['message']);changed['network_scope']='different-network'
        check('wrong-signed-network-refused',lambda:client.call('POST','/auth/verify',{'challenge_id':c['challenge_id'],'signature':sign_personal_message(json.dumps(changed,sort_keys=True,separators=(',',':')),keys[0])},expect=401))
        payload=proof(c,keys[0])
        def concurrent_redeem():
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                outcomes=list(pool.map(lambda _:client.call('POST','/auth/verify',payload,expect=None),range(2)))
            need(sorted(outcomes)==[200,401],'Challenge redeemed more or less than once')
        check('concurrent-challenge-single-winner',concurrent_redeem)
        check('challenge-replay-refused',lambda:client.call('POST','/auth/verify',payload,expect=401))
        expired=challenge(0)
        def expire_challenge():
            cid=str(uuid.UUID(expired['challenge_id']))
            source.text('exec','-T','database','psql','-U','great_library','-d','great_library','-v','ON_ERROR_STOP=1','-c',f"UPDATE glr_challenges SET expires_at=now()-interval '1 minute' WHERE id='{cid}'")
            client.call('POST','/auth/verify',proof(expired,keys[0]),expect=401)
        check('expired-challenge-refused',expire_challenge)
        a=check('author-wallet-authentication',lambda:login(0))
        b=check('reader-wallet-authentication',lambda:login(1))
        def roles():
            need(client.call('GET','/auth/me',token=a)=={'wallet_address':addresses[0],'operator':True},'Author identity mismatch')
            need(client.call('GET','/auth/me',token=b)=={'wallet_address':addresses[1],'operator':False},'Reader identity mismatch')
            client.call('GET','/operator/status',token=a)
            client.call('GET','/operator/status',token=b,expect=403)
        check('operator-authorization',roles)
        def peer_scope():
            peer=stack('-peer')
            peer.up()
            remote=Client(peer.base())
            persistence.poll(lambda:persistence.ready(remote.base,True,schema_version),args.timeout)
            need(remote.call('GET','/auth/scope')['deployment_id']!=scope['deployment_id'],'Independent deployment identity collision')
            remote.call('GET','/auth/me',token=a,expect=401)
            foreign=remote.call('POST','/auth/challenge',{'wallet_address':addresses[0]})
            remote.call('POST','/auth/verify',{'challenge_id':foreign['challenge_id'],'signature':proof(challenge(0),keys[0])['signature']},expect=401)
        check('independent-runtime-scope-isolation',peer_scope)
        def expired_session():
            token=login(1)
            digest=hashlib.sha256(token.encode()).hexdigest()
            result=source.text('exec','-T','database','psql','-U','great_library','-d','great_library','-v','ON_ERROR_STOP=1','-c',f"UPDATE glr_sessions SET expires_at=now()-interval '1 minute' WHERE token_hash='{digest}'")
            need('UPDATE 1' in result,'Hashed session witness not found')
            client.call('GET','/auth/me',token=token,expect=401)
        check('hashed-session-expiry',expired_session)
        ap=check('author-registration',lambda:client.call('PUT','/authors/me',{'display_name':'Disposable Author'},token=a))
        bp=check('independent-author-registration',lambda:client.call('PUT','/authors/me',{'display_name':'Independent Reader'},token=b))
        need(ap['author_id']!=bp['author_id'],'Identity collision')
        pid=str(uuid.uuid4()); e1=str(uuid.uuid4());e2=str(uuid.uuid4())
        title='GlrWitness'+run
        pub={'publication_id':pid,'title':title,'description':'Library acceptance astronomy','collection':'Disposable series'}
        route='/publications/'+pid
        check('publication-register',lambda:client.call('POST','/publications',pub,token=a))
        check('publication-idempotent-retry',lambda:client.call('POST','/publications',pub,token=a))
        check('publication-conflicting-retry-denied',lambda:client.call('POST','/publications',{**pub,'title':'Changed'},token=a,expect=409))
        check('publication-cross-author-denied',lambda:client.call('POST','/publications',pub,token=b,expect=404))
        free=b'GLR04 free document '+run.encode(); restricted=b'GLR04 restricted edition '+run.encode(); preview=b'GLR04 public preview'
        body1={'edition_id':e1,'access_mode':'free','assets':[asset('content',free)]}
        check('cross-author-ingestion-denied',lambda:client.call('POST',route+'/editions',body1,token=b,expect=404))
        bad={**body1,'assets':[{**body1['assets'][0],'sha256':'0'*64}]}
        check('invalid-content-digest-denied',lambda:client.call('POST',route+'/editions',bad,token=a,expect=422))
        draft=check('edition-ingest',lambda:client.call('POST',route+'/editions',body1,token=a))
        def equal(actual,expected):
            need(actual==expected,'Witness mismatch')
        check('edition-idempotent-retry',lambda:equal(client.call('POST',route+'/editions',body1,token=a),draft))
        check('edition-conflicting-retry-denied',lambda:client.call('POST',route+'/editions',{**body1,'access_mode':'restricted'},token=a,expect=409))
        def hidden():
            client.call('GET',route,expect=404)
            client.call('GET','/editions/'+e1+'/content',expect=404)
            client.call('GET','/editions/'+e1+'/content',token=b,expect=404)
            equal(client.call('GET','/publications?q='+title)['items'],[])
            equal(client.call('GET','/editions/'+e1+'/content',token=a,raw=True),free)
        check('draft-non-disclosure',hidden)
        def signed(d,expected):
            m=json.loads(d['message'])
            need(m['publication_id']==pid and m['edition_id']==expected['edition_id'] and m['wallet_address']==addresses[0] and m['title']==title and m['access_mode']==expected['access_mode'] and all(m[k]==v for k,v in scope.items()),'Manifest identity mismatch')
            need(m['assets']==sorted([{k:x[k] for k in ('role','sha256','media_type')}|{'byte_length':len(base64.b64decode(x['data_base64']))} for x in expected['assets']],key=lambda x:x['role']),'Manifest content mismatch')
            return {'signature':sign_personal_message(d['message'],keys[0])}
        sig=signed(draft,body1)
        check('cross-author-publish-denied',lambda:client.call('POST','/editions/'+e1+'/publish',sig,token=b,expect=404))
        check('invalid-publication-signature-denied',lambda:client.call('POST','/editions/'+e1+'/publish',{'signature':sign_personal_message(draft['message'],keys[1])},token=a,expect=401))
        published=check('signed-publication-publish',lambda:client.call('POST','/editions/'+e1+'/publish',sig,token=a))
        need(published['published_at'] and published['signature']==sig['signature'],'Missing publication receipt')
        check('publication-publish-idempotence',lambda:equal(client.call('POST','/editions/'+e1+'/publish',sig,token=a),published))
        def discover():
            items=client.call('GET','/publications?'+urlencode({'q':title,'author_id':ap['author_id'],'collection':pub['collection']}))['items']
            need(len(items)==1 and items[0]['publication_id']==pid,'Search mismatch')
            need(client.call('GET','/authors/'+ap['author_id'])['display_name']=='Disposable Author','Author profile missing')
            need(any(c['name']==pub['collection'] for c in client.call('GET','/collections')['items']),'Collection missing')
            need(client.call('GET',route)['latest_edition_id']==e1,'Latest edition mismatch')
        check('catalogue-search-author-collection',discover)
        check('anonymous-free-content-integrity',lambda:equal(client.call('GET','/editions/'+e1+'/content',raw=True),free))
        body2={'edition_id':e2,'access_mode':'restricted','assets':[asset('content',restricted),asset('preview',preview)]}
        d2=check('second-edition-ingest',lambda:client.call('POST',route+'/editions',body2,token=a))
        check('second-edition-publish',lambda:client.call('POST','/editions/'+e2+'/publish',signed(d2,body2),token=a))
        def access(reader_token):
            need(client.call('GET',route)['latest_edition_id']==e2,'Latest edition not updated')
            equal(client.call('GET','/editions/'+e1+'/content',raw=True),free)
            client.call('GET','/editions/'+e2+'/content',expect=403)
            client.call('GET','/editions/'+e2+'/content',token=reader_token,expect=403)
            equal(client.call('GET','/editions/'+e2+'/content',token=a,raw=True),restricted)
            equal(client.call('GET','/editions/'+e2+'/assets/preview',raw=True),preview)
            equal([x['role'] for x in client.call('GET','/editions/'+e2+'/assets')['items']],['preview'])
        check('edition-history-and-restricted-distribution',lambda:access(b))
        def concurrent_editions():
            payloads=[{'edition_id':str(uuid.uuid4()),'access_mode':'restricted','assets':[asset('content',bytes([i]))]} for i in (1,2)]
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                rows=list(pool.map(lambda d:client.call('POST',route+'/editions',d,token=a),payloads))
            equal(sorted(r['edition_number'] for r in rows),[3,4])
        check('concurrent-edition-numbering',concurrent_editions)
        def immutable():
            for sql in (f"UPDATE editions SET access_mode='restricted' WHERE id='{e1}'",f"DELETE FROM edition_assets WHERE edition_id='{e1}'"):
                try:
                    source.text('exec','-T','database','psql','-U','great_library','-d','great_library','-v','ON_ERROR_STOP=1','-c',sql)
                except RuntimeError as exc:
                    need('immutable' in str(exc),'Unexpected immutability test failure')
                else:
                    raise RuntimeError('Published edition mutation permitted')
        check('database-published-edition-immutability',immutable)
        check('session-revocation',lambda:client.call('POST','/auth/logout',token=b))
        check('revoked-session-refused',lambda:client.call('GET','/auth/me',token=b,expect=401))
        def recreate():
            old=source.container_id('great-library')
            source.text('up','-d','--no-deps','--force-recreate','great-library',timeout=args.build_timeout)
            need(source.container_id('great-library')!=old,'Container was not recreated')
            client.base=source.base()
            persistence.poll(lambda:persistence.ready(client.base,True,schema_version),args.timeout)
        check('application-recreation',recreate)
        def recovery():
            equal(client.call('GET','/auth/scope'),scope)
            equal(client.call('GET','/auth/me',token=a)['wallet_address'],addresses[0])
            verify_reader_after_restart(client,b,lambda:login(1),addresses[1],'/editions/'+e2+'/content',access)
        check('restart-session-revocation-and-content-persistence',recovery)
        check('final-author-logout',lambda:client.call('POST','/auth/logout',token=a))
        check('final-author-session-refused',lambda:client.call('GET','/auth/me',token=a,expect=401))
        report['status']='PASS_IDENTITY_PUBLICATION_DISTRIBUTION'
    except Exception as exc:
        report['reason']=str(exc)
    finally:
        for i,s in reversed(list(enumerate(stacks))):
            try:
                check('cleanup-'+str(i),s.cleanup)
            except Exception:
                report['status']='FAIL'
        path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print('GLR04 '+report['status']+' report='+str(path),flush=True)
    return 0 if report['status']=='PASS_IDENTITY_PUBLICATION_DISTRIBUTION' else 1


if __name__=='__main__':
    raise SystemExit(main())
