"""WS09D7D: website replacement against independently owned persistent services.

The local Docker fixture owns two Compose projects. The backend is provisioned
and seeded before the MCEL publisher is called. Only the mock control plane
and mock site's public HTTPS transport are substituted. Directus HTTPS, SQL,
release installation, public reads, and authenticated test writes are real.
No production ownership transfer, real Coolify access, or production mounts.
"""
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from main_computer import web_studio_coolify as api, web_studio_publishing as pub
from main_computer import web_studio_remote_release as remote
from main_computer import website_project_manifest as w
from test_mcel_web_studio_ws09d3 import (ROOT, SITE, CONFIG, repo, ok, op,
                                        publish, save_revision)
from test_mcel_web_studio_ws09d7a import IsolatedDestination, PRIVATE


def enable_blog(root):
    project = w.load_website_project(root, SITE)
    manifest = dict(project.manifest)
    manifest['features'] = dict(manifest.get('features', {}))
    manifest['features']['blog'] = {'enabled': True, 'selected': True, 'cms': 'directus',
                                  'content_runtime': 'directus', 'content': {'provider': 'directus', 'collection': 'posts'}}
    (project.path/'site.json').write_text(json.dumps(manifest), encoding='utf-8')


def test_external_service_is_not_part_of_publication(repo):
    root, client = repo
    enable_blog(root)
    config = CONFIG | {'cms_url': 'https://independent-cms.example.test'}
    ok(root, 'configure-target', config=json.dumps(config), confirm=True)
    first = publish(root)
    assert first['verified']
    original = api.saved_spec(client.item)
    assert set(original) == {'services'} and set(original['services']) == {'web'}
    assert original['services']['web']['environment']['DIRECTUS_URL'] == config['cms_url']
    assert 'volumes' not in original['services']['web']
    save_revision(root, SITE, css='body { color: navy }')
    second = publish(root)
    updated = api.saved_spec(client.item)
    assert second['verified'] and second['resource_uuid'] == first['resource_uuid']
    assert set(updated) == {'services'} and set(updated['services']) == {'web'}
    assert updated['services']['web']['environment'] == original['services']['web']['environment']
    assert updated['services']['web']['command'] != original['services']['web']['command']
    assert 'volumes' not in updated['services']['web']
    assert client.calls == [('POST', '/services'), ('POST', '/services/'+first['resource_uuid']+'/start'),
                            ('PATCH', '/services/'+first['resource_uuid']),
                            ('POST', '/services/'+first['resource_uuid']+'/restart?latest=false')]
    before = client.calls[:]
    assert op(root, 'configure-target', config=json.dumps(config | {'cms_url':'https://other.example.test'}), confirm=True)[0] == 400
    assert client.calls == before


def test_foreign_legacy_ownership_still_requires_review(repo):
    root, client = repo
    # A historical verified release is evidence of a legacy publication, not
    # proof that the canonical publisher owns its remote resource.
    pub._save_receipt(root, {'site_id':SITE, 'lane':'remote-prod', 'receipt_id':'a'*32,
                             'target':{'mode':'scp','url':CONFIG['domain']}, 'verified':True,
                             'recorded_at':'2026-01-01T00:00:00Z', 'resource_uuid':'legacyresource'})
    code, result = op(root, 'plan', lane='remote-prod')
    assert code == 400 and 'Legacy managed release history' in result.get('error','')
    assert not client.calls
    print('WS09D7D LEGACY RESOURCE ADOPTION BLOCKED (separate ownership transition required)', flush=True)


def test_explicit_reset_is_refused_before_deployment(repo):
    root, client = repo
    enable_blog(root)
    config = CONFIG | {'cms_url':'https://independent-cms.example.test'}
    ok(root, 'configure-target', config=json.dumps(config), confirm=True)
    project = w.load_website_project(root, SITE)
    manifest = project.manifest
    manifest['backend'] = {'cms':{'local_connection':{'mode':'overwrite_existing','reset_requested':True}}}
    (project.path/'site.json').write_text(json.dumps(manifest), encoding='utf-8')
    code, result = op(root, 'plan', lane='remote-prod')
    assert code == 400 and 'Destructive CMS reset' in result.get('error','')
    assert not client.calls and not pub._remote_receipts(root,SITE)


