"""Canonical Coolify API-only publication. No host transport; explicitly reviewed web-only resource adoption.
The D2D inline Compose release method is bounded and admits only web artifacts.
CMS is either an explicitly bound external HTTPS service or an owned private Directus service.
"""
import base64
import hashlib
import ipaddress
import json
import re
import socket
import secrets
import zlib
from urllib.parse import urlsplit
from deploy.coolify import remote_site_release as protocol
from main_computer import web_studio_remote_release as remote
from main_computer import web_studio_runtime_release as runtimes
from main_computer import web_studio_glr_remote as glr_remote
from main_computer.website_coolify_harness import registered_controller, inventory, select, verify_project, verify_server, environments
from main_computer.website_coolify_harness import Coolify, UUID
from main_computer.web_studio_runtime import require

KEY='web_studio_coolify'
ADOPTION_KEY='web_studio_coolify_adoption'
FIELDS={'controller_id','network','server_uuid','project_uuid','environment_uuid','domain','cms_url'}
# Coolify v4.7.10 writes Compose over stdin, not one shell argument.
# Keep the already deployed argv-list format, but enforce separate bounds for
# each argument, aggregate argv, and the actual serialized API declaration.
# Linux execve also counts environment/pointers; 256 KiB leaves headroom on
# normal Docker Linux runtimes (remote deployment still requires acceptance).
ARG_CHUNK=8192
MAX_INLINE=256*1024
MAX_COMPOSE_WIRE=384*1024
MAX_SAVED_COMPOSE=512*1024
LABEL='io.main-computer.web-studio.owner'
CMS_URL='http://cms:8055'
CMS_EMAIL='admin@example.com'
CMS_IMAGE='directus/directus:11.5.1'
CMS_SOURCE='main_computer/directus_blog_bootstrap.py'
STARTUP=r'''
import base64, importlib.util, json, os, pathlib, sys, tempfile, zlib
bundle=json.loads(zlib.decompress(base64.b64decode(''.join(sys.argv[1:]))))
site=bundle['site']; receipt=bundle['receipt']; digest=bundle['digest']
worker={'__name__':'ws_release'}; exec(compile(base64.b64decode(bundle['worker']),'<release-worker>','exec'),worker)
root=pathlib.Path(tempfile.mkdtemp(prefix='web-studio-')); target=root/site
files=worker['unpack'](base64.b64decode(bundle['archive']),digest)
assert worker['install'](target,site,bundle['owner'],receipt,digest,files)['state']=='complete'
assert worker['observe'](target,site,bundle['owner'],receipt,digest)['state']=='complete'
os.environ['CONTENT_ROOT']=str(root)
if bundle.get('managed_cms'):
    import time, urllib.request
    deadline=time.monotonic()+150
    while True:
        try:
            with urllib.request.urlopen('http://cms:8055/server/ping',timeout=4) as response:
                if response.read(16).strip()==b'pong':break
        except OSError:pass
        if time.monotonic()>=deadline:raise RuntimeError('CMS_NOT_READY')
        time.sleep(2)
    if bundle.get('cms_bootstrap'):
        ctx={'__name__':'ws_cms_bootstrap'}
        exec(compile(base64.b64decode(bundle['cms_bootstrap']),'<cms-bootstrap>','exec'),ctx)
        password=os.environ.pop('WS_CMS_PASSWORD')
        result=ctx['ensure_directus_blog_runtime']('http://cms:8055',admin_email='admin@example.com',admin_password=password,timeout_s=12)
        if result.get('ok') is not True:raise RuntimeError('CMS_BOOTSTRAP_FAILED')
        del password,result
        ctx.clear()
spec=importlib.util.spec_from_file_location('ws_site_runtime',target/worker['RUNTIME'])
app=importlib.util.module_from_spec(spec);spec.loader.exec_module(app)
if bundle.get('runtime_release'):
    gateway={'__name__':'ws_runtime_gateway'}
    exec(compile(base64.b64decode(bundle['gateway']),'<runtime-gateway>','exec'),gateway)
    if bundle['runtime_release'].get('packaged')=='great-library':
        gateway['attach'](app,bundle['runtime_release'],receipt,ready_override=gateway['glr_ready'](bundle['runtime_release'],bundle['owner'],bundle.get('packaged_previous_deployment')))
    else:gateway['attach'](app,bundle['runtime_release'],receipt)
app.main()
'''


