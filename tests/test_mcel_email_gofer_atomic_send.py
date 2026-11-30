from pathlib import Path
from types import SimpleNamespace
import pytest
from main_computer import gofer_service as g
from tools import mcel_email_gofer_migrate as t, mcel_email_gofer_functional as f
ROOT=Path(__file__).resolve().parents[1]

def test_hook(tmp_path):
 d=tmp_path/'internal/mail';(d/'jmap').mkdir(parents=True)
 p=d/'jmap_send.go';p.write_text('\tif !since.IsZero() {\n\t\tstate, emailID, err := jmapSendOutcome(')
 t.patch_atomic_send(tmp_path,ROOT)
 text=p.read_text();assert text.index('SendAtomicStructured')<text.index('jmapSendOutcome(')
 assert 'if !since.IsZero() { return "", errors.New(' in text
 assert (d/'jmap/mc_atomic_send.go').exists()
 with pytest.raises(g.GoferError,match='CONTRACT_CHANGED'):t.patch_atomic_send(tmp_path,ROOT)

@pytest.mark.parametrize('present',[False,True])
def test_image_gate(tmp_path,monkeypatch,present):
 labels={t.ATOMIC_RECEIVE_LABEL:t.ATOMIC_RECEIVE_VERSION,t.ATOMIC_UPLOAD_LABEL:t.ATOMIC_UPLOAD_VERSION,t.ATOMIC_IDENTITY_LABEL:t.ATOMIC_IDENTITY_VERSION,t.ATOMIC_BLOB_LABEL:t.ATOMIC_BLOB_VERSION,'com.main-computer.gofer.base':g.IMAGE}
 if present:labels[t.ATOMIC_SEND_LABEL]=t.ATOMIC_SEND_VERSION
 monkeypatch.setattr(g,'installation',lambda root:'fixture');monkeypatch.setattr(t,'inspect_image',lambda *a,**k:{'Id':'sha256:'+'b'*64,'Config':{'Labels':labels}})
 calls=[];monkeypatch.setattr(t,'activate',lambda *a,**k:calls.append(a))
 assert t.main(['install','--root',str(tmp_path),'--authorize-gofer-replacement','--authorize-post-cutover-upgrade'])==(0 if present else 2)
 assert bool(calls)==present

def test_observer_ignores_historical_failure_and_labels_new_candidate(tmp_path):
 r=f.Results(tmp_path,'core');rows=[{'id':'old','account_id':'a','status':'failed','last_error':'Email/import'}];c=SimpleNamespace(obj=lambda path:rows)
 base=f.outgoing_snapshot(c,'a');obs=f.outgoing_observer(r,'forward',c,'a','new subject',base);obs()
 rows.append({'id':'new','account_id':'a','status':'failed','last_error':'Email/set forbidden'})
 with pytest.raises(f.Blocked,match='OUTGOING_CANDIDATE_FAILED'):obs()
 assert r.data['outgoing_observations']['forward']['jobs'][0]['error_categories']==['CREATE']
 assert r.data['outgoing_observations']['forward']['scope']=='new-account-job-candidates'

def test_old_structured_send_image_refused(tmp_path,monkeypatch):
 labels={t.ATOMIC_UPLOAD_LABEL:t.ATOMIC_UPLOAD_VERSION,t.ATOMIC_IDENTITY_LABEL:t.ATOMIC_IDENTITY_VERSION,t.ATOMIC_BLOB_LABEL:t.ATOMIC_BLOB_VERSION,t.ATOMIC_RECEIVE_LABEL:t.ATOMIC_RECEIVE_VERSION,'com.main-computer.gofer.base':g.IMAGE,t.ATOMIC_SEND_LABEL:'1'}
 monkeypatch.setattr(g,'installation',lambda root:'fixture');monkeypatch.setattr(t,'inspect_image',lambda *a,**k:{'Id':'sha256:'+'b'*64,'Config':{'Labels':labels}})
 calls=[];monkeypatch.setattr(t,'activate',lambda *a,**k:calls.append(a))
 assert t.ATOMIC_SEND_VERSION=='2'
 assert t.main(['install','--root',str(tmp_path),'--authorize-gofer-replacement','--authorize-post-cutover-upgrade'])==2
 assert not calls
