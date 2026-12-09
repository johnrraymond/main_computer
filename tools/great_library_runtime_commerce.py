"""GLR05B-C disposable exchange and sale acceptance; actual MC Hub code, no live funds."""
from __future__ import annotations
import argparse
import concurrent.futures
import json
import secrets
import tempfile
import time
import uuid
from pathlib import Path
from tools import great_library_runtime_smoke as smoke, great_library_runtime_persistence as persistence
from tools.great_library_compose import Stack
from tools.great_library_runtime_publication import Client,asset,need
from tools.great_library_hub_witness import HubWitness

REPO=Path(__file__).resolve().parents[1]
POLICY='glr05bc-disposable-1-to-1-v1'

def canonical(body): return json.dumps(body,sort_keys=True,separators=(',',':'),ensure_ascii=True)
def offer_message(scope,eid,oid,seller,amount):
    return canonical({'schema':'mcwp.great-library.cc-offer.v1',**scope,'policy_id':POLICY,'currency':'CC',
                      'edition_id':eid,'offer_id':oid,'seller':seller,'amount_atomic':str(amount)})
def purchase_message(scope,offer,buyer,operation):
    return canonical({'schema':'mcwp.great-library.cc-purchase.v1',**scope,'policy_id':POLICY,'currency':'CC','buyer':buyer,'operation_id':operation,
                      **{k:offer[k] for k in ('offer_id','edition_id','seller','amount_atomic')}})

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-root',required=True,type=Path)
    parser.add_argument('--timeout',type=int,default=120)
    parser.add_argument('--build-timeout',type=int,default=900)
    parser.add_argument('--recovery',action='store_true',help='Also verify automatic reconciliation and stale restore fencing')
    args=parser.parse_args(argv)
    if min(args.timeout,args.build_timeout)<1: parser.error('Positive timeouts required')
    run=uuid.uuid4().hex
    report={'schema':'mc.glr05bc.commerce.v1','status':'FAIL','run_id':run,'fixture_only':True,'production_enabled':False,
            'settlement_authority':'MC StableHubPayoutLedgerDirectory / disposable local JSON store / status-only HTTP witness',
            'checks':{},'not_run':['deployed_hub_http_and_tls','foundationdb_settlement','real_worker_earnings','production_issuance','production_policy_approval','automatic_background_reconciliation','restore_fencing','production_privilege_separation','coolify']}
    path=REPO/'runtime/reports/great_library_runtime'/run/'report.json'; path.parent.mkdir(parents=True,exist_ok=True)
    stacks=[]; hub=None; temp=None
    def check(name,fn):
        start=time.monotonic(); print('GLR05BC '+name+' BEGIN',flush=True)
        try: result=fn()
        except Exception as exc:
            # Client status mismatches contain only method/path and status. Do not
            # serialize arbitrary container output which may contain credentials.
            reason=str(exc) if isinstance(exc,AssertionError) or str(exc).startswith(('GET /','POST /','PUT /')) else type(exc).__name__
            report['checks'][name]={'status':'FAIL','reason':reason,'elapsed_ms':round((time.monotonic()-start)*1000)}
            print('GLR05BC '+name+' FAIL '+reason,flush=True); raise
        report['checks'][name]={'status':'PASS','elapsed_ms':round((time.monotonic()-start)*1000)}
        print('GLR05BC '+name+' PASS',flush=True); return result
    def equal(a,b): need(a==b,'Unexpected commerce result')
    try:
        root=args.runtime_root.resolve(); need(not root.is_relative_to(REPO),'External runtime required')
        manifest=check('manifest',lambda:smoke.read_manifest(root)); need(manifest['schema_version'] in (4,5),'GLR05BC schema required')
        from main_computer.multisession_key_signing import private_key_to_address,sign_personal_message
        from main_computer.org_credit_transfer import canonical_transfer_intent
        from main_computer.container_runtime import resolve_container_runtime
        engine=resolve_container_runtime(cwd=REPO,require_compose=True)
        need(engine.runtime=='docker','GLR05BC Docker Desktop host gateway required')
        keys=[secrets.randbelow(2**255-1)+1 for _ in range(4)]
        addresses=[private_key_to_address(k) for k in keys]
        temp=tempfile.TemporaryDirectory(prefix='mc-glr05bc-hub-')
        hub=check('isolated-hub-authority',lambda:HubWitness(REPO,Path(temp.name)/'hub.json',addresses[3]))
        def stack(suffix=''):
            s=Stack(engine,root,'mc-glr05-'+run+suffix,REPO,build_timeout=args.build_timeout,operators=[addresses[0]])
            stacks.append(s)
            config=json.loads(s.override.read_text()); config['services']['great-library']['environment'].update(hub.env())
            s.override.write_text(json.dumps(config),encoding='utf-8'); return s
        source=stack(); check('compose-clean-install',source.up); c=Client(source.base())
        smoke.verify_http(c.base,manifest,check,args.timeout)
        check('commerce-schema-ready',lambda:persistence.poll(lambda:persistence.ready(c.base,True,manifest['schema_version']),args.timeout))
        scope=c.call('GET','/auth/scope'); equal(scope['network_scope'],'disposable-test')
        report['scope']=scope
        def login(client,i):
            challenge=client.call('POST','/auth/challenge',{'wallet_address':addresses[i]})
            expected=json.loads(challenge['message']); equal(expected['wallet_address'],addresses[i]); equal(expected['network_scope'],'disposable-test')
            return client.call('POST','/auth/verify',{'challenge_id':challenge['challenge_id'],'signature':sign_personal_message(challenge['message'],keys[i])})['access_token']
        tokens=check('wallet-authentication',lambda:[login(c,i) for i in range(3)])
        def sql(statement,db=source): return db.text('exec','-T','database','psql','-X','-qAt','-U','great_library','-d','great_library','-v','ON_ERROR_STOP=1','-c',statement)
        def bal(i): return int(c.call('GET','/culturecoin/balance',token=tokens[i])['balance_atomic'])
        def reconcile(expected,supply,exchanges,purchases):
            equal([bal(i) for i in range(3)],expected)
            equal(int(sql('SELECT supply FROM cc_supply')),supply); equal(int(sql('SELECT coalesce(sum(balance),0) FROM cc_balances')),supply)
            equal(int(sql('SELECT count(*) FROM cc_exchange_receipts')),exchanges); equal(int(sql('SELECT count(*) FROM cc_purchases')),purchases)
            equal(int(sql('SELECT count(*) FROM cc_journal')),exchanges+purchases)
        qpath='/culturecoin/exchange-quotes'
        def request_quote(amount,op=None,expect=200,i=1,client=c,token=None):
            return client.call('POST',qpath,{'quote_id':str(op or uuid.uuid4()),'energy_credit_wei':str(amount)},token=token or tokens[i],expect=expect)
        def claim(q,expect=200,signature=None,i=1):
            return c.call('POST',qpath+'/'+q['quote_id']+'/claim',{'signature':signature or sign_personal_message(q['message'],keys[i])},token=tokens[i],expect=expect)
        def locked():
            status=c.call('GET','/culturecoin/status'); need(not status['production_enabled'] and status['mode']=='locked','Production lock missing')
            request_quote(100,expect=503); reconcile([0,0,0],0,0,0)
        if manifest['schema_version']>=5: source.text('exec','-T','great-library','python','-m','library.fence','initialize-disposable')
        check('production-lock-zero-supply',locked)
        # No direct CC fixture funding: only verified Hub settlement may issue CC here.
        sql('UPDATE cc_ledger_control SET fixture_enabled=true WHERE singleton')
        check('fixture-hub-funding',lambda:hub.seed(addresses[1],'1'))
        q=check('exchange-quote',lambda:request_quote(100))
        stale=None
        if args.recovery:
            need(manifest['schema_version']>=5,'GLR05DE schema required')
            stale=check('pre-issuance-database-backup',lambda:source.compose('exec','-T','database','sh','-c','export PGPASSWORD="$POSTGRES_PASSWORD"; exec pg_dump -h 127.0.0.1 -U great_library -d great_library -Fc',timeout=120))
        def validate_quote():
            equal(q['policy_id'],POLICY); equal(q['amount_atomic'],'100'); equal(q['message'],canonical_transfer_intent(q['intent']))
            equal(q['intent']['transfer_id'],scope['deployment_id']+':'+q['quote_id']); equal(q['intent']['wallet_address'],addresses[1]); equal(q['intent']['recipient_wallet_address'],addresses[3]); equal(q['intent']['credit_wei'],'100'); equal(q['intent']['cluster_id'],hub.cluster); equal(q['intent']['chain_id'],hub.chain)
            equal(request_quote(100,q['quote_id']),q); request_quote(101,q['quote_id'],expect=409)
            claim(q,expect=401,signature=sign_personal_message(q['message'],keys[2])); claim(q,expect=404,i=2)
            claim(q,expect=409); reconcile([0,0,0],0,0,0)
        check('quote-binding-and-unsettled-refusal',validate_quote)
        def settlement():
            signature=sign_personal_message(q['message'],keys[1]); receipt=hub.transfer(q['intent'],signature)
            equal(receipt['status'],'confirmed'); equal(hub.transfer(q['intent'],signature),receipt)
            equal(hub.available(addresses[1]),10**18-100); equal(hub.available(addresses[3]),100)
            return receipt
        receipt=check('actual-hub-ledger-debit-and-treasury-credit',settlement)
        def unavailable():
            hub.unavailable=True
            try: claim(q,expect=503); reconcile([0,0,0],0,0,0)
            finally: hub.unavailable=False
        check('settled-but-authority-unavailable-no-issuance',unavailable)
        def issue():
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                results=list(pool.map(lambda _:claim(q),range(2)))
            equal(results[0],results[1]); equal(results[0]['receipt_id'],receipt['receipt_id']); equal(results[0]['amount_atomic'],'100')
            equal(claim(q),results[0]); reconcile([0,100,0],100,1,0)
            return results[0]
        issued=check('authoritative-status-issuance-concurrent-retry',issue)
        def cross_deployment():
            peer=stack('-peer'); peer.up(); remote=Client(peer.base()); persistence.poll(lambda:persistence.ready(remote.base,True,manifest['schema_version']),args.timeout)
            ps=remote.call('GET','/auth/scope'); need(ps['deployment_id']!=scope['deployment_id'],'Duplicate deployment')
            pt=login(remote,1)
            if manifest['schema_version']>=5: peer.text('exec','-T','great-library','python','-m','library.fence','initialize-disposable')
            sql('UPDATE cc_ledger_control SET fixture_enabled=true WHERE singleton',peer)
            newq=request_quote(100,q['quote_id'],client=remote,token=pt)
            need(newq['intent']['transfer_id']!=q['intent']['transfer_id'],'Cross-deployment intent collision')
            remote.call('POST',qpath+'/'+q['quote_id']+'/claim',{'signature':sign_personal_message(q['message'],keys[1])},token=pt,expect=401)
            equal(remote.call('GET','/culturecoin/balance',token=pt)['balance_atomic'],'0')
        check('independent-deployment-receipt-refused',cross_deployment)
        c.call('PUT','/authors/me',{'display_name':'Disposable GLR05 author'},token=tokens[0])
        pid=str(uuid.uuid4()); c.call('POST','/publications',{'publication_id':pid,'title':'GLR05 commerce witness'},token=tokens[0])
        def publish():
            eid=str(uuid.uuid4()); text=('restricted '+eid).encode(); preview=b'public preview'
            draft=c.call('POST','/publications/'+pid+'/editions',{'edition_id':eid,'access_mode':'restricted','assets':[asset('content',text),asset('preview',preview)]},token=tokens[0])
            c.call('POST','/editions/'+eid+'/publish',{'signature':sign_personal_message(draft['message'],keys[0])},token=tokens[0]); return eid,text
        eid,text=check('publish-restricted-edition',publish)
        def offering(edition,price):
            oid=str(uuid.uuid4()); route='/editions/'+edition+'/offering'; message=offer_message(scope,edition,oid,addresses[0],price)
            body={'offer_id':oid,'amount_atomic':str(price),'signature':sign_personal_message(message,keys[0])}
            c.call('PUT',route,body,token=tokens[2],expect=404)
            c.call('PUT',route,{**body,'signature':sign_personal_message(message,keys[1])},token=tokens[0],expect=401)
            result=c.call('PUT',route,body,token=tokens[0]); equal(c.call('PUT',route,body,token=tokens[0]),result); equal(c.call('GET',route),result)
            changed={'offer_id':oid,'amount_atomic':str(price+1),'signature':sign_personal_message(offer_message(scope,edition,oid,addresses[0],price+1),keys[0])}
            c.call('PUT',route,changed,token=tokens[0],expect=409)
            return result
        offer=check('author-signed-immutable-offering',lambda:offering(eid,60))
        content='/editions/'+eid+'/content'
        def before():
            c.call('GET',content,expect=403); c.call('GET',content,token=tokens[1],expect=403)
            equal(c.call('GET','/editions/'+eid+'/assets/preview',raw=True),b'public preview')
            equal(c.call('GET','/culturecoin/entitlements',token=tokens[1])['items'],[])
        check('paid-content-denied-before-purchase',before)
        def payload(offer,i=1,op=None):
            op=str(op or uuid.uuid4()); return {'offer_id':offer['offer_id'],'operation_id':op,'signature':sign_personal_message(purchase_message(scope,offer,addresses[i],op),keys[i])}
        def buy(p,i=1,expect=200): return c.call('POST','/culturecoin/purchases',p,token=tokens[i],expect=expect)
        p=payload(offer)
        def purchase():
            buy(payload(offer,2),i=2,expect=409); buy(payload(offer,0),i=0,expect=422)
            buy({**p,'signature':sign_personal_message(purchase_message(scope,offer,addresses[1],p['operation_id']),keys[2])},expect=401)
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool: results=list(pool.map(lambda _:buy(p),range(2)))
            equal(results[0],results[1]); equal(buy(p),results[0]); buy(payload(offer),expect=409)
            reconcile([60,40,0],100,1,1); return results[0]
        bought=check('atomic-purchase-author-credit-entitlement-idempotence',purchase)
        def read():
            equal(c.call('GET',content,token=tokens[1],raw=True),text)
            c.call('GET',content,token=tokens[2],expect=403); c.call('GET',content,expect=403)
            equal(c.call('GET','/culturecoin/entitlements',token=tokens[1])['items'],[{'edition_id':eid,'offer_id':offer['offer_id'],'operation_id':p['operation_id']}])
        check('paid-content-authorized-only-to-buyer',read)
        def race():
            a,_=publish(); b,_=publish(); offers=[offering(a,40),offering(b,40)]; ps=[payload(o) for o in offers]
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool: result=list(pool.map(lambda pp:buy(pp,expect=None),ps))
            equal(sorted(result),[200,409]); reconcile([100,0,0],100,1,2)
            winner=result.index(200); c.call('GET','/editions/'+[a,b][winner]+'/content',token=tokens[1],raw=True); c.call('GET','/editions/'+[a,b][1-winner]+'/content',token=tokens[1],expect=403)
        check('concurrent-purchase-double-spend-prevention',race)
        def db_guards():
            for stmt in ['UPDATE cc_purchases SET operation_id=gen_random_uuid()','DELETE FROM cc_exchange_receipts','TRUNCATE cc_offers CASCADE']:
                try: sql(stmt)
                except RuntimeError as exc: need('CC_JOURNAL_APPEND_ONLY' in str(exc),'Unexpected refusal')
                else: raise RuntimeError('Mutable commerce evidence')
            reconcile([100,0,0],100,1,2)
        check('database-commerce-evidence-immutable',db_guards)
        def restart():
            old=source.container_id('great-library'); source.text('up','-d','--no-deps','--force-recreate','great-library',timeout=args.build_timeout)
            need(source.container_id('great-library')!=old,'Container not recreated'); c.base=source.base(); persistence.poll(lambda:persistence.ready(c.base,True,manifest['schema_version']),args.timeout)
            equal(claim(q),issued); equal(buy(p),bought); reconcile([100,0,0],100,1,2)
            old_token=tokens[1]; c.call('POST','/auth/logout',token=old_token); c.call('GET',content,token=old_token,expect=401)
            tokens[1]=login(c,1); equal(c.call('GET',content,token=tokens[1],raw=True),text)
            equal(hub.available(addresses[1]),10**18-100); equal(hub.available(addresses[3]),100)
        check('restart-recovery-no-double-issuance-or-debit',restart)
        report['final_cc_supply_atomic']='100'
        if args.recovery:
            def automatic_recovery():
                queued=request_quote(25); sig=sign_personal_message(queued['message'],keys[1]); route=qpath+'/'+queued['quote_id']
                hub.unavailable=True
                try:
                    equal(c.call('POST',route+'/prepare',{'signature':sig},token=tokens[1])['state'],'queued')
                    c.call('POST',route+'/prepare',{'signature':sig},token=tokens[2],expect=404)
                    transfer=hub.transfer(queued['intent'],sig); equal(transfer['status'],'confirmed')
                    c.call('POST','/auth/logout',token=tokens[1]); reconcile_sql=int(sql('SELECT supply FROM cc_supply')); equal(reconcile_sql,100)
                    source.text('up','-d','--no-deps','--force-recreate','great-library',timeout=args.build_timeout)
                    c.base=source.base(); persistence.poll(lambda:persistence.ready(c.base,True,manifest['schema_version']),args.timeout)
                    equal(int(sql('SELECT supply FROM cc_supply')),100)
                finally: hub.unavailable=False
                # No /claim call: background observer must complete after restart.
                tokens[1]=login(c,1)
                def issued_by_worker():
                    equal(c.call('GET',route+'/reconciliation',token=tokens[1])['state'],'issued')
                    reconcile([100,25,0],125,2,2)
                persistence.poll(issued_by_worker,args.timeout)
                equal(hub.available(addresses[3]),125)
                equal(claim(queued)['receipt_id'],transfer['receipt_id'])
            check('automatic-reconciliation-after-logout-outage-restart',automatic_recovery)
            def stale_restore():
                # Restore an actual older database into the SAME disposable
                # deployment; keep the separate monetary-fence volume intact.
                source.text('stop','great-library')
                source.text('exec','-T','database','psql','-X','-U','great_library','-d','postgres','-v','ON_ERROR_STOP=1','-c','DROP DATABASE great_library WITH (FORCE)')
                source.text('exec','-T','database','psql','-X','-U','great_library','-d','postgres','-v','ON_ERROR_STOP=1','-c','CREATE DATABASE great_library')
                persistence.restore_database(source,stale)
                source.up('great-library',build=False); c.base=source.base()
                persistence.poll(lambda:persistence.ready(c.base,True,manifest['schema_version']),args.timeout)
                equal(int(sql('SELECT supply FROM cc_supply')),0)
                tokens[1]=login(c,1)
                equal(c.call('GET','/culturecoin/status')['mode'],'restore_fenced')
                claim(q,expect=503); request_quote(1,expect=503)
                c.call('GET','/culturecoin/balance',token=tokens[1],expect=503)
                equal(int(sql('SELECT supply FROM cc_supply')),0); equal(hub.available(addresses[3]),125)
            check('stale-database-restore-fenced-before-reissuance',stale_restore)
            report['not_run']=[x for x in report['not_run'] if x not in ('automatic_background_reconciliation','restore_fencing')]
            report['final_cc_supply_atomic']='125'; report['restored_database_fenced']=True
            report['status']='PASS_ISOLATED_RECONCILIATION_AND_RESTORE_FENCING'
        else: report['status']='PASS_ISOLATED_HUB_LEDGER_EXCHANGE_AND_CULTURAL_COMMERCE'
        report['hub_status_observations']=hub.lookups
    except Exception as exc:
        report['error_type']=type(exc).__name__
    finally:
        for i,s in reversed(list(enumerate(stacks))):
            try: check('cleanup-'+str(i),s.cleanup)
            except Exception: report['status']='FAIL'
        if hub:
            try: check('cleanup-hub-witness',hub.close)
            except Exception: report['status']='FAIL'
        if temp: temp.cleanup()
        path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8'); print('GLR05BC '+report['status']+' report='+str(path),flush=True)
    return 0 if report['status'].startswith('PASS_') else 1

if __name__=='__main__': raise SystemExit(main())