def sha(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def addresses(host):
    values={x[4][0] for x in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)}
    require(values and all(ipaddress.ip_address(x).is_global and not ipaddress.ip_address(x).is_multicast for x in values),'Public DNS address required')
    return values


def validate(config):
    require(isinstance(config,dict) and set(config) in (FIELDS,FIELDS|{'cms_mode'}) and all(isinstance(v,str) and len(v)<=2048 for v in config.values()),'Exact Coolify target configuration required')
    require(re.fullmatch(r'coolify-[A-Za-z0-9_-]{1,119}',config['controller_id']) and config['network'] in ('mainnet','testnet','test','dev'),'Registered Mother controller and network required')
    require(all(UUID.fullmatch(config[k]) for k in ('server_uuid','project_uuid','environment_uuid')),'Explicit placement UUIDs required')
    require('cms_mode' not in config or (config['cms_mode']=='managed' and not config['cms_url']),'Managed CMS requires cms_mode=managed and an empty cms_url')
    for key in ('domain','cms_url'):
        if key=='cms_url' and not config[key]:continue
        value=config[key];host=remote._public_https(value)
        require(value.isascii() and not any(c.isspace() for c in value) and '.' in host and re.fullmatch(r'[a-z0-9.-]+',host),'HTTPS DNS root required')
    require(not config['cms_url'] or urlsplit(config['cms_url']).hostname!=urlsplit(config['domain']).hostname,'CMS must be independently hosted')
    return {**config,'domain':'https://'+urlsplit(config['domain']).hostname+'/','cms_url':('https://'+urlsplit(config['cms_url']).hostname) if config['cms_url'] else ''}


def discover(root,config):
    require(isinstance(config,dict) and set(config)=={'controller_id','network'} and all(isinstance(v,str) for v in config.values()),'Controller discovery requires controller_id and network')
    require(re.fullmatch(r'coolify-[A-Za-z0-9_-]{1,119}',config['controller_id']) and config['network'] in ('mainnet','testnet','test','dev'),'Registered Mother controller and network required')
    try:
        url,token,_,_,_=registered_controller(root/'runtime/state',config['network'],config['controller_id'],'web-studio-discovery')
        client=Coolify(url,token,registered_controller=True);inv=inventory(client)
        require(len(inv['projects'])<=100,'Controller inventory exceeds budget')
        return {**config,**inv,'environments_by_project':{p['uuid']:environments(client,p['uuid'],inv['projects']) for p in inv['projects']},'management_transport':client.management_transport,'read_only':True}
    except Exception:raise ValueError('Registered Coolify inventory unavailable') from None


def context(root,config):
    config=validate(config)
    try:
        url,token,_,generation,network=registered_controller(root/'runtime/state',config['network'],config['controller_id'],'web-studio')
        client=Coolify(url,token,registered_controller=True)
        inv=inventory(client);sid=config['server_uuid'];pid=config['project_uuid'];eid=config['environment_uuid']
        verify_server(client,select(inv['servers'],sid,'SERVER'))
        verify_project(client,select(inv['projects'],pid,'PROJECT'))
        env=select(environments(client,pid,inv['projects']),eid,'ENVIRONMENT')
        detail=client.request('GET','/projects/'+pid+'/'+eid)
        require(detail.get('uuid')==eid and detail.get('name')==env['name'] and type(detail.get('id')) is int and detail['id']>0,'Environment identity unavailable')
        server=client.request('GET','/servers/'+sid)
        host=server.get('ip');require(isinstance(host,str) and host,'Server address unavailable')
        if host in ('localhost','127.0.0.1','::1','host.docker.internal'):host=urlsplit(client.url).hostname
        ips=addresses(host);require(len(ips)==1 and addresses(urlsplit(config['domain']).hostname)==ips,'Website DNS does not match selected server')
        if config['cms_url']:addresses(urlsplit(config['cms_url']).hostname)
        binding={'origin_digest':sha(client.url),'generation':str(generation),'environment_id':detail['id'],'environment_name':env['name'],'server_ip':next(iter(ips)),'management_transport':client.management_transport}
        return client,binding
    except Exception as exc:
        # Do not reflect controller responses or credentials into a browser/report.
        if isinstance(exc,ValueError):raise
        raise ValueError('Coolify placement or registered API authority unavailable') from None


