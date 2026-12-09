"""GLR05A: isolated PostgreSQL CultureCoin ledger acceptance; never uses real funds."""
from __future__ import annotations
import argparse
import concurrent.futures
import hashlib
import json
import secrets
import time
import uuid
from pathlib import Path

from tools import great_library_runtime_smoke as smoke
from tools import great_library_runtime_persistence as persistence
from tools.great_library_compose import Stack
from tools.great_library_runtime_publication import Client, need

REPO = Path(__file__).resolve().parents[1]
POLICY = 'glr05a-disposable-v1'
MAX = 10**38-1


def signed_message(scope, sender, recipient, amount, operation_id):
    return json.dumps({'schema':'mcwp.great-library.cc-transfer.v1','purpose':'culturecoin-transfer',**scope,
                       'ledger_id':scope['deployment_id'],'policy_id':POLICY,'currency':'CC','sender':sender,
                       'recipient':recipient,'amount_atomic':amount,'operation_id':str(operation_id)},
                      sort_keys=True,separators=(',',':'),ensure_ascii=True)


def validate_policy(policy):
    need(policy.get('schema')=='mcwp.great-library.ledger-policy.v1' and policy.get('status')=='ENGINEERING_BASELINE_NOT_PRODUCTION_APPROVAL','Unexpected policy contract')
    need(all(policy.get(k) is False for k in ('production_enabled','production_issuance_enabled','production_exchange_enabled')),'Production policy not locked')
    f=policy.get('fixture_policy',{})
    need(f.get('id')==POLICY and f.get('currency')=='CC' and f.get('initial_supply_atomic')=='0' and f.get('decimals')==18 and f.get('max_atomic')==str(MAX),'Unexpected fixture parameters')
    need(set(policy.get('proposed_production_policy',{}))=={f'P{i:02d}' for i in range(1,15)},'Incomplete proposed policy register')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-root',required=True,type=Path)
    parser.add_argument('--suite',choices=['ledger'],default='ledger')
    parser.add_argument('--timeout',type=int,default=120)
    parser.add_argument('--build-timeout',type=int,default=900)
    args=parser.parse_args(argv)
    if min(args.timeout,args.build_timeout)<1: parser.error('Positive timeouts required')
    run=uuid.uuid4().hex
    report={'schema':'mc.glr05a.economics.v1','status':'FAIL','run_id':run,'suite':'ledger',
            'fixture_only':True,'production_enabled':False,'checks':{},'not_run':['production_policy_approval','energy_credit_settlement','real_worker_earnings','production_issuance','publication_purchases','reader_entitlements','restore_fencing','production_privilege_separation']}
    path=REPO/'runtime/reports/great_library_runtime'/run/'report.json'
    path.parent.mkdir(parents=True,exist_ok=True)
    stacks=[]
    def check(name,fn):
        start=time.monotonic()
        print('GLR05A '+name+' BEGIN',flush=True)
        try: result=fn()
        except Exception as exc:
            # Do not serialize credential-bearing HTTP or DB responses.
            report['checks'][name]={'status':'FAIL','error_type':type(exc).__name__,'elapsed_ms':round((time.monotonic()-start)*1000)}
            print('GLR05A '+name+' FAIL '+type(exc).__name__,flush=True)
            raise
        report['checks'][name]={'status':'PASS','elapsed_ms':round((time.monotonic()-start)*1000)}
        print('GLR05A '+name+' PASS',flush=True)
        return result
    def equal(actual,expected): need(actual==expected,'Unexpected ledger result')
    try:
        root=args.runtime_root.resolve(); need(not root.is_relative_to(REPO),'External runtime required')
        manifest=check('manifest',lambda:smoke.read_manifest(root))
        need(manifest.get('schema_version') in (3,4,5) and manifest['deployment'].get('mode')=='compose','GLR05A schema required')
        report['runtime_version']=manifest['runtime_version']
        policy_path=root/'docs/economics/glr05a-ledger-policy.json'
        report['policy_sha256']=hashlib.sha256(policy_path.read_bytes()).hexdigest()
        check('policy-locked-and-exact',lambda:validate_policy(json.loads(policy_path.read_text(encoding='utf-8'))))
        from main_computer.multisession_key_signing import private_key_to_address, sign_personal_message
        from main_computer.container_runtime import podman_command_cwd, resolve_container_runtime
        engine=resolve_container_runtime(cwd=REPO,require_compose=True)
        cwd=podman_command_cwd(REPO) if engine.runtime=='podman' else REPO
        keys=[secrets.randbelow(2**255-1)+1 for _ in range(3)]
        addresses=[private_key_to_address(k) for k in keys]
        def stack(suffix=''):
            s=Stack(engine,root,'mc-glr05-'+run+suffix,cwd,build_timeout=args.build_timeout,operators=[addresses[0]])
            stacks.append(s); return s
        source=stack(); check('compose-clean-install',source.up)
        c=Client(source.base())
        smoke.verify_http(c.base,manifest,check,args.timeout)
        check('ledger-schema-ready',lambda:persistence.poll(lambda:persistence.ready(c.base,True,manifest['schema_version']),args.timeout))
        scope=c.call('GET','/auth/scope'); report['scope']=scope
        need(scope['network_scope']=='disposable-test','Wrong scope')
        def login(client,i):
            ch=client.call('POST','/auth/challenge',{'wallet_address':addresses[i]})
            parsed=json.loads(ch['message'])
            need(parsed['wallet_address']==addresses[i] and parsed['network_scope']=='disposable-test','Bad challenge')
            response=client.call('POST','/auth/verify',{'challenge_id':ch['challenge_id'],'signature':sign_personal_message(ch['message'],keys[i])})
            equal(response['wallet_address'],addresses[i]); return response['access_token']
        tokens=check('wallet-authentication',lambda:[login(c,i) for i in range(3)])
        def sql(statement, *, db=source):
            return db.text('exec','-T','database','psql','-X','-qAt','-U','great_library','-d','great_library','-v','ON_ERROR_STOP=1','-c',statement)
        def refused_sql(statement, expected):
            try: sql(statement)
            except RuntimeError as exc:
                need(expected in str(exc),'Unexpected database refusal'); return
            raise RuntimeError('Database accepted forbidden operation')
        def payload(i,j,amount,op=None,*,signer=None,domain=None):
            op=str(op or uuid.uuid4()); recipient=addresses[j]
            msg=signed_message(domain or scope,addresses[i],recipient,str(amount),op)
            return {'operation_id':op,'recipient':recipient,'amount_atomic':str(amount),'signature':sign_personal_message(msg,keys[i if signer is None else signer])}
        def send(i,p,expect=200): return c.call('POST','/culturecoin/transfers',p,token=tokens[i],expect=expect)
        def balances(): return [int(c.call('GET','/culturecoin/balance',token=t)['balance_atomic']) for t in tokens]
        def reconcile(expected,rows):
            equal(balances(),expected)
            equal(sql('SELECT supply::text FROM cc_supply'),str(sum(expected)))
            equal(sql('SELECT coalesce(sum(balance),0)::text FROM cc_balances'),str(sum(expected)))
            equal(sql('SELECT count(*) FROM cc_journal'),str(rows))
            equal(sql('SELECT count(*) FROM cc_balances WHERE balance<0'),'0')
        def issue_stmt(op,amount):
            # Only values generated inside this disposable test, never untrusted SQL input.
            return f"INSERT INTO cc_journal(kind,operation_id,recipient,amount) VALUES ('fixture_issue','{op}','{addresses[0]}',{amount})"
        issue_id=uuid.uuid4()
        def locked():
            st=c.call('GET','/culturecoin/status'); equal(st['mode'],'locked'); equal(st['fixture_policy'],POLICY); equal(st['fixture_decimals'],18); equal(st['max_atomic'],str(MAX))
            need(not any(st[k] for k in ('production_enabled','issuance_enabled','exchange_enabled')),'Production money enabled')
            reconcile([0,0,0],0)
            send(0,payload(0,1,1),503)
            refused_sql(issue_stmt(issue_id,100),'CC_LEDGER_LOCKED')
            for route in ['/culturecoin/mint','/culturecoin/issue','/culturecoin/exchange','/culturecoin/admin/mint']:
                c.call('POST',route,{},token=tokens[0],expect=404)
            c.call('GET','/culturecoin/balance',expect=401)
            c.call('POST','/culturecoin/transfers',payload(0,1,1),expect=401)
        check('zero-supply-production-lock-no-mint',locked)
        def seed():
            equal(sql('SELECT count(*) FROM cc_journal'),'0')
            # This privileged operation exists ONLY in this MC acceptance harness, on its own ephemeral Compose DB.
            sql('BEGIN; UPDATE cc_ledger_control SET fixture_enabled=true WHERE singleton; '+issue_stmt(issue_id,100)+'; COMMIT;')
            equal(c.call('GET','/culturecoin/status')['mode'],'disposable_fixture')
            reconcile([100,0,0],1)
            refused_sql(issue_stmt(issue_id,100),'duplicate key')
        check('isolated-fixture-only-issuance',seed)
        def invalid():
            for amount in ['0','-1','1.5','01','1e3',' 1',str(MAX+1)]:
                send(0,payload(0,1,amount),422)
            for amount in [1,True,1.5,None]:
                p=payload(0,1,1); p['amount_atomic']=amount; send(0,p,422)
            send(0,payload(0,0,1),422)
            send(0,payload(0,1,101),409)
            send(1,payload(1,0,1),409)
            send(0,payload(0,1,1,signer=1),401)
            changed=payload(0,1,1); changed['amount_atomic']='2'; send(0,changed,401)
            send(0,payload(0,1,1,domain=scope|{'network_scope':'other'}),401)
            send(0,payload(0,1,1,domain=scope|{'deployment_id':str(uuid.uuid4())}),401)
            reconcile([100,0,0],1)
        check('exact-amount-and-signed-scope-validation',invalid)
        first=payload(0,1,20)
        def retry():
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                receipts=list(pool.map(lambda _:send(0,first),range(2)))
            equal(receipts[0],receipts[1]); equal(send(0,first),receipts[0]); equal(receipts[0]['amount_atomic'],'20')
            send(0,payload(0,1,21,first['operation_id']),409)
            reconcile([80,20,0],2)
        check('concurrent-idempotent-transfer-and-conflict',retry)
        def race():
            ps=[payload(0,1,60),payload(0,2,60)]
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                outcomes=list(pool.map(lambda p:send(0,p,None),ps))
            equal(sorted(outcomes),[200,409]); winner=outcomes.index(200)
            expected=[20,80,0] if winner==0 else [20,20,60]
            reconcile(expected,3); return expected
        expected=check('concurrent-double-spend-conservation',race)
        def db_guards():
            for stmt in ['UPDATE cc_journal SET amount=1','DELETE FROM cc_journal','TRUNCATE cc_journal']:
                refused_sql(stmt,'CC_JOURNAL_APPEND_ONLY')
            # Direct insufficient debit and fractional amount are rejected even outside the HTTP path.
            stmt=f"INSERT INTO cc_journal(kind,operation_id,sender,recipient,amount,signed_intent,signature) VALUES ('transfer','{uuid.uuid4()}','{addresses[0]}','{addresses[1]}',21,'fixture','fixture')"
            refused_sql(stmt,'CC_INSUFFICIENT_BALANCE')
            refused_sql(issue_stmt(uuid.uuid4(),'0.5'),'check constraint')
            refused_sql(issue_stmt(uuid.uuid4(),MAX),'CC_SUPPLY_LIMIT')
            sql('BEGIN; '+issue_stmt(uuid.uuid4(),1)+'; ROLLBACK;')
            reconcile(expected,3)
        check('database-guards-append-only-and-rollback',db_guards)
        def peer_scope():
            peer=stack('-peer'); peer.up(); remote=Client(peer.base())
            persistence.poll(lambda:persistence.ready(remote.base,True,manifest['schema_version']),args.timeout)
            peer_scope=remote.call('GET','/auth/scope'); need(peer_scope['deployment_id']!=scope['deployment_id'],'Ledger identity collision')
            equal(remote.call('GET','/culturecoin/status')['mode'],'locked')
            remote.call('GET','/culturecoin/balance',token=tokens[0],expect=401)
            peer_token=login(remote,0); equal(remote.call('GET','/culturecoin/balance',token=peer_token)['balance_atomic'],'0')
            remote.call('POST','/culturecoin/transfers',first,token=peer_token,expect=503)
        check('independent-ledger-zero-and-session-isolation',peer_scope)
        def restart():
            old=source.container_id('great-library')
            source.text('up','-d','--no-deps','--force-recreate','great-library',timeout=args.build_timeout)
            need(source.container_id('great-library')!=old,'Application not recreated')
            c.base=source.base(); persistence.poll(lambda:persistence.ready(c.base,True,manifest['schema_version']),args.timeout)
            equal(c.call('GET','/auth/scope'),scope); reconcile(expected,3); send(0,first); reconcile(expected,3)
            c.call('POST','/auth/logout',token=tokens[0]); send(0,payload(0,1,1),401)
            tokens[0]=login(c,0); reconcile(expected,3)
        check('restart-journal-and-idempotence-revocation',restart)
        def large_exact():
            large=10**30+123
            sql(issue_stmt(uuid.uuid4(),large))
            receipt=send(0,payload(0,2,large))
            equal(receipt['amount_atomic'],str(large))
            reconcile([expected[0],expected[1],expected[2]+large],5)
            return str(100+large)
        report['final_fixture_supply_atomic']=check('large-exact-integer-roundtrip',large_exact)
        report['status']='PASS_ISOLATED_CULTURECOIN_LEDGER'
    except Exception as exc:
        report['error_type']=type(exc).__name__
    finally:
        for i,s in reversed(list(enumerate(stacks))):
            try: check('cleanup-'+str(i),s.cleanup)
            except Exception: report['status']='FAIL'
        path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print('GLR05A '+report['status']+' report='+str(path),flush=True)
    return 0 if report['status']=='PASS_ISOLATED_CULTURECOIN_LEDGER' else 1


if __name__=='__main__': raise SystemExit(main())
