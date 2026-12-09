"""WS09D2A API-only acceptance; actual archive/runtime, controlled controller."""
import ast
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import zlib
import pytest
from tools import web_studio_ws09d2a as h
from main_computer import website_project_manifest as w
from deploy.coolify import remote_site_release as p

SITE='ws09d2-'+'a'*16
RID='abcd1234abcd1234'
PLACE={'server_uuid':'server1234','project_uuid':'project1234','environment_uuid':'environment1234','environment_name':'test','environment_id':42}
TARGET={'site':SITE,'server_ip':'8.8.8.8','domain':'https://'+SITE+'.8.8.8.8.sslip.io/'}
PROOF='d'*64

def journal(tmp_path,resource=RID):
    return h.Journal(tmp_path/'report.json',{'target':TARGET.copy(),'placement':PLACE.copy(),'controller':'coolify-b','resource':resource,'checks':{}})

@pytest.fixture
def artifact(tmp_path):
    root=tmp_path/'fixture';h.fixture(root,TARGET);files,release=h.artifact(root,SITE,'b'*32)
    return root,files,release

def decode(spec):
    cmd=spec['services']['web']['command'];return json.loads(zlib.decompress(base64.b64decode(''.join(cmd[4:]))))

def run_startup(flags, source, arguments, *, env, check=False):
    # Windows CreateProcess limits the entire command line, even when the
    # Linux container's bundle is split into individually short arguments.
    # Carry the exact startup source and argv over stdin for this local
    # subprocess witness. The production Compose command is not changed.
    launcher = (
        "import json,sys; source,args=json.load(sys.stdin); "
        "sys.argv=['-c',*args]; "
        "exec(compile(source,'<string>','exec'),{'__name__':'__main__','__package__':None})"
    )
    return subprocess.run(
        [sys.executable, *flags, launcher],
        input=json.dumps([source, arguments], ensure_ascii=True),
        env=env, capture_output=True, text=True, encoding='utf-8',
        timeout=30, check=check,
    )


def test_startup_transport_preserves_large_argument_vector():
    # Exceed the Windows limit without exceeding the per-argument size used
    # by Compose. Prove exact argv and script execution, not just launch.
    chunks=['a'*8192, 'b'*8192, 'c'*8192, 'd'*8192, 'e'*8192, 'quotes " and spaces \\']
    source='import json,sys; print(json.dumps(sys.argv))'
    result=run_startup(['-B','-c'],source,chunks,env=os.environ.copy(),check=True)
    assert json.loads(result.stdout)==['-c',*chunks]


def test_api_compose_no_direct_host_access_or_private_artifacts(artifact):
    root,files,release=artifact;spec=h.compose(TARGET,'password','secret',files,release);payload=h.create_payload(PLACE,TARGET,spec)
    assert json.loads(base64.b64decode(payload['docker_compose_raw']))==spec
    assert payload['name']==SITE and not payload['instant_deploy'] and not payload['force_domain_override'] and not payload['connect_to_docker_network']
    assert payload['urls']==[{'name':'web','url':TARGET['domain'].rstrip('/')+':8080'}]
    assert set(spec['services'])=={'web','cms'} and 'volumes' not in spec['services']['web']
    for svc in spec['services'].values():assert 'ports' not in svc and not svc.get('privileged') and svc['labels'][h.LABEL]==SITE
    assert spec['services']['cms']['volumes']==['database:/directus/database','uploads:/directus/uploads']
    assert all(v['labels']=={h.LABEL:SITE} for v in spec['volumes'].values())
    bundle=decode(spec);assert bundle['mode']=='create' and bundle['expected_proof'] is None
    assert 'password' not in bundle and 'secret' not in bundle
    extracted=p.unpack(base64.b64decode(bundle['archive']),release['artifact_digest']);assert extracted==files
    assert all(name not in extracted for name in h.PRIVATE) and b'WS09D2A PRIVATE WITNESS' not in b''.join(extracted.values())
    assert json.loads(files['site.json'])['backend']['cms']['publish']['url']=='http://cms:8055'
    compile(base64.b64decode(bundle['cms_source']),'<cms>','exec')
    assert len(spec['services']['web']['command'][3])<8192
    assert all(len(arg)<=8192 for arg in spec['services']['web']['command'])
    for site in ('hub-site','johnrraymond','../x'):
        with pytest.raises(h.Refused):h.compose(TARGET|{'site':site},'password','secret',files,release)


