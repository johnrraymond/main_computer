"""WS09D9: composition admission and opt-in real three-runtime fixture.

The fixture exercises selected runtime processes, not production publication.
Only disposable known source is executed. No saved user program is executed.
"""
import copy
import json
import os
import uuid
from pathlib import Path

import pytest

from main_computer import web_studio_runtime as runtime
from main_computer import web_studio_publishing as pub
from main_computer import website_project_manifest as websites
from main_computer.website_mutation_authority import atomic_bytes
from test_mcel_web_studio_ws05 import repo, SITE, ROOT, BASE, call, files, inspect, mutate, ok, project
from test_mcel_web_studio_ws09d7d import LocalDocker


def declaration():
    return {'runtimes': [
        {'runtime':'fastapi','base_path':'/api/python','entry':'backend/python/app.py',
         'capabilities':['api'], 'routes':[{'method':'GET','path':'/api/python/health','name':'Python health','source':'backend/python/app.py'}]},
        {'runtime':'node-express','base_path':'/api/node','entry':'backend/node/app.js',
         'capabilities':['api'], 'routes':[{'method':'GET','path':'/api/node/health','name':'Node health','source':'backend/node/app.js'}]},
        {'runtime':'worker','base_path':'/api','entry':'backend/worker/job.py','capabilities':['jobs'],'routes':[]}
    ]}


def test_legacy_projection_and_composition_round_trip(repo):
    legacy=declaration()['runtimes'][0]
    data=json.loads(project(repo)['builder']);data['backend']={**legacy,'future_setting':{'preserve':True}}
    data['another_section']={'preserve':True}
    websites.save_website_project_files(repo,SITE,builder=json.dumps(data))
    before=files(repo);other=project(repo,'beta-site')
    evidence=inspect(repo)['runtime_composition'];assert evidence['format']=='legacy' and evidence['runtimes']==[legacy];assert files(repo)==before
    config=declaration();v=ok(repo,'configure-backend',config=json.dumps(config))
    assert v['runtime']['config']==config and v['runtime']['runtime_composition']=={
        'format':'composition','runtimes':config['runtimes'],'execution':'source_required','publication_blocked':True}
    assert v['receipt']['verified'] is False
    saved=json.loads(project(repo)['builder']);assert saved['backend']==config|{'future_setting':{'preserve':True}}
    assert saved['another_section']==data['another_section'] and project(repo,'beta-site')==other
    # Normal website saves preserve the saved composition.
    websites.save_website_project_files(repo,SITE,css='body { color: navy; }')
    assert inspect(repo)['config']==config
    before=files(repo)
    assert mutate(repo,'configure-backend',config=json.dumps(legacy))[0]==400
    saved['backend']=legacy
    assert call(repo,BASE+'/save',{'site_id':SITE,'revision':project(repo)['revision'],'file':'builder','body':json.dumps(saved)})[0]==400
    assert files(repo)==before
    # Removing all runtimes is explicit; no storage operation is performed.
    v=ok(repo,'configure-backend',config=json.dumps({'runtimes':[]}))
    assert v['runtime']['runtime_composition']['execution']=='static' and not v['runtime']['runtime_composition']['publication_blocked']
    assert json.loads(project(repo)['builder'])['backend']=={'runtimes':[],'future_setting':{'preserve':True}}


@pytest.mark.parametrize('kind',['duplicate','none','entry_collision','mixed','worker_http','route_conflict','parameter_conflict','head_conflict','outside_base','reserved','bad_entry','unknown','bad_parameter','too_many','public_source','shared_source','case_conflict','duplicate_parameter','hub_route'])
def test_invalid_composition_refused_before_save(repo,kind):
    config=declaration();a,b,c=config['runtimes']
    if kind=='duplicate':b['runtime']='fastapi'
    elif kind=='none':c['runtime']='none';c['capabilities']=[]
    elif kind=='entry_collision':b['entry']=a['entry'].upper()
    elif kind=='mixed':config['runtime']='none'
    elif kind=='worker_http':c['routes']=copy.deepcopy(a['routes'])
    elif kind=='route_conflict':b['base_path']=a['base_path'];b['routes'][0]['path']=a['routes'][0]['path']
    elif kind=='parameter_conflict':b['base_path']=a['base_path'];b['routes'][0]['path']='/api/python/{id}'
    elif kind=='head_conflict':b['base_path']=a['base_path'];b['routes'][0].update(path=a['routes'][0]['path'],method='HEAD')
    elif kind=='outside_base':b['routes'][0]['path']='/other'
    elif kind=='reserved':b['base_path']='/api';b['routes'][0]['path']='/api/{section}/status'
    elif kind=='bad_entry':a['entry']='../beta-site/app.py'
    elif kind=='unknown':a['runtime']='unknown'
    elif kind=='bad_parameter':a['routes'][0]['path']='/api/python/{bad-id}'
    elif kind=='too_many':config['runtimes'].append(copy.deepcopy(c))
    elif kind=='public_source':b['routes'][0]['source']='src/server.js'
    elif kind=='shared_source':b['routes'][0]['source']=a['entry']
    elif kind=='case_conflict':b['base_path']='/API/PYTHON';b['routes'][0]['path']='/API/PYTHON/HEALTH'
    elif kind=='duplicate_parameter':a['routes'][0]['path']='/api/python/{x}/{x}'
    elif kind=='hub_route':b['base_path']='/api';b['routes'][0]['path']='/api/hub/status'
    before=files(repo)
    assert mutate(repo,'configure-backend',config=json.dumps(config))[0]==400
    assert files(repo)==before
    data=json.loads(project(repo)['builder']);data['backend']=config
    assert call(repo,BASE+'/save',{'site_id':SITE,'revision':project(repo)['revision'],'file':'builder','body':json.dumps(data)})[0]==400
    assert files(repo)==before