def managed(target):return target.get('cms_mode')=='managed'


def cms_storage(owner, password, secret):
    labels={LABEL:owner}
    return ({'image':CMS_IMAGE,'environment':{'SECRET':secret,'ADMIN_EMAIL':CMS_EMAIL,'ADMIN_PASSWORD':password,'DB_CLIENT':'sqlite3','DB_FILENAME':'/directus/database/data.db','WEBSOCKETS_ENABLED':'false'},'volumes':['database:/directus/database','uploads:/directus/uploads'],'labels':labels,'restart':'unless-stopped','mem_limit':'768m','cpus':1.0}, {'database':{'labels':labels},'uploads':{'labels':labels}})


def cms_bootstrap_source(root):
    path=root/CMS_SOURCE
    require(path.is_file() and path.resolve()==path.absolute() and not path.is_symlink(),'Trusted CMS bootstrap missing or indirect')
    source=path.read_bytes();require(len(source)<=256*1024,'CMS bootstrap exceeds budget')
    return source


def spec(root,target,files,owner,receipt,*,previous_spec=None):
    require(protocol.TOKEN.fullmatch(owner) and protocol.TOKEN.fullmatch(receipt),'Invalid release identity')
    require(protocol.digest(protocol.validated_hashes(protocol.hashes(files)))==target['artifact_digest'],'Artifact digest mismatch')
    worker_path=root/'deploy/coolify/remote_site_release.py'
    require(worker_path.resolve()==worker_path.absolute() and not worker_path.is_symlink(),'Indirect release worker refused')
    worker=worker_path.read_bytes()
    require(protocol.sha(worker)==target['worker_sha256'],'Release worker changed')
    b64=lambda b:base64.b64encode(b).decode('ascii')
    bundle={'site':target['site_slug'],'owner':owner,'receipt':receipt,'digest':target['artifact_digest'],'archive':b64(protocol.zip_bytes(files)),'worker':b64(worker)}
    runtime_release=target.get('runtime_release')
    runtime_services={}
    packaged=glr_remote.is_packaged(target)
    packaged_volumes=None
    if packaged:
        from main_computer.website_project_manifest import load_website_project
        current,packages=glr_remote.capture(root,load_website_project(root,target['site_slug']))
        require(current==runtime_release and not managed(target) and not target['cms_url'] and not target.get('runtime_topology') and not target.get('adoption'),'Packaged runtime release or topology changed')
        password=secrets.token_hex(32) if previous_spec is None else previous_spec['services'][glr_remote.DB]['environment']['POSTGRES_PASSWORD']
        runtime_services,packaged_volumes=glr_remote.services(current,packages,owner,password,label=LABEL,chunk=ARG_CHUNK,max_inline=MAX_INLINE)
        if previous_spec is not None:
            require(set(previous_spec)=={'services','volumes'} and set(previous_spec['services'])=={'web',*runtime_services} and all(previous_spec['services'][k]==v for k,v in runtime_services.items()) and previous_spec['volumes']==packaged_volumes,'Packaged runtime storage or credentials changed; review required')
            require(target.get('packaged_previous_deployment'),'Prior packaged identity required')
        bundle['runtime_release']=current
        bundle['gateway']=b64((runtimes.GATEWAY+glr_remote.READY).encode())
        bundle['packaged_previous_deployment']=target.get('packaged_previous_deployment')
    elif runtime_release:
        from main_computer.website_project_manifest import load_website_project
        current,packages=runtimes.capture(load_website_project(root,target['site_slug']))
        require(current==runtime_release,'Private backend source or execution recipe changed')
        bundle['runtime_release']=current
        bundle['gateway']=b64(runtimes.GATEWAY.encode())
        runtime_services=runtimes.services(current,packages,owner,receipt,chunk=ARG_CHUNK,max_inline=MAX_INLINE,label=LABEL)
    # Only the previously admitted runtime set may be replaced. The publisher
    # binds this transition to verified receipts and the exact incumbent digest.
    transition=target.get('runtime_topology')
    before=set(transition['before']) if transition else set(runtime_services)
    require(packaged or before<=set(runtimes.NAMES.values()),'Invalid prior runtime topology')
    if transition:
        require(set(transition['after'])==set(runtime_services),'Runtime transition differs from captured composition')
        require(previous_spec is not None and sha(previous_spec)==transition['previous_compose_digest'],'Runtime transition requires exact incumbent Compose')
    cms=None;volumes=None;password=None
    if managed(target):
        source=cms_bootstrap_source(root)
        require(protocol.sha(source)==target['cms_bootstrap_sha256'],'CMS bootstrap changed')
        bundle['managed_cms']=True
        if previous_spec is None:
            password=secrets.token_hex(32)
            cms,volumes=cms_storage(owner,password,secrets.token_hex(32))
            bundle['cms_bootstrap']=b64(source)
        else:
            require(set(previous_spec)=={'services','volumes'} and set(previous_spec['services'])==({'web','cms'}|before),'Managed CMS declaration changed')
            cms=previous_spec['services']['cms'];volumes=previous_spec['volumes']
            env=cms.get('environment',{})
            require(all(isinstance(env.get(k),str) and re.fullmatch(r'[a-f0-9]{64}',env[k]) for k in ('ADMIN_PASSWORD','SECRET')),'Managed CMS credentials unavailable')
            expected_cms,expected_volumes=cms_storage(owner,env['ADMIN_PASSWORD'],env['SECRET'])
            require(cms==expected_cms and volumes==expected_volumes,'Managed CMS configuration changed; storage review required')
    elif not packaged:
        require(previous_spec is None or set(previous_spec)=={'services'} and set(previous_spec['services'])==({'web'}|before),'Existing service topology cannot be changed by publication')
    packed=b64(zlib.compress(json.dumps(bundle,separators=(',',':')).encode(),9))
    command=['python','-B','-c',STARTUP,*[packed[i:i+ARG_CHUNK] for i in range(0,len(packed),ARG_CHUNK)]]
    require(all(len(x.encode())+1<=ARG_CHUNK+1 for x in command),'Coolify command argument exceeds bounded chunk size')
    require(sum(len(x.encode())+1 for x in command)<=MAX_INLINE,'Inline Coolify artifact budget exceeded; no alternate transport')
    env={'SITE_ID':target['site_slug'],'MC_SITE_ID':target['site_slug'],'SITE_LANE':'production','MC_RUNTIME_LANE':'production','BLOG_ENABLED':'true' if target['blog_enabled'] else 'false','BLOG_PROVIDER':'directus'}
    if target['cms_url']:env['DIRECTUS_URL']=target['cms_url']
    if managed(target):
        env['DIRECTUS_URL']=CMS_URL
        if password is not None:env['WS_CMS_PASSWORD']=password
    result={'services':{'web':{'image':'python:3.12-slim','command':command,'environment':env,'expose':['8080'],'labels':{LABEL:owner},'restart':'unless-stopped','mem_limit':'384m','cpus':0.5,'cap_drop':['ALL'],'security_opt':['no-new-privileges:true']}}}
    result['services'].update(runtime_services)
    if cms is not None:result['services']['cms']=cms;result['volumes']=volumes
    if packaged:result['volumes']=packaged_volumes;result['services']['web']['depends_on']={glr_remote.API:{'condition':'service_healthy'}}
    # Check the same encoding used for POST/PATCH, including JSON expansion,
    # before publication admission and again before the actual API mutation.
    compose_wire(result)
    return result


