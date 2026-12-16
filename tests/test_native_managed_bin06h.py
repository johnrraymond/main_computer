"""Active-release acceptance through the real receiver, without live network/Docker."""
import json
from pathlib import Path
import subprocess

import pytest
from main_computer.revision_service import official_binaries as o
from main_computer.revision_service.binaries import sha, raw_manifest
from tools.native_managed import run


class Remote:
    def __init__(self):
        self.objects={};self.calls=[];self.tag=None

    def release(self,seq,seh='a'*40,slh='b'*40):
        tag=f'safe-{seq}'
        m={'schema':o.SCHEMA,'repository':o.REPOSITORY,'channel':'safe-mode',
           'tag':tag,'sequence':seq,'artifacts':{}}
        for name,rev in [('seh',seh),('stable-hub',slh)]:
            h=bytearray(64);h[:6]=b'\x7fELF\x02\x01';h[16:18]=b'\x02\x00';h[18:20]=b'\x3e\x00'
            blob=bytes(h)+f'{name}-{seq}'.encode();evidence=raw_manifest({'name':name,'entry':o.SERVICE_ENTRIES[name],'source_revision':rev,'blob_sha256':sha(blob),'size':len(blob),'admission':'scoped-native-testing-only','production_promotion':False})
            m['artifacts'][name]={'entry':o.SERVICE_ENTRIES[name],'admission':'scoped-native-testing-only','platform':'linux-x86_64',
                'source_revision':rev,'size':len(blob),'blob_sha256':sha(blob),
                'evidence_size':len(evidence),'evidence_sha256':sha(evidence)}
            self.objects[tag,name+'-linux-x86_64']=blob
            self.objects[tag,name+'-verification.json']=evidence
        raw=raw_manifest(m);self.objects[tag,'manifest.json']=raw;self.tag=tag
        return sha(raw)

    def latest(self):
        return self.tag

    def get(self,tag,name,path,maximum):
        self.calls.append((tag,name));raw=self.objects[tag,name]
        assert len(raw)<=maximum
        Path(path).write_bytes(raw)


@pytest.fixture
def active(tmp_path,monkeypatch):
    remote=Remote();monkeypatch.setattr(o,'GitHubReleases',lambda:remote)
    svc=o.OfficialBinaries(tmp_path/'runtime/revision-service')
    digest=remote.release(37);svc.pull_latest();svc.set_auto(False)
    remote.calls.clear()
    return remote,svc,digest


def test_active_selection_uses_mixed_provenance_without_network_or_activation(tmp_path,active):
    remote,svc,digest=active;before=svc.status()
    remote.release(38)
    sel=run.active_selection(tmp_path)
    assert sel.tag=='safe-37' and sel.digest==digest and sel.sequence==37
    assert sel.source_revisions=={'seh':'a'*40,'stable-hub':'b'*40}
    assert sel.peer_revision=='a'*40
    assert sel.assets['manifest.json'][1]==digest
    assert svc.status()==before and not remote.calls


def test_missing_active_release_does_not_create_receiver_state(tmp_path):
    with pytest.raises(RuntimeError,match='pull-latest'):run.active_selection(tmp_path)
    assert not (tmp_path/'runtime').exists()


@pytest.mark.parametrize('name',o.FILES)
def test_corrupted_active_asset_refused(tmp_path,active,name):
    _,svc,digest=active
    p=svc.directory(digest)/name;p.write_bytes(b'corrupt')
    with pytest.raises(RuntimeError,match='No verified active'):run.active_selection(tmp_path)


def test_isolated_receiver_fetches_selected_tag_and_reuses_exact_pair(tmp_path,active):
    remote,svc,digest=active;before=svc.status();sel=run.active_selection(tmp_path)
    remote.release(38)
    report={};lab=tmp_path/'lab'/'receiver-state'
    folder=run.receive(lab,report,sel)
    assert folder!=svc.directory(digest) and folder.name==digest
    assert set(report['first_downloads'])==set(o.FILES)
    assert report['repeat_downloads']==['manifest.json']
    assert report['offline_cache_reuse'] and report['interrupted_first_install_refused']
    assert all(tag==sel.tag for tag,_ in remote.calls)
    assert report['release']==sel.provenance() and svc.status()==before
    report2={};run.receive(lab,report2,sel)
    assert not report2['fresh_cache'] and report2['first_downloads']==['manifest.json']


