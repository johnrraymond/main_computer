"""Local Git/filesystem, mocked enrolled qualification and official release transport.
No actual native compilation, production promotion or remote effects.
"""
from pathlib import Path
import json
import pytest
from main_computer.revision_service import RevisionError
from main_computer.revision_service import native_preparation as p, official_binaries as o
from main_computer.revision_service.binaries import fingerprint, raw_manifest, sha
from test_native_distribution_bin03a import env, manual, write, elf, git, commit
from test_revision_binary_publication_bin03b import Remote, stage_commit
from main_computer.revision_service.binary_publication import Publication

class Reader:
    def __init__(self, assets): self.assets=assets;self.calls=[]
    def latest(self):return max((tag for tag,name in self.assets if name=='manifest.json'),key=lambda t:int(t.split('-')[1]),default=None)
    def get(self,tag,name,path,maximum):
        self.calls.append((tag,name));data=self.assets[tag,name];assert len(data)<=maximum;Path(path).write_bytes(data)

@pytest.fixture
def mixed(env,monkeypatch):
    root,s,calls=env;manual(s);revision=git(root,'rev-parse','HEAD');assets={};records={};selections={}
    for i in (1,2):
        tag='safe-'+str(i);rows={}
        for n in ('seh','stable-hub'):
            blob=elf(f'{tag}-{n}');evidence=raw_manifest({'original':f'{tag}-{n}','name':n,'entry':o.SERVICE_ENTRIES[n],'source_revision':revision,'blob_sha256':sha(blob),'size':len(blob),'admission':'scoped-native-testing-only','production_promotion':False})
            assets[tag,n+'-linux-x86_64']=blob;assets[tag,n+'-verification.json']=evidence
            rows[n]={'entry':o.SERVICE_ENTRIES[n],'source_revision':revision,'size':len(blob),'blob_sha256':sha(blob),'platform':o.PLATFORM,
                     'evidence_size':len(evidence),'evidence_sha256':sha(evidence),'admission':'scoped-native-testing-only'}
        raw=raw_manifest({'schema':o.SCHEMA,'repository':o.REPOSITORY,'channel':'safe-mode','sequence':i,'tag':tag,'artifacts':rows})
        assets[tag,'manifest.json']=raw;records[tag]=rows;selections[tag]={'origin':'published','tag':tag,'manifest_sha256':sha(raw)}
    reader=Reader(assets);s.policy.remote=reader
    def qualify(root,native,snapshot,inputs,tc,receipt):
        data=json.loads(receipt.read_bytes());binary=root/data['binary']
        if data['name']!=native.name or data['source_revision']!=revision or data['input_sha256']!=snapshot['input_sha256']:
            p.refuse('FIXTURE_ADMISSION_REFUSED','Fixture admission source/name mismatch')
        if fingerprint(binary)!=(data['size'],data['sha256']):p.refuse('FIXTURE_ADMISSION_REFUSED','Fixture binary mismatch')
        e={'name':native.name,'entry':native.entry,'size':data['size'],'blob_sha256':data['sha256'],'admission':'scoped-native-testing-only','production_promotion':False,'admission_receipt_sha256':fingerprint(receipt)[1]}
        if 'peer' in data:e['qualified_peer']=data['peer']
        return revision,binary,e
    # This fixture is an enrolled test adapter, not real SEH admission authority.
    monkeypatch.setattr(p.Preparation,'retained_validators',staticmethod(lambda:{'fixture.retained':qualify}))
    def retained(name,marker='a',peer=None):
        binary=write(root/f'runtime/reports/retained/{name}-{marker}.bin',elf(f'{name}-{marker}'))
        size,digest=fingerprint(binary);data={'schema':'fixture.retained','source_revision':revision,'input_sha256':p.source_snapshot(root)['input_sha256'],'binary':binary.relative_to(root).as_posix(),'name':name,'size':size,'sha256':digest}
        if peer:data['peer']=peer
        receipt=write(binary.with_suffix('.json'),data)
        return {'origin':'retained','receipt':receipt.relative_to(root).as_posix()}
    return root,s,calls,reader,selections,records,retained

