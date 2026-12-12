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
from main_computer.web_studio_runtime import require, cms_connection, verify_start_scope, record, require_publishable_runtime

LANES = {'local', 'dev', 'remote-prod'}
# Process-local, single-use plans; durable execution evidence precedes external effects.
_PLANS = {}
_ADOPTIONS = {}


def controllers(root):
    return dc.load_deployment_controller_registry(root, persist=False).to_dict()['controllers']


def mother_controllers(root):
    """Public inventory only; never disclose registry documents or credentials."""
    from tools.seh_control import identity as st
    try:
        _, binding, document = st.read(root / 'runtime/state', 'mainnet')
        rows = [{'controller_id': row['identity'], 'network': row['network']}
                for row in st.sources(document)
                if row['kind'] == 'network-controller' and row['enabled'] is True
                and row['network'] in ('mainnet', 'testnet', 'test', 'dev')
                and re.fullmatch(r'coolify-[A-Za-z0-9_-]{1,119}', row['identity'])]
        return {'status': 'available', 'generation': binding.binding.generation, 'controllers': rows}
    except Exception:
        return {'status': 'unavailable', 'generation': None, 'controllers': []}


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


def _adoption_history(rows,target):
    legacy=[r for r in rows if r.get('verified') and r.get('target',{}).get('mode')!='coolify-api']
    if legacy:
        adopted=target.get('adoption')
        require(adopted and all(r.get('resource_uuid')==adopted['resource_uuid'] and not r.get('remote_owner') and _visit_url(r['target'].get('url'))==target['url'] for r in legacy),'Legacy managed release history requires separate migration review')
    return [r for r in rows if r.get('verified') and r.get('target',{}).get('mode')=='coolify-api']


def _adoption_review(root,project,config,rid):
    require(not project.manifest.get(api.ADOPTION_KEY),'Existing adoption is immutable; review required')
    rows=_remote_receipts(root,project.id)
    require(not _unresolved(rows) and not any(r.get('verified') and r.get('target',{}).get('mode')=='coolify-api' for r in rows),'Existing managed or unresolved publication; adoption refused')
    c=cms_connection(project)
    require(not w._directus_reset_required(c) and c.get('mode')!='overwrite_existing','Destructive CMS reset is not admitted')
    incumbent=project.manifest.get(api.KEY)
    require(incumbent is None or incumbent==config,'Existing configured target differs')
    legacy=record(record(project.manifest.get('publish_targets')).get('remote_prod'))
    if legacy.get('domain'):
        old_domain=urlsplit(_visit_url(legacy['domain']))
        require(old_domain.hostname==urlsplit(config['domain']).hostname and old_domain.port in (None,80,443),'Existing website domain differs')
    for key in ('resource_uuid','service_uuid'):
        if legacy.get(key):require(legacy[key]==rid,'Recorded legacy resource differs')
    existing_cms=w._publish_directus_url_from_manifest(project.manifest)
    require(not existing_cms or existing_cms==config['cms_url'],'Existing CMS binding differs')
    for other in w.list_website_projects(root,ensure_defaults=False):
        if other.id==project.id:continue
        raw=record(other.manifest.get(api.KEY));old=record(record(other.manifest.get('publish_targets')).get('remote_prod'))
        for domain in (raw.get('domain'),old.get('domain')):
            if domain:require(urlsplit(_visit_url(domain)).hostname!=urlsplit(config['domain']).hostname,'Website domain already assigned to another local project')
        require(record(other.manifest.get(api.ADOPTION_KEY)).get('resource_uuid')!=rid and all(old.get(key)!=rid for key in ('resource_uuid','service_uuid')),'Resource already assigned to another local project')
        require(not any(r.get('resource_uuid')==rid for r in _remote_receipts(root,other.id)),'Resource already has another local publication history')
    client,target,_=api.target(root,project,config)
    snapshot=api.adoption_snapshot(client,target,rid)
    _adoption_history(rows,target|{'adoption':snapshot})
    return snapshot


def _assert_adoption_snapshot(client,target):
    adopted=target['adoption']
    require(api.adoption_snapshot(client,target,adopted['resource_uuid'])=={k:v for k,v in adopted.items() if k!='owner'},'Reviewed incumbent changed; no adoption update admitted')