def compose_wire(spec):
    encoded=base64.b64encode(json.dumps(spec,separators=(',',':')).encode()).decode('ascii')
    require(len(encoded)<=MAX_COMPOSE_WIRE,'Coolify serialized Compose exceeds API budget; no alternate transport')
    return encoded


def payload(target,spec):
    return {'docker_compose_raw':compose_wire(spec),'instant_deploy':False,'connect_to_docker_network':False,'force_domain_override':False,'redact_all_env_values_in_logs':True,'urls':[{'name':'web','url':target['url'].rstrip('/')+':8080'}]}


def name(target,owner):return 'web-studio-'+owner


def _resource(client,target,observed):
    item=client.request('GET','/services/'+observed)
    require(item.get('uuid')==observed,'Coolify resource UUID changed')
    require(item.get('environment_id')==target['environment_id'],'Coolify environment changed')
    for key in ('server_uuid','project_uuid','environment_uuid'):
        require(not item.get(key) or item[key]==target[key],'Coolify placement changed')
    hosted=client.request('GET','/servers/'+target['server_uuid']+'/resources')
    if isinstance(hosted,dict):hosted=hosted.get('resources',hosted.get('data'))
    require(isinstance(hosted,list) and sum(isinstance(x,dict) and x.get('uuid')==observed for x in hosted)==1,'Coolify server ownership unavailable')
    apps=item.get('applications');dbs=item.get('databases') or []
    require(isinstance(apps,list) and isinstance(dbs,list) and all(isinstance(x,dict) for x in apps+dbs),'Unexpected component inventory; no adoption')
    web=[x for x in apps if x.get('name')=='web']
    cms=[x for x in apps+dbs if x.get('name')=='cms']
    private=runtimes.names(target)
    packaged=glr_remote.is_packaged(target)
    if packaged:private=private|{glr_remote.DB}
    retired=set(target.get('runtime_topology',{}).get('retired',[]))
    require(retired<=set(runtimes.NAMES.values())-private,'Invalid retired runtime identities')
    components=apps+dbs
    expected={'web'}|({'cms'} if managed(target) else set())|private
    observed_names=[x.get('name') for x in components]
    require(all(isinstance(n,str) for n in observed_names) and len(set(observed_names))==len(observed_names),'Unexpected component inventory; no adoption')
    require(len(web)==1 and len(cms)==int(managed(target)) and expected<=set(observed_names)<=expected|retired,'Unexpected component inventory; no adoption')
    require(not any(x.get('name') in (private|retired)-({glr_remote.DB} if packaged else set()) for x in dbs),'Backend runtime must be an application component')
    require(all(not x.get('fqdn') for x in components if x.get('name') in private|retired),'Backend runtime must remain private')
    # Coolify may keep a component record after its service is removed from
    # Compose. Only a historically admitted, explicitly stopped record is safe.
    from main_computer.website_coolify_harness import safe_status
    require(all(safe_status(x.get('status')).split(':')[0] in ('exited','stopped','dead') for x in apps if x.get('name') in retired),'Retired runtime not confirmed stopped')
    require((web[0].get('fqdn') or '').rstrip('/')==target['url'].rstrip('/'),'Coolify public route changed')
    require(not cms or not cms[0].get('fqdn'),'Managed CMS must remain private')
    return item