@pytest.mark.parametrize('slh,seh',[('retained','published'),('published','retained'),('published','published'),('retained','retained'),('published','build'),('build','published')])
def test_acquisition_matrix(mixed,slh,seh):
    root,s,calls,reader,published,records,retained=mixed
    kinds={'stable-hub':slh,'seh':seh};selected={n:retained(n) if k=='retained' else published['safe-1'] if k=='published' else {'origin':'build'} for n,k in kinds.items()}
    result=s.prepare(no_build='build' not in kinds.values(),selections=selected)
    assert set(calls)=={n for n,k in kinds.items() if k=='build'}
    assert s.verify()['digest']==result['digest']
    before=list(calls);repeat=s.prepare(no_build=True,selections=selected)
    assert repeat['digest']==result['digest'] and repeat['work']['binaries_copied']==0 and before==calls
    for n,k in kinds.items():
        if k=='published':
            raw=(Path(result['directory'])/(n+'-verification.json')).read_bytes()
            assert raw==reader.assets['safe-1',n+'-verification.json']
            assert reader.calls.count(('safe-1',n+'-linux-x86_64'))==1
        else:assert ('safe-1',n+'-linux-x86_64') not in reader.calls
    assert s.policy.status()['active']=='' and s.policy.status()['highest_sequence']==0


def test_distinct_retained_keys_and_old_preparation_identity(mixed):
    root,s,calls,reader,published,records,retained=mixed
    a=s.prepare(no_build=True,selections={'stable-hub':retained('stable-hub','a'),'seh':published['safe-1']})
    b=s.prepare(no_build=True,selections={'stable-hub':retained('stable-hub','b'),'seh':published['safe-1']})
    assert a['manifest']['artifacts']['stable-hub']['build_key']!=b['manifest']['artifacts']['stable-hub']['build_key']
    write(s.repo/'prepared.json',{'schema':p.SCHEMA,'digest':a['digest']});assert s.verify()['digest']==a['digest'] and not calls


def test_invalid_selection_preserves_pointer(mixed):
    root,s,calls,reader,published,records,retained=mixed
    sel={'stable-hub':retained('stable-hub'),'seh':published['safe-1']};first=s.prepare(no_build=True,selections=sel)
    receipt=root/sel['stable-hub']['receipt'];row=json.loads(receipt.read_bytes());row['schema']='untrusted';write(receipt,row)
    with pytest.raises(RevisionError):s.verify()
    with pytest.raises(RevisionError,match='No enrolled validator'):s.prepare(selections=sel)
    assert json.loads((s.repo/'prepared.json').read_bytes())['digest']==first['digest'] and not calls


def test_peer_constraint_and_manifest_pin(mixed):
    root,s,calls,reader,published,records,retained=mixed
    peer={k:records['safe-1']['seh'][k] for k in ('size','blob_sha256')};peer['name']='seh'
    sel={'stable-hub':retained('stable-hub',peer=peer),'seh':published['safe-2']}
    with pytest.raises(RevisionError,match='peer differs'):s.prepare(no_build=True,selections=sel)
    sel['seh']={**published['safe-1'],'manifest_sha256':'0'*64}
    with pytest.raises(RevisionError,match='manifest digest differs'):s.prepare(no_build=True,selections=sel)
    sel['seh']=published['safe-1'];assert s.prepare(no_build=True,selections=sel)['status']=='PREPARED_NOT_PUBLISHED' and not calls


def test_published_source_change_refuses(mixed):
    root,s,calls,reader,published,records,retained=mixed
    write(root/'main_computer/seh/relay.py',b'changed\n');commit(root)
    with pytest.raises(RevisionError,match='service/deployment inputs differ'):
        s.prepare(no_build=True,selections={'seh':published['safe-1'],'stable-hub':retained('stable-hub')})
    assert not calls and not s.repo.exists()


def test_existing_publisher_and_receiver(mixed,tmp_path):
    root,s,calls,reader,published,records,retained=mixed
    git(root,'remote','add','origin',o.SOURCE_REMOTE+'.git')
    prepared=s.prepare(no_build=True,selections={'stable-hub':retained('stable-hub'),'seh':published['safe-1']})
    git(s.repo,'config','user.name','Fixture');git(s.repo,'config','user.email','fixture@example.invalid')
    remote=Remote();pub=Publication(root,policy=s.policy,remote=remote);review=stage_commit(pub,None,sequence=2)
    assert review['plan']['preparation_digest']==prepared['digest']
    assert pub.publish(review['approval'])['status']=='PUBLISHED_SCOPED_TESTING_ONLY'
    receiver=o.OfficialBinaries(tmp_path/'receiver',remote.receiver());assert receiver.pull_latest(automatic=True)['release']['tag']=='safe-2'
    assert not calls


