"""Offline public-mail smoke contracts; no external accounts or sends."""
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from tools import mcel_email_public_smoke as s

A='fixture@mailpal.com'; B='mcsmoke123@atomicmail.ai'; RUN='a'*24


def test_targets_and_authorization(capsys):
    assert s.main(['--list'])==0
    assert capsys.readouterr().out.splitlines()==['mailpal MCEL_GOFER_IMAP_SMTP','atomicmail NATIVE_JMAP_AGENT']
    with pytest.raises(SystemExit): s.main([])


def test_mailpal_profile():
    p=s.MailPal.profile(A,'secret')
    assert p['provider']=='other' and p['smtp_host']=='smtp.mailpal.com' and p['imap_port']==993
    assert p['smtp_port']==465 and p['smtp_tls_mode']=='tls' and p['username']==A
    with pytest.raises(s.b.Blocked): s.MailPal.profile('fixture@example.com','secret')


def test_scoped_identity_storage(tmp_path,monkeypatch):
    monkeypatch.setenv('APPDATA','previous')
    mp=s.MailPal(tmp_path/'mailpal','local-model')
    assert mp.existing() is None
    with s.scoped_environment({'APPDATA':str(mp.directory)}):
        assert str(mp.directory)==s.os.environ['APPDATA']
    assert s.os.environ['APPDATA']=='previous'
    mp.credential.write_text(json.dumps({'mailpal_email':A,'mailpal_app_password':'secret'}))
    assert mp.existing()['password']=='secret'


def test_atomic_registration_and_reuse(tmp_path,monkeypatch):
    at=s.Atomic(tmp_path/'atomic','mcsmoke123','on-demand')
    calls=[]
    def cli(*args):
        calls.append(args); at.credential.write_text(json.dumps({'apiKey':'secret','inbox':B})); return {'inbox':B}
    monkeypatch.setattr(at,'cli',cli)
    monkeypatch.setattr(at,'inbox',lambda:('inbox','identity'))
    assert at.provision()==B and at.provision()==B
    assert calls==[('register','--username','mcsmoke123','--watch','on-demand')]


def test_atomic_refuses_other_identity(tmp_path):
    at=s.Atomic(tmp_path/'atomic','mcsmoke123','on-demand')
    at.credential.write_text(json.dumps({'apiKey':'secret','inbox':'different@atomicmail.ai'}))
    with pytest.raises(s.b.Blocked,match='ATOMIC_IDENTITY_CHANGED'): at.existing()


def test_atomic_cli_secret_sanitization(tmp_path,monkeypatch):
    at=s.Atomic(tmp_path/'atomic','mcsmoke123','on-demand',command=['fixture'])
    monkeypatch.setenv('ATOMIC_MAIL_API_KEY','wrong-key')
    def run(args,**kw):
        assert 'ATOMIC_MAIL_API_KEY' not in kw['env']
        assert kw['env']['ATOMIC_MAIL_CREDENTIALS_DIR']==str(at.directory)
        assert kw['stdin']==s.subprocess.DEVNULL
        return SimpleNamespace(returncode=1,stdout='sensitive api key',stderr='sensitive token')
    monkeypatch.setattr(s.subprocess,'run',run)
    with pytest.raises(s.b.Blocked,match='^ATOMIC_CLI_REGISTER_FAILED$'): at.cli('register')


def item(**kw):
    return dict(id='msg',mailboxIds={'inbox':True},subject='Subject',messageId=['id@example'],
                **{'from':[{'email':A}],'to':[{'email':B}]},textBody=[{'partId':'b'}],bodyValues={'b':{'value':'Body'}},**kw)


@pytest.mark.parametrize('variant,expected',[('ok',True),('sent',False),('wrong-sender',False),('wrong-recipient',False),('wrong-body',False),('truncated',False)])
def test_atomic_receive_strict_inbox(tmp_path,monkeypatch,variant,expected):
    at=s.Atomic(tmp_path/'atomic','mcsmoke123','on-demand')
    monkeypatch.setattr(at,'inbox',lambda:('inbox','identity'))
    row=item()
    if variant=='sent': row['mailboxIds']={'sent':True}
    if variant=='wrong-sender': row['from']=[{'email':'wrong@example.com'}]
    if variant=='wrong-recipient': row['to']=[{'email':'wrong@example.com'}]
    if variant=='wrong-body': row['bodyValues']['b']['value']='Wrong'
    if variant=='truncated': row['bodyValues']['b']['isTruncated']=True
    def jmap(calls):
        assert calls[0][1]['filter']['inMailbox']=='inbox'
        return {'g':('Email/get',{'list':[row]})}
    monkeypatch.setattr(at,'jmap',jmap)
    assert bool(at.received(A,B,'Subject','Body')) is expected


