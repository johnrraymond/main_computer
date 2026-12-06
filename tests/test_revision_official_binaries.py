from pathlib import Path
import json
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from main_computer.revision_service import RevisionError,RevisionService
from main_computer.revision_service import official_binaries as o
from main_computer.revision_service.binaries import BinaryRevisions,sha,raw_manifest
from main_computer.viewport_routes_revision_service import dispatch
from tools.revision_official_binaries import prepare


def elf(marker=b'x'):
    h=bytearray(64);h[:6]=b'\x7fELF\x02\x01';h[16:18]=(2).to_bytes(2,'little');h[18:20]=(62).to_bytes(2,'little');return bytes(h)+marker


class Remote:
    def __init__(self,key):self.key=key;self.objects={};self.calls=[];self.tag='';self.offline=False;self.onget=None
    def release(self,seq,marker=b'x',slh=None):
        tag='safe-'+str(seq);m={'schema':o.SCHEMA,'repository':o.REPOSITORY,'channel':'safe-mode','sequence':seq,'tag':tag,'artifacts':{}}
        for n in o.NAMES:
            blob=elf(marker if n=='seh' or slh is None else slh);evidence=b'{"status":"test"}'
            m['artifacts'][n]={'source_revision':'a'*40,'blob_sha256':sha(blob),'size':len(blob),'platform':o.PLATFORM,'evidence_sha256':sha(evidence),'evidence_size':len(evidence),'admission':'scoped-native-testing-only'}
            self.objects[tag,n+'-linux-x86_64']=blob;self.objects[tag,n+'-verification.json']=evidence
        raw=raw_manifest(m);self.objects[tag,'manifest.json']=raw;self.objects[tag,'manifest.sig']=self.key.sign(raw);self.tag=tag;return sha(raw)
    def latest(self):
        if self.offline:o.fail('OFFICIAL_REMOTE_UNAVAILABLE','fixture offline',503)
        return self.tag
    def get(self,tag,name,path,maximum):
        self.calls.append(name);value=self.objects[tag,name]
        assert len(value)<=maximum;Path(path).write_bytes(value)
        if self.onget:self.onget(name)


@pytest.fixture
def fixture(tmp_path):
    key=Ed25519PrivateKey.generate();remote=Remote(key);svc=o.OfficialBinaries(tmp_path,remote,key.public_key());return key,remote,svc


def test_default_receiver_and_persistence(fixture):
    _,r,s=fixture;assert s.status()['autoUpdate'] is True
    assert s.status()['cache']=='NOT_INSTALLED';assert not s.status()['publisher_available']
    s.set_auto(False);assert not o.OfficialBinaries(s.root.parent.parent,r,s.key).status()['autoUpdate'];s.set_auto(True)
    assert s.status()['autoUpdate'] is True


def test_atomic_pair_pull_and_unchanged_assets(fixture):
    _,r,s=fixture;a=r.release(1);assert s.safe_mode()['active']==a;assert s.status()['cache']=='VERIFIED_SCOPED_BUILD'
    r.calls.clear();assert s.pull_latest()['active']==a;assert r.calls==['manifest.json','manifest.sig']
    b=r.release(2,b'x',b'y');r.calls.clear();assert s.pull_latest()['active']==b
    assert r.calls==['manifest.json','manifest.sig','slh-linux-x86_64'];assert len(s.history())==2
    assert s.inspect(a)['sequence']==1


def test_receiver_manual_operations_rejected(fixture):
    _,r,s=fixture;a=r.release(1);s.pull_latest()
    with pytest.raises(RevisionError,match='Disable Auto Update'):s.select(a)
    with pytest.raises(RevisionError,match='Disable Auto Update'):o.publish_staged(s)
    legacy=BinaryRevisions(s.root.parent.parent)
    with pytest.raises(RevisionError,match='Disable Auto Update'):legacy.select('seh','a'*64)
    with pytest.raises(RevisionError,match='Disable Auto Update'):legacy.publish('seh','bad','a'*40,'bad','opaque')


