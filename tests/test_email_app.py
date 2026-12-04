"""Managed Gofer cutover contracts. These are offline, not live provider certification."""
from __future__ import annotations

import base64
import json
import threading
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from main_computer import gofer_service as g
from main_computer import mcel_email_route as route

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT/'main_computer/web/applications'


def sample_record(port=18090):
    return {'installation':'a'*20,'port':port,'setup':'s'*64,'password':'p'*64,'initialized':False}


def test_provisioning_is_private_stable_and_installation_scoped(tmp_path,monkeypatch):
    monkeypatch.setattr(g,'state_directory',lambda:tmp_path/'AuthBootstrap')
    a, first=g.state(tmp_path/'a',create=True)
    b, second=g.state(tmp_path/'b',create=True)
    assert a != b and first['password'] != second['password']
    assert g.state(tmp_path/'a')[1] == first
    assert a.parent.parent.name=='Gofer'
    assert '.localhost:' in g.base_url(first)
    assert g.container_name(first) != g.container_name(second)


def test_inspect_rejects_unmanaged_or_public_container(monkeypatch):
    r=sample_record()
    obj={'Config':{'Labels':{g.LABEL:r['installation']},'Image':g.IMAGE},
         'HostConfig':{'PortBindings':{'8090/tcp':[{'HostIp':'127.0.0.1','HostPort':str(r['port'])}]}},
         'Mounts':[{'Type':'volume','Name':g.container_name(r)+'-data','Destination':'/data'}],
         'State':{'Running':True}}
    monkeypatch.setattr(g,'docker',lambda *a,**k:json.dumps([obj]))
    assert g.inspect(r,require_running=True)['State']['Running']
    obj['HostConfig']['PortBindings']['8090/tcp'][0]['HostIp']='0.0.0.0'
    with pytest.raises(g.GoferError,match='IDENTITY_MISMATCH'):g.inspect(r)
    obj['HostConfig']['PortBindings']['8090/tcp'][0]['HostIp']='127.0.0.1'
    obj['Config']['Image']='attacker:latest'
    with pytest.raises(g.GoferError,match='IDENTITY_MISMATCH'):g.inspect(r)


def test_start_pins_image_and_binds_loopback_then_stop_retains_volume(tmp_path,monkeypatch):
    r=sample_record(); running={'value':False}; calls=[]
    monkeypatch.setattr(g,'state',lambda *a,**k:(tmp_path/'service.json',r))
    monkeypatch.setattr(g,'private_state',lambda *a:tmp_path/'service.json')
    def inspect(record,**kw):
        if not running['value']: return None
        return {'State':{'Running':True},'HostConfig':{'RestartPolicy':{'Name':'unless-stopped'}}}
    def docker(*args,**kwargs):
        calls.append((args,kwargs)); running['value']=args[0]!='stop'; return ''
    monkeypatch.setattr(g,'inspect',inspect);monkeypatch.setattr(g,'docker',docker)
    monkeypatch.setattr(g.Client,'call',lambda *a,**k:(200,{},b'ok'))
    monkeypatch.setattr(g,'authenticated',lambda *a:None)
    assert g.start(tmp_path)==g.base_url(r)
    args,kw=calls[0]; assert args[0]=='run' and args[-1]==g.IMAGE
    assert '127.0.0.1:18090:8090' in args and '--restart=unless-stopped' in args
    assert r['setup'] not in args and kw['env']['GOFER_SETUP_TOKEN']==r['setup']
    assert kw['env']['GOFER_AUTH_MODE']=='personal'
    assert 'GOFER_ALLOW_INSECURE_LAN' not in args
    assert any('target=/data' in a for a in args)
    g.stop(tmp_path);assert calls[-1][0]==('stop','--time','20',g.container_name(r))
    assert not any('rm' in a or '-v' in a for a,_ in calls)


