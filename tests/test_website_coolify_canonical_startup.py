"""Opt-in local Docker witness for the exact canonical website Compose payload.

No remote controller, existing Docker project, or production website is modified.
The only Compose change is an ephemeral loopback port mapping for the witness.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from urllib.request import build_opener, ProxyHandler
from uuid import uuid4

import pytest

ROOT=Path(__file__).resolve().parents[1]


@pytest.mark.skipif(os.environ.get('MCEL_WEBSITE_HARNESS_LOCAL_DOCKER')!='1',reason='Explicit opt-in local disposable Docker witness')
def test_canonical_container_startup(tmp_path,monkeypatch):
    from main_computer import web_studio_coolify as api, website_coolify_harness as h, website_project_manifest as w
    from test_mcel_web_studio_ws09d3 import CONFIG, BINDING, Client, SITE, seed
    assert api.Coolify is h.Coolify, 'Apply website harness integration first'
    seed(tmp_path)
    for rel in (w.SITE_RUNTIME_SOURCE,Path('deploy/coolify/remote_site_release.py')):
        dest=tmp_path/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(ROOT/rel,dest)
    client=Client(tmp_path)
    monkeypatch.setattr(api,'context',lambda root,config:(client,BINDING.copy()))
    _,target,files=api.target(tmp_path,w.load_website_project(tmp_path,SITE),CONFIG)
    owner=uuid4().hex;receipt=uuid4().hex;spec=api.spec(tmp_path,target,files,owner,receipt)
    assert set(spec)=={'services'} and set(spec['services'])=={'web'}
    web=spec['services']['web'];assert not web.get('volumes') and not web.get('privileged') and not web.get('ports')
    # Compose receives the actual production command array, through a file
    # rather than the Windows process command line. No startup substitution.
    web['ports']=['127.0.0.1::8080']
    name='website-harness-'+uuid4().hex[:16];path=tmp_path/'website-harness.compose.json'
    path.write_text(json.dumps(spec),encoding='utf-8')
    docker=shutil.which('docker');assert docker,'Docker unavailable'
    prefix=[docker,'compose','-p',name,'-f',str(path)]
    # Never inherit operator Compose selection or alternate Docker contexts via
    # the Compose project/file variables. The configured Docker daemon remains
    # the operator's chosen local runtime; reject nonlocal Docker endpoints.
    env=os.environ.copy()
    for key in list(env):
        if key.startswith('COMPOSE_'):env.pop(key)
    def run(args,timeout=40):
        return subprocess.run(args,cwd=tmp_path,env=env,text=True,encoding='utf-8',errors='replace',capture_output=True,timeout=timeout)
    def command(*args,timeout=40):return run([*prefix,*args],timeout)
    host=env.get('DOCKER_HOST','')
    assert not host or host.startswith(('npipe://','unix://')),'Nonlocal Docker endpoint refused'
    context=run([docker,'context','inspect']);assert context.returncode==0,'Docker context unavailable'
    endpoints=json.loads(context.stdout);assert len(endpoints)==1
    endpoint=endpoints[0]['Endpoints']['docker']['Host'];assert endpoint.startswith(('unix://','npipe://')),'Nonlocal Docker context refused'
    old=run([docker,'ps','-a','--filter','label=com.docker.compose.project='+name,'--format','{{.ID}}']);assert old.returncode==0 and not old.stdout.strip(),'Disposable project collision'
    assert run([docker,'image','inspect',web['image']]).returncode==0,'Required existing image unavailable; no implicit image pull'
    resolved=command('config','--format','json');assert resolved.returncode==0,'Compose declaration invalid'
    actual=json.loads(resolved.stdout)['services']['web']
    assert actual['command']==web['command'],'Compose transformed canonical startup command'
    assert actual['environment']==web['environment'],'Compose transformed canonical environment'
    opener=build_opener(ProxyHandler({}))
    report={'schema':'website.harness.local-container.v1','project':name,'receipt_id':receipt,'status':'FAIL'}
    admitted=False
    print('WEBSITE HARNESS LOCAL',name,'starting exact canonical Compose',flush=True)
    try:
        admitted=True
        up=command('up','-d','--no-build','--pull','never',timeout=120)
        assert up.returncode==0,'Disposable Compose up failed'
        deadline=time.monotonic()+60;last=None
        while time.monotonic()<deadline:
            ps=command('ps','--all','--format','json');assert ps.returncode==0,'Compose state unavailable'
            try:rows=json.loads(ps.stdout);rows=rows if isinstance(rows,list) else [rows]
            except ValueError:rows=[json.loads(line) for line in ps.stdout.splitlines() if line.strip()]
            assert all(row.get('Service')=='web' for row in rows),'Unexpected disposable service'
            state=rows[0].get('State') if rows else 'not-observed';report['container_state']=h.safe_status(state)
            if state!=last:print('WEBSITE HARNESS LOCAL STATE',state,flush=True);last=state
            if state in ('exited','dead','restarting'):raise AssertionError('Canonical container failed startup')
            port=command('port','web','8080')
            m=re.fullmatch(r'127\.0\.0\.1:(\d+)',port.stdout.strip()) if port.returncode==0 else None
            if m:
                origin='http://127.0.0.1:'+m.group(1)
                try:
                    with opener.open(origin+'/api/site/status',timeout=3) as r:status=json.load(r)
                    with opener.open(origin+'/',timeout=3) as r:page=r.read(2*1024*1024)
                except OSError:time.sleep(1);continue
                assert status['ok'] is True and status['site_id']==SITE
                assert status['remote_release']=={'receipt':receipt,'digest':target['artifact_digest']}
                assert status['runtime_sha256']==target['runtime_sha256']
                assert hashlib.sha256(page).hexdigest()==target['index_sha256']
                report['status']='PASS';print('WEBSITE HARNESS LOCAL STARTUP PASS',flush=True);break
            time.sleep(1)
        assert report['status']=='PASS','Canonical container startup deadline expired'
    finally:
        if admitted:
            # Evidence is safe structural log evidence only, never arbitrary output.
            try:
                logs=command('logs','--no-color','--tail','100','web')
                report['logs']=h.log_summary(logs.stdout+'\n'+logs.stderr)
            finally:
                # Exact unique project, no named/anonymous volume deletion or prune.
                try:
                    stopped=command('down',timeout=90);report['cleanup']='PASS' if stopped.returncode==0 else 'FAIL'
                except Exception:report['cleanup']='UNVERIFIED'
        dest=ROOT/'runtime/reports/web-studio/website-harness'/name/'report.json';dest.parent.mkdir(parents=True,exist_ok=False);dest.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');print('WEBSITE HARNESS LOCAL REPORT',dest,flush=True)
    assert report.get('cleanup')=='PASS','Disposable cleanup unverified'
