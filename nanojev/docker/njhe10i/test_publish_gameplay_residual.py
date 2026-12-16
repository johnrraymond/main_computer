from types import SimpleNamespace
import numpy as np
import pytest
import publish_gameplay_residual as R


def model(path,delta=None):
    w=np.arange(6144,dtype=float).reshape(3,2048)/4096
    if delta is not None:w+=delta[None,:]
    np.savez(path,weights=w,bias=np.zeros(3),u=np.zeros((0,2048)),q=np.zeros(0),powers=np.zeros(0))


def test_fusion(tmp_path):
    b,t,d=[tmp_path/n for n in ('base.npz','trained.npz','residual.npz')];delta=np.full(2048,.25);model(b);model(t,delta);np.savez(d,delta=delta)
    R.verify_fusion(b,t,d);model(t,delta*2)
    with pytest.raises(ValueError,match='RESIDUAL_FUSION'):R.verify_fusion(b,t,d)


def test_live_receipt_audit(tmp_path):
    m=tmp_path/'model.npz';model(m);h=R.sha(m);ready={'model_sha256':h,'status':'READY'};R.write(tmp_path/'ready.json',ready)
    x=np.ones((3,2048));arms=np.arange(3);p=tmp_path/'000000.npz';np.savez(p,x=x,arms=arms);y=np.sum(x*R.arrays(m)['weights'][arms],axis=1);r=dict(status='PASS',sequence=0,input_sha256=R.sha(p),model_sha256=h,values=y.tolist());R.write(tmp_path/'000000.json',r)
    w=dict(encryptedDuringGame=True,clearFallbacks=0,physicalBackboneForwards=0,modelCalls=3,he=dict(setup=ready,batches=1,readouts=3,raw_sign_changes=0,outside_prior_numerical_tolerance=0))
    assert R.audit_he(tmp_path,m,w)['readouts']==3
    r['values'][0]+=1;R.write(tmp_path/'000000.json',r)
    with pytest.raises(ValueError,match='HE_DIFFERENTIAL'):R.audit_he(tmp_path,m,w)


def payload(tmp_path,monkeypatch):
    for k in R.FILES:(tmp_path/k).write_bytes(k.encode())
    for k,n in [('MODEL_SHA','model.npz'),('RESIDUAL_SHA','residual.npz'),('PACK_SHA','residual-manifest.json')]:monkeypatch.setattr(R,k,R.sha(tmp_path/n))
    for k,n in [('MODEL_SHA','base-model.npz'),('ORIGINAL_SHA','source-candidate.npz')]:monkeypatch.setattr(R.P,k,R.sha(tmp_path/n))
    R.write(tmp_path/'SHA256_MANIFEST.json',{'files':{k:R.sha(tmp_path/k) for k in R.FILES}})
    return tmp_path

class Hub:
    def __init__(self,p):self.p=p;self.files={'.gitattributes'};self.commit='initial';self.tag=None;self.uploads=0
    def create_repo(self,repo,**kw):assert repo==R.REPO and repo!=R.P.REPO and kw['private'] is False
    def model_info(self,repo,revision=None):return SimpleNamespace(sha=self.tag if revision==R.TAG else self.commit,private=False)
    def list_repo_files(self,*a,**kw):return list(self.files)
    def upload_folder(self,**kw):assert kw['repo_id']==R.REPO and kw['parent_commit']=='initial';self.files.update(kw['allow_patterns']);self.commit='release';self.uploads+=1;return SimpleNamespace(oid=self.commit)
    def create_tag(self,repo,tag,revision,**kw):assert tag==R.TAG;self.tag=revision
    def download(self,repo,name,**kw):assert repo==R.REPO;return self.p/name


def test_publish_immutable(tmp_path,monkeypatch):
    p=payload(tmp_path,monkeypatch);h=Hub(p);assert R.publish(p,h,h.download)['remote_verified'];R.publish(p,h,h.download);assert h.uploads==1
    h.files.add('unrelated');
    with pytest.raises(ValueError,match='REMOTE_FILE_SET'):R.publish(p,h,h.download)
    assert h.uploads==1


def test_refuse_mutated_pack(tmp_path,monkeypatch):
    p=payload(tmp_path,monkeypatch);(p/'residual.npz').write_bytes(b'bad');h=Hub(p)
    with pytest.raises(ValueError,match='ARTIFACT_HASH'):R.publish(p,h,h.download)
    assert h.uploads==0
