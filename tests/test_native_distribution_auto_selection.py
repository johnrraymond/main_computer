"""Default operator path, real Git/filesystem and fixture qualification/remote."""
import json
from pathlib import Path
import pytest
from main_computer.revision_service import RevisionError
from main_computer.revision_service import native_preparation as p, official_binaries as o
from main_computer.revision_service.binaries import fingerprint,raw_manifest
from test_native_distribution_bin03a import env,write,commit
from test_native_distribution_bin06de import mixed


def enroll(mixed, name='stable-hub', peer=None, marker='a'):
    root,s,_,_,_,_,retained=mixed
    selected=retained(name,marker,peer)
    receipt=json.loads((root/selected['receipt']).read_bytes())
    receipt['toolchain']=p.certified_toolchain(root)
    path=write(s.reports/('retained-'+name)/'admission.json',receipt)
    return {'origin':'retained','receipt':path.relative_to(root).as_posix()}


def test_plain_inventory_prepare_verify_current_pair(mixed,monkeypatch):
    root,s,calls,reader,published,records,_=mixed
    monkeypatch.setattr(reader,'latest',lambda:'safe-1')
    peer={k:records['safe-1']['seh'][k] for k in ('size','blob_sha256')};peer['name']='seh'
    enroll(mixed,peer=peer)
    inventory=s.inventory()
    assert inventory['planned_campaigns']==[]
    assert {n:r['action'] for n,r in inventory['artifacts'].items() if n!='slh'}=={'stable-hub':'REUSED_RETAINED_ADMISSION','seh':'REUSED_PUBLISHED'}
    assert not s.repo.exists() and not calls
    first=s.prepare(no_build=True)
    assert first['actions']=={'stable-hub':'REUSED_RETAINED_ADMISSION','seh':'REUSED_PUBLISHED'}
    assert first['work']['campaigns_executed']==0 and not calls
    assert s.verify()['digest']==first['digest']
    # Previously pinned official selection is reused without asking for a tag,
    # even after a newer release becomes available.
    monkeypatch.setattr(reader,'latest',lambda:pytest.fail('cached origin should be rediscovered'))
    again=s.prepare(no_build=True)
    assert again['digest']==first['digest'] and again['work']['binaries_copied']==0
    assert ('safe-1','stable-hub-linux-x86_64') not in reader.calls
    assert s.policy.status()['active']=='' and s.policy.status()['highest_sequence']==0


def test_rediscover_existing_explicit_cache_without_canonical_receipt(mixed):
    root,s,calls,reader,published,records,retained=mixed
    first=s.prepare(no_build=True,selections={'stable-hub':retained('stable-hub'),'seh':published['safe-1']})
    assert s.inventory()['planned_campaigns']==[]
    assert s.prepare(no_build=True)['digest']==first['digest']==s.verify()['digest']
    assert not calls


def test_distinct_admissions_are_ambiguous_without_operator_override(mixed):
    root,s,calls,reader,published,records,retained=mixed
    first=s.prepare(no_build=True,selections={'stable-hub':retained('stable-hub','a'),'seh':published['safe-1']})
    second=s.prepare(no_build=True,selections={'stable-hub':retained('stable-hub','b'),'seh':published['safe-1']})
    for operation in (s.inventory,lambda:s.prepare(no_build=True),s.prepare):
        with pytest.raises(RevisionError,match='Multiple qualified stable-hub'):operation()
    assert json.loads((s.repo/'prepared.json').read_bytes())['digest']==second['digest']
    assert first['digest']!=second['digest'] and not calls


def test_invalid_current_admission_blocks_without_fallback(mixed):
    root,s,calls,reader,published,records,retained=mixed
    sel=enroll(mixed);receipt=root/sel['receipt'];data=json.loads(receipt.read_bytes())
    write(root/data['binary'],b'bad')
    with pytest.raises(RevisionError,match='Fixture binary mismatch'):s.prepare()
    assert not calls and not reader.calls and not s.repo.exists()


def test_stale_admission_does_not_permanently_block_build(mixed,monkeypatch):
    root,s,calls,reader,published,records,retained=mixed
    sel=enroll(mixed);path=root/sel['receipt'];data=json.loads(path.read_bytes());data['input_sha256']='0'*64;write(path,data)
    monkeypatch.setattr(reader,'latest',lambda:None)
    inventory=s.inventory();assert inventory['planned_campaigns']==['seh','stable-hub']
    assert 'Historical admission' in inventory['artifacts']['stable-hub']['discovery_notes'][0]
    with pytest.raises(RevisionError,match='No-build preparation refused'):s.prepare(no_build=True)
    assert not calls
    assert s.prepare()['actions']=={'seh':'BUILT','stable-hub':'BUILT'}