def adoption_identity(item):
    web=item['applications'][0]
    require(isinstance(web.get('uuid'),str) and UUID.fullmatch(web['uuid']),'Exact existing web component UUID required')
    require(isinstance(item.get('name'),str) and 0<len(item['name'])<=256 and not item['name'].startswith('web-studio-'),'Already managed or unnamed resource; adoption refused')
    require(item.get('description') is None or isinstance(item['description'],str) and len(item['description'])<=4096,'Invalid existing resource description')
    return sha([item['uuid'],item['name'],item.get('description'),web['uuid']])


def adoption_snapshot(client,target,rid):
    # Deliberately narrow transition: a standalone, stateless web consumer.
    # Never take over a database, CMS, named/bind volume, custom network,
    # credential environment, external port or other unreviewed configuration.
    require(not managed(target) and isinstance(rid,str) and UUID.fullmatch(rid),'Exact existing web-only resource required')
    require(sum(x.get('uuid')==rid for x in client.services())==1,'Existing resource not uniquely visible')
    item=_resource(client,target,rid);identity=adoption_identity(item)
    spec=saved_spec(item)
    require(set(spec)=={'services'} and isinstance(spec['services'],dict) and set(spec['services'])=={'web'},'Adoption requires standalone web service without persistent storage')
    web=spec['services']['web']
    allowed={'image','command','environment','expose','restart','mem_limit','cpus','cap_drop','security_opt'}
    require(isinstance(web,dict) and set(web)<=allowed and web.get('image')=='python:3.12-slim' and web.get('expose')==['8080'],'Existing web declaration requires separate migration review')
    env=web.get('environment',{})
    require(isinstance(env,dict) and set(env)<={'SITE_ID','MC_SITE_ID','SITE_LANE','MC_RUNTIME_LANE','BLOG_ENABLED','BLOG_PROVIDER','DIRECTUS_URL'},'Existing credential or service configuration requires review')
    require(env.get('DIRECTUS_URL','')==target['cms_url'] and env.get('BLOG_ENABLED','false')==('true' if target['blog_enabled'] else 'false'),'Existing CMS binding differs; no adoption')
    require(env.get('SITE_ID',target['site_slug'])==target['site_slug'] and env.get('MC_SITE_ID',target['site_slug'])==target['site_slug'],'Existing site identity differs')
    require(env.get('BLOG_PROVIDER','directus')=='directus','Unsupported existing CMS provider')
    from main_computer.website_coolify_harness import safe_status
    require(safe_status(item['applications'][0].get('status')).split(':')[0]=='running','Existing website must be running for adoption review')
    homepage=remote.https_read(target['url'],'/',protocol.MAX_BYTES,expected_ip=target['server_ip'])
    return {'resource_uuid':rid,'identity_digest':identity,'compose_digest':sha(spec),'homepage_sha256':protocol.sha(homepage),'placement_digest':sha({k:target[k] for k in ('controller_id','network','server_uuid','project_uuid','environment_uuid','environment_id','origin_digest','generation','server_ip','url','cms_url')})}


