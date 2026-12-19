"""WS05 admission over the existing website / Blog / SQLite / Directus authorities.

No container or database implementation is duplicated here. Configuration is not
runtime verification. Destructive reset is intentionally not admitted by WS05.
"""
import json
import re
from pathlib import PurePosixPath
from urllib.parse import urlsplit

from main_computer import blog_install as blog
from main_computer import website_project_manifest as websites
from main_computer.sqlite_publish import default_sqlite_connection_config, sqlite_database_connections, resolve_source_db_path

Error = websites.WebsiteProjectError
RUNTIMES = {'none', 'fastapi', 'node-express', 'worker'}
PACKAGED_RUNTIME = 'great-library'
PACKAGED_PENDING = 'Great Library packaged runtime provisioning is not admitted yet'
PRODUCTS = {'api', 'forms', 'database', 'blog', 'auth', 'email', 'jobs', 'webhooks', 'ai', 'secrets', 'logs'}
OPS = {'register-glr-package': {'package_path'}, 'configure-backend': {'config'}, 'select-blog': set(), 'prepare-sqlite': set(),
       'bind-directus': {'mode', 'port'}, 'prepare-blog': set(), 'start-directus': set()}


def require(condition, message):
    if not condition:
        raise Error(message)


def record(value):
    return value if isinstance(value, dict) else {}


def builder(project):
    value = json.loads((project.path / 'builder.json').read_text(encoding='utf-8'))
    require(isinstance(value, dict), 'Builder configuration must be a JSON object')
    return value


def relative_entry(value):
    return (isinstance(value, str) and len(value) <= 240 and bool(value) and '\\' not in value
            and ':' not in value and not value.startswith('/') and not any(x in ('..', '.') for x in value.split('/'))
            and not any(not x for x in value.split('/')) and all(re.fullmatch(r'[A-Za-z0-9_.-]+', x) for x in PurePosixPath(value).parts))


def route_path(value):
    return isinstance(value, str) and len(value) <= 240 and bool(re.fullmatch(r'/(?:[A-Za-z0-9_{}:.-]+/)*[A-Za-z0-9_{}:.-]*', value)) and not any(x in ('.','..') for x in value.split('/'))


LEGACY_FIELDS = {'runtime', 'base_path', 'entry', 'capabilities', 'routes'}
DEFAULT_BACKEND = {'runtime': 'none', 'base_path': '/api', 'entry': 'backend/app.py', 'capabilities': [], 'routes': []}


def _validate_runtime(config):
    require(isinstance(config, dict) and set(config) == LEGACY_FIELDS, 'Backend configuration requires runtime, base_path, entry, capabilities and routes')
    require(isinstance(config['runtime'], str) and config['runtime'] in RUNTIMES, 'Unknown backend runtime')
    require(route_path(config['base_path']) and relative_entry(config['entry']), 'Invalid backend base path or entry')
    caps, routes = config['capabilities'], config['routes']
    require(isinstance(caps, list) and all(isinstance(x,str) and x in PRODUCTS for x in caps) and len(set(caps)) == len(caps), 'Unknown or duplicate backend capability')
    require(isinstance(routes, list) and len(routes) <= 100, 'Routes must be a bounded list')
    require(config['runtime'] != 'none' or not (caps or routes), 'Static runtime cannot declare backend capabilities or routes')
    seen = set()
    for row in routes:
        require(isinstance(row, dict) and set(row) == {'method','path','name','source'}, 'Each route requires method, path, name and source')
        require(isinstance(row['method'],str) and row['method'] in {'GET','POST','PUT','PATCH','DELETE','HEAD','OPTIONS'} and route_path(row['path']) and relative_entry(row['source']) and isinstance(row['name'],str) and 0 < len(row['name']) <= 128, 'Invalid route declaration')
        key = (row['method'],row['path']); require(key not in seen,'Duplicate backend route'); seen.add(key)
    return config