def test_atomic_duplicate_rejected(tmp_path,monkeypatch):
    at=s.Atomic(tmp_path/'atomic','mcsmoke123','on-demand')
    monkeypatch.setattr(at,'inbox',lambda:('inbox','identity'))
    monkeypatch.setattr(at,'jmap',lambda calls:{'g':('Email/get',{'list':[item(),item()]})})
    with pytest.raises(s.b.Blocked,match='DUPLICATE_ATOMIC_DELIVERY'): at.received(A,B,'Subject','Body')


def test_atomic_reply_references_and_rejected_submission(tmp_path,monkeypatch):
    at=s.Atomic(tmp_path/'atomic','mcsmoke123','on-demand')
    monkeypatch.setattr(at,'inbox',lambda:('inbox','identity'))
    def jmap(calls,submission=False):
        if not submission: return {'m':('Mailbox/get',{'list':[{'id':'sent','role':'sent'}]})}
        draft=calls[0][1]['create']['d']; sub=calls[1][1]['create']['s']
        assert draft['inReplyTo']==draft['references']==['id@example'] and sub['identityId']=='identity'
        assert sub['envelope']['rcptTo']==[{'email':A}]
        return {'e':('Email/set',{'created':{'d':{}}}),'s':('EmailSubmission/set',{'notCreated':{'s':{'type':'forbidden'}}})}
    monkeypatch.setattr(at,'jmap',jmap)
    with pytest.raises(s.b.Blocked,match='ATOMIC_SUBMISSION_UNVERIFIED'): at.reply(B,A,'Re: Subject','Reply',item())


def test_cross_provider_journal_reconciles_without_resend(monkeypatch):
    writes=[]; journal={'run_id':RUN,'checks':{}}; snapshots=[]
    profile=s.MailPal.profile(A,'secret'); account='mailpal-id'; inventory={account:{'email':A}}
    monkeypatch.setattr(s.b,'inventory',lambda call:inventory)
    def submit(*args): writes.append('smtp'); raise OSError('private detail')
    monkeypatch.setattr(s.b,'submit',submit)
    class AtomicFixture:
        username='mcsmoke123'
        def inbox(self): return 'inbox','identity'
        def received(self,*args): return {'messageId':['test@example']}
        def reply(self,*args): writes.append('jmap'); raise TimeoutError('private token')
    def wait(*args): return {'message_id':'reply@example'},0.1
    monkeypatch.setattr(s.b,'wait_received',wait)
    for _ in range(2):
        s.exercise(lambda p:pytest.fail('unexpected write'),AtomicFixture(),profile,journal,lambda:snapshots.append(dict(journal['checks'])),30)
    assert writes==['smtp','jmap']
    assert journal['checks']['atomic-inbox']==journal['checks']['mailpal-inbox']=='PASS'
    assert journal['checks']['atomic-public-address-roundtrip']=='PASS'
    assert journal['operation_errors']=={'mailpal-submit':'OSError','atomic-reply':'TimeoutError'}
    assert any(x.get('mailpal-submit')=='ATTEMPTED' for x in snapshots)
    assert any(x.get('atomic-reply')=='ATTEMPTED' for x in snapshots)


def test_no_reply_when_outbound_not_received(monkeypatch):
    journal={'run_id':RUN,'checks':{}}
    monkeypatch.setattr(s.b,'inventory',lambda call:{'id':{'email':A}})
    monkeypatch.setattr(s.b,'submit',lambda *args:None)
    monkeypatch.setattr(s,'poll',lambda *args: (_ for _ in ()).throw(s.b.Blocked('DELIVERY_NOT_OBSERVED_BEFORE_DEADLINE')))
    at=SimpleNamespace(username='mcsmoke123',inbox=lambda:None,received=lambda *args:None,reply=lambda *args:pytest.fail('unexpected reply'))
    with pytest.raises(s.b.Blocked): s.exercise(None,at,s.MailPal.profile(A,'secret'),journal,lambda:None,30)
    assert 'atomic-reply' not in journal['checks']
    assert 'atomic-public-address-roundtrip' not in journal['checks']


