from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pytest
import publish_affine as P


def fixture_payload(tmp,monkeypatch):
    for n in P.FILES:(tmp/n).write_bytes(n.encode())
    monkeypatch.setattr(P,'MODEL_SHA',P.sha(tmp/'model.npz'));monkeypatch.setattr(P,'ORIGINAL_SHA',P.sha(tmp/'source-candidate.npz'))
    P.write(tmp/'SHA256_MANIFEST.json',{'files':{n:P.sha(tmp/n) for n in P.FILES}})
    return tmp

class FakeHub:
    def __init__(self,folder,private=False,conflict=False):self.folder=folder;self.files={'.gitattributes'};self.private=private;self.commit='initial';self.tag=None;self.uploads=0;self.conflict=conflict
    def create_repo(self,repo,**kwargs):assert repo==P.REPO and 'CLEF' not in repo
    def model_info(self,repo,revision=None):return SimpleNamespace(sha=self.tag if revision==P.TAG else self.commit,private=self.private)
    def list_repo_files(self,repo,**kwargs):return list(self.files)
    def upload_folder(self,**kwargs):
        assert kwargs['repo_id']==P.REPO and kwargs['parent_commit']=='initial';self.uploads+=1;self.files.update(kwargs['allow_patterns']);self.commit='release';return SimpleNamespace(oid=self.commit)
    def download(self,repo,name,**kwargs):assert repo==P.REPO;return self.folder/name
    def create_tag(self,repo,tag,revision,**kwargs):assert repo==P.REPO and tag==P.TAG;self.tag='other' if self.conflict else revision

def test_publication_reuses_exact_release_and_never_touches_champion(tmp_path,monkeypatch):
    folder=fixture_payload(tmp_path,monkeypatch);hub=FakeHub(folder)
    r=P.publish(folder,hub,hub.download);assert r['remote_verified'] and hub.uploads==1 and r['commit']=='release'
    P.publish(folder,hub,hub.download);assert hub.uploads==1


def test_different_existing_model_is_not_overwritten(tmp_path,monkeypatch):
    folder=fixture_payload(tmp_path,monkeypatch);hub=FakeHub(folder);hub.files.add('unrelated-model.npz')
    with pytest.raises(ValueError,match='REMOTE_FILE_SET'):P.publish(folder,hub,hub.download)
    assert hub.uploads==0


def test_conflicting_tag_and_private_repo_fail(tmp_path,monkeypatch):
    folder=fixture_payload(tmp_path,monkeypatch);hub=FakeHub(folder,private=True)
    with pytest.raises(ValueError,match='DESTINATION_NOT_PUBLIC'):P.publish(folder,hub,hub.download)
    assert hub.uploads==0
    hub=FakeHub(folder,conflict=True)
    with pytest.raises(ValueError,match='IMMUTABLE_TAG_CONFLICT'):P.publish(folder,hub,hub.download)


def test_mutated_model_refused(tmp_path,monkeypatch):
    folder=fixture_payload(tmp_path,monkeypatch);(folder/'model.npz').write_bytes(b'changed');hub=FakeHub(folder)
    with pytest.raises(ValueError,match='ARTIFACT_HASH'):P.publish(folder,hub,hub.download)
    assert hub.uploads==0


def test_independent_he_audit(tmp_path,monkeypatch):
    model=tmp_path/'model.npz';rng=np.random.default_rng(2);w=rng.normal(size=(3,2048));b=np.array([1.,2.,3.]);np.savez(model,weights=w,bias=b);monkeypatch.setattr(P,'MODEL_SHA',P.sha(model))
    count=0
    for i in range(28):
        n=83 if i<26 else 82;x=rng.normal(size=(n,2048));arms=np.arange(n)%3;f=tmp_path/f'{i:06}.npz';np.savez(f,x=x,arms=arms);y=np.sum(x*w[arms],axis=1)+b[arms];P.write(tmp_path/f'{i:06}.json',dict(status='PASS',sequence=i,input_sha256=P.sha(f),model_sha256=P.MODEL_SHA,values=y.tolist()));count+=n
    assert count==2322 and P.audit_requests(tmp_path,model)['max_abs_error']==0
    p=tmp_path/'000027.json';r=P.read(p);r['values'][0]+=1;P.write(p,r)
    with pytest.raises(ValueError,match='HE_RELEASE_DIFFERENTIAL'):P.audit_requests(tmp_path,model)