def test_startup_real_release_install_and_corruption_refusal(tmp_path,artifact):
    _,files,release=artifact;spec=h.compose(TARGET,'password','secret',files,release);cmd=spec['services']['web']['command']
    # Execute the exact installation prefix as a real child process, not a
    # simulation of the release worker. Stop before private CMS network calls.
    prefix=cmd[3].split('# Readiness retries')[0]+"\nprint(json.dumps({'target':str(target),'marker':worker['read_marker'](target)}))"
    temp=tmp_path/'runtime';temp.mkdir();env=os.environ|{'TMPDIR':str(temp),'TEMP':str(temp),'TMP':str(temp)}
    out=run_startup(cmd[1:3],prefix,cmd[4:],env=env,check=True)
    result=json.loads(out.stdout);target=Path(result['target']);assert target.is_relative_to(temp)
    assert result['marker']['receipt']==release['receipt_id'] and result['marker']['state']=='complete'
    assert {n:(target/n).read_bytes() for n in files}==files
    assert all(not (target/n).exists() for n in h.PRIVATE)
    bundle=decode(spec);bundle['digest']='0'*64;packed=base64.b64encode(zlib.compress(json.dumps(bundle).encode())).decode()
    out=run_startup(cmd[1:3],prefix,[packed[i:i+8192] for i in range(0,len(packed),8192)],env=env)
    assert out.returncode!=0 and not out.stdout


def test_dns_binding_and_legacy_ssh_arguments_removed(monkeypatch):
    monkeypatch.setattr(h.socket,'getaddrinfo',lambda host,*args,**kw:[(2,1,6,'',('8.8.8.8',443)) if not host.endswith('foreign.example') else (2,1,6,'',('9.9.9.9',443))])
    client=SimpleNamespace(url='https://controller.example')
    assert h.target_for(client,{'ip':'127.0.0.1'},SITE)==TARGET
    with pytest.raises(h.Refused,match='DISPOSABLE_DNS_MISMATCH'):h.target_for(client,{'ip':'8.8.8.8'},SITE,'foreign.example')
    with pytest.raises(h.Refused):h.target_for(client,{'ip':'8.8.8.8'},'hub-site')
    tree=ast.parse(Path(h.__file__).read_text(encoding='utf-8'))
    assert not any(isinstance(n,ast.Import) and any(x.name in ('paramiko','subprocess') for x in n.names) for n in ast.walk(tree))
    assert not any(isinstance(n,ast.Attribute) and n.attr in ('terminal','exec_command','transfer','observe') for n in ast.walk(tree))
    with pytest.raises(SystemExit):h.main(['run','--ssh-target','root@host','--admit-disposable'])


class Client:
    def __init__(self):self.calls=[];self.created=False;self.spec=None;self.state='exited';self.detail={'uuid':RID,'name':SITE,'description':'WS09D2A API disposable '+SITE,'environment_id':42}
    def services(self):return [self.detail|{'status':self.state}] if self.created else []
    def request(self,method,path,body=None,**kwargs):
        self.calls.append((method,path))
        if method=='POST' and path=='/services':
            assert not self.created;self.created=True;self.spec=json.loads(base64.b64decode(body['docker_compose_raw']));return {'uuid':RID}
        if method=='PATCH' and path=='/services/'+RID:
            assert self.created;self.spec=json.loads(base64.b64decode(body['docker_compose_raw']));return {}
        if method=='GET' and path=='/services/'+RID:return self.detail|{'status':self.state}
        if method=='GET' and path=='/servers/'+PLACE['server_uuid']+'/resources':return [{'uuid':RID}] if self.created else []
        if method=='POST' and path=='/services/'+RID+'/start':
            assert self.state=='exited','Coolify start refuses already running';self.state='running:healthy';return {}
        if method=='POST' and path=='/services/'+RID+'/restart?latest=false':
            assert self.state=='running:healthy';return {}
        if method=='POST' and path=='/services/'+RID+'/stop?docker_cleanup=false':self.state='exited';return {}
        raise AssertionError((method,path))