def _route_shape(path):
    # A parameter can match any literal segment. Treat two overlapping routes
    # conservatively as ambiguous, irrespective of the eventual framework.
    parts = path.strip('/').split('/') if path != '/' else []
    for part in parts:
        require(bool(re.fullmatch(r'[A-Za-z0-9_.-]+|\{[A-Za-z_][A-Za-z0-9_]*\}', part)),
                'Composition routes require literal segments or {parameter} segments')
    names = [part for part in parts if part.startswith('{')]
    require(len(names) == len(set(names)), 'Duplicate route parameter name')
    # Express defaults to case-insensitive paths; reserve route ownership
    # conservatively across frameworks.
    return tuple(None if part.startswith('{') else part.casefold() for part in parts)


def _overlap(a, b):
    return len(a) == len(b) and all(x is None or y is None or x == y for x, y in zip(a, b))


def validate_composition(config):
    require(isinstance(config, dict) and set(config) == {'runtimes'}, 'Composition requires exactly runtimes')
    rows = config['runtimes']
    require(isinstance(rows, list) and len(rows) <= len(RUNTIMES - {'none'}) + 1, 'Runtimes must be a bounded list')
    owners, entries, sources, routes = set(), set(), {}, []
    for row in rows:
        if isinstance(row, dict) and row.get('runtime') == PACKAGED_RUNTIME:
            require(set(row) == {'runtime'}, 'Packaged runtime accepts only its registered identity')
            require(PACKAGED_RUNTIME not in owners, 'Select each executable runtime at most once; empty list means static')
            owners.add(PACKAGED_RUNTIME)
            continue
        _validate_runtime(row)
        runtime = row['runtime']
        require(runtime != 'none' and runtime not in owners, 'Select each executable runtime at most once; empty list means static')
        owners.add(runtime)
        entry = row['entry'].casefold()
        require(entry.startswith('backend/'), 'Composition entry must be private under backend/')
        require(entry not in entries, 'Runtime entry paths must be distinct')
        entries.add(entry)
        require(sources.setdefault(entry, runtime) == runtime, 'Backend source cannot belong to different runtimes')
        require(row['base_path'] == '/' or (not row['base_path'].endswith('/') and all(x is not None for x in _route_shape(row['base_path']))), 'Runtime base path must be literal and canonical')
        require(runtime != 'worker' or not row['routes'], 'Worker runtime cannot own HTTP routes')
        for route in row['routes']:
            source = route['source'].casefold()
            require(source.startswith('backend/'), 'Composition route source must be private under backend/')
            require(sources.setdefault(source, runtime) == runtime, 'Backend source cannot belong to different runtimes')
            path = route['path']
            base = row['base_path']
            require(path == base or base == '/' or path.startswith(base + '/'), 'Route is outside its runtime base path')
            require(path == '/' or not path.endswith('/'), 'Composition routes must be canonical')
            shape = _route_shape(path)
            # The website server's reserved API namespace and homepage are not
            # application routes. Parameter patterns cannot claim the namespace.
            require(shape and not (len(shape) >= 2 and all(x is None or x == y for x, y in zip(shape[:2], ('api', 'site'))))
                    and not _overlap(shape, ('api', 'hub', 'status'))
                    and not (len(shape) == 1 and shape[0] in (None, 'api', 'index.html', 'style.css', 'script.js', 'runtime.js', 'favicon.ico')), 'Website-owned route namespace is reserved')
            # GET may implicitly serve HEAD.
            methods = {'GET', 'HEAD'} if route['method'] == 'GET' else {route['method']}
            require(not any(methods & prior_methods and _overlap(shape, prior_shape) for prior_methods, prior_shape in routes), 'Ambiguous or duplicate composition route ownership')
            routes.append((methods, shape))
    if PACKAGED_RUNTIME in owners:
        require(not any(len(shape) >= 2 and all(x is None or x == y for x,y in zip(shape[:2], ('api','v1')))
                        for _,shape in routes), 'Great Library owns the reserved /api/v1 namespace')
    return config