def test_manual_rollback_and_automatic_highwater(fixture):
    _,r,s=fixture;a=r.release(1);s.pull_latest();b=r.release(2,b'y');s.pull_latest()
    s.set_auto(False);assert s.select(a)['active']==a;assert s.safe_mode()['active']==a
    s.set_auto(True);r.offline=True
    with pytest.raises(RevisionError):s.safe_mode()
    r.offline=False;assert s.safe_mode()['active']==b;r.tag='safe-1'
    with pytest.raises(RevisionError,match='older'):s.pull_latest()
    assert s.status()['active']==b


def test_equivocation_refused(fixture):
    _,r,s=fixture;a=r.release(1);s.pull_latest();r.release(1,b'y')
    with pytest.raises(RevisionError,match='equivocated'):s.pull_latest()
    assert s.status()['active']==a


@pytest.mark.parametrize('asset',['manifest.sig','slh-linux-x86_64','slh-verification.json'])
def test_tamper_preserves_active_pair(fixture,asset):
    _,r,s=fixture;a=r.release(1);s.pull_latest();r.release(2,b'y')
    data=r.objects[r.tag,asset];r.objects[r.tag,asset]=data[:-1]+bytes([data[-1]^1])
    # For unchanged evidence the receiver can satisfy the signed hash from cache, so invalidate that candidate.
    if asset=='slh-verification.json':(s.directory(a)/asset).unlink()
    with pytest.raises(RevisionError):s.pull_latest()
    assert s.status()['active']==a


def test_offline_cache_verified_and_no_fallback_on_bad_signature(fixture):
    _,r,s=fixture;a=r.release(1);s.pull_latest();r.offline=True
    assert s.safe_mode()['offline'];r.offline=False;r.release(2,b'z');r.objects[r.tag,'manifest.sig']=bytes(64)
    with pytest.raises(RevisionError,match='Signature'):s.safe_mode()
    r.offline=True;(s.directory(a)/'seh-linux-x86_64').write_bytes(b'bad')
    with pytest.raises(RevisionError):s.safe_mode()


def test_toggle_during_automatic_pull_does_not_activate(fixture):
    _,r,s=fixture;a=r.release(1);s.pull_latest();r.release(2,b'z');r.onget=lambda name:s.set_auto(False) if name=='slh-linux-x86_64' else None
    with pytest.raises(RevisionError,match='disabled during retrieval'):s.pull_latest(automatic=True)
    assert s.status()['active']==a;assert not s.status()['autoUpdate']


def test_missing_trust_fails_closed(fixture,monkeypatch,tmp_path):
    _,r,_=fixture;p=tmp_path/'trust.json';p.write_text('{"ed25519_public_key":null}');monkeypatch.setattr(o,'TRUST',p)
    s=o.OfficialBinaries(tmp_path/'new',r)
    with pytest.raises(RevisionError,match='public key'):s.pull_latest()
    assert not r.calls


def test_authenticated_route_policy(tmp_path):
    root=tmp_path/'repo';root.mkdir();svc=RevisionService(tmp_path/'state',[root]);base='/api/revision/binaries'
    assert dispatch(svc,'GET',base,'')[1]['autoUpdate'] is True
    with pytest.raises(RevisionError):dispatch(svc,'POST',base+'/auto-update','',{'enabled':'false'})
    with pytest.raises(RevisionError):dispatch(svc,'POST',base+'/publish','',{'token':'bad'})
    assert not dispatch(svc,'POST',base+'/auto-update','',{'enabled':False})[1]['autoUpdate']
    assert dispatch(svc,'GET',base+'/history','')[1]['releases']==[]
    with pytest.raises(RevisionError,match='Publisher token'):dispatch(svc,'POST',base+'/publish','',{})