def test_cookie_and_redirect_boundary_with_real_local_http():
    seen=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            seen.append((self.path,self.headers.get('Host'),self.headers.get('Cookie')))
            if self.path=='/login':
                self.send_response(200);self.send_header('Set-Cookie','test_session=local-only; HttpOnly; Path=/');self.end_headers();self.wfile.write(b'<form action="/login"><input type="hidden" name="csrf" value="test"></form>')
            elif self.path=='/redirect':
                self.send_response(303);self.send_header('Location','https://example.invalid/secret');self.end_headers()
            else:
                self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(b'{"ids":[],"total":0}')
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        r=sample_record(server.server_port);c=g.Client(r)
        c.page('/login');assert c.forms.forms['/login']['csrf']=='test'
        assert c.valid();assert seen[-1][2]=='test_session=local-only'
        assert seen[-1][1]==g.base_url(r).split('//')[1]
        assert c.call('/redirect')[0]==303
        assert len(seen)==3
    finally:server.shutdown();server.server_close();thread.join()


def test_owner_bootstrap_is_not_retried_for_initialized_owner(monkeypatch):
    r=sample_record();c=g.Client(r);r['initialized']=True
    c.call=Mock(return_value=(200,{},b''))
    with pytest.raises(g.GoferError,match='LOGIN_FAILED'):c.authenticate(r)
    assert all(call.args[0]=='/login' for call in c.call.call_args_list)
    assert c.call.call_args.kwargs['form']=={'identifier':'mc-owner','password':r['password']}


def test_individual_inventory_and_account_folder_scope():
    c=g.Client(sample_record());c.ungroup=Mock();c.obj=Mock(return_value={'ids':[{'id':'1','account':'a'},{'id':'2','account':'b'}],'total':2})
    rows,total,cap=c.ids('inbox',account='a')
    assert rows==[{'id':'1','account':'a'}] and total==1 and not cap
    c.obj.assert_called_once_with('/mail/folder/inbox/ids')
    c.ungroup.assert_called_once()
    c.ids('all','a & b','a');assert 'q=a+%26+b' in c.obj.call_args.args[0]


def test_inventory_cannot_claim_truncated_complete():
    c=g.Client(sample_record());c.ungroup=Mock();c.obj=Mock(return_value={'ids':[{'id':'1','account':'a'}],'total':100,'truncated':True})
    assert c.ids('inbox')[1:]==(100,True)
    c.obj.return_value={'ids':[{'id':'1','account':'a'}]*2,'total':2}
    with pytest.raises(g.GoferError,match='DUPLICATE'):c.ids('inbox')


def test_mail_body_is_plain_text_only_and_attachment_bytes_preserved():
    m=EmailMessage();m['From']='sender@example.test';m['Subject']='Subject';m.set_content('<script>bad()</script><p>Hello</p><img src="https://example.test/pixel">',subtype='html');m.add_attachment(b'\x00\xff',maintype='application',subtype='octet-stream',filename='test.bin')
    text=g.body_text(m);assert 'Hello' in text and 'bad()' not in text and 'https:' not in text
    assert g.summary(m,{'id':'1','account':'a'})['attachments'] is True
    assert list(m.iter_attachments())[0].get_payload(decode=True)==b'\x00\xff'


@pytest.mark.parametrize('value',['../x','1/2','https://evil.test','-1','1?foo=bar',''])
def test_message_id_cannot_be_a_route(value):
    with pytest.raises(ValueError):g.message_id(value)


def fake_handler():
    h=SimpleNamespace(server=SimpleNamespace(debug_root=ROOT,mc_gateway_verifier=object(),signal=Mock()),headers={
        'Host':'127.0.0.1:8765','Origin':'http://127.0.0.1:8765','Content-Type':'application/json','Content-Length':'20','Sec-Fetch-Site':'same-origin'},
        _read_json=Mock(return_value={'action':'status'}),_send_json=Mock())
    return h


def test_legacy_and_cross_origin_requests_cannot_reach_gofer(monkeypatch):
    operation=Mock();monkeypatch.setattr(g,'operation',operation)
    monkeypatch.setattr(route,'enabled',lambda:False);h=fake_handler();route.handle_email(h)
    assert h._send_json.call_args.args[1]==403;operation.assert_not_called()
    monkeypatch.setattr(route,'enabled',lambda:True);h=fake_handler();h.headers['Origin']='http://other.test';route.handle_email(h)
    assert h._send_json.call_args.args[1]==403;operation.assert_not_called()
    h=fake_handler();h.server.mc_gateway_verifier=None;route.handle_email(h)
    assert h._send_json.call_args.args[1]==403;operation.assert_not_called()


