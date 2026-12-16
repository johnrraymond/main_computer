"""Task authority integration behind signed MCEL ingress; no live mutations."""
import io
import json
from types import SimpleNamespace
from main_computer import hardened_ingress as ingress, task_http_authority as task


class Handler:
    def __init__(self, method, path, verifier, session="session-a", csrf=None):
        self.path=path
        self.client_address=("127.0.0.1", 10000)
        self.server=SimpleNamespace(server_address=("127.0.0.1",8765), mc_gateway_verifier=verifier)
        body=b"{}" if method=="POST" else b""
        self.rfile=io.BytesIO(body)
        self.wfile=io.BytesIO()
        self.headers={"Host":"127.0.0.1:8765", "Sec-Fetch-Site":"same-origin"}
        if method=="POST":
            self.headers.update({"Origin":"http://127.0.0.1:8765", "Content-Type":"application/json", "Content-Length":str(len(body))})
        if csrf is not None: self.headers["X-MCEL-Task-CSRF"]=csrf
        self.headers[ingress.HEADER]=ingress.issue_assertion(verifier.authority.key, session=session, method=method, path=path, body=body, host=self.headers["Host"])
        # HTTPMessage interface for ingress length validation.
        from email.message import Message
        headers=Message()
        for k,v in self.headers.items(): headers[k]=v
        self.headers=headers
        self.sent=[]
        self.refusal=None
    def _send_json(self, body, status): self.refusal=(body,status)
    def send_response(self, status): self.sent.append(("status",status))
    def send_header(self, key, value): self.sent.append((key,value))
    def end_headers(self): pass


def test_gateway_bound_task_authority(monkeypatch):
    monkeypatch.setenv("MAIN_COMPUTER_HARDENED_CANDIDATE","1")
    monkeypatch.setattr(task,"_GATEWAY_SESSIONS",{})
    valid={"session-a","session-b"}
    verifier=ingress.AssertionVerifier(SimpleNamespace(key=b"test-key",sessions=SimpleNamespace(valid=lambda session: session in valid)))
    issued=Handler("GET",task.SESSION_ROUTE,verifier)
    assert ingress.admit(issued,"GET")
    task.issue(issued)
    assert issued.refusal is None and not any(k=="Set-Cookie" for k,v in issued.sent)
    token=json.loads(issued.wfile.getvalue())["csrf"]
    second=Handler("GET",task.SESSION_ROUTE,verifier)
    assert ingress.admit(second,"GET")
    task.issue(second)
    assert json.loads(second.wfile.getvalue())["csrf"]==token
    route="/api/applications/task/action"
    good=Handler("POST",route,verifier,csrf=token)
    assert ingress.admit(good,"POST") and task.require(good)
    for session,csrf in [("session-b",token),("session-a",None),("session-a","wrong")]:
        denied=Handler("POST",route,verifier,session=session,csrf=csrf)
        assert ingress.admit(denied,"POST") and not task.require(denied)
    direct=Handler("POST",route,verifier,csrf=token)
    assert not task.require(direct)
    valid.remove("session-a")
    revoked=Handler("POST",route,verifier,csrf=token)
    assert not ingress.admit(revoked,"POST") and not task.require(revoked)
    assert not ingress.admit(good,"POST") and not hasattr(good,"mc_task_owner")


def test_gateway_token_expiry(monkeypatch):
    monkeypatch.setenv("MAIN_COMPUTER_HARDENED_CANDIDATE","1")
    monkeypatch.setattr(task,"_GATEWAY_SESSIONS",{})
    clock=[100.0]
    monkeypatch.setattr(task.time,"monotonic",lambda:clock[0])
    verifier=ingress.AssertionVerifier(SimpleNamespace(key=b"test-key",sessions=SimpleNamespace(valid=lambda _:True)))
    issued=Handler("GET",task.SESSION_ROUTE,verifier)
    assert ingress.admit(issued,"GET")
    task.issue(issued)
    token=json.loads(issued.wfile.getvalue())["csrf"]
    clock[0]+=task._TTL+1
    expired=Handler("POST","/api/applications/task/action",verifier,csrf=token)
    assert ingress.admit(expired,"POST") and not task.require(expired)
    renewed=Handler("GET",task.SESSION_ROUTE,verifier)
    assert ingress.admit(renewed,"GET")
    task.issue(renewed)
    assert json.loads(renewed.wfile.getvalue())["csrf"]!=token