def tls_files(folder, hostname):
    # Private test CA: no disabling certificate/hostname checks in the actual
    # website. Only this isolated fixture trusts it. Never mount the CA key.
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
    now = datetime.now(timezone.utc)
    ca_key = rsa.generate_private_key(public_exponent=65537,key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'WS09D7D disposable CA')])
    ca = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(ca_key.public_key())
          .serial_number(x509.random_serial_number()).not_valid_before(now-timedelta(days=1))
          .not_valid_after(now+timedelta(days=2)).add_extension(x509.BasicConstraints(ca=True,path_length=0),critical=True)
          .sign(ca_key,hashes.SHA256()))
    key = rsa.generate_private_key(public_exponent=65537,key_size=2048)
    leaf = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,hostname)]))
            .issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now-timedelta(days=1)).not_valid_after(now+timedelta(days=1))
            .add_extension(x509.BasicConstraints(ca=False,path_length=None),critical=True)
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(hostname)]),critical=False)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),critical=False)
            .sign(ca_key,hashes.SHA256()))
    (folder/'ca.pem').write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    (folder/'tls.pem').write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    (folder/'tls.key').write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))


def mount(path, target):
    return {'type':'bind','source':str(path.resolve()),'target':target,'read_only':True}


class LocalDocker:
    def __init__(self):
        assert shutil.which('docker'), 'Local Docker CLI required'
        self.env = {k:v for k,v in os.environ.items() if k not in ('DOCKER_HOST','DOCKER_CONTEXT','DOCKER_TLS_VERIFY','DOCKER_CERT_PATH')}
        data = self.run('context','inspect','default',timeout=15, scoped=False)
        host = json.loads(data)[0]['Endpoints']['docker']['Host']
        assert host.startswith(('unix:///','npipe:////./pipe/')), 'Only a local Docker daemon is admitted'
        assert self.run('info','--format','{{.OSType}}',timeout=20).strip() == b'linux', 'Linux Docker containers required'

    def run(self,*args,timeout=120,stdin=None,scoped=True):
        cmd = ['docker'] + (['--context','default'] if scoped else []) + list(args)
        result = subprocess.run(cmd,env=self.env,capture_output=True,input=stdin,timeout=timeout)
        # Do not dump Compose payloads, environment variables or login bodies.
        if result.returncode != 0:
            raise RuntimeError(f'Local Docker {args[0]} command failed ({result.returncode})')
        return result.stdout

    def compose(self,project,file,*args,timeout=120,stdin=None):
        return self.run('compose','-p',project,'-f',str(file),*args,timeout=timeout,stdin=stdin)


