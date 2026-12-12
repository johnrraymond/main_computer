"""GLR07E: bounded packaged runtime delivery using canonical Coolify API.
No host transport, remote build context, arbitrary Compose, or package upgrades.
"""
import base64
import hashlib
import json
import re
import uuid
import zlib
from main_computer import web_studio_glr_provision as local
from main_computer import web_studio_runtime_release as release
from main_computer.web_studio_runtime import require

API, DB = local.API, local.DB
KIND = local.KIND

# Equivalent to the trusted Dockerfile's pinned requirements and unprivileged
# runtime. Coolify's admitted API transport has no build-context upload.
# Root is used only to initialize new private volume roots, then dropped.
BOOTSTRAP = r'''
import base64, hashlib, json, os, pathlib, re, stat, subprocess, sys, tempfile, zlib
b=json.loads(zlib.decompress(base64.b64decode(''.join(sys.argv[1:]))))
files={k:base64.b64decode(v,validate=True) for k,v in b['files'].items()}
assert hashlib.sha256(json.dumps({k:hashlib.sha256(v).hexdigest() for k,v in files.items()},sort_keys=True,separators=(',',':')).encode()).hexdigest()==b['digest']
assert re.fullmatch('[a-f0-9]{32}',b['owner']) and os.getuid()==0
uid=10001
roots=[pathlib.Path('/var/lib/great-library/assets'),pathlib.Path('/var/lib/great-library/fence')]
mounts={line.split()[4] for line in pathlib.Path('/proc/self/mountinfo').read_text().splitlines()}
for p in roots:
    assert str(p) in mounts and p.is_dir() and not p.is_symlink()
    st=p.stat()
    if st.st_uid==0:
        assert not any(p.iterdir()), 'Foreign volume contents'
        p.chmod(0o700);os.chown(p,uid,uid)
    else:assert st.st_uid==uid and st.st_gid==uid and stat.S_IMODE(st.st_mode)==0o700
os.setgroups([]);os.setgid(uid);os.setuid(uid)
assert os.getuid()==uid and os.getgid()==uid
for p in roots:
    marker=p/'.ws-owner'
    if marker.exists():assert not marker.is_symlink() and marker.read_text()==b['owner'], 'Foreign volume owner'
    else:
        assert not any(p.iterdir()), 'Unowned volume contents'
        with marker.open('x') as f:f.write(b['owner']);f.flush();os.fsync(f.fileno())
root=pathlib.Path(tempfile.mkdtemp(prefix='ws-glr-'))
for name,data in files.items():
    if name not in ('requirements.txt','runtime.json') and not (name.startswith('library/') and name.endswith(('.py','.sql'))):continue
    p=root/name;assert p.resolve().is_relative_to(root);p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
env=dict(os.environ,HOME=str(root),PYTHONPATH=str(root/'deps'),PYTHONDONTWRITEBYTECODE='1',PYTHONUNBUFFERED='1')
pip_env={k:v for k,v in env.items() if not k.startswith('GLR_')}
subprocess.run([sys.executable,'-m','pip','install','--no-cache-dir','--disable-pip-version-check','--target',str(root/'deps'),'-r',str(root/'requirements.txt')],check=True,env=pip_env)
os.chdir(root)
os.execve(sys.executable,[sys.executable,'-m','uvicorn','library.app:app','--host','0.0.0.0','--port','8080','--no-proxy-headers'],env)
'''

READY = r'''
def glr_ready(composition, owner, previous):
    import uuid
    row=composition['runtimes'][0]
    def read(path):
        conn=http.client.HTTPConnection('runtime-great-library',8080,timeout=3)
        try:
            conn.request('GET',path);r=conn.getresponse();data=r.read(8193)
            if r.status!=200 or len(data)>8192:raise ValueError('runtime not ready')
            return json.loads(data)
        finally:conn.close()
    def ready(service):
        try:
            if service!='runtime-great-library':return False
            r=read('/readyz');i=read('/api/v1/runtime');s=read('/api/v1/auth/scope')
            return (r['ok'] is True and r['dependencies']['database']=={'ok':True,'schema_version':row['schema_version']}
                    and r['dependencies']['assets']['ok'] is True and i['runtime_id']=='great-library'
                    and i['runtime_version']==row['runtime_version'] and i['api_version']=='v1'
                    and s['runtime_id']=='great-library' and s['network_scope']=='ws-remote-'+owner
                    and str(uuid.UUID(s['deployment_id']))==s['deployment_id']
                    and previous in (None,s['deployment_id']))
        except (OSError,ValueError,KeyError,TypeError,http.client.HTTPException):return False
    return ready
'''