def test_registration_lanes_independent_and_preflight_recoverable(tmp_path,monkeypatch,capsys):
    """Missing dependency must not consume the one allowed registration attempt."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(s.g,'private_state',lambda root: tmp_path/'service.json')
    counts={'mailpal':0,'atomic':0}
    class MP:
        def __init__(self,*args): pass
        def existing(self): return None
        def preflight(self): raise s.b.Blocked('MAILPAL_ONEID_SDK_REQUIRED')
        def provision(self,*args): pytest.fail('preflight failure must not register')
    class AT:
        def __init__(self,*args): pass
        def existing(self): return B if counts['atomic'] else None
        def preflight(self): pass
        def provision(self): counts['atomic']+=1; return B
    monkeypatch.setattr(s,'MailPal',MP); monkeypatch.setattr(s,'Atomic',AT)
    args=['--username','mcsmoke123','--watch','on-demand','--authorize-provision','--authorize-enrollment','--authorize-test-mail']
    assert s.main(args)==1 and s.main(args)==1
    assert counts['atomic']==1
    journal=json.loads((tmp_path/'public-mail-smoke/pair.json').read_text())
    assert journal['provision']=={'atomicmail':'PASS'}
    report=json.loads((tmp_path/'runtime/reports/mcel_email_public_smoke'/journal['run_id']/'report.json').read_text())
    assert report['operation_errors']['provision-mailpal']=='MAILPAL_ONEID_SDK_REQUIRED'
    assert report['consumer_promotion']=='NOT_CERTIFIED' and report['atomic_mcel_integration']=='NOT_IMPLEMENTED'
    assert 'username' not in report and 'profiles' not in report


def test_atomic_identity_get_uses_submission_capability(tmp_path,monkeypatch):
    at=s.Atomic(tmp_path/'atomic','mcsmoke123','on-demand')
    def jmap(calls,submission=False):
        assert submission
        return {'mb':('Mailbox/get',{'list':[{'id':'inbox','role':'inbox'}]}),
                'identity':('Identity/get',{'list':[{'id':'identity','email':B}]})}
    monkeypatch.setattr(at,'jmap',jmap)
    assert at.inbox()==('inbox','identity')


@pytest.mark.parametrize('key,value', [('inbox','mcsmoke123'),('inboxId','mcsmoke123'),('inboxId',B),('inbox',B)])
def test_atomic_recovers_existing_local_part_or_address(tmp_path,monkeypatch,key,value):
    at=s.Atomic(tmp_path/'atomic','mcsmoke123','on-demand')
    at.credential.write_text(json.dumps({'apiKey':'secret',key:value}))
    monkeypatch.setattr(at,'cli',lambda *args:pytest.fail('no registration replay'))
    probes=[]
    monkeypatch.setattr(at,'inbox',lambda:probes.append(True) or ('inbox','identity'))
    assert at.provision()==B and probes==[True]


def test_atomic_register_local_part_response(tmp_path,monkeypatch):
    at=s.Atomic(tmp_path/'atomic','mcsmoke123','on-demand')
    def cli(*args):
        at.credential.write_text(json.dumps({'apiKey':'secret','inboxId':'mcsmoke123'}))
        return {'inbox':'mcsmoke123'}
    monkeypatch.setattr(at,'cli',cli)
    monkeypatch.setattr(at,'inbox',lambda:('inbox','identity'))
    assert at.provision()==B


@pytest.mark.parametrize('metadata',[{}, {'inboxId':'mcsmoke123'}])
def test_atomic_requires_authenticated_identity_even_with_saved_key(tmp_path,monkeypatch,metadata):
    at=s.Atomic(tmp_path/'atomic','mcsmoke123','on-demand')
    at.credential.write_text(json.dumps({'apiKey':'secret',**metadata}))
    def jmap(calls,submission=False):
        return {'mb':('Mailbox/get',{'list':[{'id':'inbox','role':'inbox'}]}),
                'identity':('Identity/get',{'list':[{'id':'other','email':'wrong@atomicmail.ai'}]})}
    monkeypatch.setattr(at,'jmap',jmap)
    with pytest.raises(s.b.Blocked,match='ATOMIC_IDENTITY_UNVERIFIED'): at.existing()


def test_atomic_conflicting_saved_identifiers_refused(tmp_path,monkeypatch):
    at=s.Atomic(tmp_path/'atomic','mcsmoke123','on-demand')
    at.credential.write_text(json.dumps({'apiKey':'secret','inbox':B,'inboxId':'wrong'}))
    monkeypatch.setattr(at,'inbox',lambda:pytest.fail('unexpected network read'))
    with pytest.raises(s.b.Blocked,match='ATOMIC_IDENTITY_CHANGED'): at.existing()


def test_atomic_provider_error_survives_pair_block(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(s.g,'private_state',lambda root:tmp_path/'service.json')
    class MP:
        def __init__(self,*args): pass
        def existing(self): return {'email':A}
    class AT:
        def __init__(self,*args): pass
        def existing(self): return None
        def preflight(self): pass
        def provision(self): raise s.b.Blocked('INVALID_PROVIDER_ADDRESS')
    monkeypatch.setattr(s,'MailPal',MP); monkeypatch.setattr(s,'Atomic',AT)
    args=['--username','mcsmoke123','--watch','on-demand','--authorize-provision','--authorize-enrollment','--authorize-test-mail']
    assert s.main(args)==1
    journal=json.loads((tmp_path/'public-mail-smoke/pair.json').read_text())
    assert journal['operation_errors']=={'provision-atomicmail':'INVALID_PROVIDER_ADDRESS','pair-readiness':'PUBLIC_PAIR_NOT_READY'}
    assert journal['provision']=={'mailpal':'PASS','atomicmail':'ATTEMPTED'}


def test_atomic_register_missing_address_requires_verified_persisted_credentials(tmp_path,monkeypatch):
    at=s.Atomic(tmp_path/'atomic','mcsmoke123','on-demand')
    monkeypatch.setattr(at,'cli',lambda *args:{'accountId':'opaque-id'})
    with pytest.raises(s.b.Blocked,match='ATOMIC_REGISTRATION_CREDENTIALS_MISSING'):
        at.provision()
    def cli(*args):
        at.credential.write_text(json.dumps({'apiKey':'secret','inboxId':'mcsmoke123'}))
        return {'accountId':'opaque-id'}
    monkeypatch.setattr(at,'cli',cli)
    monkeypatch.setattr(at,'inbox',lambda:('inbox','identity'))
    assert at.provision()==B


def test_atomic_uncertain_registration_without_credentials_never_replays(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(s.g,'private_state',lambda root:tmp_path/'service.json')
    private=tmp_path/'public-mail-smoke'; private.mkdir()
    (private/'pair.json').write_text(json.dumps({'username':'mcsmoke123','run_id':RUN,
        'status':'BLOCKED','checks':{},'provision':{'atomicmail':'ATTEMPTED'},
        'operation_errors':{},'delivery_seconds':{}}))
    class MP:
        def __init__(self,*args): pass
        def existing(self): return {'email':A}
    monkeypatch.setattr(s,'MailPal',MP)
    monkeypatch.setattr(s.Atomic,'run_cli',lambda *args:pytest.fail('no CLI allowed'))
    args=['--watch','on-demand','--authorize-provision','--authorize-enrollment','--authorize-test-mail']
    assert s.main(args)==1
    journal=json.loads((private/'pair.json').read_text())
    assert journal['run_id']==RUN
    assert journal['operation_errors']['provision-atomicmail']=='PROVISION_UNCERTAIN_NO_RETRY'

@pytest.mark.parametrize('mail_id,identity_id,email,ok',[
    (B,B,'',True),('mcsmoke123','mcsmoke123','',True),
    ('opaque','opaque','',False),(B,'opaque','',False),
    (B,B,'wrong@atomicmail.ai',False),(B,'other@atomicmail.ai',B,False),
    (None,None,'',False)])
def test_atomic_blank_identity_requires_authenticated_public_account_address(tmp_path,monkeypatch,mail_id,identity_id,email,ok):
    at=s.Atomic(tmp_path/'atomic','mcsmoke123','on-demand')
    at.credential.write_text(json.dumps({'apiKey':'secret','inboxId':'mcsmoke123'}))
    monkeypatch.setattr(at,'identity_records',lambda:({'accountId':mail_id,'list':[{'id':'inbox','role':'inbox'}]}, {'accountId':identity_id,'list':[{'id':'identity','email':email}]}))
    if ok:
        assert at.existing()==B and at.inbox()==('inbox',None)
        assert at.diagnose()['account_ids_agree'] is True
    else:
        with pytest.raises(s.b.Blocked): at.existing()


def test_atomic_reply_infers_identity_for_verified_account_address(tmp_path,monkeypatch):
    at=s.Atomic(tmp_path/'atomic','mcsmoke123','on-demand')
    monkeypatch.setattr(at,'inbox',lambda:('inbox',None))
    def jmap(calls,submission=False):
        if not submission: return {'m':('Mailbox/get',{'list':[{'id':'sent','role':'sent'}]})}
        sub=calls[1][1]['create']['s']
        assert 'identityId' not in sub
        assert sub['envelope']['mailFrom']=={'email':B}
        return {'e':('Email/set',{'created':{'d':{}}}),'s':('EmailSubmission/set',{'created':{'s':{}}})}
    monkeypatch.setattr(at,'jmap',jmap)
    at.reply(B,A,'Re: Subject','Reply',item())


@pytest.mark.parametrize('metadata,ok',[
    ({'apiKey':'secret','inboxId':'mcsmoke123'},True),
    ({'apiKey':'secret','inboxId':B},True),
    ({'apiKey':'secret'},False),
    ({'inboxId':'mcsmoke123'},False),
    ({'apiKey':'secret','inboxId':'other'},False),
    ({'apiKey':'secret','inboxId':'mcsmoke123','inbox':'other'},False),
    (None,False)])
def test_atomic_documented_default_domain_requires_bound_credentials(tmp_path,monkeypatch,metadata,ok):
    at=s.Atomic(tmp_path/'atomic','mcsmoke123','on-demand')
    if metadata is not None: at.credential.write_text(json.dumps(metadata))
    monkeypatch.setattr(at,'identity_records',lambda:({'accountId':'mcsmoke123','list':[{'id':'inbox','role':'inbox'}]}, {'accountId':'mcsmoke123','list':[{'id':'identity','email':''}]}))
    if ok:
        assert at.existing()==B
        assert at.address_basis=='default-domain-derived'
    else:
        with pytest.raises(s.b.Blocked): at.inbox()
        assert at.address_basis is None


def test_default_domain_diagnostic_distinguishes_candidate(tmp_path,monkeypatch,capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(s.g,'private_state',lambda root:tmp_path/'service.json')
    private=tmp_path/'public-mail-smoke'; private.mkdir()
    (private/'pair.json').write_text(json.dumps({'username':'mcsmoke123'}))
    at=s.Atomic(private/'atomicmail','mcsmoke123','on-demand')
    at.credential.write_text(json.dumps({'apiKey':'secret','inboxId':'mcsmoke123'}))
    monkeypatch.setattr(s.Atomic,'identity_records',lambda self:({'accountId':'mcsmoke123','list':[{'id':'inbox','role':'inbox'}]}, {'accountId':'mcsmoke123','list':[{'id':'identity','email':''}]}))
    assert s.main(['--diagnose-atomic'])==0
    out=capsys.readouterr().out
    assert 'ATOMIC_ADDRESS_CANDIDATE default-domain-derived' in out
    assert 'ATOMIC_PUBLIC_DELIVERY_REQUIRED '+B in out
    assert 'ATOMIC_ADDRESS_VERIFIED' not in out and 'secret' not in out

@pytest.mark.parametrize('wrapped',[False,True])
def test_atomic_submission_and_implicit_email_update_share_call_id(tmp_path,monkeypatch,wrapped):
    at=s.Atomic(tmp_path/'atomic','mcsmoke123','on-demand')
    monkeypatch.setattr(at,'inbox',lambda:('inbox',None))
    def cli(*args):
        ops=json.loads((at.directory/'smoke-ops.json').read_text())['methodCalls']
        if ops[0][0]=='Mailbox/get':
            rows=[['Mailbox/get',{'list':[{'id':'sent','role':'sent'}]},'m']]
        else:
            assert [x[2] for x in ops]==['e','s']
            rows=[['Email/set',{'created':{'d':{'id':'draft'}}},'e'],
                  ['EmailSubmission/set',{'created':{'s':{'id':'sub'}}},'s'],
                  ['Email/set',{'updated':{'draft':None}},'s']]
        result={'methodResponses':rows}
        return {'result':result} if wrapped else result
    monkeypatch.setattr(at,'cli',cli)
    at.reply(B,A,'Re: Subject','Reply',item())


def test_atomic_parser_refuses_duplicate_same_method_and_tag(tmp_path,monkeypatch):
    at=s.Atomic(tmp_path/'atomic','mcsmoke123','on-demand')
    monkeypatch.setattr(at,'cli',lambda *args:{'methodResponses':[['EmailSubmission/set',{},'s'],['EmailSubmission/set',{},'s']]})
    with pytest.raises(s.b.Blocked,match='ATOMIC_JMAP_RESPONSE_AMBIGUOUS'):
        at.jmap([],submission=True)


@pytest.mark.parametrize('status',['draft','sent','none','wrong-body','unsupported-submission-query'])
def test_atomic_read_only_reply_diagnostic(tmp_path,monkeypatch,status):
    at=s.Atomic(tmp_path/'atomic','mcsmoke123','on-demand')
    row={'id':'reply','subject':'Re: Subject','from':[{'email':B}],'to':[{'email':A}],
         'mailboxIds':{'sent':True},'keywords':{'$draft':status=='draft','$sent':status!='draft'},
         'inReplyTo':['id@example'],'textBody':[{'partId':'b'}],
         'bodyValues':{'b':{'value':'Wrong' if status=='wrong-body' else 'Reply'}}}
    messages=[] if status=='none' else [row]
    def cli(*args):
        assert args[0]=='jmap_request'
        calls=json.loads((at.directory/'smoke-ops.json').read_text())['methodCalls']
        assert all(x[0].endswith(('/get','/query')) for x in calls)
        if calls[0][0]=='EmailSubmission/query':
            assert calls[0][1]['filter']=={'emailIds':['reply']}
            if status=='unsupported-submission-query':
                return {'methodResponses':[['error',{'type':'unknownMethod'},'sq']]}
            return {'methodResponses':[['EmailSubmission/query',{'ids':[] if status=='draft' else ['sub']},'sq']]}
        return {'methodResponses':[['Mailbox/get',{'list':[{'id':'sent','role':'sent'}]},'m'],
            ['Email/query',{'ids':[x['id'] for x in messages],'total':len(messages)},'q'],['Email/get',{'list':messages},'g']]}
    monkeypatch.setattr(at,'cli',cli)
    result=at.diagnose_reply(B,A,'Re: Subject','Reply',item())
    assert result['public_delivery']=='NOT_ESTABLISHED_BY_ATOMIC_COPY'
    if status in ('none','wrong-body'):
        assert result['matching_reply_count']==0
        if status=='wrong-body':
            assert result['candidates'][0]['checks']['body_matches'] is False
            assert result['candidates'][0]['checks']['sender_matches'] is True
        else: assert result['candidates']==[]
    else:
        assert result['matching_reply_count']==1
        match=result['matching_replies'][0]
        assert match['draft']==(status=='draft') and match['reply_reference_matches']
        if status=='unsupported-submission-query':
            assert match['submission_query_error']=='ATOMIC_JMAP_METHOD_FAILED'
        else: assert match['submission_records']==(0 if status=='draft' else 1)


def test_explicit_new_roundtrip_preserves_old_run_and_reuses_accounts(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(s.g,'private_state',lambda root:tmp_path/'service.json')
    private=tmp_path/'public-mail-smoke'; private.mkdir()
    for directory in ('atomicmail','mailpal/oneid'):
        folder=private/directory; folder.mkdir(parents=True); (folder/'credentials.json').write_text('{}')
    old={'username':'mcsmoke123','run_id':RUN,'status':'BLOCKED','checks':{'atomic-inbox':'PASS','atomic-reply':'ATTEMPTED'},'provision':{'mailpal':'PASS','atomicmail':'PASS'},'operation_errors':{'atomic-reply':'ATOMIC_JMAP_METHOD_MISSING'},'delivery_seconds':{'mailpal-to-atomic':22.8}}
    (private/'pair.json').write_text(json.dumps(old))
    class MP:
        def __init__(self,*a): pass
        def existing(self): return {'email':A}
        def preflight(self): pytest.fail('no registration')
    class AT:
        def __init__(self,*a): pass
        def existing(self): return B
        def preflight(self): pytest.fail('no registration')
    monkeypatch.setattr(s,'MailPal',MP); monkeypatch.setattr(s,'Atomic',AT)
    # Stop at the gateway; the new run should already have been journaled.
    import sys
    from types import ModuleType
    auth=ModuleType('tools.mcel_functional_auth'); auth.ORIGIN='https://fixture'
    def blocked(*a): raise s.b.Blocked('GATEWAY_FIXTURE_STOP')
    auth.authenticated_request=blocked
    monkeypatch.setitem(sys.modules,'tools.mcel_functional_auth',auth)
    args=['--new-roundtrip','--watch','on-demand','--authorize-provision','--authorize-enrollment','--authorize-test-mail']
    assert s.main(args)==1
    new=json.loads((private/'pair.json').read_text())
    assert new['previous_run_id']==RUN and new['run_id']!=RUN and new['checks']=={}
    assert new['mailboxes']=={'mailpal':A,'atomicmail':B}
    assert json.loads((private/('pair-'+RUN+'.json')).read_text())==old


@pytest.mark.parametrize('action',['status','list','detail'])
def test_mailpal_reads_retry_transient_only(action):
    journal={}; calls=[]; sleeps=[]
    def call(payload):
        calls.append(payload)
        if len(calls)<3: raise s.b.Blocked('EMAIL_API_REFUSED_HTTP_502')
        return {'ok':True}
    read=s.retry_mailpal_reads(call,journal,lambda:None,sleep=sleeps.append)
    assert read({'action':action})=={'ok':True}
    assert len(calls)==3 and sleeps==[2,5]
    assert journal['mailpal_read_diagnostics']=={'last_failure':{'action':action,'error':'EMAIL_API_REFUSED_HTTP_502'},'transient_failures':2,'recovered':True}


@pytest.mark.parametrize('action,code,count',[('send','EMAIL_API_REFUSED_HTTP_502',1),('enroll','EMAIL_API_REFUSED_HTTP_502',1),('list','EMAIL_API_REFUSED_HTTP_403',1),('list','EMAIL_API_REFUSED_HTTP_502',3)])
def test_mailpal_read_retry_refuses_writes_and_permanent_errors(action,code,count):
    calls=[]; journal={}
    def call(payload):
        calls.append(payload); raise s.b.Blocked(code)
    with pytest.raises(s.b.Blocked,match=code): s.retry_mailpal_reads(call,journal,lambda:None,sleep=lambda _:None)({'action':action})
    assert len(calls)==count


@pytest.mark.parametrize('variant,expected',[('matching',1),('wrong-body',0),('wrong-sender',0),('empty',0)])
def test_mailpal_direct_inbox_readonly(variant,expected):
    from email.message import EmailMessage
    subject='Re: MCEL public smoke '+RUN; body='reply'
    msg=EmailMessage(); msg['Subject']=subject; msg['From']=B if variant!='wrong-sender' else 'wrong@example.com'; msg['To']=A; msg['Message-ID']='<test@example.com>'; msg.set_content(body if variant!='wrong-body' else 'other')
    class IMAP:
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def login(self,user,password): assert user==A and password=='secret'; return 'OK',[]
        def select(self,folder,readonly=False): assert folder=='INBOX' and readonly; return 'OK',[]
        def uid(self,op,*args):
            if op=='SEARCH': assert args[-1]=='"'+subject+'"'; return 'OK',[b'' if variant=='empty' else b'1']
            assert op=='FETCH' and args==(b'1','(BODY.PEEK[]<0.262145>)')
            return 'OK',[(b'1',msg.as_bytes()),b')']
    def connect(host,port,**kwargs):
        assert host=='imap.mailpal.com' and port==993 and kwargs['ssl_context'].check_hostname
        return IMAP()
    result=s.diagnose_mailpal_inbox(s.MailPal.profile(A,'secret'),B,subject,body,connect=connect)
    assert result['matching_inbox_messages']==expected
    assert result['mcel_receive']=='NOT_CERTIFIED_BY_DIRECT_IMAP'
    assert result['public_delivery']==('PASS' if expected else 'NOT_OBSERVED')


def test_resume_submitted_reply_recovers_gateway_read_without_resend(monkeypatch):
    journal={'run_id':RUN,'checks':{'mailpal-enrollment':'PASS','mailpal-submit':'PASS','atomic-inbox':'PASS','atomic-reply':'PASS'},'mailpal_account':'id','delivery_seconds':{'mailpal-to-atomic':15.23}}
    actions=[]
    def call(payload):
        action=payload['action']; actions.append(action)
        if action=='status': return {'senders':{'id':{'email':A}}}
        if action=='list':
            if actions.count('list')==1: raise s.b.Blocked('EMAIL_API_REFUSED_HTTP_502')
            assert payload['account']=='id' and payload['folder']=='inbox'
            return {'messages':[{'id':'1','account':'id','subject':'Re: MCEL public smoke '+RUN}]}
        if action=='detail': return {'subject':'Re: MCEL public smoke '+RUN,'sender':B,'to':A,'body':'MCEL controlled agent test '+RUN+' reply','message_id':'reply@example.com'}
        pytest.fail('unexpected write: '+action)
    at=SimpleNamespace(username='mcsmoke123',inbox=lambda:None,received=lambda *a:{'messageId':['original@example.com']},reply=lambda *a:pytest.fail('unexpected resend'))
    original=s.retry_mailpal_reads
    monkeypatch.setattr(s,'retry_mailpal_reads',lambda call,j,save:original(call,j,save,sleep=lambda _:None))
    s.exercise(call,at,s.MailPal.profile(A,'secret'),journal,lambda:None,30)
    assert actions==['status','list','list','detail','status']
    assert journal['checks']['mailpal-inbox']==journal['checks']['atomic-public-address-roundtrip']=='PASS'
    assert journal['delivery_seconds']['mailpal-to-atomic']==15.23


@pytest.mark.parametrize('variant',['junk','altered-body','none','incomplete'])
def test_mailpal_folder_diagnostic(variant):
    from email.message import EmailMessage
    subject='Re: MCEL public smoke '+RUN; body='MCEL controlled agent test '+RUN+' reply'
    msg=EmailMessage(); msg['Subject']=subject; msg['From']=B; msg['To']=A; msg['Message-ID']='<test@example.com>'
    msg.set_content(body if variant!='altered-body' else body+'\nextra')
    class IMAP:
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def login(self,user,password): assert user==A and password=='secret'; return 'OK',[]
        def list(self):
            return 'OK',[b'(\\HasNoChildren) "/" INBOX',b'(\\Junk) "/" "Junk Mail"',b'(\\Noselect) "/" Parent']+([b'invalid'] if variant=='incomplete' else [])
        def select(self,name,readonly=False):
            assert readonly and name in (b'INBOX',b'"Junk Mail"'); self.folder=name; return 'OK',[]
        def uid(self,op,*args):
            if op=='SEARCH':
                assert args[-1]=='"'+RUN+'"'
                return 'OK',[b'1' if self.folder==b'"Junk Mail"' and variant in ('junk','altered-body') else b'']
            assert op=='FETCH' and args==(b'1','(BODY.PEEK[]<0.262145>)')
            return 'OK',[(b'1',msg.as_bytes()),b')']
    result=s.diagnose_mailpal_folders(s.MailPal.profile(A,'secret'),B,subject,body,connect=lambda *a,**kw:IMAP())
    assert result['search_complete']==(variant!='incomplete')
    assert result['exact_matches_across_folders']==(variant=='junk')
    assert result['mcel_receive']=='NOT_CERTIFIED_BY_DIRECT_IMAP'
    if variant in ('junk','altered-body'):
        c=result['folders'][1]['candidates'][0]
        assert c['body_marker_present'] and c['checks']['body_matches']==(variant=='junk')

@pytest.fixture
def mailpal_recovery(tmp_path, monkeypatch):
    import sys
    from types import ModuleType
    mp=s.MailPal(tmp_path/'mailpal','local-model')
    mp.credential.write_text(json.dumps({'identity':'saved'}))
    calls=[]
    sdk=ModuleType('oneid'); credentials=ModuleType('oneid.credentials')
    credentials.get_credentials_directory=lambda:mp.sdk_dir
    sdk.enroll=lambda **kw:pytest.fail('must never enroll again')
    sdk.mailpal=SimpleNamespace()
    monkeypatch.setitem(sys.modules,'oneid',sdk)
    monkeypatch.setitem(sys.modules,'oneid.credentials',credentials)
    def persisted():
        mp.credential.write_text(json.dumps({'identity':'saved','mailpal_email':A,'mailpal_app_password':'secret'}))
        return SimpleNamespace(primary_email=A,app_password='secret')
    return mp,sdk,calls,persisted


def test_mailpal_recovers_already_activated_identity(mailpal_recovery):
    mp,sdk,calls,persisted=mailpal_recovery
    sdk.mailpal.activate=lambda **kw:(calls.append(kw) or persisted())
    ledger={'identity-enroll':'PASS','mailbox-activate':'ATTEMPTED'}
    assert mp.provision(ledger,recover_activation=True)['email']==A
    assert calls==[{}] and ledger['mailbox-activate']=='PASS'


def test_mailpal_recovery_uses_only_new_challenge(mailpal_recovery,monkeypatch):
    mp,sdk,calls,persisted=mailpal_recovery
    def activate(**kw):
        calls.append(kw)
        if not kw: return SimpleNamespace(challenge_token='fresh',prompt='question')
        assert kw=={'challenge_token':'fresh','challenge_answer':'answer'}
        return persisted()
    sdk.mailpal.activate=activate
    monkeypatch.setattr(s,'answer_challenge',lambda *a:'answer')
    ledger={'identity-enroll':'PASS','mailbox-activate':'ATTEMPTED'}
    assert mp.provision(ledger,recover_activation=True)['email']==A
    assert len(calls)==2 and ledger['activation-answer']=='PASS'


def test_mailpal_recovery_refuses_active_account_without_password(mailpal_recovery):
    mp,sdk,calls,persisted=mailpal_recovery
    sdk.mailpal.activate=lambda **kw:SimpleNamespace(primary_email=A)
    ledger={'identity-enroll':'PASS','mailbox-activate':'ATTEMPTED'}
    with pytest.raises(s.b.Blocked,match='MAILPAL_ACTIVE_ACCOUNT_PASSWORD_UNAVAILABLE'):
        mp.provision(ledger,recover_activation=True)
    assert ledger['mailbox-activate']=='ATTEMPTED'


def test_mailpal_smoke_keeps_uncertain_activation_guard(mailpal_recovery):
    mp,sdk,calls,persisted=mailpal_recovery
    sdk.mailpal.activate=lambda **kw:pytest.fail('not authorized for recovery')
    with pytest.raises(s.b.Blocked,match='MAILPAL_ACTIVATION_UNCERTAIN_NO_RETRY'):
        mp.provision({'identity-enroll':'PASS','mailbox-activate':'ATTEMPTED'})