class IndependentBackend:
    def __init__(self,docker,folder,run_id):
        self.docker=docker; self.folder=folder; folder.mkdir()
        self.project='ws09d7d-backend-'+run_id
        self.network='ws09d7d-consumer-'+run_id
        self.host='cms-'+run_id+'.example.test'
        self.url='https://'+self.host
        self.password=secrets.token_hex(32)
        self.file=folder/'backend.json'; self.attempted=False
        tls_files(folder,self.host)
        (folder/'nginx.conf').write_text('server { listen 443 ssl; server_name '+self.host+';\n'
            'ssl_certificate /fixture/tls.pem; ssl_certificate_key /fixture/tls.key;\n'
            'client_max_body_size 4m; location / { proxy_pass http://cms:8055; '
            'proxy_set_header Host $host; proxy_set_header X-Forwarded-Proto https; } }\n',encoding='utf-8')
        db_password=secrets.token_hex(32)
        spec={'services':{
            'db':{'image':'postgres:16-alpine','environment':{'POSTGRES_DB':'content','POSTGRES_USER':'content','POSTGRES_PASSWORD':db_password},
                  'volumes':['database:/var/lib/postgresql/data'], 'healthcheck':{'test':['CMD','pg_isready','-U','content','-d','content'],'interval':'2s','timeout':'3s','retries':40}},
            'cms':{'image':api.CMS_IMAGE,'environment':{'SECRET':secrets.token_hex(32),'ADMIN_EMAIL':api.CMS_EMAIL,'ADMIN_PASSWORD':self.password,
                   'DB_CLIENT':'pg','DB_HOST':'db','DB_PORT':'5432','DB_DATABASE':'content','DB_USER':'content','DB_PASSWORD':db_password,'PUBLIC_URL':self.url},
                   'volumes':['uploads:/directus/uploads'],'depends_on':{'db':{'condition':'service_healthy'}}},
            'proxy':{'image':'nginx:alpine','depends_on':['cms'],
                     'volumes':[mount(folder/'nginx.conf','/etc/nginx/conf.d/default.conf'),mount(folder/'tls.pem','/fixture/tls.pem'),mount(folder/'tls.key','/fixture/tls.key')],
                     'networks':{'default':{},'consumer':{'aliases':[self.host]}}},
            'witness':{'image':'python:3.12-slim','command':['python','-c','import time; time.sleep(7200)'],
                       'environment':{'SSL_CERT_FILE':'/fixture/ca.pem'},'volumes':[mount(folder/'ca.pem','/fixture/ca.pem')], 'networks':['consumer']}
        },'volumes':{'database':{},'uploads':{}},'networks':{'default':{'internal':True},'consumer':{'name':self.network,'internal':True}}}
        self.file.write_text(json.dumps(spec),encoding='utf-8')

    def command(self,*args,**kwargs):
        return self.docker.compose(self.project,self.file,*args,**kwargs)

    def start(self):
        self.attempted=True
        self.command('up','-d','--pull','missing','--no-build',timeout=600)
        program = ('import urllib.request\nwith urllib.request.urlopen('+repr(self.url+'/server/ping')+',timeout=4) as r:\n assert r.read(32).strip()==b"pong"\n').encode()
        deadline=time.monotonic()+180
        while True:
            try:
                self.command('exec','-T','witness','python','-',stdin=program,timeout=15)
                return
            except (AssertionError,RuntimeError,subprocess.TimeoutExpired):
                assert time.monotonic()<deadline,'Independent Directus HTTPS not ready'
                time.sleep(2)

    def identity(self):
        result={}
        for service in ('db','cms','proxy'):
            cid=self.command('ps','-q',service).decode().strip()
            assert len(cid)==64 and all(c in '0123456789abcdef' for c in cid), 'Exact backend container required'
            item=json.loads(self.docker.run('inspect',cid))[0]
            assert item['State']['Running'] and not item['State']['Restarting']
            assert item['Config']['Labels']['com.docker.compose.project']==self.project
            vols={m['Destination']:m['Name'] for m in item['Mounts'] if m['Type']=='volume'}
            evidence={}
            for dest,name in vols.items():
                volume=json.loads(self.docker.run('volume','inspect',name))[0]
                assert volume['Labels']['com.docker.compose.project']==self.project
                evidence[dest]={'name':name,'created_at':volume['CreatedAt']}
            result[service]={'id':cid,'started_at':item['State']['StartedAt'],'restarts':item['RestartCount'],
                             'volumes':evidence,'configuration_sha256':api.sha(item['Config'])}
        assert set(result['db']['volumes'])=={'/var/lib/postgresql/data'}
        assert set(result['cms']['volumes'])=={'/directus/uploads'}
        result['database_system_id']=self.command('exec','-T','db','psql','-U','content','-d','content','-Atc','SELECT system_identifier FROM pg_control_system()').decode().strip()
        assert result['database_system_id'].isdigit()
        # Schema dump deliberately excludes volatile pg_dump restriction markers,
        # not schema changes. Admin session/audit rows may legitimately change.
        schema=self.command('exec','-T','db','pg_dump','-U','content','-d','content','--schema-only','--no-owner','--no-privileges')
        result['schema_sha256']=hashlib.sha256(b'\n'.join(line for line in schema.splitlines() if not line.startswith((b'\\restrict ',b'\\unrestrict ')))).hexdigest()
        return result

    def close(self):
        if self.attempted:
            self.command('down','--volumes','--timeout','5',timeout=90)
        # These contain disposable secrets; do not retain after scoped cleanup.
        for name in ('backend.json','tls.key'):
            (self.folder/name).unlink(missing_ok=True)