def test_composition_preserves_cms_and_revision_admission(repo,monkeypatch):
    monkeypatch.setattr(websites,'_main_computer_directus_owner_for_port',lambda *a:None)
    ok(repo,'select-blog');ok(repo,'prepare-sqlite');ok(repo,'bind-directus',mode='create_new',port='28200')
    before=inspect(repo);saved=files(repo);revision=project(repo)['revision'];config=declaration()
    ok(repo,'configure-backend',config=json.dumps(config))
    after=inspect(repo)
    assert after['connection']==before['connection'] and after['sqlite']==before['sqlite']
    db=websites.load_website_project(repo,SITE).path / 'data' / 'content.sqlite'
    key=str(db.relative_to(repo))  # Match files() using the host's native path representation.
    assert key in saved, 'SQLite database missing from pre-mutation snapshot'
    assert db.is_file() and db.read_bytes()==saved[key]
    changed=files(repo)
    assert call(repo,BASE+'/runtime',{'site_id':SITE,'revision':revision,'operation':'configure-backend','confirm':True,'config':json.dumps({'runtimes':[]})})[0]==409
    assert files(repo)==changed


def test_nonempty_composition_cannot_claim_static_publication(repo,monkeypatch):
    ok(repo,'configure-backend',config=json.dumps(declaration()))
    monkeypatch.setattr(pub.api,'target',lambda *a:pytest.fail('Remote placement reached'))
    monkeypatch.setattr(pub,'load_local_platform_registry',lambda *a,**k:pytest.fail('Local placement reached'))
    monkeypatch.setattr(websites,'prepare_blog_deploy_setup',lambda *a,**k:pytest.fail('Legacy publisher reached'))
    for lane in ('local','dev','remote-prod'):
        status,value=call(repo,BASE+'/publishing',{'site_id':SITE,'revision':project(repo)['revision'],'operation':'plan','lane':lane})
        assert status==400
        assert ('Declared backend source missing' in value['error'] if lane=='remote-prod' else 'composition' in value['error'] and 'not admitted' in value['error'])
        with pytest.raises(websites.WebsiteProjectError,match='composition'):
            websites.publish_website(repo,SITE,lane=lane)
    assert not (repo/'runtime/reports/web-studio/publishing').exists()


def fixture_spec(folder,config,nonce):
    """Build only fixed test sources; declarations choose distinct services.

    Each API is reachable only within the Compose network. The worker calls
    both over actual HTTP, proving concurrent execution and route ownership.
    No arbitrary saved code, public ports, host mounts, or persistent volumes.
    """
    config=runtime.validate_composition(config)
    services={};paths={}
    for row in config['runtimes']:
        kind=row['runtime'];entry=Path(row['entry']).name
        target=folder/kind;target.mkdir(parents=True,exist_ok=False)
        if kind=='fastapi':
            path=row['routes'][0]['path'];paths[kind]=path
            text='from fastapi import FastAPI\napp = FastAPI()\n@app.get('+repr(path)+')\ndef health():\n    return '+repr({'runtime':kind,'nonce':nonce})+'\n'
            dockerfile='FROM python:3.12-slim\nWORKDIR /fixture\nRUN pip install --no-cache-dir fastapi==0.115.12 uvicorn==0.34.2\nCOPY '+entry+' .\nCMD ["python","-m","uvicorn","'+Path(entry).stem+':app","--host","0.0.0.0","--port","8080"]\n'
        elif kind=='node-express':
            path=row['routes'][0]['path'];paths[kind]=path
            text='const express = require("express");\nconst app=express();\napp.get('+json.dumps(path)+', (_req,res)=>res.json('+json.dumps({'runtime':kind,'nonce':nonce})+'));\napp.listen(8080,"0.0.0.0");\n'
            dockerfile='FROM node:22-alpine\nWORKDIR /fixture\nRUN npm install --no-audit --no-fund --save-exact express@5.1.0\nCOPY '+entry+' .\nCMD ["node","'+entry+'"]\n'
        else:
            text='''import json, os, time, urllib.request, urllib.error
expected=json.loads(os.environ['EXPECTED'])
results={}
for kind,path in expected.items():
    deadline=time.monotonic()+90
    while True:
        try:
            with urllib.request.urlopen('http://'+kind+':8080'+path,timeout=3) as res:
                value=json.load(res)
                assert res.status==200 and value=={'runtime':kind,'nonce':os.environ['NONCE']}
                results[kind]=value
            break
        except (OSError,urllib.error.URLError):
            if time.monotonic()>=deadline:raise
            time.sleep(1)
print(json.dumps({'worker':'executed','witnesses':results}),flush=True)
'''
            dockerfile='FROM python:3.12-slim\nWORKDIR /fixture\nCOPY '+entry+' .\nCMD ["python","'+entry+'"]\n'
        (target/entry).write_text(text,encoding='utf-8')
        (target/'Dockerfile').write_text(dockerfile,encoding='utf-8')
        services[kind]={'build':{'context':'./'+kind},'restart':'no','mem_limit':'384m','cpus':0.5}
    if 'worker' in services:
        services['worker']['environment']={'EXPECTED':json.dumps(paths),'NONCE':nonce}
    return {'services':services}