def test_published_source_difference_does_not_download_obsolete_blob(mixed):
    root,s,calls,reader,published,records,retained=mixed
    write(root/'main_computer/seh/relay.py',b'changed\n');commit(root)
    inventory=s.inventory();assert 'seh' in inventory['planned_campaigns']
    assert ('safe-2','seh-linux-x86_64') not in reader.calls
    assert not calls


def test_official_unavailable_does_not_trigger_build(mixed,monkeypatch):
    root,s,calls,reader,published,records,retained=mixed
    def offline():o.fail('OFFICIAL_REMOTE_UNAVAILABLE','fixture offline',503)
    monkeypatch.setattr(reader,'latest',offline)
    with pytest.raises(RevisionError,match='offline'):s.prepare()
    assert not calls and not s.repo.exists()


def test_peer_not_available_refuses_before_build(mixed,monkeypatch):
    root,s,calls,reader,published,records,retained=mixed
    enroll(mixed,peer={'name':'seh','size':1,'blob_sha256':'a'*64})
    monkeypatch.setattr(reader,'latest',lambda:None)
    with pytest.raises(RevisionError,match='Qualified peer unavailable'):s.prepare()
    assert not calls and not s.repo.exists()


def test_remote_release_manifest_pinned_at_discovery(mixed,monkeypatch):
    root,s,calls,reader,published,records,retained=mixed
    real=reader.get;count=0
    def changing(tag,name,path,maximum):
        nonlocal count
        if name=='manifest.json':
            count+=1
            if count==2:
                row=json.loads(reader.assets[tag,name]);row['artifacts']['stable-hub']['blob_sha256']='0'*64
                reader.assets[tag,name]=raw_manifest(row)
        return real(tag,name,path,maximum)
    monkeypatch.setattr(reader,'get',changing)
    with pytest.raises(RevisionError,match='manifest digest differs'):s.prepare(no_build=True)
    assert not calls and not s.repo.exists()


def test_empty_remote_is_not_inferred_from_404(monkeypatch):
    import contextlib,io
    remote=o.GitHubReleases()
    def missing():o.fail('OFFICIAL_RELEASE_NOT_FOUND','fixture 404',409)
    monkeypatch.setattr(remote,'_latest_metadata',missing)
    @contextlib.contextmanager
    def listing(url):yield io.BytesIO(b'[]')
    monkeypatch.setattr(remote,'open',listing)
    assert remote.latest_for_preparation() is None
    @contextlib.contextmanager
    def nonempty(url):yield io.BytesIO(b'[{"draft":true}]')
    monkeypatch.setattr(remote,'open',nonempty)
    with pytest.raises(RevisionError,match='not empty'):remote.latest_for_preparation()


def test_plain_cli_summary_and_full_receipts(mixed,monkeypatch,capsys):
    from tools import native_distribution as cli
    root,s,calls,reader,published,records,_=mixed
    enroll(mixed)
    monkeypatch.setattr(cli,'ROOT',root);monkeypatch.setattr(cli,'Preparation',lambda root:s)
    assert cli.main(['inventory'])==0
    output=capsys.readouterr().out
    path=Path(output.split('BIN03A REPORT ',1)[1].splitlines()[0]);report=json.loads(path.read_bytes())
    assert report['artifacts']['stable-hub']['blob_sha256'] and report['artifacts']['seh']['selection']['manifest_sha256']
    assert 'REUSED_RETAINED_ADMISSION' in output and 'REUSED_PUBLISHED' in output
    assert report['artifacts']['stable-hub']['blob_sha256'] not in output
    assert cli.main(['prepare','--no-build'])==0
    assert cli.main(['verify'])==0 and not calls


def test_explicit_ordinary_build_bypasses_remote_and_retained(mixed,monkeypatch):
    root,s,calls,reader,published,records,_=mixed
    enroll(mixed)
    monkeypatch.setattr(reader,'latest',lambda:pytest.fail('explicit ordinary build should not query remote'))
    selected={n:{'origin':'build'} for n in ('seh','stable-hub')}
    assert s.inventory(selections=selected)['planned_campaigns']==['seh','stable-hub']
    with pytest.raises(RevisionError,match='No-build preparation refused'):s.prepare(no_build=True,selections=selected)
    assert not calls
    assert s.prepare(selections=selected)['actions']=={'seh':'BUILT','stable-hub':'BUILT'}
    assert s.prepare(no_build=True,selections=selected)['work']['campaigns_executed']==0
