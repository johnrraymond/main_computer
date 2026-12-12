"""GLR07D: packaged local runtime adapter for the existing website publisher.

One local lane, one pinned package, private per-site provisioning evidence.
No remote publication, migration, financial write admission or volume removal.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import time
import uuid
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler
import yaml
from main_computer import web_studio_glr_contract as contract
from main_computer import web_studio_runtime as runtime
from main_computer.container_runtime import resolve_container_runtime
from main_computer.website_mutation_authority import atomic_bytes, linked

KIND = 'great-library'
API = 'runtime-great-library'
DB = 'runtime-glr-database'
VOLUMES = {'glr_database':'database','glr_assets':'assets','glr_fence':'monetary_fence'}
LABEL = 'mc.web-studio.glr-owner'
ONLY = [{'runtime':KIND}]
require = runtime.require


def selected(project):
    if not (project.path/'builder.json').is_file():return False
    raw = runtime.record(runtime.builder(project).get('backend'))
    return 'runtimes' in raw and any(r['runtime']==KIND for r in runtime.composition_config(raw)['runtimes'])


def directory(root, site):
    require(isinstance(site,str) and re.fullmatch(r'[a-z0-9][a-z0-9-]{0,79}',site),'Invalid packaged runtime site')
    p = Path(root).resolve() / 'runtime/local-platform/glr' / site
    require(p.resolve()==p and not any(linked(q) for q in (p,*p.parents)), 'Indirect packaged runtime state refused')
    return p


def bound(root, site):
    return directory(root,site).exists()


def read_state(root,site):
    p=directory(root,site)/'gateway/binding.json'
    require(p.resolve()==p and p.is_file() and not linked(p) and p.stat().st_size<=4096,'Packaged runtime binding missing; inspect incomplete provisioning')
    s=json.loads(p.read_text(encoding='utf-8'))
    require(set(s)=={'site','owner','digest','service','port','deployment_id'} and s['site']==site
            and re.fullmatch('[a-f0-9]{32}',s['owner']) and re.fullmatch('[a-f0-9]{64}',s['digest'])
            and re.fullmatch('[a-z0-9][a-z0-9_.-]*',s['service']) and type(s['port']) is int and 1<=s['port']<=65535
            and (s['deployment_id'] is None or str(uuid.UUID(s['deployment_id']))==s['deployment_id']), 'Invalid packaged runtime binding')
    return s


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _digest(files):
    return _hash(json.dumps({k:_hash(v) for k,v in files.items()},sort_keys=True,separators=(',',':')).encode())


def package(root, *, source=None):
    """Capture the trusted implementation and gateway recipe, not user site files."""
    from main_computer.web_studio_runtime_release import GATEWAY
    from main_computer.web_studio_glr_binding import package_root
    p=Path(source) if source is not None else package_root(root)
    c=contract.contract(p)
    names=['Dockerfile','.dockerignore','requirements.txt','runtime.json','compose.yaml','contracts/openapi-v1.json']
    names += [x.relative_to(p).as_posix() for x in sorted((p/'library').rglob('*')) if x.suffix in ('.py','.sql') and '__pycache__' not in x.parts]
    require(len(names)<=128 and 'library/app.py' in names,'Invalid packaged runtime source inventory')
    files={n:contract._read(p,n,512*1024) for n in names}
    require(sum(map(len,files.values()))<=2*1024*1024,'Packaged runtime source exceeds budget')
    recipe=GATEWAY+'\n'+LOCAL_LAUNCH
    files['.gateway-recipe']=recipe.encode()
    return {'runtime':KIND,'source_digest':_digest(files),'runtime_version':c['runtime_version'],
            'schema_version':c['schema_version'],'routes':[{'method':r['method'],'path':r['path']} for r in c['routes'] if r['binding']=='website']},files


def admission(root,project,lane):
    require(lane in ('local','remote-prod'),'Great Library packaged runtime is not admitted in development lane')
    raw=runtime.record(runtime.builder(project).get('backend'))
    require(runtime.composition_config(raw)['runtimes']==ONLY,'Great Library mixed-runtime provisioning is not admitted yet')
    from main_computer import website_project_manifest as w
    from main_computer.local_platform_compose import _directus_required
    require(not runtime.cms_connection(project) and not _directus_required(project.manifest) and not w._blog_runtime_required(project),'Great Library with CMS provisioning is not admitted yet')
    ev,_=package(root)
    if bound(root,project.id):
        require(read_state(root,project.id)['digest']==ev['source_digest'],'Packaged runtime release changed; explicit upgrade qualification required')
    return ev


def _docker(root,*args):
    engine=resolve_container_runtime(cwd=root,probe=False)
    require(engine.runtime=='docker','Packaged runtime local provisioning requires Docker')
    try:
        r=subprocess.run(engine.container_args(*args),cwd=root,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=45)
    except (OSError,subprocess.TimeoutExpired):
        raise runtime.Error('Packaged runtime Docker observation unavailable') from None
    require(r.returncode==0,'Packaged runtime Docker observation failed')
    return r.stdout


def scope_name(s):
    return 'ws-local-'+s['owner']


def volume_names(s):
    return {key:'mc-ws-glr-'+s['owner']+'-'+suffix for key,suffix in VOLUMES.items()}


def check_ownership(root,site,service,state=None):
    from main_computer.local_platform_compose import site_compose_project_name
    project=site_compose_project_name(site)
    ids=_docker(root,'ps','-aq','--filter','label=com.docker.compose.project='+project).split()
    rows=json.loads(_docker(root,'inspect','--type','container',*ids)) if ids else []
    seen=set(); expected={API,DB,service}
    for row in rows:
        labels=row.get('Config',{}).get('Labels') or {}; name=labels.get('com.docker.compose.service')
        if name not in expected:
            require(False,'Existing site service outside packaged topology; use a fresh website')
        require(state is not None and name not in seen and labels.get(LABEL)==state['owner']
                and labels.get('com.docker.compose.project')==project,'Existing or foreign local container; packaged adoption is not admitted')
        seen.add(name)
        if name in (API,DB):
            mounts={m.get('Destination'):m.get('Name') for m in row.get('Mounts',[]) if m.get('Type')=='volume'}
            v=volume_names(state)
            want={'/var/lib/postgresql/data':v['glr_database']} if name==DB else {'/var/lib/great-library/assets':v['glr_assets'],'/var/lib/great-library/fence':v['glr_fence']}
            require(mounts==want and all(m.get('Type')=='volume' for m in row.get('Mounts',[])) and not row.get('HostConfig',{}).get('PortBindings'),'Packaged runtime storage or port ownership changed')
        else:
            ports=row.get('HostConfig',{}).get('PortBindings') or {}
            require(ports=={'8080/tcp':[{'HostIp':'127.0.0.1','HostPort':str(state['port'])}]},'Packaged site port ownership changed')
    if state:
        existing=set(_docker(root,'volume','ls','--format','{{.Name}}').splitlines()); names=set(volume_names(state).values())
        present=names & existing
        if state['deployment_id'] is not None:require(present==names,'Persistent runtime storage missing; refusing replacement')
        if present:
            volumes=json.loads(_docker(root,'volume','inspect',*sorted(present)))
            require({v.get('Name') for v in volumes}==present,'Persistent volume inventory mismatch')
            for row in volumes:
                labels=row.get('Labels') or {}
                require(labels.get(LABEL)==state['owner'] and labels.get('com.docker.compose.project')==project,'Foreign persistent runtime volume refused')
    return seen


def _private(path,data):
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|getattr(os,'O_BINARY',0),0o600)
    with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())


def prepare(root,project,service,port,expected=None):
    ev,files=package(root); admitted=admission(root,project,'local'); folder=directory(root,project.id)
    require(ev==admitted and (expected is None or expected==ev),'Packaged runtime changed after planning')
    if folder.exists():
        s=read_state(root,project.id)
        require(s['service']==service and s['port']==port and s['digest']==ev['source_digest'],'Packaged placement or source changed')
        check_ownership(root,project.id,service,s); validate_snapshot(folder,s)
        return s
    check_ownership(root,project.id,service)
    folder.mkdir(parents=True,mode=0o700,exist_ok=False)
    s={'site':project.id,'owner':secrets.token_hex(16),'digest':ev['source_digest'],'service':service,'port':port,'deployment_id':None}
    # An interrupted write leaves a refused, inspectable binding, never silently regenerated secrets.
    for name,data in files.items():
        dst=folder/'package'/name;dst.parent.mkdir(parents=True,exist_ok=True);_private(dst,data)
    (folder/'gateway').mkdir()
    recipe=files['.gateway-recipe'].decode(); composition={'runtimes':[ev|{'service':API}],'digest':ev['source_digest']}
    launcher=recipe+'\nrun('+repr(composition)+','+repr(s['owner'])+','+repr(scope_name(s))+','+repr(ev['runtime_version'])+','+repr(ev['schema_version'])+')\n'
    _private(folder/'gateway/launch.py',launcher.encode())
    _private(folder/'database.env',('GLR_DB_PASSWORD='+secrets.token_hex(32)+'\n').encode())
    # Database and API consume different env names but identical secret bytes.
    password=(folder/'database.env').read_text().split('=',1)[1].strip()
    _private(folder/'postgres.env',('POSTGRES_PASSWORD='+password+'\n').encode())
    _private(folder/'gateway/binding.json',(json.dumps(s,sort_keys=True)+'\n').encode())
    return s


def validate_snapshot(folder,s):
    p=folder/'package'; files={}
    require(p.is_dir() and p.resolve()==p,'Missing packaged snapshot')
    for f in p.rglob('*'):
        require(not linked(f) and f.resolve()==f,'Indirect packaged snapshot')
        if f.is_file():
            require(f.stat().st_size<=512*1024 and len(files)<128,'Packaged snapshot exceeds budget');files[f.relative_to(p).as_posix()]=f.read_bytes()
    require(_digest(files)==s['digest'],'Packaged runtime snapshot changed')
    for name,prefix in [('database.env','GLR_DB_PASSWORD='),('postgres.env','POSTGRES_PASSWORD=')]:
        f=folder/name;require(f.is_file() and not linked(f) and re.fullmatch(prefix+'[a-f0-9]{64}\n?',f.read_text()),'Invalid packaged runtime secret state')
    require((folder/'database.env').read_text().split('=',1)[1].strip()==(folder/'postgres.env').read_text().split('=',1)[1].strip(),'Packaged runtime secret state differs')
    f=folder/'gateway/launch.py';require(f.is_file() and not linked(f),'Missing packaged gateway')
    # The launcher must be exactly derived from pinned package bytes, not site-authored code.
    ev=contract.contract(p); routes=[{'method':r['method'],'path':r['path']} for r in ev['routes'] if r['binding']=='website']
    composition={'runtimes':[{'runtime':KIND,'source_digest':s['digest'],'runtime_version':ev['runtime_version'],'schema_version':ev['schema_version'],'routes':routes,'service':API}],'digest':s['digest']}
    expected=files['.gateway-recipe'].decode()+'\nrun('+repr(composition)+','+repr(s['owner'])+','+repr(scope_name(s))+','+repr(ev['runtime_version'])+','+repr(ev['schema_version'])+')\n'
    require(f.read_text()==expected,'Packaged gateway changed')


def augment(root,site,text):
    s=read_state(root,site);folder=directory(root,site);validate_snapshot(folder,s)
    spec=yaml.safe_load(text); services=spec['services'];web=services[s['service']]
    require(not spec.get('volumes') and API not in services and DB not in services and not web.get('depends_on'),'Existing CMS or packaged dependency collision')
    # Development is explicitly unadmitted. Do not generate a competing site lane.
    spec['services']=services={s['service']:web}
    require(API not in services and DB not in services and not web.get('depends_on'),'Packaged service name or dependency collision')
    source=yaml.safe_load((folder/'package/compose.yaml').read_text());db=source['services']['database']
    # Admit fixed keys only, never execute arbitrary Compose fields from a package.
    services[DB]={'image':db['image'],'environment':{'POSTGRES_DB':'great_library','POSTGRES_USER':'great_library'},'env_file':[str(folder/'postgres.env')],
                  'volumes':['glr_database:/var/lib/postgresql/data'],'restart':'unless-stopped','healthcheck':{'test':['CMD-SHELL','pg_isready -U great_library -d great_library'],'interval':'5s','timeout':'3s','retries':10},'labels':{LABEL:s['owner']}}
    services[API]={'build':{'context':str(folder/'package'),'dockerfile':'Dockerfile'},'expose':['8080'],
                   'environment':{'GLR_DB_HOST':DB,'GLR_DB_PORT':'5432','GLR_DB_NAME':'great_library','GLR_DB_USER':'great_library','GLR_NETWORK_SCOPE':scope_name(s),'GLR_OPERATOR_WALLETS':'','GLR_ASSET_ROOT':'/var/lib/great-library/assets','GLR_FENCE_ROOT':'/var/lib/great-library/fence'},
                   'env_file':[str(folder/'database.env')],'volumes':['glr_assets:/var/lib/great-library/assets','glr_fence:/var/lib/great-library/fence'],
                   'depends_on':{DB:{'condition':'service_healthy'}},'restart':'unless-stopped','healthcheck':{'test':['CMD','python','-c',"import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/readyz', timeout=10).close()"],'interval':'10s','timeout':'12s','retries':5},'labels':{LABEL:s['owner']}}
    web['ports']=[f"127.0.0.1:{s['port']}:8080"]
    web['depends_on']={API:{'condition':'service_healthy'}};web['labels']={LABEL:s['owner']}
    web['volumes']=[{'type':'bind','source':str(Path(root).resolve()/'runtime/websites'/site),'target':'/app/runtime/websites/'+site,'read_only':True},
                    {'type':'bind','source':str(folder/'gateway'),'target':'/glr-gateway','read_only':True}]
    web['command']=['python','/glr-gateway/launch.py']
    spec.setdefault('volumes',{}).update({k:{'name':v,'labels':{LABEL:s['owner']}} for k,v in volume_names(s).items()})
    return '# Generated packaged local runtime; credentials remain outside website source.\n'+yaml.safe_dump(spec,sort_keys=False)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


def verify(root,site,*,bind=False,timeout=45):
    s=read_state(root,site)
    require(check_ownership(root,site,s['service'],s)=={s['service'],API,DB},'Packaged runtime services incomplete')
    opener=build_opener(ProxyHandler({}),NoRedirect());base=f"http://127.0.0.1:{s['port']}"
    def read(path):
        with opener.open(base+path,timeout=4) as r:
            data=r.read(8193);require(r.status==200 and len(data)<=8192,'Packaged runtime HTTP witness unavailable');return json.loads(data)
    deadline=time.monotonic()+timeout
    while True:
        try:
            witness=read('/api/site/runtime-composition');scope=read('/api/v1/auth/scope')
            require(witness=={'receipt':s['owner'],'digest':s['digest'],'runtimes':{API:{'receipt':s['owner'],'runtime':KIND,'source_digest':s['digest']}}},'Packaged runtime release witness mismatch')
            deployment=str(uuid.UUID(scope['deployment_id']))
            require(scope=={'runtime_id':KIND,'deployment_id':deployment,'network_scope':scope_name(s)},'Packaged runtime scope mismatch')
            require(s['deployment_id'] is None and bind or s['deployment_id']==deployment,'Persistent deployment identity changed')
            if s['deployment_id'] is None:
                s['deployment_id']=deployment;atomic_bytes(directory(root,site)/'gateway/binding.json',(json.dumps(s,sort_keys=True)+'\n').encode())
            return {'verified':True,'deployment_id':deployment,'network_scope':scope_name(s),'source_digest':s['digest']}
        except (OSError,ValueError,KeyError,TypeError):
            if time.monotonic()>=deadline:raise runtime.Error('Packaged runtime readiness or persistent identity verification failed') from None
            time.sleep(0.5)


LOCAL_LAUNCH = r"""
def run(composition, owner, scope, version, schema):
    import sys, uuid
    sys.path.insert(0,'/app')
    import app
    def read(path):
        conn=http.client.HTTPConnection('runtime-great-library',8080,timeout=3)
        try:
            conn.request('GET',path);r=conn.getresponse();raw=r.read(8193)
            if r.status!=200 or len(raw)>8192:raise ValueError('runtime not ready')
            return json.loads(raw)
        finally:conn.close()
    def ready(service):
        try:
            if service!='runtime-great-library':return False
            r=read('/readyz');i=read('/api/v1/runtime');s=read('/api/v1/auth/scope')
            from pathlib import Path
            binding=json.loads(Path('/glr-gateway/binding.json').read_text())
            if binding['owner']!=owner or binding['digest']!=composition['digest'] or binding['deployment_id'] not in (None,s['deployment_id']):return False
            return (r['ok'] is True and r['dependencies']['database']=={'ok':True,'schema_version':schema}
                    and r['dependencies']['assets']['ok'] is True and i['runtime_id']=='great-library'
                    and i['runtime_version']==version and i['api_version']=='v1' and s['runtime_id']=='great-library'
                    and s['network_scope']==scope and str(uuid.UUID(s['deployment_id']))==s['deployment_id'])
        except (OSError,ValueError,KeyError,TypeError,http.client.HTTPException):return False
    attach(app,composition,owner,ready_override=ready,admitted=lambda:True)
    app.main()
"""