def test_no_build_and_no_provision(mixed,monkeypatch):
    root,s,calls,reader,published,records,retained=mixed
    base=p.certified_toolchain
    def check(root,provision=False):
        assert not provision;return base(root,provision=False)
    monkeypatch.setattr(p,'certified_toolchain',check)
    # Missing local SLH can now be discovered from the latest official release.
    discovered=s.prepare(no_build=True,selections={'seh':published['safe-1']})
    assert discovered['actions']=={'seh':'REUSED_PUBLISHED','stable-hub':'REUSED_PUBLISHED'} and not calls
    assert s.prepare(no_build=True,selections={'stable-hub':retained('stable-hub'),'seh':published['safe-1']})['work']['campaigns_executed']==0


def test_remote_manifest_change_after_preparation_refused(mixed):
    root,s,calls,reader,published,records,retained=mixed
    first=s.prepare(no_build=True,selections={'stable-hub':retained('stable-hub'),'seh':published['safe-1']})
    manifest=json.loads(reader.assets['safe-1','manifest.json']);manifest['artifacts']['stable-hub']['blob_sha256']='0'*64
    reader.assets['safe-1','manifest.json']=raw_manifest(manifest)
    with pytest.raises(RevisionError,match='manifest digest differs'):s.verify()
    assert json.loads((s.repo/'prepared.json').read_bytes())['digest']==first['digest'] and not calls


def test_reuse_ordinary_verified_receipt_for_either_service(env):
    root,s,calls=env;manual(s);first=s.prepare();before=list(calls)
    selections={n:{'origin':'retained','receipt':str(s.cache(next(x for x in p.REGISTRY if x.name==n),row['build_key']))} for n,row in first['manifest']['artifacts'].items()}
    again=s.prepare(no_build=True,selections=selections)
    assert first['digest']==again['digest']==s.verify()['digest'] and before==calls


def test_cli_retry_preserves_selections(mixed,monkeypatch,capsys):
    from tools import native_distribution as cli
    root,s,calls,reader,published,records,retained=mixed
    monkeypatch.setattr(cli,'ROOT',root)
    write(root/'main_computer/seh/relay.py',b'changed\n')
    assert cli.main(['prepare','--no-build','--stable-hub-admission',"runtime/reports/a b's.json",'--seh-release','safe-1','--seh-release-digest',published['safe-1']['manifest_sha256']])==2
    out=capsys.readouterr();r=json.loads(Path(out.out.split('BIN03A REPORT ',1)[1].splitlines()[0]).read_bytes())
    assert "--stable-hub-admission 'runtime/reports/a b''s.json'" in r['retry_command']
    assert "--seh-release 'safe-1'" in r['retry_command'] and published['safe-1']['manifest_sha256'] in r['retry_command']
    assert '--no-build' in r['retry_command'] and not calls


def test_existing_elf07f_adapter_contract(env,monkeypatch):
    from main_computer.revision_service import native_stable_hub_admission as a
    root,s,calls=env;manual(s);snap,targets=p.source_snapshot(root,details=True);tc=p.certified_toolchain(root)
    blob=write(root/'runtime/reports/fixture-elf',elf('retained'));size,digest=fingerprint(blob)
    receipt=write(root/a.RECEIPT,{'schema':'mc.native-distribution.retained-stable-hub-admission.v1','status':a.STATUS,'source_revision':snap['source_revision'],
        'executable':{'path':blob.relative_to(root).as_posix(),'bytes':size,'sha256':digest},'source_correspondence':'BYTE_IDENTICAL',
        'lineage':{'f_acceptance':{'sha256':'a'*64,'gates':['fixture']}},'remaining':['fixture limitation']})
    saved=json.loads(receipt.read_bytes());monkeypatch.setattr(a,'evaluate',lambda *args:saved)
    slh=next(x for x in p.REGISTRY if x.name=='stable-hub')
    hit=s.selected_artifact(slh,p.target_snapshot(snap,targets['stable-hub']),targets['stable-hub'],tc,{'origin':'retained','receipt':str(receipt)},global_snapshot=snap)
    assert hit[2]['qualified_peer']=={'name':'seh','size':a.audit.SEH[0],'blob_sha256':a.audit.SEH[1]}
    assert hit[2]['admission_receipt_sha256']==fingerprint(receipt)[1] and hit[1]==blob
    seh=next(x for x in p.REGISTRY if x.name=='seh')
    with pytest.raises(RevisionError,match='cannot admit another service'):
        s.selected_artifact(seh,p.target_snapshot(snap,targets['seh']),targets['seh'],tc,{'origin':'retained','receipt':str(receipt)},global_snapshot=snap)
    assert not calls
