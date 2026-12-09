"""WS06: read-only planning and explicitly admitted saved-site deployment.

The incumbent's dry-run writes generated files; never use it for planning.
The existing publisher remains the only execution authority.
"""
import hashlib
import json
import re
import time
import secrets
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit
from main_computer import website_project_manifest as w
from main_computer.website_mutation_authority import atomic_bytes
from main_computer import deployment_controllers as dc
from main_computer import web_studio_remote_release as remote
from main_computer import web_studio_coolify as api
from main_computer.local_platform_registry import load_local_platform_registry
from main_computer.web_studio_runtime import require, cms_connection, verify_start_scope, record

LANES = {'local', 'dev', 'remote-prod'}
# Process-local, single-use plans; durable execution evidence precedes external effects.
_PLANS = {}


def controllers(root):
    return dc.load_deployment_controller_registry(root, persist=False).to_dict()['controllers']


def _tree_digest(project):
    digest = hashlib.sha256()
    require(not project.path.is_symlink() and not getattr(project.path,'is_junction',lambda:False)(), 'Linked website root refused')
    for p in sorted(project.path.rglob('*')):
        require(not getattr(p,'is_junction',lambda:False)() and not p.is_symlink() and p.resolve().is_relative_to(project.path.resolve()), 'Unsafe website artifact path')
        if p.is_file():
            digest.update(p.relative_to(project.path).as_posix().encode() + b'\0')
            digest.update(bytes.fromhex(w._file_sha256(p)))
    return digest.hexdigest()


def _target(root, project):
    config=project.manifest.get(api.KEY)
    require(config is not None, 'Configure an explicit Mother Coolify API target; legacy SSH targets are not admitted')
    return api.validate(config)


def _scope(root, project, lane):
    c = cms_connection(project)
    require(not w._directus_reset_required(c) and c.get('mode') != 'overwrite_existing', 'Destructive CMS reset is not admitted')
    if lane == 'remote-prod':
        config=_target(root,project)
        for other in w.list_website_projects(root,ensure_defaults=False):
            if other.id!=project.id:
                raw=other.manifest.get(api.KEY)
                legacy=record(record(other.manifest.get('publish_targets')).get('remote_prod'))
                for domain in (record(raw).get('domain'),legacy.get('domain')):
                    if domain:
                        require(urlsplit(_visit_url(domain)).hostname!=urlsplit(config['domain']).hostname,'Website domain already assigned to another local project')
        client,target,_=api.target(root,project,config)
        rows=_remote_receipts(root,project.id)
        require(not any(r.get('verified') and r.get('target',{}).get('mode')!='coolify-api' for r in rows),'Legacy managed release history requires separate migration review')
        prior=[r for r in rows if r.get('verified')]
        if prior:
            old=prior[-1];_remote_owner(rows,target)
            require(old['target'].get('origin_digest')==target['origin_digest'],'Controller origin changed')
            item=api.owned(client,target,old['remote_owner'],old.get('resource_uuid'))
            require(item is not None and api.observed_spec(item)==old['compose_digest'],'Prior managed Compose changed; no update admitted')
        return target
    registry = load_local_platform_registry(root, create_if_missing=False)
    entry = registry.sites.get(project.id)
    require(entry is not None and entry.repo_relative_path == w.website_repo_relative_path(project.id), 'Register this website with the local platform before planning')
    row = registry.resolve(project.id, lane)
    require(bool(row.status_url) and bool(row.url), 'Website lane must have status and frontend URLs')
    require(all(other.id == project.id or all(r.port != row.port and r.service != row.service for r in other.lanes.values()) for other in registry.sites.values()), 'Shared website port or service')
    require(sum(r.port == row.port or r.service == row.service for r in entry.lanes.values()) == 1, 'Local and development lanes overlap')
    compose = w.site_compose_project_name(project.id)
    preflight = w._site_web_port_preflight(row.port, row.service, compose)
    require(preflight.get('ok') is True and preflight.get('docker_checked') is True, 'Web port ownership unavailable or conflicting; inspect runtime before publishing')
    require(all(o.get('project') == compose and o.get('service') == row.service for o in preflight.get('owners',[])), 'Foreign or stale web container; automatic repair not admitted')
    if c:
        require(c.get('public_port') not in {r.port for entry in registry.sites.values() for r in entry.lanes.values()}, 'CMS port conflicts with a website lane')
        require(c.get('managed') is True and c.get('external') is False and c.get('service_name') == w._safe_directus_service_name(project.id) and c.get('database_volume') == project.id+'_directus_database' and c.get('uploads_volume') == project.id+'_directus_uploads', 'Shared or custom CMS requires ownership review')
        for other in w.list_website_projects(root, ensure_defaults=False):
            if other.id != project.id:
                oc = cms_connection(other)
                storage = record(record(record(other.manifest.get('backend')).get('cms')).get('storage'))
                require(not ({c['database_volume'],c['uploads_volume']} & {oc.get('database_volume'),oc.get('uploads_volume'),storage.get('database_volume'),storage.get('uploads_volume')}) and oc.get('service_name') != c['service_name'] and oc.get('public_port') != c.get('public_port'), 'Another website references CMS resources')
        verify_start_scope(root, project, c)
    from main_computer.local_platform_compose import _directus_required
    require(not (_directus_required(project.manifest) or w._blog_runtime_required(project)) or bool(c), 'Prepare Blog and dedicated CMS before publishing')
    return {'lane':lane, 'service':row.service, 'port':row.port, 'url':w.client_reachable_url(row.url), 'status_url':w.client_reachable_url(row.status_url), 'compose_project':compose, 'cms_service':c.get('service_name',''), 'verification':'site identity and status, plus configured CMS checks'}


