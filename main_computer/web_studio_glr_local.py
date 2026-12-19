"""GLR06F2: adopt only the existing fixed local Great Library deployment.

The Web Studio project manifest owns the binding. No Docker creation, image
build, container deletion, volume mutation, arbitrary command or key access.
"""
from __future__ import annotations
import argparse
import json
import re
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler

from main_computer import website_project_manifest as w
from main_computer.website_mutation_authority import authority, atomic_bytes, linked

SITE = 'great-library'
KIND = 'glr-local-existing'
KEY = 'glr_local_binding'
PROJECT = 'mc-glr-local'
SERVICES = ('database', 'great-library', 'website')
URLS = {'public': 'http://127.0.0.1:8780/', 'author': 'http://127.0.0.1:8781/'}
ID = re.compile(r'[0-9a-f]{64}\Z')
UUID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z')


def require(ok, message):
    if not ok:
        raise w.WebsiteProjectError(message)


def external(project):
    return project.kind == KIND or KEY in project.manifest


def _docker(*args):
    try:
        if args and args[0] == 'inspect':
            from main_computer.web_studio_read_probe import run_read_probe
            result = run_read_probe(['docker', *args], timeout=45)
            result.stdout = result.stdout.decode('utf-8', errors='replace')
        else:
            result = subprocess.run(['docker', *args], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=45)
    except (OSError, subprocess.TimeoutExpired):
        raise w.WebsiteProjectError('Great Library Docker operation unavailable or timed out; inspect before retrying') from None
    require(result.returncode == 0, 'Great Library Docker operation failed; inspect the existing containers before retrying')
    return result.stdout


def _inventory(ids=None):
    refs = [ids[s] if ids else PROJECT+'-'+s+'-1' for s in SERVICES]
    try:
        rows = json.loads(_docker('inspect', '--type', 'container', *refs))
    except (ValueError, TypeError):
        raise w.WebsiteProjectError('Invalid Docker inventory') from None
    require(isinstance(rows,list) and len(rows)==3, 'Expected exactly three adopted containers')
    result = {}
    for row in rows:
        labels = row.get('Config',{}).get('Labels') or {}
        service = labels.get('com.docker.compose.service')
        cid = row.get('Id','')
        require(service in SERVICES and service not in result and ID.fullmatch(cid)
                and labels.get('com.docker.compose.project') == PROJECT
                and row.get('Name') == '/'+PROJECT+'-'+service+'-1'
                and (ids is None or ids[service] == cid), 'Great Library container ownership changed; no operation admitted')
        expected_mounts = {'database': {'/var/lib/postgresql/data': PROJECT+'_database'},
                           'great-library': {'/var/lib/great-library/assets': PROJECT+'_assets', '/var/lib/great-library/fence': PROJECT+'_monetary_fence'},
                           'website': {}}[service]
        mounts = row.get('Mounts') or []
        require(all(m.get('Type')=='volume' for m in mounts)
                and len(mounts)==len(expected_mounts)
                and {m['Destination']:m.get('Name') for m in mounts}==expected_mounts,
                'Great Library storage topology changed; no operation admitted')
        ports = row.get('HostConfig',{}).get('PortBindings') or {}
        expected_ports = {str(p)+'/tcp':[{'HostIp':'127.0.0.1','HostPort':str(p)}] for p in (8780,8781)} if service=='great-library' else {}
        require(ports==expected_ports, 'Great Library port topology changed; no operation admitted')
        state = row.get('State') or {}
        result[service] = {'id':cid,'running':state.get('Running') is True,
                           'health':(state.get('Health') or {}).get('Status','unknown'),
                           'network_mode':row.get('HostConfig',{}).get('NetworkMode','')}
    require(result['website']['network_mode'] == 'container:'+result['great-library']['id'],
            'Great Library website network namespace changed; no operation admitted')
    return result


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _verify_http(deployment):
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    for role, url in URLS.items():
        try:
            with opener.open(url+'glr-health',timeout=4) as response:
                raw = response.read(4097)
                value = json.loads(raw) if len(raw)<=4096 else None
                require(response.status==200 and value=={'ok':True,'role':role,'runtime_id':'great-library','network_scope':'local-persistent','deployment_id':deployment}, 'Great Library release identity mismatch')
        except (OSError,ValueError,TypeError):
            raise w.WebsiteProjectError('Great Library release identity or HTTP health unavailable') from None


