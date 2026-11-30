from pathlib import Path
import pytest
from main_computer import gofer_service as g
from tools import mcel_email_gofer_migrate as t

ROOT=Path(__file__).resolve().parents[1]
SIG='func (c *Client) UploadBlob(ctx context.Context, session *Session, accountID, contentType string, data []byte) (string, error) {'

def test_upload_hook_exact_and_idempotence_guard(tmp_path):
    d=tmp_path/'internal/mail/jmap'; d.mkdir(parents=True)
    p=d/'submission.go'; p.write_text(SIG+'\n if session==nil { return "",nil }\n}')
    t.patch_atomic_upload(tmp_path,ROOT)
    text=p.read_text()
    assert text.count('mcUploadAtomicBlob')==1
    assert text.index('mcUploadAtomicBlob')<text.index('if session==nil')
    for name in ('atomic_upload.go','atomic_upload_test.go'):
        assert (d/('mc_'+name)).read_bytes()==(ROOT/'docker/gofer-atomic'/name).read_bytes()
    with pytest.raises(g.GoferError,match='CONTRACT_CHANGED'): t.patch_atomic_upload(tmp_path,ROOT)

@pytest.mark.parametrize('present',[False,True])
def test_install_requires_upload_label(tmp_path,monkeypatch,present,capsys):
    labels={t.ATOMIC_RECEIVE_LABEL:t.ATOMIC_RECEIVE_VERSION,t.ATOMIC_SEND_LABEL:t.ATOMIC_SEND_VERSION,'com.main-computer.gofer.base':g.IMAGE,t.ATOMIC_BLOB_LABEL:t.ATOMIC_BLOB_VERSION,t.ATOMIC_IDENTITY_LABEL:t.ATOMIC_IDENTITY_VERSION}
    if present: labels[t.ATOMIC_UPLOAD_LABEL]=t.ATOMIC_UPLOAD_VERSION
    monkeypatch.setattr(g,'installation',lambda root:'fixture')
    monkeypatch.setattr(t,'inspect_image',lambda *a,**k:{'Id':'sha256:'+'b'*64,'Config':{'Labels':labels}})
    calls=[]
    monkeypatch.setattr(t,'activate',lambda *a,**k:calls.append(a))
    rc=t.main(['install','--root',str(tmp_path),'--authorize-gofer-replacement','--authorize-post-cutover-upgrade'])
    assert rc==(0 if present else 2)
    assert bool(calls)==present
    if not present: assert 'GOFER_ATOMIC_UPLOAD_IMAGE_UPGRADE_REQUIRED' in capsys.readouterr().out