def _fingerprint(root, project, target):
    # Include all saved files, not only the WS02 editable revision. Bind target
    # inputs and credential changes without returning their contents.
    return hashlib.sha256(json.dumps([w._website_revision(project) if target.get('mode')=='coolify-api' else _tree_digest(project),target],sort_keys=True).encode()).hexdigest()


def _remote_receipts(root, site):
    folder=root/'runtime/reports/web-studio/publishing'
    rows=[]
    for path in folder.glob('*.json'):
        require(not path.is_symlink() and path.stat().st_size<=256*1024,'Unsafe publishing receipt')
        row=json.loads(path.read_text(encoding='utf-8'))
        if row.get('site_id')==site and row.get('lane')=='remote-prod':
            require(re.fullmatch(r'[a-f0-9]{32}',row.get('receipt_id','')) and path.stem==row['receipt_id'],'Invalid remote receipt identity')
            rows.append(row)
    return sorted(rows,key=lambda row:row.get('recorded_at',''))


def _unresolved(rows):
    return [row for row in rows if row.get('verified') is not True and row.get('state')!='refused_before_write']


def _location(target):
    return tuple(target.get(k) for k in ('controller_id','network','server_uuid','project_uuid','environment_uuid','url','cms_url'))


def _remote_owner(rows,target):
    require(not _unresolved(rows),'Unresolved remote deployment; reconcile existing receipt before any new release')
    verified=[r for r in rows if r.get('verified') is True]
    require(all(r.get('target',{}).get('mode')=='coolify-api' and _location(r['target'])==_location(target) for r in verified),'Existing managed target cannot be rebound automatically')
    owners={row.get('remote_owner') for row in verified}
    require(len(owners)<=1 and all(isinstance(x,str) and re.fullmatch(r'[a-f0-9]{32}',x) for x in owners),'Remote ownership evidence requires review')
    return next(iter(owners)) if owners else uuid.uuid4().hex


def _save_receipt(root,receipt):
    folder=root/'runtime/reports/web-studio/publishing'
    folder.mkdir(parents=True,exist_ok=True)
    atomic_bytes(folder/(receipt['receipt_id']+'.json'),(json.dumps(receipt,indent=2)+'\n').encode('utf-8'))