def test_independent_backend_topology_and_tls(tmp_path):
    from cryptography import x509
    from cryptography.hazmat.primitives.asymmetric import padding
    backend=IndependentBackend(None,tmp_path/'backend','1234567890abcdef')
    spec=json.loads(backend.file.read_text(encoding='utf-8'))
    assert set(spec['services'])=={'db','cms','proxy','witness'}
    assert set(spec['volumes'])=={'database','uploads'}
    assert spec['services']['cms']['environment']['DB_CLIENT']=='pg'
    assert spec['services']['cms']['environment']['DB_HOST']=='db'
    assert all('ports' not in row for row in spec['services'].values())
    assert all(row['internal'] for row in spec['networks'].values())
    assert set(spec['services']['proxy']['networks'])=={'default','consumer'}
    assert spec['services']['proxy']['networks']['consumer']['aliases']==[backend.host]
    assert spec['services']['witness']['networks']==['consumer']
    assert 'networks' not in spec['services']['db'] and 'networks' not in spec['services']['cms']
    ca=x509.load_pem_x509_certificate((backend.folder/'ca.pem').read_bytes())
    leaf=x509.load_pem_x509_certificate((backend.folder/'tls.pem').read_bytes())
    assert leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)==[backend.host]
    ca.public_key().verify(leaf.signature,leaf.tbs_certificate_bytes,padding.PKCS1v15(),leaf.signature_hash_algorithm)
    backend.close()
    assert not (backend.folder/'backend.json').exists() and not (backend.folder/'tls.key').exists()


class ExistingServiceDestination(IsolatedDestination):
    def __init__(self,root,config,run_id,backend):
        super().__init__(root,config,run_id)
        self.project='ws09d7d-web-'+run_id
        self.rid='ws09d7d'+run_id
        self.backend=backend

    def docker(self,*args,timeout=120,stdin=None):
        return self.backend.docker.compose(self.project,self.compose,*args,timeout=timeout,stdin=stdin)

    def start(self):
        spec=api.saved_spec(self.item)
        assert set(spec)=={'services'} and set(spec['services'])=={'web'}, 'Publication attempted to own persistent services'
        web=spec['services']['web']
        assert set(web)<={'image','command','environment','expose','labels','restart','mem_limit','cpus','cap_drop','security_opt'}
        assert web['image']=='python:3.12-slim' and web['environment']['DIRECTUS_URL']==self.backend.url
        assert not any('PASSWORD' in k or 'SECRET' in k for k in web['environment'])
        # Test transport only: isolated network and disposable CA. The release
        # command is exactly the canonical Compose argv; no runtime injection.
        local={'services':{'web':{**web,'environment':{**web['environment'],'SSL_CERT_FILE':'/fixture/ca.pem'},
                                  'volumes':[mount(self.backend.folder/'ca.pem','/fixture/ca.pem')],
                                  'networks':['consumer'],'restart':'no'}},
               'networks':{'consumer':{'external':True,'name':self.backend.network}}}
        self.compose.write_text(json.dumps(local),encoding='utf-8')
        self.started=True
        self.docker('up','-d','--force-recreate','--pull','never','--no-build')
        deadline=time.monotonic()+60
        while True:
            try:
                if self.http('/api/site/status',128*1024)[0]==200 and self.http('/api/site/blog/runtime',128*1024)[0]==200:break
            except (AssertionError,RuntimeError,subprocess.TimeoutExpired):pass
            assert time.monotonic()<deadline,'Replacement runtime or existing CMS read not ready'
            time.sleep(1)
        self.item['status']='running:unknown:excluded'
        self.item['applications'][0]['status']=self.item['status']

    def container_id(self):
        return self.docker('ps','-q','web').decode().strip()