def _runtime_topology(target, prior):
    """Bind a topology transition to verified history, never controller guesses."""
    if not prior:return target
    from main_computer import web_studio_glr_remote as glr_remote
    packaged=glr_remote.continuity(target,prior)
    if packaged is not None:return packaged
    before=api.runtimes.names(prior[-1]['target']);after=api.runtimes.names(target)
    known=set().union(*(api.runtimes.names(row['target']) for row in prior))
    retired=known-after
    if before!=after or retired:
        require(not target.get('adoption'),'Legacy adoption cannot change runtime topology')
        return target|{'runtime_topology':{'before':sorted(before),'after':sorted(after),'retired':sorted(retired),
                                          'previous_receipt':prior[-1]['receipt_id'],'previous_compose_digest':prior[-1]['compose_digest']}}
    return target


def _scope(root, project, lane):
    from main_computer import web_studio_glr_provision as packaged
    glr=packaged.admission(root,project,lane) if packaged.selected(project) else None
    require(glr or not packaged.bound(root,project.id),'Persistent packaged runtime requires retirement review')
    if lane != 'remote-prod':require_publishable_runtime(project,allow_packaged=bool(glr))
    elif not glr:api.runtimes.capture(project)  # Refuse missing private source before controller access.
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
        prior=_adoption_history(rows,target)
        if prior:
            old=prior[-1];_remote_owner(rows,target)
            target=_runtime_topology(target,prior)
            require(old['target'].get('origin_digest')==target['origin_digest'],'Controller origin changed')
            require(old['target'].get('environment_id')==target['environment_id'],'Coolify environment changed')
            item=api.owned(client,old['target'],old['remote_owner'],old.get('resource_uuid'))
            require(item is not None and api.observed_spec(item)==old['compose_digest'],'Prior managed Compose changed; no update admitted')
        elif target.get('adoption'):
            _assert_adoption_snapshot(client,target)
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
    if glr:
        state=packaged.read_state(root,project.id) if packaged.bound(root,project.id) else None
        if state:require((state['service'],state['port'])==(row.service,row.port),'Packaged local placement changed')
        packaged.check_ownership(root,project.id,row.service,state)
    return ({'packaged_runtime':glr} if glr else {}) | {'lane':lane, 'service':row.service, 'port':row.port, 'url':w.client_reachable_url(row.url), 'status_url':w.client_reachable_url(row.status_url), 'compose_project':compose, 'cms_service':c.get('service_name',''), 'verification':'site identity and status, plus configured CMS checks'}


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
    return tuple(target.get(k) for k in ('controller_id','network','server_uuid','project_uuid','environment_uuid','url','cms_url','cms_mode'))