def owned(client,target,owner,rid=None):
    adopted=target.get('adoption')
    if adopted:
        observed=adopted['resource_uuid']
        require(isinstance(observed,str) and UUID.fullmatch(observed) and owner==adopted['owner'] and (rid is None or rid==observed),'Adopted resource identity changed')
        require(sum(x.get('uuid')==observed for x in client.services())==1,'Adopted resource not uniquely visible')
        item=_resource(client,target,observed)
        require(adoption_identity(item)==adopted['identity_digest'],'Adopted resource identity changed')
        return item
    found=[x for x in client.services() if x.get('name')==name(target,owner)]
    require(len(found)<=1,'Ambiguous Coolify resource name')
    if not found:return None
    observed=found[0].get('uuid');require(isinstance(observed,str) and UUID.fullmatch(observed) and (rid is None or rid==observed),'Coolify resource UUID changed')
    item=_resource(client,target,observed)
    require(item.get('name')==name(target,owner) and item.get('description')=='Web Studio managed '+target['site_slug']+' '+owner,'Foreign Coolify resource')
    return item


def saved_spec(item):
    # Never overwrite an operator-modified Compose declaration, including mounts.
    raw=item.get('docker_compose_raw');require(isinstance(raw,str) and len(raw)<=MAX_SAVED_COMPOSE,'Saved Compose evidence unavailable; review required')
    def unique(pairs):
        result={}
        for key,value in pairs:
            if key in result:raise ValueError('Duplicate Compose key')
            result[key]=value
        return result
    try:
        value=json.loads(raw,object_pairs_hook=unique)
    except (ValueError,TypeError):
        try:value=json.loads(base64.b64decode(raw,validate=True),object_pairs_hook=unique)
        except (ValueError,TypeError):
            # Coolify can normalize raw JSON to YAML. Reject duplicate keys.
            import yaml
            class Unique(yaml.SafeLoader):pass
            def mapping(loader,node):
                result={}
                for key,val in node.value:
                    k=loader.construct_object(key)
                    if k in result:raise ValueError('Duplicate Compose key')
                    result[k]=loader.construct_object(val)
                return result
            Unique.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,mapping)
            try:value=yaml.load(raw,Loader=Unique)
            except Exception:raise ValueError('Saved Compose evidence unavailable; review required') from None
    require(isinstance(value,dict),'Saved Compose evidence unavailable; review required')
    return value


def observed_spec(item):return sha(saved_spec(item))