def test_authenticated_gateway_handler_only_returns_normalized_result(monkeypatch,tmp_path):
    monkeypatch.setattr(g,'private_state',lambda root:tmp_path/'service.json')
    # Exercise the active local-store contract independently of installation markers.
    monkeypatch.setattr(g,'local_store_mode',lambda root:True)
    monkeypatch.setattr(route,'enabled',lambda:True);op=Mock(return_value={'ok':True,'engine':'Gofer','senders':{}});monkeypatch.setattr(g,'operation',op)
    h=fake_handler();route.handle_email(h);op.assert_called_once_with(ROOT,{'action':'status'},local_only=True);h._send_json.assert_called_once_with({'ok':True,'engine':'Gofer','senders':{}})
    op.side_effect=OSError('secret diagnostic');h=fake_handler();route.handle_email(h)
    assert 'secret diagnostic' not in str(h._send_json.call_args)


def test_cutover_layout_and_lifecycle_wiring():
    from main_computer.mcel_email_application import compile_email_application
    ir, composition = compile_email_application()
    assert ir['application']['appId'] == 'email' and not ir.get('layouts')
    assert any(r['recipe'] == 'navigation' for r in composition['regions'])
    script=(WEB/'scripts/mcel-semantic-email-ports.js').read_text()
    assert '/api/applications/email' in script
    assert 'localStorage' not in script and 'innerHTML' not in script and '/email/check' not in script
    dispatch=(ROOT/'main_computer/viewport_route_dispatch.py').read_text()
    assert 'route_path == "/api/applications/email"' in dispatch and '"/api/applications/email/check"' not in dispatch
    launcher=(ROOT/'scripts/main-computer-start-stop.ps1').read_text()
    assert all('main_computer.gofer_service '+a+' --root' in launcher for a in ('start','stop','status'))


def test_sending_account_metadata_only_from_native_template():
    html=b'''<div data-compose-account-item data-account-id="evil" data-account-email="evil@example.test"></div>
    <template id="compose-account-data"><div data-compose-account-item data-account-id="a" data-account-email="a@example.test" data-account-name="A" data-account-default-identity=""></div><div data-compose-account-item data-account-id="a" data-identity-id="other" data-identity-email="other@example.test"></div></template>'''
    assert g.Forms(html).senders=={'a':{'email':'a@example.test','name':'A','default_identity':''}}


def test_inventory_distinguishes_empty_from_unrecognized_page():
    c=g.Client(sample_record()); c.page=lambda _: setattr(c,'forms',g.Forms(b'<template id="compose-account-data"></template>'))
    assert c.sending_accounts()=={}
    c.page=lambda _: setattr(c,'forms',g.Forms(b'<html>login page</html>'))
    with pytest.raises(g.GoferError,match='INVENTORY_UNAVAILABLE'): c.sending_accounts()


def test_enrollment_provider_tls_and_rejects_plaintext():
    for provider, imap, smtp in [('gmail','imap.gmail.com','smtp.gmail.com'),('yahoo','imap.mail.yahoo.com','smtp.mail.yahoo.com')]:
        fields=g.enrollment_fields({'provider':provider,'email':'u@example.test','password':'abcd efgh','imap_host':'evil.example','imap_tls_mode':'none'})
        assert fields['imap_host']==imap and fields['smtp_host']==smtp
        assert fields['imap_port']==993 and fields['smtp_port']==465
        assert fields['imap_tls_mode']==fields['smtp_tls_mode']=='tls'
        assert fields['password']=='abcdefgh'
    payload={'provider':'other','email':'u@example.test','password':'private value','imap_host':'mail.example.test','smtp_host':'mail.example.test','imap_port':993,'smtp_port':587,'imap_tls_mode':'tls','smtp_tls_mode':'starttls'}
    assert g.enrollment_fields(payload)['password']=='private value'
    for change in ({'imap_tls_mode':'none'},{'smtp_tls_mode':'none'},{'imap_host':'https://evil.example'},{'smtp_port':True},{'provider':'outlook'},{'password':''}):
        with pytest.raises(ValueError):g.enrollment_fields({**payload,**change})


