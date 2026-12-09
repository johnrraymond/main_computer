"""WS05 admission over the existing website / Blog / SQLite / Directus authorities.

No container or database implementation is duplicated here. Configuration is not
runtime verification. Destructive reset is intentionally not admitted by WS05.
"""
import json
import re
from pathlib import PurePosixPath

from main_computer import blog_install as blog
from main_computer import website_project_manifest as websites
from main_computer.sqlite_publish import default_sqlite_connection_config, sqlite_database_connections, resolve_source_db_path

Error = websites.WebsiteProjectError
RUNTIMES = {'none', 'fastapi', 'node-express', 'worker'}
PRODUCTS = {'api', 'forms', 'database', 'blog', 'auth', 'email', 'jobs', 'webhooks', 'ai', 'secrets', 'logs'}
OPS = {'configure-backend': {'config'}, 'select-blog': set(), 'prepare-sqlite': set(),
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


def validate_config(text):
    require(isinstance(text, str) and 0 < len(text) <= 65536, 'Supply a backend configuration JSON object (maximum 64 KiB)')
    config = json.loads(text)
    require(isinstance(config, dict) and set(config) == {'runtime','base_path','entry','capabilities','routes'}, 'Backend configuration requires runtime, base_path, entry, capabilities and routes')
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


def cms_connection(project):
    return record(record(record(project.manifest.get('backend')).get('cms')).get('local_connection'))


def inspect_runtime(root, site):
    project = websites.load_website_project(root, site)
    revision = websites._website_revision(project)
    contract = blog.blog_install_assumptions(root, site)
    connection = cms_connection(project)
    config = builder(project).get('backend', {'runtime':'none','base_path':'/api','entry':'backend/app.py','capabilities':[],'routes':[]})
    return {'site_id':site,'revision':revision,'config':config,
            'configuration_only':True,'runtime_plan':contract['blog_runtime_plan'],
            'layers':[{k:l[k] for k in ('id','label','status','existing_resource_detected')} for l in contract['layers']],
            'sqlite':contract['sqlite'], 'directus':contract['directus'],
            'connection':{k:connection[k] for k in ('mode','service_name','database_volume','uploads_volume','public_port','managed','external','reset_requested') if k in connection}}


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
    require(set(body) == {'site_id','revision','operation','confirm'} | OPS[operation] and body['confirm'] is True
            and isinstance(body['revision'],str) and bool(body['revision']), 'Exact runtime operation, revision and confirmation required')
    project = websites.load_website_project(root, site)
    websites._require_website_revision(project, body['revision'])
    contract = blog.blog_install_assumptions(root, site)
    plan = contract['blog_runtime_plan']
    connection = cms_connection(project)
    status = {x['id']:x['status'] for x in contract['layers']}
    receipt = {'operation':operation,'site_id':site,'verified':False,'source':'backend'}
    if operation == 'configure-backend':
        config = validate_config(body['config']); data = builder(project)
        # Preserve other builder sections and unknown incumbent backend fields.
        data['backend'] = {**record(data.get('backend')), **config}
        websites.save_website_project_files(root,site,builder=json.dumps(data,ensure_ascii=False,indent=2)+'\n',expected_revision=body['revision'])
        receipt['action'] = 'configuration_saved'
    elif operation == 'select-blog':
        require(not plan['selected'] and not plan['enabled'] and not connection and not project.manifest.get('blog_install') and not record(project.manifest.get('runtime_config')).get('content') and not record(project.manifest.get('backend')).get('cms') and not sqlite_database_connections(project), 'Existing Blog/CMS/database configuration will not be reset; inspect it instead')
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
            result = blog.install_blog_layer(root,site,'cms',{'directus_connection':{'mode':body['mode'],'public_port':int(body['port'])},'keep_existing':True})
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
            require(connection.get('managed') is True and connection.get('external') is False and connection.get('service_name') == websites._safe_directus_service_name(site)
                    and connection.get('database_volume') == f'{site}_directus_database' and connection.get('uploads_volume') == f'{site}_directus_uploads', 'Shared or custom Directus storage requires separate ownership review; WS05 will not start it')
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