def _remote_owner(rows,target):
    require(not _unresolved(rows),'Unresolved remote deployment; reconcile existing receipt before any new release')
    verified=_adoption_history(rows,target)
    require(all(r.get('target',{}).get('mode')=='coolify-api' and _location(r['target'])==_location(target) for r in verified),'Existing managed target cannot be rebound automatically')
    owners={row.get('remote_owner') for row in verified}
    require(len(owners)<=1 and all(isinstance(x,str) and re.fullmatch(r'[a-f0-9]{32}',x) for x in owners),'Remote ownership evidence requires review')
    if target.get('adoption'):
        owner=target['adoption']['owner']
        require(not owners or owners=={owner},'Adopted owner changed')
        return owner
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
            prior=_adoption_history([r for r in _remote_receipts(root,project.id) if r['receipt_id']!=receipt_id],target)
            previous=prior[-1] if prior else None
            require(_runtime_topology({k:v for k,v in target.items() if k not in ('runtime_topology','packaged_previous_deployment')},prior)==target,'Prior runtime topology changed after admission')
            item=api.owned(client,previous['target'] if previous else target,owner,previous.get('resource_uuid') if previous else None)
            if previous:
                require(item is not None and api.observed_spec(item)==previous['compose_digest'],'Prior managed Compose changed; no update admitted')
                require(previous['target'].get('origin_digest')==target['origin_digest'],'Controller origin changed')
                require(previous['target'].get('environment_id')==target['environment_id'],'Coolify environment changed')
                # Verify the old live release and preserve the exact admitted CMS/volumes.
                require(remote.verify_public(previous['target'],previous['receipt_id']),'Previous runtime unavailable')
                from main_computer import web_studio_glr_remote as glr_remote
                if glr_remote.is_packaged(target):
                    glr_remote.verify_scope(previous['target'],owner,target['packaged_previous_deployment'])
                spec=api.spec(root,target,files,owner,receipt_id,previous_spec=api.saved_spec(item))
                receipt.update(resource_uuid=item['uuid'],compose_digest=api.sha(spec),remote_intent='update')
                _save_receipt(root,receipt)
                client.request('PATCH','/services/'+item['uuid'],api.payload(target,spec))
                receipt['remote_intent']='restart';_save_receipt(root,receipt)
                client.request('POST','/services/'+item['uuid']+'/restart?latest=false')
            elif target.get('adoption'):
                _assert_adoption_snapshot(client,target)
                require(item is not None and api.observed_spec(item)==target['adoption']['compose_digest'],'Reviewed incumbent changed')
                spec=api.spec(root,target,files,owner,receipt_id,previous_spec=api.saved_spec(item))
                receipt.update(resource_uuid=item['uuid'],compose_digest=api.sha(spec),remote_intent='adopt-update')
                _save_receipt(root,receipt)
                client.request('PATCH','/services/'+item['uuid'],api.payload(target,spec))
                receipt['remote_intent']='restart';_save_receipt(root,receipt)
                client.request('POST','/services/'+item['uuid']+'/restart?latest=false')
            else:
                require(item is None,'Unowned preexisting Coolify service; no adoption')
                spec=api.spec(root,target,files,owner,receipt_id)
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
    from main_computer import web_studio_glr_local as glr
    if glr.external(project):
        return {'site_id':site,'revision':w._website_revision(project),'local_lifecycle':glr.inspect(project),'target_locked':True,'target_unresolved':False,'mother_controllers':{'status':'unavailable','controllers':[]},'remote_receipts':[]}
    rows=_remote_receipts(root,site)
    return {'site_id':site,'revision':w._website_revision(project),'controller_authority':'Mother registered Coolify API only','legacy_targets_read_only':dc.site_publish_targets(project.manifest | {'id':site},root),
            'mother_controllers':mother_controllers(root),'target_locked':bool(project.manifest.get(api.ADOPTION_KEY) or any(r.get('verified') for r in rows)), 'target_unresolved':bool(_unresolved(rows)), 'coolify_target':project.manifest.get(api.KEY),'adoption':project.manifest.get(api.ADOPTION_KEY),'remote_receipts':[{k:r.get(k) for k in ('receipt_id','action','verified','remote_state','resource_uuid','remote_intent','verification_detail','recorded_at')} for r in rows[-20:]]}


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
    from main_computer import web_studio_glr_local as glr
    if glr.external(project):
        glr._binding(project)
        require(lane=='local','Only the adopted Great Library local lane is admitted')
        return {'site_id':site,'revision':revision,'lane':lane,'url':glr.URLS['public'],'port':8780,'evidence':'configured','recorded_at':'','live_verified':False,'read_only':True}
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
    extras = {'manage-local':{'action','confirm'}, 'plan':{'lane'}, 'publish':{'lane','plan_id','confirm'}, 'configure-target':{'config','confirm'}, 'discover-controller':{'config'}, 'configure-controller':{'config','confirm'}, 'reconcile':{'receipt_id'}, 'review-adoption':{'config','resource_uuid'}, 'adopt-resource':{'config','resource_uuid','review_id','confirm'}}
    require(op in extras and set(body)=={'site_id','revision','operation'} | extras[op], 'Exact publishing operation required')
    project = w.load_website_project(root, site)
    expected=root/'runtime/websites'/site
    require(not expected.is_symlink() and not getattr(expected,'is_junction',lambda:False)() and expected.resolve()==project.path, 'Linked website root refused')
    require(isinstance(body['revision'],str) and bool(body['revision']), 'Observed revision required')
    w._require_website_revision(project, body['revision'])
    from main_computer import web_studio_glr_local as glr
    if glr.external(project):
        require(op=='manage-local' and body['confirm'] is True, 'Adopted Great Library allows only confirmed local lifecycle; source and remote deployment remain separate')
        receipt=glr.manage(root,project,body['action'])
        return {'project':w.read_website_project_files(root,site),'receipt':receipt}
    if op=='manage-local':
        from main_computer import web_studio_glr_provision as packaged
        from main_computer.local_platform_lifecycle import website_docker_action
        require(body['confirm'] is True and body['action'] in ('start','stop','restart') and packaged.bound(root,site),'Confirmed packaged local lifecycle required')
        actions=('stop','start') if body['action']=='restart' else (body['action'],)
        result=None
        for action in actions:
            result=website_docker_action(root,action,site,lane='local',timeout_s=180)
            require(result.get('ok') is True,'Packaged local lifecycle action failed')
        receipt={'site_id':site,'operation':op,'lifecycle_action':body['action'],'verified':bool(result.get('verified')),'action':'packaged_local_'+body['action'],'receipt_id':uuid.uuid4().hex,'recorded_at':datetime.now(timezone.utc).isoformat()}
        _save_receipt(root,receipt)
        return {'project':w.read_website_project_files(root,site),'receipt':receipt}
    if op in ('review-adoption','adopt-resource'):
        require(isinstance(body['config'],str) and len(body['config'])<=16384,'Bounded adoption configuration required')
        config=api.validate(json.loads(body['config']))
        rid=body['resource_uuid']
        snapshot=_adoption_review(root,project,config,rid)
        now=time.monotonic()
        for key,value in list(_ADOPTIONS.items()):
            if value[-1]<now:del _ADOPTIONS[key]
        binding=(str(root.resolve()),site,body['revision'],config,snapshot)
        if op=='review-adoption':
            while len(_ADOPTIONS)>=64:_ADOPTIONS.pop(next(iter(_ADOPTIONS)))
            token=secrets.token_hex(24);_ADOPTIONS[token]=(*binding,now+300)
            return {'site_id':site,'revision':body['revision'],'review_id':token,'snapshot':snapshot,'target':config,'expires_in_seconds':300,'read_only':True}
        require(body['confirm'] is True and isinstance(body['review_id'],str),'Explicit adoption confirmation required')
        admission=_ADOPTIONS.pop(body['review_id'],None)
        require(admission is not None and admission[:-1]==binding,'Adoption review expired, used, or incumbent changed; review again')
        w._require_website_revision(w.load_website_project(root,site),body['revision'])
        manifest=dict(project.manifest);manifest[api.KEY]=config
        manifest[api.ADOPTION_KEY]=snapshot|{'owner':uuid.uuid4().hex}
        from main_computer.website_mutation_authority import commit
        commit(root,site,{'site.json':(json.dumps(manifest,indent=2)+'\n').encode('utf-8')})
        return {'project':w.read_website_project_files(root,site),'receipt':{'site_id':site,'operation':op,'verified':False,'action':'adoption_recorded_no_remote_write','resource_uuid':rid}}
    if op=='reconcile':
        require(isinstance(body['receipt_id'],str) and re.fullmatch(r'[a-f0-9]{32}',body['receipt_id']),'Exact remote receipt required')
        rows=_remote_receipts(root,site)
        receipt=next((r for r in rows if r['receipt_id']==body['receipt_id']),None)
        require(receipt is not None and receipt.get('remote_owner'),'Managed remote receipt required')
        require(not receipt.get('verified') and receipt in _unresolved(rows),'Only unresolved receipts may be reconciled')
        t=_target(root,project); prior=receipt['target']
        require(prior.get('mode')=='coolify-api' and all(prior.get(k)==v for k,v in t.items()) and prior.get('adoption')==project.manifest.get(api.ADOPTION_KEY),'Remote target changed or legacy receipt; ownership review required')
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
        require(not (prior or project.manifest.get(api.ADOPTION_KEY)) or project.manifest.get(api.KEY)==config,'Existing managed placement is immutable; migration review required')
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
        current=_runtime_topology(current,_adoption_history(_remote_receipts(root,site),current))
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
        result=w.publish_website(root,site,lane=lane,dry_run=False,verify=True,timeout_s=600,strict_identity=True,**({'packaged_runtime':target['packaged_runtime']} if 'packaged_runtime' in target else {}))
    except Exception:
        # A timeout or exception after admission is an uncertain execution,
        # not permission to retry automatically. Record that outcome.
        result={'ok':False,'verified':False,'uncertain':True}
    command_completed=result.get('returncode')==0 and not result.get('dry_run')
    ok=result.get('ok') is True and command_completed
    verified=ok and lane!='remote-prod' and result.get('verified') is True and not result.get('publish_metadata_error')
    if verified and 'packaged_runtime' in target:
        receipt['packaged_runtime_verify']=result.get('packaged_runtime_verify')
        verified=bool(receipt['packaged_runtime_verify'] and receipt['packaged_runtime_verify'].get('verified'))
    receipt.update(command_completed=command_completed,verified=verified,
                   action='verified_local_runtime' if verified else 'transfer_completed_unverified' if ok and lane=='remote-prod' else 'deployment_outcome_uncertain' if result.get('uncertain') else 'deployment_not_verified',
                   state='finished',finished_at=datetime.now(timezone.utc).isoformat())
    atomic_bytes(path,(json.dumps(receipt,indent=2)+'\n').encode('utf-8'))
    return {'project':w.read_website_project_files(root,site),'receipt':receipt}