def cms_witness(command,backend,mode,proof=None,write=False):
    # The already accepted Directus witness seeds published/draft/upload data
    # from the independent owner, and later uses the same credentials through
    # the replacement website's consumer network. No public write endpoint.
    from tools.web_studio_ws09d2a import CMS_WITNESS
    source=(ROOT/api.CMS_SOURCE).read_text(encoding='utf-8')
    witness=CMS_WITNESS.replace("base='http://cms:8055'",'base='+repr(backend.url),1)
    assert witness!=CMS_WITNESS
    script=(source+'\nimport hashlib\nemail='+repr(api.CMS_EMAIL)+'\npassword='+repr(backend.password)+'\nmode='+repr(mode)+'\nexpected_proof='+repr(proof)+'\n'+witness)
    if write:
        # Authenticated API write from inside the new web container, using a
        # transient test client, not an invented website administration API.
        script += "\nnew=data('/items/posts',method='POST',token=token,body={'slug':'ws09d7d-after-replacement','status':'published','title':'Replacement write','body':'Written after replacement','published_on':'2026-01-02'})\nassert data('/items/posts/'+str(new['id']),token=token)['body']=='Written after replacement'\n"
    script+='\nprint(proof)\n'
    output=command('python','-',stdin=script.encode(),timeout=120).decode().strip().splitlines()
    assert output and len(output[-1])==64 and all(c in '0123456789abcdef' for c in output[-1]), 'CMS proof missing'
    return output[-1]


