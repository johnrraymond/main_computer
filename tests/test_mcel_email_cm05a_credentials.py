from html import escape
from unittest.mock import Mock
import pytest
from main_computer import mcel_email_credentials as c

AID='native-id'; EMAIL='person@example.test'
FIELDS={'provider':'imap','email_address':EMAIL,'display_name':'A & B','imap_host':'mail.example.test','imap_port':'993','imap_tls_mode':'tls','smtp_host':'mail.example.test','smtp_port':'587','smtp_tls_mode':'starttls','username':EMAIL,'auth_method':'plain','smtp_username':EMAIL}


def html(fields=None, aid=AID, extra=''):
    fields=FIELDS if fields is None else fields
    content=[]
    for k,v in fields.items():
        if k in c.SELECTS:
            content.append(f'<div class="select-container w-full"><div><button><input type="hidden" name="{k}" data-tui-selectbox-hidden-input></button></div><div><div data-tui-selectbox-selected="false" data-tui-selectbox-value="x"></div><div data-tui-selectbox-selected="true" data-tui-selectbox-value="{escape(v)}"></div></div></div>')
        else:
            content.append(f'<input name="{k}" value="{escape(v,quote=True)}"'+(' disabled' if k=='smtp_username' else '')+'>')
    return ('<form id="edit-account-form" hx-post="/api/accounts/'+aid+'/edit">'+''.join(content)+extra+'</form>').encode()


class Native:
    def __init__(self):self.calls=[];self.candidate_ok=True;self.update_code=200;self.saved_ok=True;self.fields=dict(FIELDS);self.identity=AID
    def sending_accounts(self):return {AID:{'email':EMAIL}}
    def page(self,path):assert path=='/settings/accounts'
    def call(self,path,method='GET',form=None,timeout=12):
        self.calls.append((path,method,form))
        if method=='GET':return 200,{},html(self.fields)
        if path.endswith('/test-changes'):return 200,{'X-Gofer-Connection-Test':'ok' if self.candidate_ok else 'failed'},b''
        if path.endswith('/edit'):return self.update_code,{'X-Gofer-Account-ID':self.identity},b''
        if path.endswith('/test?wizard=check'):return 200,{'X-Gofer-Connection-Test':'ok' if self.saved_ok else 'failed'},b''
        raise AssertionError(path)


def test_pinned_form_decodes_selected_values_and_disabled_smtp_username():
    assert c.EditForm(html(),AID).fields==FIELDS

@pytest.mark.parametrize('fields,extra,reason',[
    ({**FIELDS,'provider':'jmap'},'','AUTH_METHOD'),
    ({**FIELDS,'auth_method':'oauth2'},'','AUTH_METHOD'),
    ({**FIELDS,'smtp_tls_mode':'plaintext'},'','ENCRYPTED_TRANSPORT'),
    ({**FIELDS,'imap_port':'0'},'','EDIT_FORM'),
    (FIELDS,'<input name="username" value="duplicate">','EDIT_FORM'),
    (FIELDS,'<input name="mail_service" value="icloud">','EDIT_FORM'),
    (FIELDS,'<div data-edit-account-reconnect-pending></div>','EDIT_FORM'),
])
def test_parser_refuses_unsupported_or_ambiguous_configuration(fields,extra,reason):
    with pytest.raises(c.g.GoferError,match=reason):c.EditForm(html(fields,extra=extra),AID)


def test_native_update_tests_then_writes_then_tests_saved():
    n=Native();assert c.replace(n,AID,EMAIL,'new')=={'ok':True,'account':AID,'state':'VERIFIED'}
    posts=[(p,f) for p,m,f in n.calls if m=='POST']
    assert [p.split('/')[-1] for p,f in posts]==['test-changes','edit','test?wizard=check']
    assert posts[0][1]==posts[1][1]=={**FIELDS,'password':'new','smtp_password':'new'}


def test_bad_candidate_never_writes():
    n=Native();n.candidate_ok=False
    with pytest.raises(c.g.GoferError,match='CANDIDATE_AUTHENTICATION_REFUSED'):c.replace(n,AID,EMAIL,'wrong')
    assert len([x for x in n.calls if x[1]=='POST'])==1

@pytest.mark.parametrize('attr,val',[('update_code',503),('identity','other'),('saved_ok',False)])
def test_ambiguous_write_never_retried_or_claimed_rolled_back(attr,val):
    n=Native();setattr(n,attr,val)
    with pytest.raises(c.g.GoferError,match='LOCAL_UPDATE_UNCERTAIN'):c.replace(n,AID,EMAIL,'new')
    assert sum(p.endswith('/edit') and m=='POST' for p,m,f in n.calls)==1


def test_separate_smtp_secret_is_supported_and_required():
    fields={**FIELDS,'smtp_username':'other-login'}
    with pytest.raises(c.g.GoferError,match='SEPARATE_SMTP'):c.candidate(fields,'new')
    assert c.candidate(fields,'new','smtp-new')['smtp_password']=='smtp-new'
    assert 'smtp_password' not in c.candidate({**FIELDS,'smtp_username':''},'new')


