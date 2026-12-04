"""Real disposable TLS bootstrap and signed source-linked handlers."""
import os
from pathlib import Path
import subprocess
import sys
ROOT=Path(__file__).resolve().parents[1]

def test_real_tls_export_relogin_and_read_only_destination():
    script=r'''
from pathlib import Path
from tempfile import TemporaryDirectory
from http.server import ThreadingHTTPServer
import json,http.client,sys
from types import SimpleNamespace
sys.path.insert(0,str(Path.cwd()/'tests'))
from test_mcel_durable_export_receipts import Chat,Office,REQUEST,EXPORT_ROUTE,LOOKUP_ROUTE,op
from main_computer.auth_bootstrap import BootstrapAuthority,BootstrapServer,generate_tls_certificate,provision
from main_computer.auth_bootstrap_service_deployment import RegisteredHandler
from main_computer.hardened_ingress import AssertionVerifier,admit
from tools.mcel_onlyoffice_cutover import ProbeHandler,running,request,auth_cookie,DEV
class App(Chat,Office,ProbeHandler):
    def _read_json(self):return json.loads(self.rfile.read(int(self.headers['Content-Length'])))
    def do_POST(self):
        if not admit(self,'POST'):return
        if self.path==EXPORT_ROUTE:self._handle_chat_console_shared_variables_export()
        elif self.path==LOOKUP_ROUTE:self._handle_onlyoffice_import_chat_variables()
        else:self._send_json({'ok':False},404)
with TemporaryDirectory(prefix='mcel-export-gateway-') as tmp:
    root=Path(tmp);state=root/'auth';proof=provision(state);cert,key,_=generate_tls_certificate(state)
    authority=BootstrapAuthority(state)
    with running(ThreadingHTTPServer(('127.0.0.1',0),App)) as app:
        app.daemon_threads=False;app.debug_root=root;app.config=SimpleNamespace(onlyoffice_storage_root=Path('workbooks'));app.signal=lambda *a,**kw:None;app.mc_gateway_verifier=AssertionVerifier(authority)
        with running(BootstrapServer(('127.0.0.1',0),authority,cert=cert,key=key,isolated_backend_ports={'dev':app.server_port})) as gateway:
            gateway.daemon_threads=False;gateway.RequestHandlerClass=RegisteredHandler
            id=op();body={'operation_id':id,**REQUEST}
            def post(route,body,cookie=None):
                status,_,data=request(DEV,gateway.server_port,cert,route,method='POST',body=body,cookie=cookie)
                return status,json.loads(data)
            assert post(EXPORT_ROUTE,body)[0]==401
            conn=http.client.HTTPConnection('127.0.0.1',app.server_port,timeout=10)
            try:
                conn.request('POST',EXPORT_ROUTE,body=json.dumps(body).encode(),headers={'Content-Type':'application/json'});assert conn.getresponse().status==401
            finally:conn.close()
            cookie=auth_cookie(gateway,proof,cert);status,receipt=post(EXPORT_ROUTE,body,cookie);assert status==200,receipt
            assert post(EXPORT_ROUTE,body,cookie)==(200,receipt)
            authority.sessions.revoke(cookie.split('=',1)[1]);assert post(LOOKUP_ROUTE,{'blob_id':id},cookie)[0]==401
            app.mc_gateway_verifier=AssertionVerifier(BootstrapAuthority(state))
            cookie2=auth_cookie(gateway,proof,cert);assert cookie!=cookie2
            assert post(LOOKUP_ROUTE,{'blob_id':id},cookie2)==(200,receipt)
            assert post(EXPORT_ROUTE,{'operation_id':id,'resume':True},cookie2)==(200,receipt)
            assert len(list((root/'workbooks').glob('*.xlsx')))==1
            print('E1C_REAL_TLS_GATEWAY_PASS',flush=True)
'''
    result=subprocess.run([sys.executable,'-c',script],cwd=ROOT,env={**os.environ,'MAIN_COMPUTER_HARDENED_CANDIDATE':'1','MAIN_COMPUTER_PRIMARY_OWNER':'dev','MAIN_COMPUTER_INSTALLATION_MODE':'dev'},capture_output=True,text=True,timeout=900 if os.name=='nt' else 180)
    assert result.returncode==0,result.stdout+result.stderr
    assert 'E1C_REAL_TLS_GATEWAY_PASS' in result.stdout