def _observe_remote(root,project,receipt,files=None):
    target=receipt['target'];owner=receipt['remote_owner'];receipt_id=receipt['receipt_id']
    try:
        client,binding=api.context(root,_target(root,project))
        require(all(target.get(k)==v for k,v in binding.items()),'Controller registration or placement changed; review required')
        if files is not None:
            spec=api.spec(root,target,files,owner,receipt_id)
            prior=[r for r in _remote_receipts(root,project.id) if r.get('verified') and r['receipt_id']!=receipt_id]
            previous=prior[-1] if prior else None
            item=api.owned(client,target,owner,previous.get('resource_uuid') if previous else None)
            if previous:
                require(item is not None and api.observed_spec(item)==previous['compose_digest'],'Prior managed Compose changed; no update admitted')
                require(previous['target'].get('origin_digest')==target['origin_digest'],'Controller origin changed')
                # Verify the old live release before replacing it. No storage mounts are admitted.
                require(remote.verify_public(previous['target'],previous['receipt_id']),'Previous runtime unavailable')
                receipt.update(resource_uuid=item['uuid'],compose_digest=api.sha(spec),remote_intent='update')
                _save_receipt(root,receipt)
                client.request('PATCH','/services/'+item['uuid'],api.payload(target,spec))
                receipt['remote_intent']='restart';_save_receipt(root,receipt)
                client.request('POST','/services/'+item['uuid']+'/restart?latest=false')
            else:
                require(item is None,'Unowned preexisting Coolify service; no adoption')
                receipt.update(compose_digest=api.sha(spec),remote_intent='create');_save_receipt(root,receipt)
                body={k:target[k] for k in ('project_uuid','environment_uuid','environment_name','server_uuid')} | api.payload(target,spec) | {'name':api.name(target,owner),'description':'Web Studio managed '+project.id+' '+owner}
                result=client.request('POST','/services',body);rid=result.get('uuid')
                require(isinstance(rid,str) and api.UUID.fullmatch(rid),'Create result uncertain')
                receipt.update(resource_uuid=rid);_save_receipt(root,receipt)
                deadline=time.monotonic()+30
                while True:
                    item=api.owned(client,target,owner,rid)
                    if item is not None:break
                    require(time.monotonic()<deadline,'Created resource not yet observable')
                    time.sleep(2)
                receipt['remote_intent']='start';_save_receipt(root,receipt)
                client.request('POST','/services/'+rid+'/start')
            receipt['command_completed']=True;_save_receipt(root,receipt)
        # Observation only; no create/update/restart may be repeated here.
        receipt['resource_uuid']=api.verify(client,target,receipt)
        receipt.pop('verification_error',None)
        receipt.update(verified=True,command_completed=True,remote_state='complete',action='verified_remote_runtime',state='finished',verification_detail='Coolify resource, saved Compose and HTTPS runtime verified')
    except Exception as exc:
        from main_computer.website_coolify_harness import failure_evidence
        receipt['verification_error']=failure_evidence(exc)
        refused=files is not None and not receipt.get('remote_intent')
        receipt.update(verified=False,remote_state='unknown',action='remote_admission_refused_no_write' if refused else 'deployment_outcome_uncertain',state='refused_before_write' if refused else 'reconciliation_required',verification_detail='Coolify admission refused before mutation' if refused else 'Observe existing resource and HTTPS release; no automatic retry')
    receipt['finished_at']=datetime.now(timezone.utc).isoformat();_save_receipt(root,receipt)
    return receipt


def inspect(root, site):
    project = w.load_website_project(root, site)
    rows=_remote_receipts(root,site)
    return {'site_id':site,'revision':w._website_revision(project),'controller_authority':'Mother registered Coolify API only','legacy_targets_read_only':dc.site_publish_targets(project.manifest | {'id':site},root),
            'coolify_target':project.manifest.get(api.KEY),'remote_receipts':[{k:r.get(k) for k in ('receipt_id','action','verified','remote_state','resource_uuid','remote_intent','verification_detail','recorded_at')} for r in rows[-20:]]}


def _visit_url(value, *, local_port=None):
    """A configured site root, never a controller/status URL or a server fetch.

    Narrow root URL admission avoids ambiguous URL parsing and credentials.
    DNS and browser redirects are not verified by this operation.
    """
    require(isinstance(value, str) and bool(value) and len(value) <= 2048
            and value.isascii() and not any(ord(c) <= 32 or ord(c) == 127 for c in value)
            and not any(c in value for c in ('\\', '%', '@', '?', '#')), 'Missing or unsafe website visit URL')
    if local_port is None and '://' not in value:
        value = 'https://' + value
    url = urlsplit(value)
    require(url.scheme in ('http', 'https') and url.hostname and not url.username and not url.password
            and url.path in ('', '/') and not url.query and not url.fragment, 'Visit requires a website HTTP(S) root URL')
    port = url.port
    require(port is None or 1 <= port <= 65535, 'Invalid website visit port')
    host = url.hostname.lower()
    if local_port is not None:
        require(host in ('localhost', '127.0.0.1', '0.0.0.0', '::1', '::') and port == local_port,
                'Website visit URL does not match the registered local lane port')
        if host in ('0.0.0.0', '::'):
            host = 'localhost'
    else:
        # A production domain is not a local service/control-plane address.
        # No DNS probe: even a valid domain may resolve or redirect elsewhere.
        require(len(host) <= 253 and '.' in host and all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label)
                for label in host.split('.')) and re.fullmatch(r'[a-z][a-z0-9-]*', host.split('.')[-1])
                and host.split('.')[-1] not in ('localhost', 'local', 'internal', 'lan', 'home'),
                'Production visit requires a configured DNS domain, not a local address')
    authority = ('[' + host + ']' if ':' in host else host)
    if port is not None:
        authority += ':' + str(port)
    return url.scheme + '://' + authority + '/'


