"""Canonical Coolify API-only publication. No host transport or adoption of existing resources.
The D2D inline Compose release method is bounded and admits only web artifacts.
CMS is a separately operated, explicitly bound HTTPS service, never replaced by this publisher.
"""
import base64
import hashlib
import ipaddress
import json
import re
import socket
import zlib
from urllib.parse import urlsplit
from deploy.coolify import remote_site_release as protocol
from main_computer import web_studio_remote_release as remote
from main_computer.website_coolify_harness import registered_controller, inventory, select, verify_project, verify_server, environments
from main_computer.website_coolify_harness import Coolify, UUID
from main_computer.web_studio_runtime import require

KEY='web_studio_coolify'
FIELDS={'controller_id','network','server_uuid','project_uuid','environment_uuid','domain','cms_url'}
MAX_INLINE=96*1024
LABEL='io.main-computer.web-studio.owner'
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
spec=importlib.util.spec_from_file_location('ws_site_runtime',target/worker['RUNTIME'])
app=importlib.util.module_from_spec(spec);spec.loader.exec_module(app)
app.main()
'''


def sha(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def addresses(host):
    values={x[4][0] for x in socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)}
    require(values and all(ipaddress.ip_address(x).is_global and not ipaddress.ip_address(x).is_multicast for x in values),'Public DNS address required')
    return values


def validate(config):
    require(isinstance(config,dict) and set(config)==FIELDS and all(isinstance(v,str) and len(v)<=2048 for v in config.values()),'Exact Coolify target configuration required')
    require(re.fullmatch(r'coolify-[A-Za-z0-9_-]{1,119}',config['controller_id']) and config['network'] in ('mainnet','testnet','test','dev'),'Registered Mother controller and network required')
    require(all(UUID.fullmatch(config[k]) for k in ('server_uuid','project_uuid','environment_uuid')),'Explicit placement UUIDs required')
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


def spec(root,target,files,owner,receipt):
    require(protocol.TOKEN.fullmatch(owner) and protocol.TOKEN.fullmatch(receipt),'Invalid release identity')
    require(protocol.digest(protocol.validated_hashes(protocol.hashes(files)))==target['artifact_digest'],'Artifact digest mismatch')
    worker_path=root/'deploy/coolify/remote_site_release.py'
    require(worker_path.resolve()==worker_path.absolute() and not worker_path.is_symlink(),'Indirect release worker refused')
    worker=worker_path.read_bytes()
    require(protocol.sha(worker)==target['worker_sha256'],'Release worker changed')
    b64=lambda b:base64.b64encode(b).decode('ascii')
    bundle={'site':target['site_slug'],'owner':owner,'receipt':receipt,'digest':target['artifact_digest'],'archive':b64(protocol.zip_bytes(files)),'worker':b64(worker)}
    packed=b64(zlib.compress(json.dumps(bundle,separators=(',',':')).encode(),9))
    command=['python','-B','-c',STARTUP,*[packed[i:i+8192] for i in range(0,len(packed),8192)]]
    require(sum(len(x.encode())+1 for x in command)<=MAX_INLINE,'Inline Coolify artifact budget exceeded; no alternate transport')
    env={'SITE_ID':target['site_slug'],'MC_SITE_ID':target['site_slug'],'SITE_LANE':'production','MC_RUNTIME_LANE':'production','BLOG_ENABLED':'true' if target['blog_enabled'] else 'false','BLOG_PROVIDER':'directus'}
    if target['cms_url']:env['DIRECTUS_URL']=target['cms_url']
    return {'services':{'web':{'image':'python:3.12-slim','command':command,'environment':env,'expose':['8080'],'labels':{LABEL:owner},'restart':'unless-stopped','mem_limit':'384m','cpus':0.5,'cap_drop':['ALL'],'security_opt':['no-new-privileges:true']}}}


def payload(target,spec):
    return {'docker_compose_raw':base64.b64encode(json.dumps(spec,separators=(',',':')).encode()).decode(),'instant_deploy':False,'connect_to_docker_network':False,'force_domain_override':False,'redact_all_env_values_in_logs':True,'urls':[{'name':'web','url':target['url'].rstrip('/')+':8080'}]}


def name(target,owner):return 'web-studio-'+owner


def owned(client,target,owner,rid=None):
    found=[x for x in client.services() if x.get('name')==name(target,owner)]
    require(len(found)<=1,'Ambiguous Coolify resource name')
    if not found:return None
    observed=found[0].get('uuid');require(isinstance(observed,str) and UUID.fullmatch(observed) and (rid is None or rid==observed),'Coolify resource UUID changed')
    item=client.request('GET','/services/'+observed)
    require(item.get('uuid')==observed and item.get('name')==name(target,owner) and item.get('description')=='Web Studio managed '+target['site_slug']+' '+owner,'Foreign Coolify resource')
    require(item.get('environment_id')==target['environment_id'],'Coolify environment changed')
    for key in ('server_uuid','project_uuid','environment_uuid'):
        require(not item.get(key) or item[key]==target[key],'Coolify placement changed')
    hosted=client.request('GET','/servers/'+target['server_uuid']+'/resources')
    if isinstance(hosted,dict):hosted=hosted.get('resources',hosted.get('data'))
    require(isinstance(hosted,list) and sum(isinstance(x,dict) and x.get('uuid')==observed for x in hosted)==1,'Coolify server ownership unavailable')
    require(not item.get('databases') and isinstance(item.get('applications'),list) and len(item['applications'])==1 and item['applications'][0].get('name')=='web','Unexpected component inventory; no adoption')
    require(item['applications'][0].get('fqdn','').rstrip('/')==target['url'].rstrip('/'),'Coolify public route changed')
    return item


def observed_spec(item):
    # Never overwrite an operator-modified Compose declaration, including mounts.
    raw=item.get('docker_compose_raw');require(isinstance(raw,str) and len(raw)<=512*1024,'Saved Compose evidence unavailable; review required')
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
    return sha(value)


def target(root,project,config):
    config=validate(config);client,binding=context(root,config)
    files,ev=remote.capture(root,project)
    require(not ev['blog_enabled'] or config['cms_url'],'Bind an existing HTTPS Directus service explicitly before publishing Blog')
    require(ev['blog_enabled'] or not config['cms_url'],'CMS binding requires enabled Blog')
    # Override the minimal runtime manifest only; never copy source CMS credentials.
    manifest=json.loads(files['site.json']);manifest.pop('backend',None)
    if config['cms_url']:manifest['backend']={'cms':{'publish':{'url':config['cms_url']}}}
    files['site.json']=json.dumps(manifest,sort_keys=True).encode()
    ev.update(artifact_digest=protocol.digest(protocol.validated_hashes(protocol.hashes(files))),artifact_bytes=sum(map(len,files.values())))
    t={**config,**binding,**ev,'url':config['domain'],'site_slug':project.id,'lane':'remote-prod','mode':'coolify-api','worker_sha256':protocol.sha((root/'deploy/coolify/remote_site_release.py').read_bytes()),'verification':'Coolify resource identity + HTTPS runtime, homepage and CMS published read; no CMS storage mutation'}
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
    return item['uuid']