def test_exact_identity_and_uncertain_stop(tmp_path):
    j=journal(tmp_path);c=Client();c.created=True;c.state='running:healthy';assert h.owned(c,j)==RID
    c.detail['environment_id']=43
    with pytest.raises(h.Refused,match='RESOURCE_ENVIRONMENT_MISMATCH'):h.owned(c,j)
    c.detail['environment_id']=42;j.set(cleanup_stop_intent=True)
    with pytest.raises(h.Refused,match='STOP_OUTCOME_UNCERTAIN'):h.stop_owned(c,j,1,'cleanup_stop')
    assert all(method=='GET' for method,_ in c.calls)
    c.state='exited';h.stop_owned(c,j,1,'cleanup_stop');assert j.data['cleanup_stop_observed']


def test_api_campaign_real_artifacts_and_storage_witness(tmp_path,monkeypatch):
    j=journal(tmp_path,None);c=Client();observed=[]
    def observe(target,release,previous=None):
        assert c.state=='running:healthy';bundle=decode(c.spec)
        assert bundle['digest']==release['artifact_digest'] and bundle['receipt']==release['receipt_id']
        files=p.unpack(base64.b64decode(bundle['archive']),bundle['digest'])
        assert p.sha(files['index.html'])==release['index_sha256'] and all(n not in files for n in h.PRIVATE)
        if observed:assert bundle['mode']=='verify' and bundle['expected_proof']==PROOF and b'WS09D2A release two' in files['index.html']
        else:assert bundle['mode']=='create'
        observed.append(release['receipt_id']);return {'cms_digest':PROOF,'instance':f'{len(observed):032x}','artifact_count':len(files)}
    monkeypatch.setattr(h,'inspect_runtime',observe)
    h.campaign(c,j,1)
    assert j.data['status']=='PASS' and j.data['stopped'] and len(observed)==3 and observed[0]!=observed[1]==observed[2]
    assert [(m,p) for m,p in c.calls if m!='GET']==[('POST','/services'),('POST','/services/'+RID+'/start'),('PATCH','/services/'+RID),('POST','/services/'+RID+'/restart?latest=false'),('POST','/services/'+RID+'/stop?docker_cleanup=false'),('POST','/services/'+RID+'/start'),('POST','/services/'+RID+'/stop?docker_cleanup=false')]
    report=j.path.read_text();assert c.spec['services']['cms']['environment']['ADMIN_PASSWORD'] not in report and c.spec['services']['cms']['environment']['SECRET'] not in report


def test_runtime_requires_exact_release_and_public_confidentiality(monkeypatch,artifact):
    _,files,release=artifact
    response={'ok':True,'site_id':SITE,'site_lane':'production','runtime_sha256':release['runtime_sha256'],'remote_release':{'receipt':release['receipt_id'],'digest':release['artifact_digest']},'disposable_witness':{'cms_digest':PROOF,'instance':'1'*32,'artifact_count':len(files)}}
    def read(target,path):
        if path.startswith('/api/site/status'):return 200,json.dumps(response).encode()
        if path.startswith('/?'):return 200,files['index.html']
        if path=='/api/site/blog/posts':return 200,json.dumps({'posts':[{'slug':'ws09d2a-published'}]}).encode()
        if path.endswith('/ws09d2a-published'):return 200,json.dumps({'post':{'body':'WS09D2A published'}}).encode()
        return 404,b'not found'
    monkeypatch.setattr(h,'public_request',read);assert h.inspect_runtime(TARGET,release)['cms_digest']==PROOF
    response['remote_release']['digest']='0'*64
    with pytest.raises(h.Refused,match='PUBLIC_RELEASE_IDENTITY_MISMATCH'):h.inspect_runtime(TARGET,release)
    response['remote_release']['digest']=release['artifact_digest'];response['site_id']='foreign-site'
    with pytest.raises(h.Refused,match='PUBLIC_RUNTIME_FOREIGN_SITE'):h.inspect_runtime(TARGET,release)
    response['site_id']=SITE
    monkeypatch.setattr(h,'public_request',lambda t,path:(200,b'private') if path=='/ssh_password.local' else read(t,path))
    with pytest.raises(h.Refused,match='PRIVATE_PUBLIC_RESOURCE'):h.inspect_runtime(TARGET,release)