def visit(root, site, lane):
    """Observe only the selected lane's address and historical evidence.

    No _scope (Docker probes), planning, deployment, secret-file reads, or
    server-side request to the target. Current reachability is not certified.
    """
    require(lane in LANES, 'Select an exact published website lane')
    project = w.load_website_project(root, site)
    revision = w._website_revision(project)
    evidence = 'configured'
    recorded_at = ''
    port = None
    if lane == 'remote-prod':
        target = record(record(project.manifest.get('publish_targets')).get('remote_prod'))
        url = _visit_url(record(project.manifest.get(api.KEY)).get('domain') or target.get('domain'))
        rows=[r for r in _remote_receipts(root,site) if r.get('state')!='refused_before_write']
        if rows and rows[-1].get('target',{}).get('url')==url:
            latest=rows[-1]
            evidence='recorded-verified' if latest.get('verified') else 'recorded-unverified'
            recorded_at=latest.get('finished_at') or latest.get('recorded_at','')
    else:
        registry = load_local_platform_registry(root, create_if_missing=False)
        entry = registry.sites.get(site)
        require(entry is not None and entry.repo_relative_path == w.website_repo_relative_path(site), 'Website is not registered for this local lane')
        row = registry.resolve(site, lane)
        require(sum(r.port == row.port or r.service == row.service for item in registry.sites.values() for r in item.lanes.values()) == 1,
                'Website visit lane port or service is shared')
        port = row.port
        url = _visit_url(row.url, local_port=port)
        old = record(record(record(project.manifest.get('local_platform')).get('lanes')).get(lane))
        if old.get('last_published_service') == row.service and isinstance(old.get('last_published_at'), str) and old['last_published_at']:
            try:
                matches = _visit_url(old.get('last_published_url'), local_port=port) == url
            except (w.WebsiteProjectError, ValueError):
                matches = False
            if matches and isinstance(old.get('last_publish_verified'), bool):
                evidence = 'recorded-verified' if old['last_publish_verified'] else 'recorded-unverified'
                recorded_at = old['last_published_at']
    return {'site_id': site, 'revision': revision, 'lane': lane, 'url': url,
            'port': port, 'evidence': evidence, 'recorded_at': recorded_at, 'live_verified': False, 'read_only': True}


