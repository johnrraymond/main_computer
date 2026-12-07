"""BC01: read-only Coolify finalist census and disposable event-journal smoke/bake-in."""
from __future__ import annotations
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
PROBE = Path(__file__).with_name('backend_completeness_probe.py')
CATALOG = Path(__file__).with_name('fixtures') / 'backend_completeness_v1.json'
CANDIDATES = {'nats': 'nats:2.11.7-alpine', 'valkey': 'valkey/valkey:8-alpine', 'redis': 'redis:7.4-alpine'}
PROBE_IMAGE = 'python:3.12-slim'
CHECKS = ('cold_ready','append','independent_read','unauthorized_read','restart_ready','restart_replay','cleanup')

class Blocked(Exception): pass
class Failed(Exception): pass


def docker(args, *, timeout=30, stdin=None):
    try:
        p = subprocess.run(['docker', *args], input=stdin, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Blocked(type(e).__name__) from None
    if p.returncode:
        raise Failed('docker '+args[0]+' exit '+str(p.returncode))
    return p.stdout.strip()


def image_id(tag, pull):
    if pull:
        docker(['pull',tag],timeout=600)
    try:
        return docker(['image','inspect','--format','{{.Id}}',tag])
    except Failed:
        raise Blocked('IMAGE_NOT_LOCAL (use --pull to authorize download)') from None


def rows(value, keys):
    if isinstance(value, dict):
        for key in keys:
            if key in value: return rows(value[key],keys)
    if not isinstance(value,list) or any(not isinstance(x,dict) for x in value):
        raise ValueError('Unexpected list response')
    return value


def inventory(client, label):
    """Never retain raw API payloads; import all visible resources, not just familiar names."""
    result = {'target':label,'status':'INCOMPLETE','finalists':[],'lists':{},'scope':'resources visible to supplied token; no promotion or deployment'}
    def fetch(path, key):
        try:
            found = rows(client.request('GET',path),(key,'data','items','resources'))
            result['lists'][path] = {'status':'PASS','count':len(found)}
            return found
        except Exception as e:
            result['lists'][path]={'status':'BLOCKED','error_type':type(e).__name__}
            return []
    seen = set()
    def add(row,kind,parent=None):
        uid=row.get('uuid')
        if not isinstance(uid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',uid):
            return False
        if uid in seen: return True
        seen.add(uid)
        # Names are administrator-defined metadata; omit URLs, env, compose, logs and secrets.
        name=str(row.get('name') or uid)[:160]
        result['finalists'].append({'uuid':uid,'name':name,'kind':kind,'parent':parent,'admission':'INCUMBENT_FINALIST','certification':'NOT_RUN'})
        return True
    unresolved=0
    for endpoint,kind in [('applications','application'),('databases','database'),('services','service')]:
        for row in fetch('/api/v1/'+endpoint,endpoint):
            if not add(row,kind): unresolved+=1; continue
            if kind=='service':
                uid=row['uuid']
                for sub,subkind in [('applications','service_application'),('databases','service_database')]:
                    for item in fetch(f'/api/v1/services/{uid}/{sub}',sub):
                        # Some Coolify versions expose numeric child ids, not UUIDs.
                        if not add(item,subkind,uid):
                            ident=item.get('id')
                            if isinstance(ident,int) and ident>=0:
                                row2=dict(item,uuid=f'{uid}-{sub}-{ident}')
                                add(row2,subkind,uid)
                            else: unresolved+=1
    for row in fetch('/api/v1/resources','resources'):
        if not add(row,'resource'): unresolved+=1
    result['unresolved_rows']=unresolved
    if not unresolved and result['lists'] and all(x['status']=='PASS' for x in result['lists'].values()): result['status']='PASS'
    return result


def coolify_inventory(label):
    from main_computer.slh.coolify import CoolifyHTTP
    key='MC_BC01_'+label.upper().replace('-','_')
    origin=os.environ.get(key+'_URL',''); token=os.environ.get(key+'_TOKEN','')
    if label=='local' and not (origin or token):
        from tools.coolify_hub_service import local_coolify_url, local_coolify_token_file, read_token_file
        origin=local_coolify_url()
        token=os.environ.get('MAIN_COMPUTER_COOLIFY_LOCAL_TOKEN') or read_token_file(local_coolify_token_file())
    return inventory(CoolifyHTTP(origin,token),label)


def smoke(candidate, pull, publish):
    checks={x:{'status':'NOT_RUN'} for x in CHECKS}
    result={'candidate':candidate,'family':'durable-event-journal','checks':checks,'status':'INCOMPLETE','promotion_authorized':False,'scope':'disposable single-node local Docker network; not Coolify or multi-node certification'}
    prefix='mc-bc01-'+secrets.token_hex(8)
    net=prefix+'-net'; engine=prefix+'-engine'; client=prefix+'-probe'; volume=prefix+'-data'
    password=secrets.token_hex(24); nonce=secrets.token_hex(16)
    created=[]; active=None
    def mark(name,status,**extra):
        checks[name]={'status':status,**extra}; publish(result)
    def probe(action):
        output=docker(['run','--rm','-i','--name',client,'--label','mc.bc01='+prefix,'--network',net,'--pull','never','--memory','128m','--cpus','0.5','--pids-limit','64','--security-opt','no-new-privileges',probe_id,'python','-c',PROBE.read_text(encoding='utf-8'),candidate,engine,action,nonce],timeout=25,stdin=password+'\n')
        if output!='BC01_PROBE_PASS': raise Failed('Unexpected probe result')
    def ready():
        deadline=time.monotonic()+60
        while True:
            try: probe('ready'); return
            except Failed:
                if time.monotonic()>=deadline: raise Failed('Readiness deadline exceeded')
                time.sleep(2)
    try:
        engine_id=image_id(CANDIDATES[candidate],pull); probe_id=image_id(PROBE_IMAGE,pull)
        result['images']={'engine_tag':CANDIDATES[candidate],'engine_id':engine_id,'probe_id':probe_id}
        active='cold_ready'
        docker(['network','create','--internal','--label','mc.bc01='+prefix,net]); created.append(('network',net))
        docker(['volume','create','--label','mc.bc01='+prefix,volume]); created.append(('volume',volume))
        cmd=['-js','-sd','/data','--user','bc','--pass',password] if candidate=='nats' else ['--appendonly','yes','--appendfsync','always','--requirepass',password]
        # No published ports, production mounts, host network, or Docker socket.
        active='cold_ready'
        docker(['run','-d','--name',engine,'--network',net,'--pull','never','--label','mc.bc01='+prefix,'--memory','512m','--cpus','1','--pids-limit','128','--security-opt','no-new-privileges','-v',volume+':/data',engine_id,*cmd]); created.append(('container',engine))
        for name,fn in [('cold_ready',ready),('append',lambda:probe('append')),('independent_read',lambda:probe('read')),('unauthorized_read',lambda:probe('deny'))]:
            active=name; start=time.monotonic(); fn(); mark(name,'PASS',elapsed_s=round(time.monotonic()-start,3))
        active='restart_ready'; docker(['restart','--time','10',engine],timeout=30); ready(); mark(active,'PASS')
        active='restart_replay'; probe('read'); mark(active,'PASS')
    except Blocked as e:
        result['blocker']=str(e)
        if active: mark(active,'BLOCKED',reason=str(e))
    except Failed as e:
        result['blocker']=str(e)
        if active: mark(active,'FAIL',reason=str(e))
    except Exception as e:
        result['blocker']=type(e).__name__
        if active: mark(active,'BLOCKED',reason=type(e).__name__)
    finally:
        # Clean only resources in this run's random namespace; also handle ambiguous create/timeout.
        if created or active:
            problems=[]
            # Only resources with the unique run label are eligible for deletion.
            for typ in ('container','volume','network'):
                listing = ['ps','-aq'] if typ=='container' else [typ,'ls','-q']
                listing += ['--filter','label=mc.bc01='+prefix]
                try:
                    ids=docker(listing).splitlines()
                    for ident in ids:
                        try: docker(['rm','-f',ident] if typ=='container' else [typ,'rm',ident])
                        except (Blocked,Failed): pass
                    remaining=docker(listing).splitlines()
                    if remaining: problems.append({'kind':typ,'remaining':remaining})
                except (Blocked,Failed): problems.append({'kind':typ,'verification':'BLOCKED'})
            mark('cleanup','FAIL' if problems else 'PASS',remaining=problems)
        statuses=[x['status'] for x in checks.values()]
        result['status']='PASS' if all(x=='PASS' for x in statuses) else ('FAIL' if 'FAIL' in statuses else 'BLOCKED')
        result['score']={'passed':statuses.count('PASS'),'total':len(CHECKS),'lower':round(100*statuses.count('PASS')/len(CHECKS),2),'upper':round(100*(len(CHECKS)-statuses.count('FAIL'))/len(CHECKS),2)}
        publish(result)
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('mode',choices=('inventory','smoke','bakein','list'))
    p.add_argument('--target',action='append',help='Coolify target label; default local. MC_BC01_<LABEL>_URL/TOKEN for explicit targets.')
    p.add_argument('--candidate',choices=CANDIDATES,action='append')
    p.add_argument('--pull',action='store_true',help='Authorize downloading candidate and probe images; otherwise cached only')
    args=p.parse_args(argv)
    if any(not re.fullmatch('[A-Za-z][A-Za-z0-9-]{0,31}',x) for x in args.target or []): p.error('Invalid target label')
    catalog=json.loads(CATALOG.read_text(encoding='utf-8'))
    if args.mode=='list': print(json.dumps(catalog,indent=2)); return 0
    run_id=dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+secrets.token_hex(5)
    dest=ROOT/'runtime'/'reports'/'backend-discovery'/'BC01'/run_id/'report.json'; dest.parent.mkdir(parents=True,exist_ok=False)
    report={'schema':'mc.backend-completeness.bc01.v1','run_id':run_id,'mode':args.mode,'catalog_version':catalog['version'],'status':'INCOMPLETE','incumbents':[],'candidates':{},'production_changes':False,'promotion_authorized':False,'weakness_closure_authorized':False}
    def save():
        tmp=dest.with_suffix('.tmp'); tmp.write_text(json.dumps(report,indent=2),encoding='utf-8'); tmp.replace(dest)
    save(); print('BC01 REPORT',dest,flush=True)
    if args.mode=='inventory':
        for label in args.target or ['local']:
            try: entry=coolify_inventory(label)
            except Exception as e: entry={'target':label,'status':'BLOCKED','error_type':type(e).__name__,'finalists':[]}
            report['incumbents'].append(entry); save(); print('BC01 INVENTORY',label,entry['status'],len(entry['finalists']),flush=True)
        outcomes=[x['status'] for x in report['incumbents']]
    else:
        # bakein repeats the same local qualification; does not claim deployed integration.
        for candidate in dict.fromkeys(args.candidate or CANDIDATES):
            def publish(result):
                report['candidates'][candidate]=result; save()
            print('BC01 START',candidate,flush=True)
            result=smoke(candidate,args.pull,publish)
            print('BC01',candidate,result['status'],result['score'],flush=True)
        outcomes=[x['status'] for x in report['candidates'].values()]
    report['status']='PASS' if outcomes and all(x=='PASS' for x in outcomes) else ('FAIL' if 'FAIL' in outcomes else 'BLOCKED')
    save(); print('BC01',report['status'],dest,flush=True); return 0 if report['status']=='PASS' else 1

if __name__=='__main__': raise SystemExit(main())