@pytest.fixture
def managed(monkeypatch):
    class J:
        def __init__(self):self.data={'state':'READY','plan':{'initial_email':'bootstrap@example.test','host':'mail.example.test','tls_mode':'host-letsencrypt','ports':{'imap':993,'starttls':587,'tls':465}},'managed_mailboxes':{EMAIL:{'state':'ENROLLED'}}}
        def set(self,**kw):self.data.update(kw)
    j=J();a=Mock();a.identities.return_value={EMAIL};n=Native()
    monkeypatch.setattr(c.m,'journal',lambda *args:j)
    monkeypatch.setattr(c.m,'binding',lambda *args:None)
    monkeypatch.setattr(c.m,'admin',lambda *args:a)
    monkeypatch.setattr(c.d,'login',lambda *args:True)
    return j,a,n


def req(action='rfc-cm05-managed-change',**kw):return {'action':action,'server_id':'x','account':AID,'email':EMAIL,'confirmation':EMAIL,'password':'secret',**kw}


def test_managed_reset_completes_and_scrubs_pending(managed):
    j,a,n=managed
    assert c.managed(None,n,req(),'owner')['state']=='VERIFIED'
    a.reset.assert_called_once_with(EMAIL,'secret');assert c.pending(j) is None
    assert j.data['managed_mailboxes'][EMAIL]=={'state':'ENROLLED'}


def test_interruption_after_remote_reset_recovery_no_duplicate_reset(managed):
    j,a,n=managed;n.update_code=503
    with pytest.raises(c.g.GoferError,match='LOCAL_UPDATE_UNCERTAIN'):c.managed(None,n,req(),'owner')
    assert c.pending(j)['state']=='REMOTE_VERIFIED'
    n.update_code=200
    with pytest.raises(c.g.GoferError,match='RECOVERY_BINDING_INVALID'):c.managed(None,n,req('rfc-cm05-managed-recover'),'other')
    assert c.managed(None,n,req('rfc-cm05-managed-recover'),'owner')['state']=='VERIFIED'
    a.reset.assert_called_once_with(EMAIL,'secret');assert c.pending(j) is None


def test_ambiguous_remote_reset_is_not_replayed(managed):
    j,a,n=managed;a.reset.side_effect=OSError('unknown')
    with pytest.raises(c.g.GoferError,match='REMOTE_RESET_UNCERTAIN'):c.managed(None,n,req(),'owner')
    assert c.pending(j)['state']=='REMOTE_RESET_INTENT'
    assert c.managed(None,n,req('rfc-cm05-managed-recover'),'owner')['state']=='VERIFIED'
    assert a.reset.call_count==1


def test_mismatched_mailbox_transport_never_resets(managed):
    j,a,n=managed;n.fields['smtp_host']='another.example.test'
    with pytest.raises(c.g.GoferError,match='MANAGED_ACCOUNT_BINDING_INVALID'):c.managed(None,n,req(),'owner')
    a.reset.assert_not_called()

@pytest.mark.parametrize('attr,val,reason',[
    ('update_code',503,'WORKER_RESTART'),
    ('identity','other','WRITE_ACK'),
    ('saved_ok',False,'SAVED_TEST'),
])
def test_ambiguous_write_reports_distinct_checkpoint(attr,val,reason):
    n=Native();setattr(n,attr,val)
    with pytest.raises(c.g.GoferError,match='LOCAL_UPDATE_UNCERTAIN_'+reason+'$'):
        c.replace(n,AID,EMAIL,'new')
    assert sum(p.endswith('/edit') and m=='POST' for p,m,f in n.calls)==1


@pytest.mark.parametrize('fragment',list(c._SAVED_FRAGMENTS))
def test_pinned_nonrouted_success_fragment_without_account_header(fragment):
    class NonRouted(Native):
        def call(self,path,method='GET',form=None,timeout=12):
            if method=='POST' and path.endswith('/edit'):
                self.calls.append((path,method,form))
                return 200,{},fragment
            return super().call(path,method,form,timeout)
    n=NonRouted()
    assert c.replace(n,AID,EMAIL,'new')['state']=='VERIFIED'
    assert sum(p.endswith('/edit') and m=='POST' for p,m,f in n.calls)==1
    assert any(p.endswith('/test?wizard=check') for p,m,f in n.calls)


@pytest.mark.parametrize('status,headers,body',[
    (200,{},b''),
    (200,{},b'<div data-account-form-error>Changes saved.</div>'),
    (200,{},b'<div role="status">Changes saved.</div>'),
    (200,{'X-Gofer-Account-ID':'other'},next(iter(c._SAVED_FRAGMENTS))),
    (503,{},next(iter(c._SAVED_FRAGMENTS))),
    (200,{},next(iter(c._SAVED_FRAGMENTS))+b'<div data-account-form-error></div>'),
])
def test_nonrouted_ack_never_guesses(status,headers,body):
    assert not c.acknowledged(status,headers,body,AID)


def test_managed_recovery_accepts_nonrouted_native_ack_without_repeating_reset(managed):
    j,a,n=managed
    n.identity='other'
    with pytest.raises(c.g.GoferError,match='WRITE_ACK'):
        c.managed(None,n,req(),'owner')
    assert c.pending(j)['state']=='REMOTE_VERIFIED'
    original_call=n.call
    def call(path,method='GET',form=None,timeout=12):
        if method=='POST' and path.endswith('/edit'):
            return 200,{},next(iter(c._SAVED_FRAGMENTS))
        return original_call(path,method,form,timeout)
    n.call=call
    assert c.managed(None,n,req('rfc-cm05-managed-recover'),'owner')['state']=='VERIFIED'
    a.reset.assert_called_once_with(EMAIL,'secret')
    assert c.pending(j) is None
