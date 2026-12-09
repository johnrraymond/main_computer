"""Managed remote release: actual filesystem worker, transport/evidence seams.
No test contacts a production host or starts a remote container.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid
import zipfile
import io
import pytest
from deploy.coolify import remote_site_release as p
from main_computer import web_studio_remote_release as remote
from main_computer import web_studio_publishing as pub
from main_computer import website_project_manifest as w
from test_mcel_web_studio_ws02 import ROOT, BASE, call, seed

SITE='alpha-site'
URL=BASE+'/publishing'

def payload(text=b'hello',**extra):
    return {'index.html':text,'site.json':b'{}',p.RUNTIME:b'# runtime',**extra}

def args(root,files,owner=None,receipt=None):
    return str(root),SITE,owner or uuid.uuid4().hex,receipt or uuid.uuid4().hex,p.digest(p.hashes(files))

def install(root,files,owner=None,receipt=None):
    a=args(root,files,owner,receipt);target=root/SITE
    assert p.install(target,*a[1:],files)=={'state':'complete'}
    return a

def test_archive_admission_and_no_private_artifact_transfer(tmp_path):
    seed(tmp_path); project=w.load_website_project(tmp_path,SITE)
    runtime=tmp_path/w.SITE_RUNTIME_SOURCE;runtime.parent.mkdir(parents=True);runtime.write_bytes(b'# trusted')
    for name in ('ssh_password.local','.env','builder.json','data/content.sqlite','dist/data/content.sqlite','assets/credentials.json','assets/foo.sqlite.json','assets/site.json','assets/secret.key','.main-computer/runtime/app.py','data/blog-posts.json'):
        f=project.path/name;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(b'PRIVATE-WITNESS')
    for name in ('assets/example.png','data/public/catalog.json','src/content/runtime-config.js','blog/index.html'):
        f=project.path/name;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(b'PUBLIC')
    # Restore builder to valid JSON; it is not part of the remote source bundle.
    (project.path/'builder.json').write_text('{}',encoding='utf-8')
    files,evidence=remote.capture(tmp_path,project)
    assert b'PRIVATE-WITNESS' not in b''.join(files.values())
    assert files[p.RUNTIME]==b'# trusted' and json.loads(files['site.json'])['id']==SITE
    assert {'assets/example.png','data/public/catalog.json','src/content/runtime-config.js','blog/index.html'}<=files.keys()
    assert p.unpack(p.zip_bytes(files),evidence['artifact_digest'])==files
    for name in ('../x','/tmp/x','assets/credentials.json','data/content.sqlite','assets/other.db.json','assets/site.json','.env','site.json/evil'):
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w') as z:z.writestr(name,b'bad')
        with pytest.raises(ValueError):p.unpack(out.getvalue(),evidence['artifact_digest'])
    with pytest.raises(ValueError):p.unpack(p.zip_bytes(files),'0'*64)


def test_owned_update_preserves_unmanaged_storage_and_removes_only_old_managed_file(tmp_path):
    first=payload(**{'assets/old.png':b'old'});a=install(tmp_path,first)
    target=tmp_path/SITE
    private=target/'data/content.sqlite';private.parent.mkdir();private.write_bytes(b'PRIVATE')
    unknown=target/'assets/operator.png';unknown.write_bytes(b'OPERATOR')
    second=payload(b'new',**{'assets/new.png':b'new'})
    b=install(tmp_path,second,owner=a[2]);assert b[3]!=a[3]
    assert p.observe(target,*b[1:])=={'state':'complete'}
    assert p.observe(target,*a[1:])=={'state':'different-release'}
    assert private.read_bytes()==b'PRIVATE' and unknown.read_bytes()==b'OPERATOR'
    assert not (target/'assets/old.png').exists()
    assert (target/'index.html').read_bytes()==b'new'


def test_foreign_target_collision_drift_and_replay_are_refused(tmp_path):
    files=payload();a=args(tmp_path,files);target=tmp_path/SITE;target.mkdir();(target/'foreign').write_bytes(b'keep')
    with pytest.raises(ValueError,match='not a completed owned'):p.install(target,*a[1:],files)
    assert (target/'foreign').read_bytes()==b'keep' and not (target/'index.html').exists()
    (target/'foreign').unlink();target.rmdir();a=install(tmp_path,files)
    with pytest.raises(ValueError,match='already executed'):p.install(target,*a[1:],files)
    b=args(tmp_path,payload(b'new'))
    with pytest.raises(ValueError,match='not a completed owned'):p.install(target,*b[1:],payload(b'new'))
    unknown=target/'assets/operator.png';unknown.parent.mkdir();unknown.write_bytes(b'owned by operator')
    new=payload(**{'assets/operator.png':b'bad'});b=args(tmp_path,new,owner=a[2])
    with pytest.raises(ValueError,match='collision'):p.install(target,*b[1:],new)
    assert unknown.read_bytes()==b'owned by operator'
    (target/'index.html').write_bytes(b'external edit')
    with pytest.raises(ValueError,match='drift'):p.install(target,*b[1:],new)
    assert p.observe(target,*a[1:])=={'state':'partial'}


def test_interrupted_write_is_not_replayed(tmp_path,monkeypatch):
    first=payload();a=install(tmp_path,first);second=payload(b'new');b=args(tmp_path,second,owner=a[2]);target=tmp_path/SITE
    atomic=p.atomic
    def interrupt(path,data):
        if path.name=='index.html':raise OSError('interrupted')
        atomic(path,data)
    monkeypatch.setattr(p,'atomic',interrupt)
    with pytest.raises(OSError):p.install(target,*b[1:],second)
    assert p.observe(target,*b[1:])=={'state':'partial'}
    monkeypatch.setattr(p,'atomic',atomic)
    with pytest.raises(ValueError,match='not a completed owned'):p.install(target,*b[1:],second)
    assert (target/'index.html').read_bytes()==b'hello'


def test_hardlink_and_mount_collision_refused(tmp_path,monkeypatch):
    a=install(tmp_path,payload());target=tmp_path/SITE
    files=payload(**{'assets/image.png':b'new'});b=args(tmp_path,files,owner=a[2]);folder=target/'assets';folder.mkdir()
    monkeypatch.setattr(p,'_MOUNTS',{str(folder)})
    with pytest.raises(ValueError,match='Mounted'):p.install(target,*b[1:],files)
    monkeypatch.setattr(p,'_MOUNTS',None)
    shared=tmp_path/'shared';shared.write_bytes(b'secret')
    try:os.link(shared,folder/'image.png')
    except OSError:pytest.skip('Filesystem does not allow hardlinks')
    with pytest.raises(ValueError,match='shared'):p.install(target,*b[1:],files)
    assert shared.read_bytes()==b'secret'


@pytest.mark.skipif(sys.platform!='linux',reason='Actual remote worker requires Linux flock and mountinfo; filesystem contract also runs on Windows')
def test_actual_linux_worker_protocol(tmp_path):
    files=payload();a=args(tmp_path,files)
    worker=ROOT/'deploy/coolify/remote_site_release.py'
    def execute(mode,data=b''):
        v=subprocess.run([sys.executable,str(worker),*a,mode],input=data,capture_output=True,timeout=10)
        assert v.returncode==0,v.stdout
        return json.loads(v.stdout)
    assert execute('inspect')=={'state':'absent'} and not (tmp_path/SITE).exists()
    assert execute('publish',p.zip_bytes(files))=={'state':'complete'}
    assert execute('inspect')=={'state':'complete'}
    before=(tmp_path/SITE/'index.html').read_bytes()
    v=subprocess.run([sys.executable,str(worker),*a,'publish'],input=p.zip_bytes(files),capture_output=True,timeout=10)
    assert v.returncode==0 and json.loads(v.stdout)=={'state':'refused-before-write'} and (tmp_path/SITE/'index.html').read_bytes()==before


def op(root,operation,**kwargs):
    rev=w.read_website_project_files(root,SITE)['revision']
    return call(root,URL,{'site_id':SITE,'revision':rev,'operation':operation,**kwargs})


def success(root,operation,**kwargs):
    code,row=op(root,operation,**kwargs);assert code==200,row;return row


def test_legacy_scp_configuration_is_refused_before_execution(tmp_path):
    seed(tmp_path)
    assert op(tmp_path,'configure-target',config=json.dumps({'controller_id':'','domain':'https://alpha.example','remote_host':'deploy@host.example','remote_root':'/srv/main-computer/sites'}),confirm=True)[0]==400
    assert op(tmp_path,'plan',lane='remote-prod')[0]==400


def test_public_identity_and_cms_verification(monkeypatch):
    receipt=uuid.uuid4().hex;body=b'<h1>website</h1>'
    target={'url':'https://alpha.example/','site_slug':SITE,'runtime_sha256':'1'*64,'artifact_digest':'2'*64,'index_sha256':p.sha(body),'blog_enabled':True}
    status={'ok':True,'site_id':SITE,'site_lane':'production','runtime_sha256':'1'*64,'remote_release':{'receipt':receipt,'digest':'2'*64}}
    blog={'ok':True,'blog':{'published_read_ok':True}}
    def read(url,path,limit):
        assert url==target['url'] and '?ws_release='+receipt in path
        if path.startswith('/api/site/status'):return json.dumps(status).encode()
        if path.startswith('/api/site/blog/runtime'):return json.dumps(blog).encode()
        return body
    monkeypatch.setattr(remote,'https_read',read)
    assert remote.verify_public(target,receipt)
    for key,bad in [('site_id','foreign'),('site_lane','local'),('runtime_sha256','old'),('remote_release',{})]:
        original=status[key];status[key]=bad
        with pytest.raises(ValueError):remote.verify_public(target,receipt)
        status[key]=original
    blog['blog']['published_read_ok']=False
    with pytest.raises(ValueError):remote.verify_public(target,receipt)


def test_nonpublic_https_rejected_before_connection(monkeypatch):
    monkeypatch.setattr(remote.socket,'getaddrinfo',lambda *a,**k:[(2,1,6,'',('127.0.0.1',443))])
    with pytest.raises(ValueError,match='Nonpublic'):remote.https_read('https://alpha.example/','/',100)
    for url in ('http://alpha.example/','https://alpha.example:444/','https://user:pass@alpha.example/'):
        with pytest.raises(ValueError):remote.https_read(url,'/',100)


def test_remote_runtime_serves_exact_admitted_bytes_and_refuses_preserved_storage(tmp_path,monkeypatch):
    import importlib.util
    import threading
    from http.client import HTTPConnection
    files=payload(b'<h1>exact CRLF bytes</h1>\r\n',**{'assets/image.png':b'img'})
    files[p.RUNTIME]=(ROOT/w.SITE_RUNTIME_SOURCE).read_bytes()
    a=install(tmp_path,files);target=tmp_path/SITE
    (target/'assets/operator.png').write_bytes(b'private preserved storage')
    monkeypatch.setenv('CONTENT_ROOT',str(tmp_path));monkeypatch.setenv('SITE_ID',SITE)
    monkeypatch.setenv('SITE_LANE','production');monkeypatch.setenv('MC_RUNTIME_LANE','production')
    monkeypatch.setenv('BLOG_ENABLED','false')
    spec=importlib.util.spec_from_file_location('ws09d2_runtime_witness',target/p.RUNTIME)
    app=importlib.util.module_from_spec(spec);spec.loader.exec_module(app)
    server=app.ThreadingHTTPServer(('127.0.0.1',0),app.SiteServerHandler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    def request(path):
        conn=HTTPConnection('127.0.0.1',server.server_address[1],timeout=5)
        try:
            conn.request('GET',path);r=conn.getresponse();return r.status,r.read()
        finally:conn.close()
    try:
        assert request('/')==(200,files['index.html'])
        assert request('/assets/image.png')==(200,b'img')
        assert request('/assets/operator.png')[0]==404
        assert request('/site.json')[0]==404
        assert request('/'+p.MARKER)[0]==404
        status=json.loads(request('/api/site/status')[1]);assert status['remote_release']=={'receipt':a[3],'digest':a[4]}
        assert status['runtime_sha256']==p.sha(files[p.RUNTIME]) and a[2] not in json.dumps(status)
        # A changed file cannot be served under the old release identity.
        (target/'assets/image.png').write_bytes(b'tampered');assert request('/assets/image.png')[0]==404
        # Simulate interrupted publication marker without actually replaying a release.
        marker=target/p.MARKER;row=json.loads(marker.read_text());row['state']='pending';marker.write_text(json.dumps(row))
        assert request('/')[0]==503 and request('/api/site/status')[0]==503
    finally:server.shutdown();server.server_close();thread.join(timeout=5)


# The SCP-specific receipt tests and live SSH gate are retired by WS09D3.
# Their canonical create/reconcile/refusal/update counterparts are exercised in
# test_mcel_web_studio_ws09d3.py, using the Mother Coolify API only.
