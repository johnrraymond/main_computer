"""Website harness: push saved sites to Coolify; reconcile and inspect receipts.

Independent identity-based disposable push uses the accepted website deployment
campaign. Saved-site push uses Web Studio publication. Both use Mother identity
and the website API adapter. No SSH or automatic mutation retry.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import ipaddress
import json
from pathlib import Path
import re
import time
from urllib.parse import urlsplit, urlunsplit
import uuid

from main_computer import website_coolify_harness as h

ROOT=Path(__file__).resolve().parents[1]
LANE='remote-prod'


def load_receipt(root,receipt_id):
    h.require(re.fullmatch(r'[a-f0-9]{32}',receipt_id),'INVALID_RECEIPT_ID')
    path=root/'runtime/reports/web-studio/publishing'/f'{receipt_id}.json'
    h.require(path.resolve()==path.absolute() and path.is_file(),'RECEIPT_NOT_FOUND_OR_LINKED')
    data=json.loads(path.read_text(encoding='utf-8'))
    h.require(data.get('receipt_id')==receipt_id and isinstance(data.get('site_id'),str) and re.fullmatch(r'[a-z0-9][a-z0-9-]{0,63}',data['site_id']) and data.get('target',{}).get('mode')=='coolify-api','RECEIPT_SCOPE_MISMATCH')
    h.require(isinstance(data.get('resource_uuid'),str) and h.UUID.fullmatch(data['resource_uuid']),'RESOURCE_NOT_RECORDED')
    return data


def authority():
    from main_computer import web_studio_coolify as api, web_studio_publishing as pub, website_project_manifest as w
    h.require(api.Coolify is h.Coolify,'INSTALL_WEBSITE_HARNESS_INTEGRATION_FIRST')
    return api,pub,w


def bound_resource(root,receipt_id):
    api,pub,w=authority()
    r=load_receipt(root,receipt_id);t=r['target'];project=w.load_website_project(root,r['site_id'])
    c,binding=api.context(root,pub._target(root,project))
    h.require(all(t.get(k)==v for k,v in binding.items()),'CONTROLLER_BINDING_CHANGED')
    item=api.owned(c,t,r['remote_owner'],r['resource_uuid']);h.require(item is not None,'OWNED_RESOURCE_NOT_OBSERVED')
    return r,project,c,item


def inspect(root,receipt_id,emit=lambda *a:None):
    from main_computer import web_studio_remote_release as remote
    api,_,_=authority();r,project,c,item=bound_resource(root,receipt_id);t=r['target']
    report={'schema':'website.coolify.acceptance.v1','site_id':r['site_id'],'receipt_id':receipt_id,'transport':'COOLIFY_API_ONLY','operation':'read-only','resource_uuid':item['uuid'],'checks':{'placement':'PASS','ownership':'PASS'}}
    emit('PLACEMENT AND OWNERSHIP PASS')
    try:
        report['checks']['compose']='PASS' if api.observed_spec(item)==r.get('compose_digest') else 'MISMATCH'
    except Exception as exc:report['checks']['compose']=h.failure_evidence(exc)
    emit('COMPOSE',report['checks']['compose'])
    report['diagnostics']=h.diagnostics(c,item)
    emit('CONTROLLER',report['diagnostics']['controller_status'],'COMPONENT',report['diagnostics']['component_status'])
    for row in report['diagnostics']['log_attempts']:emit('LOG CHANNEL',row)
    if 'startup_log_evidence' in report['diagnostics']:emit('STARTUP LOG EVIDENCE',report['diagnostics']['startup_log_evidence'])
    try:report['checks']['https']='PASS' if remote.verify_public(t,receipt_id) is True else 'UNVERIFIED'
    except Exception as exc:report['checks']['https']=h.failure_evidence(exc)
    emit('HTTPS',report['checks']['https'])
    report['status']='PASS' if report['checks']['compose']=='PASS' and report['checks']['https']=='PASS' and report['diagnostics']['component_status'].startswith('running') else 'NOT_VERIFIED'
    return report


def canonical(root,site,operation,**fields):
    """Use the exact production operation contract, not a second deployer."""
    _,pub,w=authority()
    h.require(isinstance(site,str) and w.validate_site_id(site)==site,'EXACT_SITE_ID_REQUIRED')
    project=w.load_website_project(root,site)
    body={'site_id':site,'revision':w._website_revision(project),'operation':operation,**fields}
    return pub.operation(root,site,body)


def existing_receipts(root,site):
    folder=root/'runtime/reports/web-studio/publishing'
    h.require(folder.resolve()==folder.absolute(),'LINKED_RECEIPT_DIRECTORY_REFUSED')
    if not folder.exists():return []
    rows=[]
    for p in sorted(folder.glob('*.json')):
        h.require(not p.is_symlink() and p.resolve()==p.absolute(),'LINKED_RECEIPT_REFUSED')
        data=json.loads(p.read_text(encoding='utf-8'))
        if data.get('site_id')==site and (data.get('lane')==LANE or data.get('target',{}).get('mode')=='coolify-api'):
            rows.append(data)
    return rows


def refuse_uncertain(root,site):
    for r in existing_receipts(root,site):
        if r.get('verified') is not True and (r.get('resource_uuid') or r.get('remote_intent') or r.get('command_completed')):
            raise h.WebsiteCoolifyError('EXISTING_UNVERIFIED_RELEASE_RECONCILE_FIRST',{'receipt_id':r.get('receipt_id')})


def receipt_summary(r):
    keys=('receipt_id','site_id','resource_uuid','verified','command_completed','remote_state','state','action','verification_error')
    return {k:r[k] for k in keys if k in r}


def check_receipt(r,site,expected=None):
    h.require(isinstance(r,dict) and r.get('site_id')==site and r.get('target',{}).get('mode')=='coolify-api','CANONICAL_RECEIPT_SCOPE_MISMATCH')
    rid=r.get('receipt_id');h.require(isinstance(rid,str) and re.fullmatch(r'[a-f0-9]{32}',rid),'CANONICAL_RECEIPT_ID_MISSING')
    if expected is not None:h.require(rid==expected,'CANONICAL_RECEIPT_CHANGED')
    return r


def reconcile(root,receipt_id,seconds,emit=lambda *a:None):
    """Observe an already admitted operation; never repeat its start or publish."""
    _,_,w=authority();original=load_receipt(root,receipt_id);site=original['site_id']
    deadline=time.monotonic()+seconds;exited_since=None;last=None
    while True:
        with w._PROJECT_LOCK:
            r=check_receipt(canonical(root,site,'reconcile',receipt_id=receipt_id)['receipt'],site,receipt_id)
        h.require(r.get('resource_uuid')==original['resource_uuid'],'CANONICAL_RESOURCE_CHANGED')
        last=receipt_summary(r);emit('OBSERVE',last)
        if r.get('verified') is True:return r
        now=time.monotonic()
        if r.get('verification_error',{}).get('code')=='CONTAINER_EXITED':
            if exited_since is None:exited_since=now
            elif now-exited_since>=30:return r
        else:exited_since=None
        if now>=deadline:return r
        time.sleep(min(3,max(0,deadline-now)))


def push(root,site,seconds,emit=lambda *a:None):
    """Admit a new revision and publish exactly once to its saved Coolify target."""
    _,_,w=authority()
    with w._PROJECT_LOCK:
        refuse_uncertain(root,site)
        plan=canonical(root,site,'plan',lane=LANE)
        h.require(plan.get('site_id')==site and plan.get('read_only') is True and plan.get('target',{}).get('mode')=='coolify-api' and isinstance(plan.get('plan_id'),str) and bool(plan['plan_id']),'COOLIFY_API_PLAN_REQUIRED')
        # Do not print admission tokens or private controller configuration.
        emit('PLAN PASS',site,plan['target'].get('url'),plan['target'].get('controller_id'))
        emit('PUBLISH ONCE',site,'COOLIFY_API_ONLY')
        result=canonical(root,site,'publish',lane=LANE,plan_id=plan['plan_id'],confirm=True)
        r=check_receipt(result['receipt'],site);emit('RECEIPT',receipt_summary(r))
    if r.get('verified') is not True and r.get('resource_uuid') and seconds>0:
        r=reconcile(root,r['receipt_id'],seconds,emit)
    return r


def disposable_from_receipt(root,receipt_id,emit=lambda *a:None):
    """Create a new static witness on the same verified placement; no adoption."""
    api,_,w=authority();r,project,c,item=bound_resource(root,receipt_id)
    h.require(api.observed_spec(item)==r.get('compose_digest'),'SOURCE_COMPOSE_MISMATCH')
    config=project.manifest.get('web_studio_coolify')
    keys={'controller_id','network','server_uuid','project_uuid','environment_uuid','domain','cms_url'}
    h.require(isinstance(config,dict) and set(config)==keys,'EXACT_COOLIFY_TARGET_REQUIRED')
    h.require(not config.get('cms_url'),'DISPOSABLE_STATIC_SOURCE_REQUIRED')
    p=urlsplit(config['domain']);prefix=project.id+'.';host=p.hostname or ''
    h.require(p.scheme=='https' and p.netloc==host and p.path in ('','/') and not p.query and not p.fragment and host.startswith(prefix) and host.endswith('.sslip.io'),'DISPOSABLE_SSLIP_DOMAIN_REQUIRED')
    addr=host[len(prefix):-len('.sslip.io')];ipaddress.IPv4Address(addr)
    site='ws09d3-'+uuid.uuid4().hex[:16]
    new_config=dict(config,domain=urlunsplit(('https',site+'.'+addr+'.sslip.io',p.path,'','')))
    with w._PROJECT_LOCK:
        target=root/'runtime/websites'/site
        h.require(not target.exists() and target.resolve()==target.absolute(),'DISPOSABLE_SITE_COLLISION')
        w.create_website_project(root,site,site)
        # Same saved-target operation as Web Studio; don't edit the previous site.
        canonical(root,site,'configure-target',config=json.dumps(new_config),confirm=True)
    emit('DISPOSABLE SITE',site,'DOMAIN',new_config['domain'])
    return site


def independent(args):
    """Call the existing accepted website implementation, not Web Studio."""
    from tools import web_studio_ws09d2a as deployment
    action = args.action
    if action == 'push':action = 'static' if args.static_only else ('ladder-lifecycle' if args.exercise_lifecycle else 'ladder')
    command = [action]
    if action in ('status','cleanup','retry-start','resume-ladder'):
        command += ['--run-id',args.run_id]
    else:
        command += ['--network',args.network,'--host',args.controller]
        for kind in ('server','project','environment'):
            for field in ('uuid','name'):
                value=getattr(args,kind+'_'+field,None)
                if value is not None:command += ['--'+kind+'-'+field,value]
        if getattr(args,'domain_suffix',None):command += ['--domain-suffix',args.domain_suffix]
    if action in ('static','ladder','ladder-lifecycle'):command += ['--dedicated-website-environment']
    if action in ('static','ladder','ladder-lifecycle','cleanup','retry-start','resume-ladder'):command += ['--admit-disposable']
    if hasattr(args,'wait_seconds'):command += ['--timeout',str(args.wait_seconds)]
    if getattr(args,'failed_activity_id',None) is not None:command += ['--failed-activity-id',str(args.failed_activity_id)]
    return deployment.main(command)


def placement_options(parser):
    parser.add_argument('--network',choices=('mainnet','testnet','test','dev'))
    parser.add_argument('--controller')
    for kind in ('server','project','environment'):
        parser.add_argument('--'+kind+'-uuid');parser.add_argument('--'+kind+'-name')
    parser.add_argument('--domain-suffix')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    subs=parser.add_subparsers(dest='action',required=True)
    for name in ('inspect','reconcile'):
        p=subs.add_parser(name,allow_abbrev=False);p.add_argument('--receipt-id',required=True)
        if name=='reconcile':p.add_argument('--wait-seconds',type=int,default=360)
    p=subs.add_parser('discover',allow_abbrev=False);placement_options(p)
    for name in ('status','cleanup','retry-start','resume-ladder'):
        p=subs.add_parser(name,allow_abbrev=False);p.add_argument('--run-id',required=True)
        if name in ('cleanup','retry-start','resume-ladder'):
            p.add_argument('--confirm',action='store_true');p.add_argument('--wait-seconds',type=int,default=360)
        if name=='retry-start':p.add_argument('--failed-activity-id',type=int,help='Confirm the latest failed Coolify startup activity for this run')
    p=subs.add_parser('push',allow_abbrev=False);group=p.add_mutually_exclusive_group()
    group.add_argument('--site-id');group.add_argument('--from-receipt')
    p.add_argument('--confirm',action='store_true');p.add_argument('--admit-disposable',action='store_true');p.add_argument('--wait-seconds',type=int,default=360)
    profiles=p.add_mutually_exclusive_group();profiles.add_argument('--exercise-lifecycle',action='store_true');profiles.add_argument('--static-only',action='store_true');placement_options(p)
    args=parser.parse_args(argv)
    if hasattr(args,'wait_seconds') and not 0<=args.wait_seconds<=600:parser.error('--wait-seconds must be 0 through 600')
    if args.action=='discover':
        if not args.network or not args.controller:parser.error('discover requires --network and --controller')
        return independent(args)
    if args.action in ('status','cleanup','retry-start','resume-ladder'):
        if not re.fullmatch(r'[a-f0-9]{16}',args.run_id):parser.error('exact independent website run ID required')
        if getattr(args,'failed_activity_id',None) is not None and args.failed_activity_id<=0:parser.error('--failed-activity-id must be positive')
        if args.action in ('cleanup','retry-start','resume-ladder') and (not args.confirm or args.wait_seconds<30):parser.error(args.action+' requires --confirm and --wait-seconds >= 30')
        return independent(args)
    if args.action=='push':
        identity=bool(args.network or args.controller)
        selectors=any(getattr(args,k+'_'+f) for k in ('server','project','environment') for f in ('uuid','name')) or bool(args.domain_suffix)
        if identity:
            if not (args.network and args.controller and args.admit_disposable and args.confirm and args.wait_seconds>=30) or args.site_id or args.from_receipt:
                parser.error('identity push requires --network --controller --admit-disposable --confirm; no prior site or receipt')
            if args.environment_uuid or args.environment_name:parser.error('identity push always uses its own website-harness environment')
            return independent(args)
        if selectors or args.exercise_lifecycle or args.static_only or not (args.site_id or args.from_receipt) or not args.confirm or bool(args.from_receipt)!=args.admit_disposable:
            parser.error('push requires a configured site, a disposable source receipt, or an explicit identity target; --confirm required')
    def emit(*a):print('WEBSITE HARNESS',*a,flush=True)
    report={'schema':'website.coolify.acceptance.v1','transport':'COOLIFY_API_ONLY','operation':args.action}
    try:
        if args.action=='inspect':report=inspect(ROOT,args.receipt_id,emit)
        else:
            if args.action=='push':
                site=args.site_id if args.site_id is not None else disposable_from_receipt(ROOT,args.from_receipt,emit)
                report['site_id']=site;r=push(ROOT,site,args.wait_seconds,emit)
            else:r=reconcile(ROOT,args.receipt_id,args.wait_seconds,emit)
            report.update(receipt_summary(r));report['status']='PASS' if r.get('verified') is True else 'NOT_VERIFIED'
    except Exception as exc:
        report.update(status='REFUSED_OR_UNVERIFIED',error=h.failure_evidence(exc));emit('REFUSED OR UNVERIFIED',report['error'])
    report['recorded_at']=datetime.now(timezone.utc).isoformat()
    dest=ROOT/'runtime/reports/web-studio/website-harness'/uuid.uuid4().hex/'report.json';dest.parent.mkdir(parents=True,exist_ok=False)
    dest.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    emit('REPORT',dest);return 0 if report['status']=='PASS' else 1


if __name__=='__main__':raise SystemExit(main())