def validate_config(text):
    require(isinstance(text, str) and 0 < len(text) <= 65536, 'Supply a backend configuration JSON object (maximum 64 KiB)')
    config = json.loads(text)
    return validate_composition(config) if isinstance(config, dict) and 'runtimes' in config else _validate_runtime(config)


def composition_config(raw):
    """One saved authority: never retain a competing singular declaration."""
    require(isinstance(raw, dict) and 'runtimes' in raw and not (LEGACY_FIELDS & set(raw)), 'Composition cannot coexist with a singular backend declaration')
    return validate_config(json.dumps({'runtimes': raw['runtimes']}))


def runtime_composition(raw):
    if isinstance(raw, dict) and 'runtimes' in raw:
        config = composition_config(raw)
        packaged = any(row['runtime'] == PACKAGED_RUNTIME for row in config['runtimes'])
        return {'format': 'composition', 'runtimes': config['runtimes'],
                'execution': 'packaged_provisioning_required' if packaged else ('remote_admission_required' if config['runtimes'] else 'static'),
                'publication_blocked': bool(config['runtimes'])}
    # Existing sites are not rewritten; show the legacy choice as a projection.
    # An incomplete legacy declaration is not silently promoted to a new one.
    if not isinstance(raw, dict) or not LEGACY_FIELDS <= raw.keys():
        return {'format': 'legacy', 'runtimes': [], 'execution': 'legacy_review_required', 'publication_blocked': False}
    config = {k: raw[k] for k in LEGACY_FIELDS}
    try:
        _validate_runtime(config)
    except (ValueError, TypeError, Error):
        return {'format': 'legacy', 'runtimes': [], 'execution': 'legacy_review_required', 'publication_blocked': False}
    return {'format': 'legacy', 'runtimes': [] if config['runtime'] == 'none' else [config],
            'execution': 'legacy_declaration_only' if config['runtime'] != 'none' else 'static', 'publication_blocked': False}


def validate_builder_transition(previous, current):
    old = record(record(previous).get('backend'))
    new = record(record(current).get('backend'))
    if 'runtimes' in old:
        require('runtimes' in new, 'Existing runtime composition cannot be replaced by a singular backend declaration; explicitly edit runtimes')
    if 'runtimes' in new:
        composition_config(new)


def require_publishable_runtime(project, *, allow_packaged=False):
    from main_computer import web_studio_glr_local as glr
    require(not glr.external(project),'Adopted Great Library cannot use the generic website publisher')
    raw = record(builder(project).get('backend'))
    if 'runtimes' in raw:
        rows=composition_config(raw)['runtimes']
        if allow_packaged and rows==[{'runtime':PACKAGED_RUNTIME}]:return
        require(not rows, 'Backend runtime composition is configured but execution is not admitted by the existing website publisher')


def cms_connection(project):
    return record(record(record(project.manifest.get('backend')).get('cms')).get('local_connection'))


def can_select_blog(project, plan, connection):
    return bool(not plan['selected'] and not plan['enabled'] and not connection and not project.manifest.get('blog_install') and not record(project.manifest.get('runtime_config')).get('content') and not record(project.manifest.get('backend')).get('cms') and not sqlite_database_connections(project))


def dedicated_connection(site, connection):
    return (connection.get('managed') is True and connection.get('external') is False
            and connection.get('service_name') == websites._safe_directus_service_name(site)
            and connection.get('database_volume') == f'{site}_directus_database'
            and connection.get('uploads_volume') == f'{site}_directus_uploads')