def capture(root,project):
    local.admission(root,project,'remote-prod')
    row,files=local.package(root)
    evidence={'runtimes':[row|{'service':API}], 'recipe':release.sha([BOOTSTRAP,READY,release.GATEWAY]),'packaged':KIND}
    evidence['digest']=release.sha(evidence)
    return evidence,files


def is_packaged(target):
    return (target.get('runtime_release') or {}).get('packaged')==KIND


def scope(owner):return 'ws-remote-'+owner


def services(evidence,files,owner,password,*,label,chunk,max_inline):
    require(re.fullmatch('[a-f0-9]{32}',owner) and re.fullmatch('[a-f0-9]{64}',password),'Invalid packaged release secrets')
    row=evidence['runtimes'][0]
    require(local._digest(files)==row['source_digest'],'Packaged source changed')
    require(evidence['recipe']==release.sha([BOOTSTRAP,READY,release.GATEWAY]),'Packaged execution recipe changed')
    b={'owner':owner,'digest':row['source_digest'],'files':{k:base64.b64encode(v).decode('ascii') for k,v in files.items()}}
    packed=base64.b64encode(zlib.compress(json.dumps(b,separators=(',',':')).encode(),9)).decode('ascii')
    cmd=['python','-B','-c',BOOTSTRAP,*[packed[i:i+chunk] for i in range(0,len(packed),chunk)]]
    require(all(len(x.encode())+1<=chunk+1 for x in cmd) and sum(len(x.encode())+1 for x in cmd)<=max_inline,'Packaged runtime inline budget exceeded')
    labels={label:owner,local.LABEL:owner}
    volumes={k:{'name':'mc-ws-glr-remote-'+owner+'-'+suffix,'labels':labels} for k,suffix in local.VOLUMES.items()}
    db={'image':'postgres:16-alpine','environment':{'POSTGRES_DB':'great_library','POSTGRES_USER':'great_library','POSTGRES_PASSWORD':password},'volumes':['glr_database:/var/lib/postgresql/data'],'labels':labels,'restart':'unless-stopped','healthcheck':{'test':['CMD-SHELL','pg_isready -U great_library -d great_library'],'interval':'5s','timeout':'3s','retries':10}}
    api={'image':'python:3.12-slim','command':cmd,'expose':['8080'],'environment':{'GLR_DB_HOST':DB,'GLR_DB_PORT':'5432','GLR_DB_NAME':'great_library','GLR_DB_USER':'great_library','GLR_DB_PASSWORD':password,'GLR_NETWORK_SCOPE':scope(owner),'GLR_OPERATOR_WALLETS':'','GLR_ASSET_ROOT':'/var/lib/great-library/assets','GLR_FENCE_ROOT':'/var/lib/great-library/fence'},'volumes':['glr_assets:/var/lib/great-library/assets','glr_fence:/var/lib/great-library/fence'],'labels':labels,'restart':'unless-stopped','depends_on':{DB:{'condition':'service_healthy'}},'healthcheck':{'test':['CMD','python','-c',"import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/readyz', timeout=10).close()"],'interval':'10s','timeout':'12s','retries':5,'start_period':'180s'},'cap_drop':['ALL'],'cap_add':['CHOWN','SETUID','SETGID'],'security_opt':['no-new-privileges:true']}
    return {API:api,DB:db},volumes


def continuity(target,prior):
    """Do not transition existing persistent resources to/from other topologies."""
    if not prior:return target
    old=prior[-1];before=is_packaged(old['target']);after=is_packaged(target)
    if not (before or after):return None
    require(before and after and not target.get('adoption'),'Packaged runtime topology requires a new managed website; retirement not admitted')
    require(old['target']['runtime_release']==target['runtime_release'],'Packaged runtime upgrade not admitted')
    proof=old.get('packaged_runtime_verify') or {}
    deployment=proof.get('deployment_id')
    require(proof.get('verified') is True and proof.get('network_scope')==scope(old['remote_owner']) and isinstance(deployment,str) and str(uuid.UUID(deployment))==deployment,'Prior packaged deployment identity unavailable')
    return target|{'packaged_previous_deployment':deployment}


def verify_scope(target,owner,expected=None):
    from main_computer import web_studio_remote_release as remote
    raw=remote.https_read(target['url'],'/api/v1/auth/scope',8192,expected_ip=target['server_ip'])
    value=json.loads(raw);deployment=str(uuid.UUID(value['deployment_id']))
    require(value=={'runtime_id':KIND,'deployment_id':deployment,'network_scope':scope(owner)} and expected in (None,deployment),'Persistent remote deployment identity changed')
    return {'verified':True,'deployment_id':deployment,'network_scope':scope(owner),'source_digest':target['runtime_release']['runtimes'][0]['source_digest']}
