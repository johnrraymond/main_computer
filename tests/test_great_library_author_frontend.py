from email.message import Message
from types import SimpleNamespace
import pytest
from tools import great_library_author_frontend as harness


class Response:
    status=200
    headers=Message()
    headers['Content-Type']='text/html'
    def __enter__(self): return self
    def __exit__(self,*args): pass
    def read(self,*args): return b'<div id="root"></div>'


def test_readiness_browser_navigation_and_separate_probe(monkeypatch,tmp_path):
    log=tmp_path/'author.log';log.write_text('Compiled successfully')
    seen=[]
    def get(req,timeout):
        assert req.get_header('Accept').startswith('text/html')
        assert req.full_url=='http://127.0.0.1:9999/'
        seen.append('navigation');return Response()
    monkeypatch.setattr(harness.smoke.HTTP,'open',get)
    harness.wait_site(SimpleNamespace(poll=lambda:None),log,'http://127.0.0.1:9999','/',lambda:seen.append('scope'),1)
    assert seen==['navigation','scope']


def test_readiness_compile_failure_and_exit(tmp_path):
    log=tmp_path/'author.log';log.write_text('Failed to compile')
    with pytest.raises(RuntimeError,match='compilation failed'):
        harness.wait_site(SimpleNamespace(poll=lambda:None),log,'http://127.0.0.1:9999','/',lambda:None,1)
    with pytest.raises(RuntimeError,match='React exited'):
        harness.wait_site(SimpleNamespace(poll=lambda:1),log,'http://127.0.0.1:9999','/',lambda:None,1)