def operation(root, site, body):
    op = body.get('operation')
    extras = {'plan':{'lane'}, 'publish':{'lane','plan_id','confirm'}, 'configure-target':{'config','confirm'}, 'discover-controller':{'config'}, 'configure-controller':{'config','confirm'}, 'reconcile':{'receipt_id'}}
    require(op in extras and set(body)=={'site_id','revision','operation'} | extras[op], 'Exact publishing operation required')
    project = w.load_website_project(root, site)
    expected=root/'runtime/websites'/site
    require(not expected.is_symlink() and not getattr(expected,'is_junction',lambda:False)() and expected.resolve()==project.path, 'Linked website root refused')
    require(isinstance(body['revision'],str) and bool(body['revision']), 'Observed revision required')
    w._require_website_revision(project, body['revision'])
    if op=='reconcile':
        require(isinstance(body['receipt_id'],str) and re.fullmatch(r'[a-f0-9]{32}',body['receipt_id']),'Exact remote receipt required')
        rows=_remote_receipts(root,site)
        receipt=next((r for r in rows if r['receipt_id']==body['receipt_id']),None)
        require(receipt is not None and receipt.get('remote_owner'),'Managed remote receipt required')
        require(not receipt.get('verified') and receipt in _unresolved(rows),'Only unresolved receipts may be reconciled')
        t=_target(root,project); prior=receipt['target']
        require(prior.get('mode')=='coolify-api' and all(prior.get(k)==v for k,v in t.items()),'Remote target changed or legacy receipt; ownership review required')
        # Observe the admitted historical release, not the current local draft.
        return {'site_id':site,'revision':body['revision'],'receipt':{k:v for k,v in _observe_remote(root,project,receipt).items() if k!='remote_owner'}}
    if op=='discover-controller':
        require(isinstance(body['config'],str) and len(body['config'])<=16384,'Bounded controller selector required')
        return {'site_id':site,'revision':body['revision'],'inventory':api.discover(root,json.loads(body['config']))}
    if op=='configure-controller':
        raise ValueError('Web Studio uses the existing Mother registration; duplicate controller configuration retired')
    if op=='configure-target':
        require(body['confirm'] is True and isinstance(body['config'],str) and len(body['config'])<=16384,'Explicit configuration confirmation required')
        require(not _unresolved(_remote_receipts(root,site)),'Reconcile unresolved remote deployment before changing target')
        config=api.validate(json.loads(body['config']))
        prior=[r for r in _remote_receipts(root,site) if r.get('verified')]
        require(not prior or project.manifest.get(api.KEY)==config,'Existing managed placement is immutable; migration review required')
        api.context(root,config)
        manifest=dict(project.manifest);manifest[api.KEY]=config
        atomic_bytes(project.path/'site.json',(json.dumps(manifest,indent=2)+'\n').encode('utf-8'))
        return {'project':w.read_website_project_files(root,site),'receipt':{'site_id':site,'operation':op,'verified':False,'action':'configuration_saved'}}
    lane=body['lane']; require(isinstance(lane,str) and lane in LANES,'Select an exact publishing lane')
    if lane=='remote-prod':require(not _unresolved(_remote_receipts(root,site)),'Unresolved remote deployment; reconcile existing receipt before any new release')
    target=_scope(root,project,lane); fingerprint=_fingerprint(root,project,target)
    now=time.monotonic()
    for key, value in list(_PLANS.items()):
        if value[-1]<now:del _PLANS[key]
    binding=(str(root.resolve()),site,lane,body['revision'],fingerprint)
    if op=='plan':
        while len(_PLANS)>=64: _PLANS.pop(next(iter(_PLANS)))
        token=secrets.token_hex(24);_PLANS[token]=(*binding,now+300)
        return {'site_id':site,'revision':body['revision'],'plan_id':token,'target':target,'expires_in_seconds':300,'read_only':True}
    require(body['confirm'] is True and isinstance(body['plan_id'],str),'Explicit deployment confirmation required')
    admission=_PLANS.pop(body['plan_id'],None)
    require(admission is not None and admission[:-1]==binding,'Plan expired, already used, or saved content/target changed; plan again')
    # Persist admission BEFORE starting external work. A killed process cannot
    # claim deployment success; its surviving receipt says outcome unknown.
    receipt = {'site_id':site,'operation':'publish','lane':lane,
               'command_completed':False,'verified':False,
               'action':'deployment_outcome_uncertain','target':target,
               'receipt_id':uuid.uuid4().hex,'observed_revision':body['revision'],
               'recorded_at':datetime.now(timezone.utc).isoformat(),
               'state':'execution_admitted'}
    if lane=='remote-prod':
        _,current,files=api.target(root,project,_target(root,project))
        require(target==current,'Remote artifact or placement changed after plan')
        receipt['remote_owner']=_remote_owner(_remote_receipts(root,site),target)
        _save_receipt(root,receipt)
        receipt=_observe_remote(root,project,receipt,files=files)
        return {'project':w.read_website_project_files(root,site),'receipt':{k:v for k,v in receipt.items() if k!='remote_owner'}}
    folder=root/'runtime/reports/web-studio/publishing'
    folder.mkdir(parents=True,exist_ok=True)
    path=folder/(receipt['receipt_id']+'.json')
    atomic_bytes(path,(json.dumps(receipt,indent=2)+'\n').encode('utf-8'))
    # No draft payload, no implicit save, no dry-run. The plan is consumed even
    # if execution fails or its outcome is uncertain. Never auto-retry.
    try:
        result=w.publish_website(root,site,lane=lane,dry_run=False,verify=True,timeout_s=600,strict_identity=True)
    except Exception:
        # A timeout or exception after admission is an uncertain execution,
        # not permission to retry automatically. Record that outcome.
        result={'ok':False,'verified':False,'uncertain':True}
    command_completed=result.get('returncode')==0 and not result.get('dry_run')
    ok=result.get('ok') is True and command_completed
    verified=ok and lane!='remote-prod' and result.get('verified') is True and not result.get('publish_metadata_error')
    receipt.update(command_completed=command_completed,verified=verified,
                   action='verified_local_runtime' if verified else 'transfer_completed_unverified' if ok and lane=='remote-prod' else 'deployment_outcome_uncertain' if result.get('uncertain') else 'deployment_not_verified',
                   state='finished',finished_at=datetime.now(timezone.utc).isoformat())
    atomic_bytes(path,(json.dumps(receipt,indent=2)+'\n').encode('utf-8'))
    return {'project':w.read_website_project_files(root,site),'receipt':receipt}
