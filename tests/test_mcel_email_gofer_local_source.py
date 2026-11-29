"""No live Docker or provider credentials are required for these tests."""
import json
import time
from email.message import EmailMessage
import pytest
from main_computer import gofer_service as g, mcel_email_gofer_atomic as m
from tools import mcel_email_gofer_migrate as tool


def test_source_patch_fail_closed_and_preserve_ownership(tmp_path):
    d=tmp_path/'internal/handler'; d.mkdir(parents=True)
    h=d/'handler.go'; r=d/'message_source.go'
    h.write_text('func (h *Handler) fetchRawMessage(ctx context.Context, msgID int64) ([]byte, error) {\n\tif bodyData == nil {\n\t\tinfo, err := h.db.GetMessageFetchInfoInternal(ctx, msgID)\n\t}\n}')
    r.write_text('msgID, _, err := h.getMessageInfo(ctx, r.PathValue("id"))\nif err != nil { return 0, nil, false }\ndata, err := h.fetchRawMessage(ctx, msgID)\n'+
                 'data, err := h.userIMAP.ReadRawMessageForExport(r.Context(), h.userID(r.Context()), id, true)')
    tool.patch_local_source(tmp_path)
    assert h.read_text().index('if len(mcLocalOnly)') < h.read_text().index('GetMessageFetchInfoInternal')
    text=r.read_text()
    assert text.index('getMessageInfo') < text.index('X-MC-Gofer-Local-Source')
    assert 'id, !mcLocalOnly)' in text and 'http.NotFound' in text
    with pytest.raises(g.GoferError,match='CONTRACT_CHANGED'): tool.patch_local_source(tmp_path)


def test_legacy_source_does_not_certify_cache():
    c=g.Client({'installation':'a'*20,'port':18090})
    c.call=lambda *a,**k: (200,{'Content-Type':'message/rfc822'},b'Message-ID: <x@test>\r\n\r\nhello')
    with pytest.raises(g.GoferError,match='LOCAL_SOURCE_CONTRACT_UNVERIFIED'):
        c.message('1',local_only=True)
    assert c.message('1')['Message-ID']=='<x@test>'
    c.call=lambda *a,**k:(404,{'X-MC-Gofer-Local-Source':'2'},b'')
    with pytest.raises(g.GoferError,match='MESSAGE_UNAVAILABLE'): c.message('1',local_only=True)


def test_old_image_refuses_new_migration(monkeypatch):
    monkeypatch.setattr(g,'docker',lambda *a,**k: json.dumps([{'Config':{'Labels':{'com.main-computer.gofer.base':g.IMAGE}}}]))
    with pytest.raises(g.GoferError,match='IMAGE_UPGRADE_REQUIRED'):
        tool.require_local_image({'image':'sha256:'+'a'*64})


class Client:
    def __init__(self): self.saved=set();self.calls=[]
    def ids(self,folder,q,account):
        rows=[{'id':'1','account':'a'}]+([{'id':'2','account':'a'}] if folder=='all' else [])
        return rows,len(rows),False
    def message(self,id,*,local_only):
        assert local_only
        if id not in self.saved: raise g.GoferError('GOFER_MESSAGE_UNAVAILABLE')
        msg=EmailMessage();msg['Message-ID']=f'<{id}@test>';return msg
    def page(self,path): assert path=='/'
    def call(self,path,method,**kwargs):
        assert method=='POST' and path.endswith('/prefetch-body') and kwargs['form']=={}
        self.calls.append(path); self.saved.add(path.split('/')[3]);return 204,{},b''


def test_prefetch_hydrates_gofer_not_export_and_deduplicates():
    c=Client();attempts={}; deadline=time.monotonic()+20
    samples={'all':['1@test','2@test'],'inbox':['1@test']}
    stats,codes=m.prefetch_missing(c,'a',samples,attempts,deadline)
    assert stats['all']['local_originals']==0 and stats['all']['local_rows']==2
    assert codes=={'http_204':2} and len(c.calls)==2
    stats,codes=m.prefetch_missing(c,'a',samples,attempts,deadline)
    assert stats['all']['matched']==2 and stats['inbox']['matched']==1
    assert not codes and len(c.calls)==2
    assert m.local_sample(c,'a','all',samples['all'])


def test_prefetch_never_uses_other_account():
    c=Client()
    with pytest.raises(g.GoferError,match='LOCAL_ACCOUNT_MISMATCH'):
        m.prefetch_missing(c,'b',{'all':['1@test']},{},time.monotonic()+10)
    assert not c.calls


def test_prefetch_rejects_old_contract():
    c=Client()
    def old(*a,**kw): raise g.GoferError('GOFER_LOCAL_SOURCE_CONTRACT_UNVERIFIED')
    c.message=old
    with pytest.raises(g.GoferError,match='CONTRACT_UNVERIFIED'):
        m.prefetch_missing(c,'a',{'all':['1@test']},{},time.monotonic()+10)
    assert not c.calls


def test_logs_are_aggregates_only(monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setattr(m.subprocess,'run',lambda *a,**k:SimpleNamespace(returncode=0,stdout='jmap sync account x@example.test failed: HTTP 401 secret\nJMAP error: invalidArguments\n',stderr=''))
    result=m.report_sync_signals({'installation':'a'*20})
    assert result=={'authentication':1,'sync_error':2,'protocol':1}