def test_storage_drift_blocks_before_further_mutation(tmp_path,monkeypatch):
    j=journal(tmp_path);c=Client();c.created=True;c.state='running:healthy'
    monkeypatch.setattr(h,'inspect_runtime',lambda *a,**k:{'cms_digest':'e'*64,'instance':'1'*32})
    with pytest.raises(h.Refused,match='CMS_STORAGE_CHANGED'):h.observe_release(c,j,{},1,expected_proof=PROOF)
    assert all(m=='GET' for m,_ in c.calls)


def test_api_update_uncertainty_not_replayed(tmp_path,monkeypatch):
    j=journal(tmp_path,None);c=Client();original=c.request
    def request(method,path,*args,**kwargs):
        if method=='PATCH':c.calls.append((method,path));raise RuntimeError('uncertain')
        return original(method,path,*args,**kwargs)
    c.request=request;monkeypatch.setattr(h,'inspect_runtime',lambda *a,**k:{'cms_digest':PROOF,'instance':'1'*32})
    with pytest.raises(RuntimeError,match='uncertain'):h.campaign(c,j,1)
    assert j.data['update_intent'] and not j.data.get('redeploy_intent') and c.calls.count(('PATCH','/services/'+RID))==1


def test_actual_startup_runtime_and_cms_witness_boundary(tmp_path,artifact):
    _,files,release=artifact;spec=h.compose(TARGET,'password','secret',files,release);cmd=spec['services']['web']['command']
    bundle=decode(spec)
    # Controlled CMS only: exercise the complete startup, actual worker and
    # imported production site-server in a child process without a live CMS.
    bundle['cms_source']=base64.b64encode(b"assert password=='password' and mode=='create'\nproof='"+PROOF.encode()+b"'\n").decode()
    packed=base64.b64encode(zlib.compress(json.dumps(bundle).encode())).decode()
    start=cmd[3].replace("deadline=time.monotonic()+150", "deadline=time.monotonic()+150",1)
    first=start.index('deadline=time.monotonic()+150');last=start.index("ctx={'__name__'",first)
    start=start[:first]+start[last:]
    start=start.replace('app.main()',"assert 'WS_CMS_PASSWORD' not in os.environ\nprint(json.dumps(app.status_payload()))")
    temp=tmp_path/'full-runtime';temp.mkdir();env=os.environ|spec['services']['web']['environment']|{'TMPDIR':str(temp),'TEMP':str(temp),'TMP':str(temp)}
    result=run_startup(cmd[1:3],start,[packed[i:i+8192] for i in range(0,len(packed),8192)],env=env,check=True)
    row=json.loads(result.stdout);assert row['ok'] and row['site_id']==SITE and row['runtime_sha256']==release['runtime_sha256']
    assert row['remote_release']=={'receipt':release['receipt_id'],'digest':release['artifact_digest']}
    assert row['disposable_witness']['cms_digest']==PROOF and 'password' not in result.stdout