def _binding(project):
    b=project.manifest.get(KEY)
    require(project.id==SITE and project.kind==KIND and isinstance(b,dict) and set(b)=={'deployment_id','containers'}
            and isinstance(b['deployment_id'],str) and UUID.fullmatch(b['deployment_id'])
            and isinstance(b['containers'],dict) and set(b['containers'])==set(SERVICES)
            and all(isinstance(x,str) and ID.fullmatch(x) for x in b['containers'].values())
            and len(set(b['containers'].values()))==3, 'Invalid Great Library local binding')
    return b


def observe(project):
    b = _binding(project)
    rows = _inventory(b['containers'])
    running = all(x['running'] for x in rows.values())
    healthy = running and all(x['health']=='healthy' for x in rows.values())
    state = 'stopped' if not any(x['running'] for x in rows.values()) else 'degraded'
    if healthy:
        try:
            _verify_http(b['deployment_id'])
            state = 'healthy'
        except w.WebsiteProjectError:
            pass
    return {'state':state,'verified':state=='healthy','deployment_id':b['deployment_id'], 'urls':dict(URLS),
            'services':{s:{'running':x['running'],'health':x['health']} for s,x in rows.items()}, 'adoption_only':True}


def inspect(project):
    try:
        return observe(project)
    except w.WebsiteProjectError as exc:
        return {'state':'unavailable','verified':False,'reason':str(exc),'urls':dict(URLS),'adoption_only':True}


def register(root, deployment):
    root=Path(root).resolve()
    require(isinstance(deployment,str) and UUID.fullmatch(deployment), 'Exact existing deployment UUID required')
    with authority(root):
        rows=_inventory()
        require(all(x['running'] and x['health']=='healthy' for x in rows.values()), 'Adoption requires all three existing containers healthy')
        _verify_http(deployment)
        b={'deployment_id':deployment,'containers':{s:rows[s]['id'] for s in SERVICES}}
        raw=root/'runtime/websites'/SITE
        require(not any(linked(p) for p in (raw,raw.parent,raw.parent.parent,raw/'site.json')) and raw.resolve()==raw.absolute(), 'Linked Great Library project refused')
        if raw.exists():
            project=w.load_website_project(root,SITE)
            require(_binding(project)==b,'Existing project or binding differs; explicit migration review required')
            return observe(project)
        atomic_bytes(raw/'site.json',(json.dumps({'id':SITE,'name':'Great Library','kind':KIND,'lane':'local',KEY:b},indent=2)+'\n').encode())
        return observe(w.load_website_project(root,SITE))


def _wait_service(ids, service):
    deadline=time.monotonic()+60
    while True:
        row=_inventory(ids)[service]
        if row['running'] and row['health']=='healthy': return
        require(time.monotonic()<deadline,'Great Library container did not become healthy; inspect before retrying')
        time.sleep(1)


def manage(root, project, action):
    from main_computer.web_studio_publishing import _save_receipt
    require(action in ('start','stop','restart'),'Unsupported Great Library lifecycle action')
    b=_binding(project); ids=b['containers']
    _inventory(ids)  # ownership before receipt and effect
    receipt={'site_id':SITE,'operation':'manage-local','lifecycle_action':action,'lane':'local',
             'receipt_id':uuid.uuid4().hex,'recorded_at':datetime.now(timezone.utc).isoformat(),
             'state':'execution_admitted','verified':False,'action':'local_lifecycle_outcome_uncertain'}
    _save_receipt(root,receipt)
    try:
        if action in ('stop','restart'):
            for service in reversed(SERVICES):
                if _inventory(ids)[service]['running']:
                    _docker('stop','--time','10',ids[service])
        if action in ('start','restart'):
            for service in SERVICES:
                if not _inventory(ids)[service]['running']:
                    _docker('start',ids[service])
                _wait_service(ids,service)
        evidence=observe(project)
        ok=evidence['state']==('stopped' if action=='stop' else 'healthy')
        receipt.update(state='finished',verified=ok,action='verified_local_'+action if ok else 'local_lifecycle_not_verified',observation=evidence)
    except Exception as exc:
        receipt.update(state='reconciliation_required',action='local_lifecycle_outcome_uncertain',error=str(exc) if isinstance(exc,w.WebsiteProjectError) else 'Local lifecycle failed; inspect existing containers')
    receipt['finished_at']=datetime.now(timezone.utc).isoformat()
    _save_receipt(root,receipt)
    return receipt


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--deployment',required=True)
    args=parser.parse_args()
    print(json.dumps(register(Path(__file__).resolve().parents[1],args.deployment),indent=2))


if __name__=='__main__': main()