def test_enrollment_requires_preflight_and_fresh_inventory_proof():
    c=Mock(); payload={'provider':'gmail','email':'u@example.test','password':'private-secret'}
    enrolled={'a':{'email':'u@example.test','name':'U','default_identity':''}}
    c.sending_accounts.side_effect=[{},enrolled]
    c.call.side_effect=[(200,{'X-Gofer-Connection-Test':'ok'},b'private-secret'),(200,{},b'private-secret wizard')]
    result=g.enroll_account(c,payload)
    assert result=={'ok':True,'senders':enrolled,'account':'a'}
    assert [a.args[0] for a in c.call.call_args_list]==['/api/accounts/test','/api/accounts']
    assert 'private-secret' not in str(result)


@pytest.mark.parametrize('case',['duplicate','transport_failed','uncertain'])
def test_enrollment_refuses_duplicate_failure_and_ambiguous_write(case,monkeypatch):
    monkeypatch.setattr(g.time,"sleep",lambda _:None)
    c=Mock();payload={'provider':'yahoo','email':'u@example.test','password':'secret-value'}
    c.sending_accounts.side_effect=([{'old':{'email':'U@example.test'}}] if case=='duplicate' else [{}]*6)
    c.call.side_effect=[(200,{'X-Gofer-Connection-Test':'failed' if case=='transport_failed' else 'ok'},b'secret-value'),(200,{},b'secret-value')]
    with pytest.raises(g.GoferError) as err:g.enroll_account(c,payload)
    assert 'secret-value' not in str(err.value)
    assert c.call.call_count=={'duplicate':0,'transport_failed':1,'uncertain':2}[case]


def test_status_and_scoped_mail_list_have_same_complete_account_inventory(monkeypatch,tmp_path):
    c=Mock(); c.sending_accounts.return_value={'a':{'email':'a@example.test'},'b':{'email':'b@example.test'}}
    c.ids.return_value=([],0,False)
    monkeypatch.setattr(g,'state',lambda root:(tmp_path/'service.json',sample_record()))
    monkeypatch.setattr(g,'inspect',lambda *a,**kw:None)
    monkeypatch.setattr(g,'authenticated',lambda *a:c)
    status=g.operation(tmp_path,{'action':'status'});listing=g.operation(tmp_path,{'action':'list','account':'a'})
    assert status['senders']==listing['senders'] and listing['accounts']==['a','b']
    assert 'native_url' not in status
    with pytest.raises(g.GoferError,match='ACCOUNT_NOT_FOUND'):g.operation(tmp_path,{'action':'list','account':'removed'})


def test_legacy_email_surface_retired():
    assert not (WEB/'apps/email.html').exists()
    assert not (WEB/'scripts/email.js').exists()
    assert not (WEB/'scripts/dom-bindings/email.js').exists()
    assert 'grid-template-columns' not in (WEB/'styles/email.css').read_text()


def test_only_successful_authenticated_poll_is_quiet(monkeypatch):
    monkeypatch.setattr(route,'enabled',lambda:True)
    h=fake_handler();h.mc_email_owner='owner';h._read_json.return_value={'action':'read-poll','job':'j'}
    op=Mock(return_value={'ok':True,'done':False,'errors':{}})
    monkeypatch.setattr(route.mcel_email_read_jobs,'operation',op)
    route.handle_email(h)
    assert h._email_quiet_poll is True
    h.server.signal.assert_not_called()
    op.return_value={'ok':True,'done':True,'errors':{'provider':'EMAIL_READ_TIMEOUT'}}
    route.handle_email(h)
    assert h._email_quiet_poll is False
    op.side_effect=g.GoferError('EMAIL_READ_JOB_EXPIRED')
    route.handle_email(h)
    assert h._email_quiet_poll is False
    assert h._send_json.call_args.args[1]==503
    op.side_effect=None;op.return_value={'ok':True,'done':False,'errors':{}}
    h._read_json.return_value={'action':'read-start','request':{'action':'status'}}
    route.handle_email(h)
    assert h._email_quiet_poll is False
    h.server.signal.assert_called_once_with('http-request',method='POST',path='/api/applications/email',email_classified=True)