@pytest.mark.parametrize('mask',range(8))
def test_all_runtime_selections(repo,mask):
    rows=[row for i,row in enumerate(declaration()['runtimes']) if mask & (1<<i)]
    config={'runtimes':rows}
    value=ok(repo,'configure-backend',config=json.dumps(config))
    assert value['runtime']['config']==config
    assert value['runtime']['runtime_composition']['publication_blocked']==bool(rows)
    assert value['receipt']['verified'] is False


def test_composition_fixture_declaration_to_isolated_services(repo,tmp_path):
    config=declaration();ok(repo,'configure-backend',config=json.dumps(config));saved=inspect(repo)['config']
    folder=tmp_path/'harness';folder.mkdir()
    spec=fixture_spec(folder,saved,'fixture-nonce')
    assert set(spec['services'])=={'fastapi','node-express','worker'}
    assert all(not ({'ports','volumes','privileged','network_mode'} & set(s)) for s in spec['services'].values())
    assert json.loads(spec['services']['worker']['environment']['EXPECTED'])=={'fastapi':'/api/python/health','node-express':'/api/node/health'}
    assert (folder/'fastapi/app.py').is_file() and (folder/'node-express/app.js').is_file() and (folder/'worker/job.py').is_file()


@pytest.mark.skipif(os.environ.get('MCEL_WS09D9_DOCKER')!='1',reason='Explicit opt-in isolated multi-runtime execution')
def test_live_three_runtime_composition(repo,tmp_path):
    docker=LocalDocker();run=uuid.uuid4().hex[:16];name='ws09d9-'+run
    report_dir=ROOT/'runtime/reports/web-studio/WS09D9'/run;report_dir.mkdir(parents=True,exist_ok=False)
    report={'schema':'web-studio.ws09d9.composition.v1','run_id':run,'project':name,'status':'INCOMPLETE','scope':'isolated fixture execution, not production publication'}
    def journal():atomic_bytes(report_dir/'report.json',(json.dumps(report,indent=2)+'\n').encode())
    journal();print('WS09D9 REPORT',report_dir/'report.json',flush=True)
    config=declaration();ok(repo,'configure-backend',config=json.dumps(config));saved=inspect(repo)['config']
    folder=tmp_path/'runtime-composition';folder.mkdir();spec=fixture_spec(folder,saved,run)
    compose=folder/'compose.json';compose.write_text(json.dumps(spec),encoding='utf-8')
    report['runtimes']=[x['runtime'] for x in saved['runtimes']];journal()
    def stage(name):
        report['stage']=name;journal();print('WS09D9',name,flush=True)
    attempted=False
    try:
        attempted=True;stage('build disposable runtimes')
        docker.compose(name,compose,'build',timeout=600)
        stage('start independent HTTP runtimes')
        docker.compose(name,compose,'up','-d','--no-build','fastapi','node-express',timeout=120)
        stage('execute worker against both HTTP runtimes')
        result=docker.compose(name,compose,'run','--rm','--no-deps','worker',timeout=210)
        witness=json.loads(result.decode().strip().splitlines()[-1]);assert witness=={'worker':'executed','witnesses':{r:{'runtime':r,'nonce':run} for r in ('fastapi','node-express')}}
        report['witness']=witness;report['status']='PASS_ISOLATED_RUNTIME_COMPOSITION';journal()
    except BaseException as exc:
        report.update(status='FAIL',error_type=type(exc).__name__);journal();raise
    finally:
        if attempted:
            try:docker.compose(name,compose,'down','--remove-orphans','--rmi','local',timeout=120);report['cleanup']='PASS'
            except Exception:report.update(status='FAIL_CLEANUP',cleanup='FAIL');journal();raise
            journal()
    print('WS09D9',report['status'],flush=True)