def test_prepare_signing_and_publisher_gate(fixture,tmp_path,monkeypatch):
    key,r,s=fixture;s.set_auto(False)
    p=tmp_path/'key.pem';p.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()));inputs={}
    for n,status in [('seh','LAW_SEH_SCOPED_PASS_SUFFICIENCY_OPEN'),('slh','LAW_SLH_CURRENT_ELF_SCOPED_GATES_PASS_SUFFICIENCY_OPEN')]:
        b=tmp_path/n;b.write_bytes(elf());e=tmp_path/(n+'.json');stages={'native':{'stages':{'actual_seh_service_entry':{'binary_sha256':sha(elf())}}}} if n=='seh' else {'FULL_BINARY':{'linked':{'sha256':sha(elf())}}};e.write_text(json.dumps({'status':status,'production_promotion':False,'stages':stages}));inputs[n]=(b,e,'a'*40)
    row=prepare(s,1,inputs,p);assert row['status']=='SIGNED_SCOPED_RELEASE_STAGED'
    folder=Path(row['path']);assert set(f.name for f in folder.iterdir())==set(o.FILES)
    assert o.manifest((folder/'manifest.json').read_bytes(),(folder/'manifest.sig').read_bytes(),key.public_key())['sequence']==1
    monkeypatch.delenv('MAIN_COMPUTER_OFFICIAL_BINARY_GITHUB_TOKEN',raising=False)
    with pytest.raises(RevisionError,match='Publisher token'):o.publish_staged(s)


def test_http_redirect_allowlist():
    redirect=o.PublicRedirect()
    from urllib.request import Request
    with pytest.raises(RevisionError):redirect.redirect_request(Request(o.API),None,302,'',{},'http://github.com/evil')
    with pytest.raises(RevisionError):redirect.redirect_request(Request(o.API),None,302,'',{},'https://github.com.evil.invalid/evil')


def test_inert_browser_receiver_policy(tmp_path):
    # Isolated DOM witness against actual dispatcher, not a live HTTP claim.
    from playwright.sync_api import sync_playwright
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from main_computer.mcel_revision_control_application import render_revision_control_page
    from urllib.parse import urlsplit
    root=tmp_path/'repo';root.mkdir();svc=RevisionService(tmp_path/'state',[root])
    def bridge(method,path,body):
        u=urlsplit(path)
        try:status,value=dispatch(svc,method,u.path,u.query,body)
        except RevisionError as e:status,value=e.status,e.payload()
        return {'status':status,'value':value}
    with sync_playwright() as p:
        browser,_=launch_semantic_browser(p)
        try:
            page=browser.new_page(viewport={'width':1560,'height':1000});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.expose_function('__revisionFixtureRequest',bridge)
            page.evaluate('''()=>{window.fetch=async(path,opts={})=>{const r=await window.__revisionFixtureRequest(opts.method||'GET',path,opts.body?JSON.parse(opts.body):null);return {ok:r.status>=200&&r.status<300,status:r.status,json:async()=>r.value}};window.confirm=()=>true;}''')
            page.set_content(render_revision_control_page(initial_view='binaries'),wait_until='domcontentloaded')
            assert page.evaluate('window.__mcelAppMountReady'),page.locator('#mcel-workbench-status').inner_text()
            page.wait_for_function('()=>window.__mcelWorkbench.app.readState("state:binary-state")?.autoUpdate===true',timeout=10000)
            check=page.locator('input[name="autoUpdate"]');assert check.is_checked()
            pub=page.locator('[data-intent="intent:binary-publish"]');assert pub.is_disabled()
            select=page.locator('form[data-intent="intent:binary-select"] button[type=submit]');assert select.is_disabled()
            check.uncheck();page.get_by_role('button',name='Apply Auto Update').click()
            page.wait_for_function('()=>window.__mcelWorkbench.app.readState("state:binary-state")?.autoUpdate===false',timeout=10000)
            assert not select.is_disabled();assert pub.is_disabled();assert not o.OfficialBinaries(svc.state_root).status()['autoUpdate'];assert not errors,errors
        finally:browser.close()
