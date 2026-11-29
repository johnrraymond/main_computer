from pathlib import Path
import json
import pytest
from main_computer import gofer_service as g
from tools import mcel_email_gofer_migrate as t

ROOT=Path(__file__).resolve().parents[1]
SIG='func (c *Client) DownloadBlob(ctx context.Context, session *Session, accountID, blobID, name, contentType string) (io.ReadCloser, error) {'

def test_exact_hook_and_native_build_test(tmp_path):
    p=tmp_path/'internal/mail/jmap'; p.mkdir(parents=True)
    b=p/'blob.go'; b.write_text(SIG+'\n return nil,nil\n}')
    d=tmp_path/'Dockerfile'; d.write_text('FROM golang AS build\nCOPY . .\nRUN go build .\n')
    t.patch_atomic_blob(tmp_path,ROOT)
    assert b.read_text().count('mcDownloadAtomicBlob')==1
    assert b.read_text().index('mcDownloadAtomicBlob')<b.read_text().index('return nil,nil')
    assert (p/'mc_atomic_blob.go').read_bytes()==(ROOT/'docker/gofer-atomic/atomic_blob.go').read_bytes()
    assert (p/'mc_atomic_blob_test.go').exists()
    assert 'go test ./internal/mail/jmap' in d.read_text()
    with pytest.raises(g.GoferError,match='CONTRACT_CHANGED'): t.patch_atomic_blob(tmp_path,ROOT)

@pytest.mark.parametrize('label',[None,'0','1'])
def test_migration_requires_blob_version(monkeypatch,label):
    labels={'com.main-computer.gofer.base':g.IMAGE,t.LOCAL_SOURCE_LABEL:t.LOCAL_SOURCE_VERSION}
    if label is not None: labels[t.ATOMIC_BLOB_LABEL]=label
    monkeypatch.setattr(g,'docker',lambda *a,**k:json.dumps([{'Config':{'Labels':labels}}]))
    rec={'image':'sha256:'+'a'*64}
    if label=='1': t.require_blob_image(rec)
    else:
        with pytest.raises(g.GoferError,match='BLOB_IMAGE_UPGRADE_REQUIRED'): t.require_blob_image(rec)