def target(root,project,config):
    config=validate(config)
    from main_computer import web_studio_glr_provision as packaged
    if packaged.selected(project):
        require(not config['cms_url'] and not managed(config),'Packaged runtime with CMS is not admitted')
        runtime_release,_=glr_remote.capture(root,project)
    else:runtime_release,_=runtimes.capture(project)
    client,binding=context(root,config)
    files,ev=remote.capture(root,project)
    require(not ev['blog_enabled'] or config['cms_url'] or managed(config),'Bind an existing HTTPS Directus service or explicitly select managed CMS before publishing Blog')
    require(ev['blog_enabled'] or not (config['cms_url'] or managed(config)),'CMS binding requires enabled Blog')
    # Override the minimal runtime manifest only; never copy source CMS credentials.
    manifest=json.loads(files['site.json']);manifest.pop('backend',None)
    if config['cms_url']:manifest['backend']={'cms':{'publish':{'url':config['cms_url']}}}
    files['site.json']=json.dumps(manifest,sort_keys=True).encode()
    ev.update(artifact_digest=protocol.digest(protocol.validated_hashes(protocol.hashes(files))),artifact_bytes=sum(map(len,files.values())))
    t={**config,**binding,**ev,'url':config['domain'],'site_slug':project.id,'lane':'remote-prod','mode':'coolify-api','worker_sha256':protocol.sha((root/'deploy/coolify/remote_site_release.py').read_bytes()),'verification':'Coolify resource identity + HTTPS runtime, homepage and CMS published read; no CMS storage mutation'}
    if runtime_release:
        t['runtime_release']=runtime_release
        t['verification']+='; private runtime process readiness and source/receipt identity'
    if managed(t):
        t['cms_bootstrap_sha256']=protocol.sha(cms_bootstrap_source(root))
        t['verification']='Coolify resource identity + HTTPS runtime, homepage and private managed CMS published read; preserve admitted CMS and named volumes'
    adopted=project.manifest.get(ADOPTION_KEY)
    if adopted is not None:
        require(not runtime_release,'Composed runtime topology requires a new managed website; legacy adoption not admitted')
        require(isinstance(adopted,dict) and set(adopted)=={'resource_uuid','identity_digest','compose_digest','homepage_sha256','placement_digest','owner'} and all(isinstance(v,str) for v in adopted.values()),'Invalid adoption evidence')
        require(UUID.fullmatch(adopted['resource_uuid']) and re.fullmatch(r'[a-f0-9]{32}',adopted['owner']) and all(re.fullmatch(r'[a-f0-9]{64}',adopted[k]) for k in ('identity_digest','compose_digest','homepage_sha256','placement_digest')),'Invalid adoption evidence')
        require(not managed(t) and adopted['placement_digest']==sha({k:t[k] for k in ('controller_id','network','server_uuid','project_uuid','environment_uuid','environment_id','origin_digest','generation','server_ip','url','cms_url')}),'Adopted placement changed; review required')
        t['adoption']=adopted
    # Preflight the actual bounded request before consuming a plan.
    spec(root,t,files,'0'*32,'0'*32)
    return client,t,files


def verify(client,target,receipt):
    item=owned(client,target,receipt['remote_owner'],receipt.get('resource_uuid'))
    require(item is not None,'Managed resource not observed')
    require(observed_spec(item)==receipt['compose_digest'],'Saved Compose declaration differs from admitted release')
    if str(item.get('status','')).lower().split(':')[0] in ('exited','stopped','dead'):
        raise ValueError('Website container exited before verification')
    require(remote.verify_public(target,receipt['receipt_id']) is True,'HTTPS verification incomplete')
    if managed(target) or target.get('runtime_release') or target.get('runtime_topology'):
        from main_computer.website_coolify_harness import safe_status
        retired=set(target.get('runtime_topology',{}).get('retired',[]))
        require(all(safe_status(x.get('status')).split(':')[0]=='running' for x in item['applications']+(item.get('databases') or []) if x.get('name') not in retired),'Managed runtime components not running')
    if glr_remote.is_packaged(target):
        receipt['packaged_runtime_verify']=glr_remote.verify_scope(target,receipt['remote_owner'],target.get('packaged_previous_deployment'))
    return item['uuid']