def test_equivocated_remote_manifest_refused_without_partial_activation(tmp_path,active):
    remote,svc,_=active;sel=run.active_selection(tmp_path)
    remote.release(37,slh='c'*40)
    lab=tmp_path/'lab'/'receiver-state'
    with pytest.raises(RuntimeError,match='Pinned download mismatch'):run.receive(lab,{},sel)
    assert not o.OfficialBinaries(lab).status()['active']
    assert svc.status()['active']==sel.digest


def test_staged_peer_uses_actual_seh_revision_and_records_both(tmp_path,monkeypatch):
    root=tmp_path/'repo';root.mkdir()
    def git(*args):return subprocess.check_output(['git',*args],cwd=root,stderr=subprocess.STDOUT).decode().strip()
    git('init');git('config','user.name','Fixture');git('config','user.email','fixture@example.invalid')
    for rel,text in {'main_computer/seh/relay.py':'# old peer','main_computer/stable_hub.py':'# stable',
        'tools/stable_hub_lab/run_lab.py':'# peer','deploy/hub-topology/smoke-topology.json':'{}'}.items():
        p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text)
    git('add','.');git('commit','-m','SEH');seh=git('rev-parse','HEAD')
    (root/'main_computer/seh/relay.py').write_text('# newer peer');git('add','.');git('commit','-m','SLH');slh=git('rev-parse','HEAD')
    remote=Remote();digest=remote.release(42,seh,slh);sel=run.selection_from_manifest(remote.objects[remote.tag,'manifest.json'],digest)
    dest=tmp_path/'staged';row=run.stage_inputs(root,dest,'stable-hub',selection=sel)
    assert row['source_revision']==seh
    assert (dest/'source/main_computer/seh/relay.py').read_text()=='# old peer'
    m=json.loads((dest/'input-manifest.json').read_bytes())
    assert m['artifact_provenance']==sel.provenance() and m['release_assets']==json.loads(json.dumps(sel.assets))


@pytest.mark.parametrize('wrong_identity',[False,True])
def test_main_all_binds_guest_report_to_active_release(tmp_path,active,monkeypatch,wrong_identity):
    remote,svc,digest=active;sel=run.active_selection(tmp_path);monkeypatch.setattr(run,'ROOT',tmp_path)
    monkeypatch.setattr(run,'command',lambda *a,**kw:b'linux')
    monkeypatch.setattr(run,'stage_inputs',lambda root,dest,lane,selection: {'source_revision':selection.peer_revision})
    monkeypatch.setattr(run,'build_image',lambda root:'fixture')
    def guest(root,image,staged,folder,lane):
        assert folder.name==digest
        provenance=sel.provenance()
        if wrong_identity:provenance['tag']='safe-1'
        return {'status':'PASS','guest':{'source_revision':sel.peer_revision,
            'release_assets':json.loads(json.dumps(sel.assets)),'artifact_provenance':provenance,'executable_sha256':{name:sel.assets[name+'-linux-x86_64'][1] for name in (('seh','stable-hub') if lane=='combined' else (lane,))}}}
    monkeypatch.setattr(run,'run_guest',guest)
    assert run.main(['all'])==int(wrong_identity)
    report=json.loads(next((tmp_path/'runtime/reports/native-managed'/sel.tag/'runs').glob('*/report.json')).read_bytes())
    assert report['manifest_sha256']==digest and report['source_revisions']==sel.source_revisions
    assert report['gates']['receiver']['status']=='PASS'
    assert report['gates']['combined']['status']==('FAIL' if wrong_identity else 'PASS')
    assert report['status']==('FAIL' if wrong_identity else 'PASS_REQUESTED_GATES_ONLY')
