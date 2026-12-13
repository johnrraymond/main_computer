"""SID02: no incompatible reuse, no fabricated SLH admission."""
import contextlib
import io
import json
from pathlib import Path
import pytest
from main_computer.revision_service import native_preparation as p, official_binaries as o, binary_publication as b
from main_computer.revision_service import RevisionError
from test_native_distribution_bin03a import env, manual


def metadata(monkeypatch, row):
    @contextlib.contextmanager
    def open_(self,url):
        yield io.BytesIO(json.dumps(row).encode())
    monkeypatch.setattr(o.GitHubReleases,'open',open_)


def test_historical_release_is_not_reuse_candidate(env,monkeypatch):
    root,s,calls=env
    monkeypatch.setattr(p,'UNIMPLEMENTED',('slh',))
    def incompatible(self):
        o.fail('OFFICIAL_RELEASE_INCOMPATIBLE','safe-2 lacks current service assets; no automatic reuse.',409)
    monkeypatch.setattr(o.GitHubReleases,'latest_for_preparation',incompatible)
    row=s.inventory()
    assert row['status']=='INVENTORIED' and row['planned_campaigns']==['seh','stable-hub']
    assert set(row['planned_compiler_attempts'])==set(o.SERVICE_ENTRIES)
    assert row['qualification_pending']==['slh']
    assert row['artifacts']['slh']['entry']=='main_computer/slh/organization_service.py'
    assert row['artifacts']['slh']['state']=='NATIVE_TARGET_NOT_IMPLEMENTED'
    assert all('safe-2' in row['artifacts'][n]['discovery_notes'][0] for n in ('seh','stable-hub'))
    assert not calls and not s.repo.exists()


def test_remote_metadata_classification(monkeypatch):
    remote=o.GitHubReleases()
    row={'tag_name':'safe-2','draft':False,'prerelease':False,'assets':[{'name':'slh-linux-x86_64','state':'uploaded'},{'name':'seh-linux-x86_64','state':'uploaded'},{'name':'manifest.json','state':'uploaded'}]}
    metadata(monkeypatch,row)
    with pytest.raises(RevisionError) as err:remote.latest_for_preparation()
    assert err.value.code=='OFFICIAL_RELEASE_INCOMPATIBLE'
    with pytest.raises(RevisionError) as err:remote.latest()
    assert err.value.code=='OFFICIAL_RELEASE_INVALID'
    row['draft']=True;metadata(monkeypatch,row)
    with pytest.raises(RevisionError) as err:remote.latest_for_preparation()
    assert err.value.code=='OFFICIAL_RELEASE_INVALID'


def test_prepare_and_publication_require_real_slh(env,monkeypatch):
    root,s,calls=env;manual(s)
    # Produce a valid pair using only the isolated old fixture mechanics.
    pair=s.prepare();assert pair['status']=='PREPARED_NOT_PUBLISHED'
    monkeypatch.setattr(p,'UNIMPLEMENTED',('slh',));monkeypatch.setattr(o,'UNIMPLEMENTED',('slh',))
    attempts=[]
    def slh():
        attempts.append('slh')
        return {'status':'COMPILER_BLOCKED','detail':'unsupported initializer','report':'fixture-report'}
    monkeypatch.setattr(s,'compile_slh',slh)
    with pytest.raises(RevisionError,match='missing qualified native targets'):s.prepare(no_build=True)
    assert not attempts
    with pytest.raises(RevisionError,match='unsupported initializer'):s.prepare()
    assert attempts==['slh']
    with pytest.raises(RevisionError,match='qualified native targets'):s.verify()
    pub=b.Publication(root,policy=s.policy) if hasattr(b,'Publication') else b.Publisher(root,policy=s.policy)
    with pytest.raises(RevisionError) as err:pub.stage(3)
    assert err.value.code=='BINARY_PUBLICATION_NATIVE_TARGET_REQUIRED'
    assert not pub.pointer.exists()


def test_compile_all_attempts_three_without_staging(env,monkeypatch):
    root,s,calls=env;manual(s)
    monkeypatch.setattr(s,'compile_slh',lambda:{'entry':o.SERVICE_ENTRIES['slh'],'status':'COMPILER_BLOCKED','detail':'fixture blocker'})
    row=s.compile('all')
    assert row['status']=='BLOCKED' and not row['ok']
    assert set(row['artifacts'])==set(o.SERVICE_ENTRIES)
    assert calls==['seh','stable-hub'] and not s.repo.exists()
    assert s.compile('seh')['ok'] and calls==['seh','stable-hub']


def test_actual_slh_entry_passed_to_current_compiler(env,monkeypatch):
    from tools.python3_to_bend2 import b03d_compile
    root,s,calls=env;manual(s);seen=[]
    def real_entry(root_,folder,**opts):
        seen.append((root_,opts));return {'status':'REJECTED','actual_entry':{'diagnostic':'fixture linker failure'}}
    monkeypatch.setattr(b03d_compile,'run',real_entry)
    result=s.compile('slh')
    assert seen==[(root,{'source_only':True,'service_name':'slh'})]
    assert result['artifacts']['slh']['detail']=='fixture linker failure' and not calls


def test_b03d_uses_real_local_entry(tmp_path,monkeypatch):
    from types import SimpleNamespace
    from tools.python3_to_bend2 import b03d_compile as c
    entry=o.SERVICE_ENTRIES['slh'];path=tmp_path/entry
    path.parent.mkdir(parents=True);path.write_text('pass\n')
    monkeypatch.setattr(c,'discover',lambda root:[SimpleNamespace(name='slh',modules=(entry,),required=(),missing=(),external=())])
    seen=[]
    def attempt(root,rel,folder,**opts):
        seen.append((rel,opts));return {'status':'REJECTED','diagnostic':'fixture compiler blocker'}
    monkeypatch.setattr(c,'project_attempt',attempt)
    report=c.run(tmp_path,tmp_path/'report',service_name='slh',heartbeat=1)
    assert report['entry']==entry and report['status']=='REJECTED'
    assert seen[0][0]==entry and seen[0][1]['service_entry'] is True
    assert seen[0][1]['without_temporal'] is False