def test_directus_bootstrap_identity_and_safe_failure(artifact):
    # Use the exact email already proven by the local Directus acceptance.
    _,files,release=artifact
    spec=h.compose(TARGET,'password','secret',files,release)
    # The fixture is independent of any operator environment overrides.
    assert h.EMAIL == 'admin@example.com'
    assert spec['services']['cms']['environment']['ADMIN_EMAIL']==decode(spec)['email']==h.EMAIL
    def failed(base, **kw):
        assert kw['admin_email']==h.EMAIL and kw['admin_password']=='password'
        return {'ok':False,'error':'credential-bearing private diagnostic','steps':[]}
    with pytest.raises(RuntimeError,match='^CMS_BOOTSTRAP_FAILED:LOGIN_OR_BOOTSTRAP$'):
        exec(h.CMS_WITNESS,{'ensure_directus_blog_runtime':failed,'mode':'create','email':h.EMAIL,'password':'password'})
    def failed_schema(base, **kw):
        return {'ok':False,'steps':[{'ok':False,'step':'schema.collection','message':'private'}]}
    with pytest.raises(RuntimeError,match='^CMS_BOOTSTRAP_FAILED:schema.collection$'):
        exec(h.CMS_WITNESS,{'ensure_directus_blog_runtime':failed_schema,'mode':'create','email':h.EMAIL,'password':'password'})


@pytest.mark.parametrize('already_updated',[False,True])
def test_resume_original_legacy_redeploy_without_recreating(tmp_path,monkeypatch,already_updated):
    j=journal(tmp_path,None);c=Client();original=c.request
    def read(target,release,previous=None):
        return {'cms_digest':PROOF,'instance':'1'*32,'artifact_count':release['artifact_count']}
    monkeypatch.setattr(h,'inspect_runtime',read)
    def old_start(method,path,*args,**kwargs):
        if method=='POST' and path=='/services/'+RID+'/restart?latest=false':
            raise RuntimeError('EMAIL_RFC_COOLIFY_HTTP_400')
        return original(method,path,*args,**kwargs)
    c.request=old_start
    with pytest.raises(RuntimeError,match='HTTP_400'):h.campaign(c,j,1)
    j.data.pop('redeploy_action');j.set(status='FAIL',error='EMAIL_RFC_COOLIFY_HTTP_400')
    c.request=original;c.calls.clear();count=0
    def observe(target,release,previous=None):
        nonlocal count
        if release==j.data['initial_release']:return read(target,release)
        if previous and not already_updated and not any(path.endswith('/restart?latest=false') for _,path in c.calls):return None
        count+=1
        return {'cms_digest':PROOF,'instance':f'{count+1:032x}','artifact_count':release['artifact_count']}
    monkeypatch.setattr(h,'inspect_runtime',observe)
    h.resume_redeploy(c,j,1)
    assert j.data['status']=='PASS' and j.data['stopped']
    mutations=[(m,p) for m,p in c.calls if m!='GET']
    assert mutations==([] if already_updated else [('POST','/services/'+RID+'/restart?latest=false')])+[('POST','/services/'+RID+'/stop?docker_cleanup=false'),('POST','/services/'+RID+'/start'),('POST','/services/'+RID+'/stop?docker_cleanup=false')]
    with pytest.raises(h.Refused,match='RESUME_NOT_ADMITTED'):h.resume_redeploy(c,j,1)


def test_resume_refuses_unverified_original_and_uncertain_restart(tmp_path,monkeypatch):
    j=journal(tmp_path);c=Client();c.created=True;c.state='running:healthy'
    j.set(status='FAIL',stage='coolify-api-redeploy',error='EMAIL_RFC_COOLIFY_HTTP_400',update_intent=True,redeploy_intent=True,checks={'actual-first-release-cms-and-confidentiality':'PASS'},initial_release={'owner':'a','receipt_id':'1','artifact_digest':'1'},second_release={'owner':'a','receipt_id':'2','artifact_digest':'2'},initial_evidence={'cms_digest':PROOF,'instance':'1'*32})
    monkeypatch.setattr(h,'inspect_runtime',lambda *a:None)
    with pytest.raises(h.Refused,match='ORIGINAL_RUNTIME_NOT_VERIFIED'):h.resume_redeploy(c,j,1)
    assert all(m=='GET' for m,_ in c.calls)
    j.set(recovery_intent=True)
    with pytest.raises(h.Refused,match='RESUME_NOT_ADMITTED'):h.resume_redeploy(c,j,1)