def studio_address(project, plan, connection):
    # Navigation only; never probe an arbitrary URL from the server. An inactive
    # legacy CMS entry is not an active Blog dependency.
    if not (plan['selected'] or plan['enabled']):
        return ''
    candidates = (connection.get('public_url'), websites._publish_directus_url_from_manifest(project.manifest))
    for value in candidates:
        if not isinstance(value, str) or not value or any(c.isspace() or ord(c) < 32 for c in value) or '\\' in value:
            continue
        try:
            parsed = urlsplit(value)
            if (parsed.hostname and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment
                    and parsed.path in ('', '/') and (parsed.scheme == 'https' or
                    (parsed.scheme == 'http' and parsed.hostname in ('127.0.0.1', 'localhost', '::1')))):
                _ = parsed.port  # reject malformed ports
                return value.rstrip('/') + '/admin/'
        except ValueError:
            continue
    return ''


def _runtime_snapshot(root, site):
    """Capture local inputs only, while the shared website authority is held."""
    project = websites.load_website_project(root, site)
    revision = websites._website_revision(project)
    from main_computer import web_studio_glr_local as glr
    if glr.external(project):
        return project, {'site_id':site,'revision':revision,'config':{}}, None, None
    contract = blog.blog_install_assumptions(root, site)
    connection = cms_connection(project)
    raw = builder(project).get('backend', DEFAULT_BACKEND)
    composition = runtime_composition(raw)
    config = composition_config(raw) if composition['format'] == 'composition' else raw
    release_digest = None
    if composition['format']=='composition' and composition['runtimes'] and composition['execution'] != 'packaged_provisioning_required':
        from main_computer import web_studio_runtime_release as release
        try:
            evidence,_=release.capture(project)
            composition['publication_blocked']=not bool(evidence)
            release_digest = evidence['digest'] if evidence else None
        except (OSError,ValueError):
            composition['execution']='source_required'
    from main_computer import web_studio_glr_binding
    state = None
    if any(row['runtime'] == PACKAGED_RUNTIME for row in composition['runtimes']):
        from main_computer import web_studio_glr_provision as provision
        if provision.bound(root,site):
            state=provision.read_state(root,site)
    local_binding = {'deployment_id':state['deployment_id'],'source_digest':state['digest'],'verified':False} if state else None
    result = {'site_id':site,'revision':revision,'config':config,
            **({'local_lifecycle':{'state':'configured','adoption_only':False}} if local_binding and local_binding.get('deployment_id') else {}),
            'configuration_only':True,'runtime_composition':composition,'runtime_plan':contract['blog_runtime_plan'],
            'studio_url':studio_address(project,contract['blog_runtime_plan'],connection),
            'dedicated_start_scope':dedicated_connection(site,connection),
            'can_select_blog':can_select_blog(project,contract['blog_runtime_plan'],connection),
            'layers':[{k:l[k] for k in ('id','label','status','existing_resource_detected')} for l in contract['layers']],
            'sqlite':contract['sqlite'], 'directus':contract['directus'],
            'connection':{k:connection[k] for k in ('mode','service_name','database_volume','uploads_volume','public_port','managed','external','reset_requested') if k in connection}}
    return project, result, web_studio_glr_binding.binding_snapshot(root), (release_digest, state)


def _runtime_readout(root, snapshot):
    """No shared website authority: only external read-only inspection."""
    import copy
    project, local, binding_bytes, extra = snapshot
    result = copy.deepcopy(local)
    from main_computer import web_studio_glr_local as glr
    if glr.external(project):
        result['local_lifecycle'] = glr.inspect(project)
        return result
    from main_computer import web_studio_glr_binding
    package_binding = web_studio_glr_binding.inspect(root, snapshot=binding_bytes)
    composition = result['runtime_composition']
    packaged = {}
    if any(row['runtime'] == PACKAGED_RUNTIME for row in composition['runtimes']):
        from main_computer import web_studio_glr_contract
        packaged[PACKAGED_RUNTIME] = web_studio_glr_contract.inspect(root, snapshot=binding_bytes)
        if composition['runtimes']==[{'runtime':PACKAGED_RUNTIME}] and packaged[PACKAGED_RUNTIME]['status']!='unavailable' and package_binding['status']=='registered':
            composition['execution']='packaged_local_remote_admitted'
            composition['publication_blocked']=False
        _, state = extra
        if state:
            packaged[PACKAGED_RUNTIME]['local_binding']={'deployment_id':state['deployment_id'],'source_digest':state['digest'],'verified':False}
    result['packaged_runtime_contracts'] = packaged
    result['great_library_package_binding'] = package_binding
    return result


