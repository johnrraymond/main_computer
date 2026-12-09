from pathlib import Path
from contextlib import nullcontext
from types import SimpleNamespace
import json
import pytest
from main_computer import gofer_service as g
from tools import mcel_email_gofer_migrate as t

ROOT=Path(__file__).resolve().parents[1]
OLD='sha256:'+'a'*64
NEW='sha256:'+'b'*64


def test_identity_hook_exact_and_rejects_duplicate(tmp_path):
    d=tmp_path/'internal/mail/jmap'; d.mkdir(parents=True)
    p=d/'submission.go';p.write_text('func (c *Client) GetIdentities() {\n\treturn &result, nil\n}\n\n// MatchIdentity picks\n')
    t.patch_atomic_identity(tmp_path,ROOT)
    assert 'mcRepairAtomicIdentity(session, accountID, &result)' in p.read_text()
    assert (d/'mc_atomic_identity.go').read_bytes()==(ROOT/'docker/gofer-atomic/atomic_identity.go').read_bytes()
    assert (d/'mc_atomic_identity_test.go').exists()
    with pytest.raises(g.GoferError,match='CONTRACT_CHANGED'): t.patch_atomic_identity(tmp_path,ROOT)

@pytest.mark.parametrize('mode',['unapproved','approved','wrong-version','wrong-store'])
def test_post_cutover_upgrade(tmp_path,monkeypatch,mode):
    calls=[];path=tmp_path/'service.json';rec={'installation':'x','image':OLD,'port':18090};path.write_text(json.dumps(rec));(tmp_path/'atomic-cutover.json').write_text('{}')
    monkeypatch.setattr(g,'state',lambda root:(path,json.loads(path.read_text())))
    monkeypatch.setattr(g,'_lifecycle_lock',lambda root:nullcontext())
    monkeypatch.setattr(g,'inspect',lambda r:{'Config':{'Env':[]}})
    monkeypatch.setattr(t,'previous_image_labels',lambda *a:{'com.main-computer.gofer.base':g.IMAGE})
    monkeypatch.setattr(t,'require_local_image',lambda r:None)
    monkeypatch.setattr(t,'require_blob_image',lambda r:None)
    monkeypatch.setattr(t,'inspect_image',lambda *a,**k:{'Config':{'Labels':{t.ATOMIC_RECEIVE_LABEL:t.ATOMIC_RECEIVE_VERSION,t.ATOMIC_SEND_LABEL:t.ATOMIC_SEND_VERSION,t.ATOMIC_UPLOAD_LABEL:t.ATOMIC_UPLOAD_VERSION,t.ATOMIC_IDENTITY_LABEL:'wrong' if mode=='wrong-version' else t.ATOMIC_IDENTITY_VERSION}}})
    def verify(root,record,path):
        calls.append(('verify',record['image']))
        if mode=='wrong-store':raise g.GoferError('GOFER_ATOMIC_UPGRADE_LOCAL_PERSISTENCE_UNVERIFIED')
    monkeypatch.setattr(t,'verify_cutover_store',verify)
    monkeypatch.setattr(g,'_recover_published_endpoint',lambda rec:'HEALTHY')
    monkeypatch.setattr(t,'pinned_base_image',lambda:None)
    monkeypatch.setattr(t,'retain_image',lambda *a:calls.append(('retain',a[1])))
    monkeypatch.setattr(g,'_stop',lambda root:calls.append('stop'))
    monkeypatch.setattr(g,'_start',lambda root:calls.append('start'))
    monkeypatch.setattr(t,'_replace_private',lambda p,b:p.write_bytes(b))
    def docker(*a,**k):
        calls.append(a);return None if a[1]=='inspect' else ''
    monkeypatch.setattr(g,'docker',docker)
    if mode!='approved':
        with pytest.raises(g.GoferError):t.activate(tmp_path,NEW,authorize_post_cutover=mode!='unapproved')
        assert 'stop' not in calls and json.loads(path.read_text())['image']==OLD
    else:
        t.activate(tmp_path,NEW,authorize_post_cutover=True)
        assert calls.index(('verify',OLD))<calls.index(('retain',OLD))<calls.index('stop')<calls.index('start')<calls.index(('verify',NEW))
        assert (tmp_path/'atomic-cutover.json').read_text()=='{}'
        assert json.loads(path.read_text())['image']==NEW

@pytest.mark.parametrize('mode',['valid','bad-address','missing-original','no-sample'])
def test_local_store_witness(tmp_path,monkeypatch,mode):
    monkeypatch.setattr(g,'local_store_mode',lambda root:True)
    monkeypatch.setattr(t.migration,'journal_path',lambda root:root/'journal.json')
    monkeypatch.setattr(t.migration,'load',lambda p:{'accounts':{'mailbox1':{'phase':'verified','account':'1','sample_hashes':{'all':[] if mode=='no-sample' else ['hash']}}}})
    monkeypatch.setattr(g,'authenticated',lambda *a:SimpleNamespace(sending_accounts=lambda:{'1':{'email':'wrong@atomicmail.ai' if mode=='bad-address' else 'mailbox1@atomicmail.ai'}}))
    monkeypatch.setattr(t.migration,'local_sample',lambda *a,**k:mode!='missing-original' and k['hashed'])
    if mode=='valid':t.verify_cutover_store(tmp_path,{},tmp_path/'service.json')
    else:
        with pytest.raises(g.GoferError):t.verify_cutover_store(tmp_path,{},tmp_path/'service.json')
