import pytest
from main_computer import gofer_service as g
from tools import mcel_email_gofer_migrate as m

class Fake:
    def __init__(self, remote=200, download=204, after=200, contract=True):
        self.remote=remote; self.download=download; self.after=after; self.contract=contract; self.calls=[]
    def page(self,path): assert path=='/'
    def call(self,path,method,**kw):
        self.calls.append((path,method))
        local=path.endswith('download=0')
        code=(404 if len(self.calls)==1 else self.after) if local else (self.download if method=='POST' else self.remote)
        headers={'Content-Type':'message/rfc822' if code==200 and method=='GET' else 'text/html'}
        if local and self.contract: headers['X-MC-Gofer-Local-Source']='2'
        return code,headers,b'PRIVATE MESSAGE SECRET'

def test_full_download_verified(capsys):
    c=Fake()
    assert m.probe_body(c,'42')=='LOCAL_ORIGINAL_VERIFIED'
    assert c.calls==[('/api/messages/42/source?download=0','GET'),('/api/messages/42/source?download=1','GET'),('/api/messages/42/download-full','POST'),('/api/messages/42/source?download=0','GET')]
    assert 'PRIVATE MESSAGE SECRET' not in capsys.readouterr().out

def test_remote_success_not_storage_proof():
    assert m.probe_body(Fake(after=404),'42')=='REMOTE_READ_OK_LOCAL_CACHE_UNVERIFIED'

def test_204_not_storage_proof():
    assert m.probe_body(Fake(remote=503,after=404),'42')=='DOWNLOAD_ACCEPTED_ORIGINAL_UNVERIFIED'

def test_legacy_refused_before_remote():
    c=Fake(contract=False)
    with pytest.raises(g.GoferError,match='CONTRACT_UNVERIFIED'): m.probe_body(c,'42')
    assert len(c.calls)==1