@pytest.mark.skipif(os.environ.get('MCEL_WS09D7D_DOCKER')!='1',reason='Explicit opt-in isolated local Docker backend fixture')
def test_existing_services_survive_website_replacement(tmp_path,monkeypatch):
    run_id=uuid.uuid4().hex[:16]
    report_path=ROOT/'runtime/reports/web-studio/WS09D7D'/run_id/'report.json'
    report_path.parent.mkdir(parents=True,exist_ok=False)
    report={'schema':'web-studio.ws09d7d.v1','run_id':run_id,'status':'INCOMPLETE','checks':{},
            'transport':'MOCK_COOLIFY_LOCAL_DOCKER','public_site_tls_tested':False,'external_cms_tls_tested':False,
            'legacy_web_ownership_adoption':'NOT_IMPLEMENTED','releases':[]}
    def journal():
        report_path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    def stage(name):
        report['stage']=name; journal(); print('WS09D7D',name,flush=True)
    backend=None; client=None
    try:
        stage('provision-independent-services')
        docker=LocalDocker(); backend=IndependentBackend(docker,tmp_path/'backend',run_id)
        backend.start()
        proof=cms_witness(lambda *a,**k:backend.command('exec','-T','witness',*a,**k),backend,'create')
        before=backend.identity()
        report['backend_before']=before;report['cms_proof']=proof
        report['checks']['independent_postgresql_directus_and_seed']='PASS'
        report['external_cms_tls_tested']=True
        stage('bind-existing-services')
        root=tmp_path/'repo';root.mkdir()
        w.create_website_project(root,SITE,SITE);enable_blog(root)
        for n in (w.SITE_RUNTIME_SOURCE,Path('deploy/coolify/remote_site_release.py')):
            p=root/n;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/n,p)
        config=CONFIG|{'controller_id':'coolify-mock','domain':'https://web-'+run_id+'.example.test/','cms_url':backend.url}
        binding={'origin_digest':'a'*64,'generation':'mock','environment_id':19,'environment_name':'isolated-fixture','server_ip':'192.0.2.1','management_transport':'HTTPS'}
        client=ExistingServiceDestination(root,config,run_id,backend)
        def context(repo,cfg):
            assert repo==root and cfg==config,'Mock target escape refused'
            return client,binding.copy()
        def forbidden(*args,**kwargs):
            pytest.fail('Real controller access forbidden in local fixture')
        monkeypatch.setattr(api,'context',context)
        monkeypatch.setattr(api,'Coolify',forbidden)
        monkeypatch.setattr(api,'registered_controller',forbidden)
        monkeypatch.setattr(remote,'https_read',client.read)
        ok(root,'configure-target',config=json.dumps(config),confirm=True)
        def verify_revision(marker):
            r=publish(root)
            assert r['verified'],r.get('verification_error',{})
            assert remote.verify_public(r['target'],r['receipt_id'])
            assert marker.encode() in client.http('/',1024*1024)[1]
            assert client.http('/api/site/blog/posts/ws09d2a-published',1024*1024)[0]==200
            assert client.http('/api/site/blog/posts/ws09d2a-draft',1024*1024)[0]==404
            for path in PRIVATE: assert client.http('/'+path,4096)[0]==404,path
            report['releases'].append({'receipt_id':r['receipt_id'],'resource_uuid':r['resource_uuid'],
                                       'digest':r['target']['artifact_digest'],'web_container':client.container_id()})
            assert backend.identity()==before,'Independent backend changed during publication'
            return r
        stage('publish-first-website')
        save_revision(root,SITE,html='<!doctype html><html><body><h1>Original website</h1></body></html>')
        first=verify_revision('Original website')
        assert cms_witness(lambda *a,**k:client.docker('exec','-T','web',*a,**k),backend,'verify',proof)==proof
        report['checks']['first_website_reads_existing_backend']='PASS'
        stage('replace-website')
        save_revision(root,SITE,html='<!doctype html><html><body><main><h1>Replacement website</h1><p>New presentation</p></main></body></html>',css='main { color: navy; }',js='console.log("replacement");')
        second=verify_revision('Replacement website')
        assert first['resource_uuid']==second['resource_uuid'] and first['receipt_id']!=second['receipt_id']
        assert report['releases'][0]['web_container']!=report['releases'][1]['web_container']
        assert client.writes==[('POST','/services'),('POST','/services/'+client.rid+'/start'),('PATCH','/services/'+client.rid),('POST','/services/'+client.rid+'/restart?latest=false')]
        report['checks']['same_web_resource_replaced_without_backend_mutation']='PASS'
        stage('verify-existing-content-and-authenticated-write')
        assert cms_witness(lambda *a,**k:client.docker('exec','-T','web',*a,**k),backend,'verify',proof,write=True)==proof
        code,body=client.http('/api/site/blog/posts/ws09d7d-after-replacement',1024*1024)
        assert code==200 and json.loads(body)['post']['body']=='Written after replacement'
        after=backend.identity();assert before==after
        report['backend_after']=after
        report['checks']['same_database_instance_schema_credentials_volumes_and_backend_containers']='PASS'
        report['checks']['published_draft_upload_and_authenticated_write']='PASS'
        report['checks']['private_resource_confidentiality']='PASS'
        report['status']='PASS_INDEPENDENT_SERVICE_REPLACEMENT'
    except BaseException as exc:
        report['status']='FAIL';report['error_type']=type(exc).__name__;raise
    finally:
        try:
            if client:client.close()
            if backend:backend.close()
            report['checks']['disposable_cleanup']='PASS'
        except BaseException:
            report['status']='FAIL_CLEANUP';raise
        finally:
            # Reports contain identity/hash evidence only, never private keys
            # or fixture credentials. Failed cleanup may leave temporary
            # Compose/key files in pytest's isolated directory for diagnosis.
            journal();print('WS09D7D',report['status'],'REPORT',report_path,flush=True)