def inspect_runtime(root, site):
    from main_computer.website_mutation_authority import authority
    with authority(root):
        snapshot = _runtime_snapshot(root, site)
    result = _runtime_readout(root, snapshot)
    with authority(root):
        try:
            current = _runtime_snapshot(root, site)
        except (OSError, ValueError, TypeError) as exc:
            raise websites.WebsiteRevisionConflict('Website changed during runtime observation; reopen before retrying.') from exc
        if current != snapshot:
            raise websites.WebsiteRevisionConflict('Website changed during runtime observation; reopen before retrying.')
    return result


def verify_start_scope(root, project, connection):
    service = connection['service_name']
    compose = websites.site_compose_project_name(project.id)
    service_owners = websites._docker_containers_for_compose_service(service)
    port_owners = websites._docker_containers_publishing_port(connection['public_port'])
    require(service_owners.get('checked') is True and port_owners.get('checked') is True, 'Container ownership inspection unavailable; startup refused')
    def own(owner):
        return owner.get('project') == compose and owner.get('service') == service and 'directus' in str(owner.get('image','')).lower()
    require(all(own(o) for o in service_owners['owners'] + port_owners['owners']), 'Foreign service or port owner; startup refused')
    require(any(websites._active_port_owner(o) for o in port_owners['owners']) or websites._site_web_port_can_bind(connection['public_port']), 'Directus port occupied by an unverified process')
    # The old execution authority may reconcile matching stale services. Do not
    # admit foreign attachments to either named volume, even if their names
    # match this project's convention. Inspect all containers, not only running.
    own_ids = [o.get('id','') for o in service_owners['owners'] if o.get('id')]
    for volume in (connection['database_volume'],connection['uploads_volume']):
        try:
            result = websites._run_container_probe(websites._container_args('ps','-aq','--filter',f'volume={volume}','--no-trunc'),timeout=10)
        except (OSError, websites.subprocess.TimeoutExpired):
            raise Error('Volume attachment inspection unavailable; startup refused') from None
        require(result.returncode == 0, 'Volume attachment inspection unavailable; startup refused')
        attached = result.stdout.split()
        unknown = [cid for cid in attached if not any(cid.startswith(known) for known in own_ids)]
        require(not unknown, 'Foreign volume attachment; startup refused (service owners=%d, port owners=%d, attachments=%d, unmatched=%d)' % (len(own_ids), len(port_owners['owners']), len(attached), len(unknown)))
        if connection['mode'] == 'create_new' and not attached:
            try:
                result = websites._run_container_probe(websites._container_args('volume','ls','--filter',f'name={volume}','--format','{{.Name}}'),timeout=10)
            except (OSError, websites.subprocess.TimeoutExpired):
                raise Error('Volume existence inspection unavailable; startup refused') from None
            require(result.returncode == 0 and volume not in result.stdout.splitlines(), 'Existing unattached volume is not new; startup refused')


def mutation(root, site, body):
    operation = body.get('operation')
    require(isinstance(operation,str) and operation in OPS, 'Unsupported runtime operation; storage reset is not admitted')
    fields = {'site_id','revision','operation','confirm'} | OPS[operation]
    # Older callers omit both optional names; the UI submits both explicitly.
    if operation == 'bind-directus' and set(body) == fields | {'database_volume','uploads_volume'}:
        fields |= {'database_volume','uploads_volume'}
    require(set(body) == fields and body['confirm'] is True
            and isinstance(body['revision'],str) and bool(body['revision']), 'Exact runtime operation, revision and confirmation required')
    project = websites.load_website_project(root, site)
    websites._require_website_revision(project, body['revision'])
    from main_computer import web_studio_glr_local as glr
    require(not glr.external(project),'Adopted Great Library runtime configuration is owned by its source repository')
    if operation == 'register-glr-package':
        from main_computer.web_studio_glr_binding import register
        binding = register(root, body['package_path'], write=True)
        return {'project':websites.read_website_project_files(root,site),'runtime':inspect_runtime(root,site),
                'receipt':{'operation':operation,'site_id':site,'verified':False,'source':'backend','action':'external_package_registered','binding':binding}}
    from main_computer import web_studio_glr_provision as packaged
    require(not packaged.bound(root,site) or operation=='configure-backend','Packaged runtime dependency topology is pinned; additional CMS not admitted')
    contract = blog.blog_install_assumptions(root, site)
    plan = contract['blog_runtime_plan']
    connection = cms_connection(project)
    status = {x['id']:x['status'] for x in contract['layers']}
    receipt = {'operation':operation,'site_id':site,'verified':False,'source':'backend'}
    if operation == 'configure-backend':
        config = validate_config(body['config']); data = builder(project)
        # Preserve other builder sections and unknown incumbent backend fields.
        prior = record(data.get('backend'))
        if 'runtimes' in config:
            data['backend'] = {**{k:v for k,v in prior.items() if k not in LEGACY_FIELDS}, **config}
        else:
            require('runtimes' not in prior, 'Existing runtime composition requires a runtimes declaration; singular update refused')
            data['backend'] = {**prior, **config}
        websites.save_website_project_files(root,site,builder=json.dumps(data,ensure_ascii=False,indent=2)+'\n',expected_revision=body['revision'])
        receipt['action'] = 'configuration_saved'
    elif operation == 'select-blog':
        require(can_select_blog(project,plan,connection), 'Existing Blog/CMS/database configuration will not be reset; inspect it instead')
        result = blog.persist_blog_intent(root,site,{'runtime_lane':'local'})
        require(result.get('ok') is True,'Blog intent persistence failed')
        receipt['action'] = 'intent_saved'
    else:
        require(plan['selected'] or plan['enabled'], 'Select Blog intent first')
        require(not websites._directus_reset_required(connection) and connection.get('mode') != 'overwrite_existing', 'Pending or historical overwrite binding requires separate ownership review; WS05 will not execute it')
        if operation == 'prepare-sqlite':
            dbs = [db for db in sqlite_database_connections(project) if db.name == 'content']
            raw = record(record(record(project.manifest.get('backend')).get('databases')).get('connections')).get('content')
            require(raw is None or bool(dbs), 'Existing non-SQLite content connection must not be replaced')
            if dbs and resolve_source_db_path(project,dbs[0]).is_file():
                # Existing configured database is already ready according to the shared authority.
                receipt['action'] = 'existing_database_preserved'
            else:
                require(not dbs or dbs[0].to_manifest_config() == default_sqlite_connection_config(), 'Custom database configuration requires separate provisioning; will not replace it')
                require(not plan['enabled'], 'Existing enabled Blog must not be reset by layer installation')
                target = project.path / 'data/content.sqlite'
                require(not target.is_symlink() and not target.parent.is_symlink() and target.resolve().is_relative_to(project.path.resolve()), 'Unsafe SQLite source path')
                result = blog.install_blog_layer(root,site,'database',{'keep_existing':True})
                require(result.get('ok') is True, str(result.get('message') or 'SQLite preparation failed'))
                receipt['action'] = result['action']
        elif operation == 'bind-directus':
            require(contract['sqlite']['connection_configured'] and contract['sqlite']['source_exists'],'Prepare SQLite first')
            require(body['mode'] in ('use_existing','create_new') and isinstance(body['port'],str) and re.fullmatch(r'[0-9]{1,5}',body['port']) and 1024 <= int(body['port']) <= 65535,'Choose a non-destructive Directus mode and valid port')
            require(not connection and status['cms'] not in ('ready','configured') and not plan['enabled'],'Existing CMS binding must not be silently replaced; inspect it instead')
            volumes = {}
            for key, default in (('database_volume',f'{site}_directus_database'),('uploads_volume',f'{site}_directus_uploads')):
                value = body.get(key,'')
                require(isinstance(value,str) and (value == '' or websites.DIRECTUS_VOLUME_RE.fullmatch(value)), 'Choose valid Docker named volumes or leave both defaults')
                volumes[key] = value or default
            require(volumes['database_volume'] != volumes['uploads_volume'], 'Database and uploads require distinct volumes')
            result = blog.install_blog_layer(root,site,'cms',{'directus_connection':{'mode':body['mode'],'public_port':int(body['port']),**volumes},'keep_existing':True})
            require(result.get('ok') is True,str(result.get('message') or 'Directus configuration failed'))
            receipt['action'] = 'binding_saved_not_started'
        elif operation == 'prepare-blog':
            require(bool(connection) and contract['sqlite']['connection_configured'] and contract['sqlite']['source_exists'],'Prepare SQLite and bind Directus first')
            require(not plan['enabled'] and status['blog'] not in ('ready','pending_deploy','configured'),'Existing Blog configuration must not be rehydrated implicitly')
            for relative in blog.BLOG_SOURCE_FILES:
                target = project.path / relative
                require(not target.exists() and not target.is_symlink() and not any(p.is_symlink() for p in target.parents if p != project.path and p.is_relative_to(project.path)) and target.resolve().is_relative_to(project.path.resolve()), 'Existing or unsafe Blog source file will not be overwritten: '+relative)
            result = blog.install_blog_layer(root,site,'blog',{'keep_existing':True})
            require(result.get('ok') is True,str(result.get('message') or 'Blog preparation failed'))
            receipt['action'] = 'prepared_pending_deploy'
        elif operation == 'start-directus':
            require(bool(connection) and status['cms'] in ('configured','ready','failed','blocked','deploying') and contract['sqlite']['source_exists'], 'Prepare SQLite and bind Directus first')
            require(dedicated_connection(site,connection), 'Shared or custom Directus storage requires separate ownership review; WS05 will not start it')
            # Refuse known cross-site references even if the names look dedicated.
            for other in websites.list_website_projects(root,ensure_defaults=False):
                if other.id != site:
                    c = cms_connection(other); storage = record(record(record(other.manifest.get('backend')).get('cms')).get('storage'))
                    require(not ({connection['database_volume'],connection['uploads_volume']} & {str(x) for x in (c.get('database_volume'),c.get('uploads_volume'),storage.get('database_volume'),storage.get('uploads_volume'))}) and c.get('service_name') != connection['service_name'] and c.get('public_port') != connection['public_port'], 'Another website references the Directus service, port or volumes')
            verify_start_scope(root,project,connection)
            result = websites.configure_website_directus_runtime(root,site,verify=True,timeout_s=180.0)
            # Successful command exit is not runtime verification.
            require(result.get('site_id') == site and result.get('ok') is True and result.get('verified') is True, 'Directus execution or verification failed; inspect server and reopen before retrying')
            checks = result.get('cms_verify',[])
            bootstrap = result.get('directus_bootstrap',[])
            require(len(checks) == 1 and checks[0].get('ok') is True and checks[0].get('service') == connection['service_name'] and checks[0].get('public_url') == connection['public_url'] and len(bootstrap) == 1 and bootstrap[0].get('ok') is True and bootstrap[0].get('service') == connection['service_name'], 'Directus service/schema evidence incomplete; inspect server before retrying')
            receipt.update(action='local_directus_verified',verified=True,service=connection['service_name'],checks={'service':True,'bootstrap':True})
    # Reobserve actual persistent state, not the requested state. No deployment.
    return {'project':websites.read_website_project_files(root,site),'runtime':inspect_runtime(root,site),'receipt':receipt}
