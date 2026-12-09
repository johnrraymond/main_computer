"""CM03 backend and real native browser navigation (remote APIs simulated)."""
import json
from unittest.mock import Mock
import pytest
from main_computer import mcel_email_managed_servers as m, mcel_email_coolify_deployment as d, mcel_email_rfc as r
from main_computer.mcel_email_mailbox_admin_service import Store, Refused
from main_computer.mcel_email_application import render_email_page
from test_mcel_email_native import browser, page, wait_view, nav

OP='a'*24
PLACE={'server_uuid':'server-123','project_uuid':'project-123','environment_uuid':'environment-123','environment_name':'mail','environment_id':7}
DOMAIN='sample-mail.example.dev'
ADDR='person@'+DOMAIN
BOOT='cm02-'+OP+'@'+DOMAIN

@pytest.fixture
def managed(tmp_path,monkeypatch):
    monkeypatch.setattr(m.g,'private_state',lambda root:tmp_path/'private'/'service.json')
    plan=d.make_plan(OP,'coolify-b','testnet',33,'http://controller.internal:8000',PLACE,DOMAIN,'mail.'+DOMAIN,'192.0.2.5',{'imap':993,'tls':465,'starttls':587},managed=True)
    plan['display_name']='My server'
    j=d.Journal(tmp_path,OP);j.create(plan)
    j.set(state='READY',create_intent=True,start_intent=True,resource='service-123')
    return tmp_path,j


def test_managed_compose_domain_scoped_and_public_projection(managed):
    root,j=managed; spec=d.spec_for(j);svc=spec['services']['mail-admin'];assert svc['environment']['MC_DOMAIN']==DOMAIN
    assert spec['services']['mailserver']['ports']==['25:25','465:465','587:587','993:993']
    assert 'docker.sock' not in json.dumps(spec);assert '/etc/letsencrypt/live/mail.'+DOMAIN+'/fullchain.pem'==svc['environment']['MC_CERT_PATH']
    for secret in (j.data['password'],j.data['admin_token']):assert secret not in json.dumps(m.operation(root,{'action':'rfc-cm03-list'},'session'))
    assert len(m.journals(root))==1


def test_admin_scope_and_reserved_bootstrap(tmp_path):
    import hashlib
    password='secret-boot'; token='administrative-token'; (tmp_path/'postfix-accounts.cf').write_text(BOOT+'|'+r.password_hash(password)+'\n')
    store=Store(tmp_path,BOOT,None,None,hashlib.sha256(token.encode()).hexdigest(),DOMAIN)
    assert store.execute(token,'identities',{})==(200,{'identities':[BOOT]})
    h=r.password_hash('next-password');assert store.execute(token,'add',{'email':ADDR,'hash':h})==(200,{'changed':True})
    with pytest.raises(Refused):store.execute(token,'add',{'email':'person@other.dev','hash':h})
    with pytest.raises(Refused):store.execute(token,'reset',{'email':BOOT,'hash':h})
    assert store.execute(token,'reset',{'email':ADDR,'hash':h})==(200,{'changed':True})
    assert store.execute('invalid','identities',{})[0]==403


def test_provision_does_not_enroll_and_recovery_does_not_repeat(managed,monkeypatch):
    root,j=managed;remote=Mock();remote.identities.side_effect=[{BOOT},{BOOT,ADDR}]
    monkeypatch.setattr(m,'admin',lambda j:remote);monkeypatch.setattr(m,'connected',lambda *_:False)
    monkeypatch.setattr(d,'login',lambda *_:True)
    monkeypatch.setattr(m.g,'operation',Mock(side_effect=AssertionError('must not enroll')))
    m.mailbox(root,j,'create-mailbox',ADDR);assert remote.change.call_count==1
    assert j.data['managed_mailboxes'][ADDR]['state']=='READY';assert not m.g.operation.called
    with pytest.raises(r.RFCError,match='RECOVERY'):m.mailbox(root,j,'create-mailbox',ADDR)
    assert remote.change.call_count==1
    assert j.data['managed_mailboxes'][ADDR]['password'] not in json.dumps(m.public(root,j))


def test_pending_operation_recovers_by_observation(managed,monkeypatch):
    root,j=managed;remote=Mock();remote.identities.return_value={BOOT};remote.change.side_effect=OSError('lost response')
    monkeypatch.setattr(m,'admin',lambda j:remote);monkeypatch.setattr(m,'connected',lambda *_:False)
    monkeypatch.setattr(d,'login',lambda *_:True)
    with pytest.raises(OSError):m.mailbox(root,j,'create-mailbox',ADDR)
    j=m.journal(root,OP);assert j.data['managed_mailboxes'][ADDR]['state']=='PENDING'
    remote.identities.return_value={BOOT,ADDR};m.mailbox(root,j,'recover-mailbox',ADDR)
    assert remote.change.call_count==1 and j.data['managed_mailboxes'][ADDR]['state']=='READY'


def test_existing_account_reset_is_refused(managed,monkeypatch):
    root,j=managed;remote=Mock();monkeypatch.setattr(m,'admin',lambda j:remote);monkeypatch.setattr(m,'connected',lambda *_:True)
    with pytest.raises(r.RFCError,match='EXISTING_ENROLLMENT'):m.mailbox(root,j,'reset-mailbox',ADDR)
    assert not remote.change.called


def test_enrollment_consumes_protected_credential_without_admin(managed,monkeypatch):
    root,j=managed;pw='generated-secret';j.set(admin_token=None,managed_mailboxes={ADDR:{'state':'READY','password':pw}})
    monkeypatch.setattr(m,'connected',lambda *_:False);monkeypatch.setattr(d,'login',lambda *args: args[-1]==pw)
    def enroll(root,request,local_only=False):
        if request['action']=='status':return {'ok':True,'senders':{}}
        assert request['password']==pw and request['email']==ADDR and local_only
        return {'ok':True,'account':'account-123'}
    monkeypatch.setattr(m.g,'operation',enroll)
    assert m.enroll(root,j,ADDR,'')=={'ok':True,'account':'account-123'}
    assert j.data['managed_mailboxes'][ADDR]=={'state':'ENROLLED'}


def test_exact_confirmation_and_disposable_exclusion(managed):
    root,j=managed
    with pytest.raises(r.RFCError,match='EXACT_SERVER_CONFIRMATION'):m.operation(root,{'action':'rfc-cm03-undeploy','server_id':OP,'confirm':True,'confirmation':'wrong'},'session')
    other=d.Journal(root,'b'*24);plan=d.make_plan('b'*24,'coolify-b','testnet',33,'http://controller.internal:8000',PLACE,DOMAIN,'mail.'+DOMAIN,'192.0.2.5',d.DEFAULT_PORTS);other.create(plan)
    assert [v['id'] for v in m.operation(root,{'action':'rfc-cm03-list'},'session')['servers']]==[OP]
    with pytest.raises(r.RFCError,match='NOT_FOUND'):m.journal(root,'b'*24)


def mock_managed(page):
    page.evaluate('''()=>{const original=window.fetch;
      const srv={id:'managed-1',name:'My Mail Server',domain:'example.test',host:'mail.example.test',controller:'coolify-b',network:'testnet',state:'READY',authority:true,bootstrap_email:'admin@example.test',placement:{environment_name:'mail'},ports:{imap:993,tls:465,starttls:587},pending:{},checks:{'smtp-imap-tls-readiness':'PASS'},task:{}};
      window.cm03={srv,ids:['admin@example.test','support@example.test'],calls:[],controllers:[{name:'coolify-b',network:'testnet',url:'https://example.test'}]};
      window.fetch=async(url,options)=>{const q=JSON.parse(options.body);if(!q.action.startsWith('rfc-cm03-'))return original(url,options);const x=window.cm03;x.calls.push(q.action);let result={ok:true};switch(q.action.slice(9)){
       case 'list':result.servers=[x.srv];result.legacy=[];break;
       case 'identities':result.identities=x.ids;result.server=x.srv;break;
       case 'controllers':result.controllers=x.controllers;result.generation=33;break;
       case 'register':x.controllers.push({name:q.name,network:q.network,url:q.url});result.controllers=x.controllers;result.generation=34;break;
       case 'discover':result.servers=[{uuid:'s',name:'localhost'}];result.projects=[{uuid:'p',name:'My first project'}];result.environments=q.project_uuid?[{uuid:'e',name:'mail'}]:[];break;
       case 'prepare':x.prepared={...x.srv,id:'new',name:q.name,domain:q.domain,host:q.host,state:'PREPARED',create_intent:false};result.server=x.prepared;break;
       case 'deploy':x.prepared.state='READY';x.prepared.task={state:'PASS',action:'deploy'};result.server=x.prepared;break;
       case 'create-mailbox':x.ids.push(q.email);x.srv.pending[q.email]='READY';x.srv.task={state:'RUNNING',action:'create-mailbox'};result.server=x.srv;break;
       case 'status':x.srv.task={state:'PASS',action:'create-mailbox'};result.server=x.srv;break;
       case 'enroll':if(q.email!=='person@example.test'||q.password)throw Error('expected protected credential');window.testMail.senders.managed={email:q.email,default_identity:''};result.account='managed';break;
       default:throw Error(q.action);
      }return {ok:true,json:async()=>JSON.parse(JSON.stringify(result))};};}''')


def test_direct_nav_and_return_to_original_mail(page):
    mock_managed(page)
    page.evaluate("()=>{window.testMail.senders={alpha:{email:'alpha@example.test',default_identity:''}}}")
    page.set_content(render_email_page());wait_view(page,'mail')
    page.locator('[data-select-key="servers"]').click();wait_view(page,'servers')
    area=page.locator('.cm03-workarea');area.get_by_text('support@example.test',exact=True).wait_for()
    assert not area.get_by_role('button',name='Return to email address setup').count()
    assert not page.locator('[data-mcel-node="surface-node:email.message-list"]').is_visible()
    page.locator('[data-select-key="account:alpha"]').click();wait_view(page,'mail')
    assert not area.is_visible();assert page.locator('[data-mcel-node="surface-node:email.message-list"]').is_visible()


def test_missing_mailbox_workflow_separate_enrollment(page):
    mock_managed(page);page.set_content(render_email_page());wait_view(page,'add')
    page.get_by_role('button',name='Advanced',exact=True).click();page.get_by_role('button',name='Other',exact=True).click()
    node=page.locator('[data-mcel-node="surface-node:email.add-other-account"]');form=node.locator('form')
    form.locator('[name=email]').fill('person@example.test');form.locator('[name=imap_host]').fill('old.example.test')
    node.get_by_role('button',name='My Mail Servers',exact=True).click();wait_view(page,'servers');area=page.locator('.cm03-workarea')
    area.get_by_role('button',name='Create requested mailbox').click();assert area.locator('[data-cm-field=mailbox]').input_value()=='person@example.test'
    page.on('dialog',lambda dialog:dialog.accept());area.get_by_role('button',name='Create Mailbox',exact=True).click()
    area.get_by_text('person@example.test selected for connection.').wait_for(timeout=10000)
    assert page.evaluate("!window.cm03.calls.includes('rfc-cm03-enroll')")
    area.get_by_role('button',name='Return to email address setup').click();wait_view(page,'add')
    assert form.locator('[name=email]').input_value()=='person@example.test';assert form.locator('[name=imap_host]').input_value()=='old.example.test'
    node.get_by_role('button',name='Connect managed mailbox').click();wait_view(page,'mail')
    assert 'person@example.test' in nav(page)
    assert page.evaluate("window.cm03.calls.filter(x=>x==='rfc-cm03-create-mailbox').length===1")


def test_add_controller_and_prepare_deploy(page):
    mock_managed(page);page.set_content(render_email_page());wait_view(page,'add')
    page.locator('[data-select-key="servers"]').click();wait_view(page,'servers');area=page.locator('.cm03-workarea')
    area.get_by_role('button',name='Add Mail Server',exact=True).click()
    area.get_by_role('button',name='Add Coolify',exact=True).click()
    area.locator('[data-cm-field=reg-name]').fill('coolify-c');area.locator('[data-cm-field=reg-url]').fill('https://controller.example.test');area.locator('[data-cm-field=reg-token]').fill('dummy-token-123')
    area.get_by_role('button',name='Add Coolify',exact=True).last.click()
    area.locator('[data-cm-field=controller]').wait_for();assert area.locator('[data-cm-field=controller]').input_value()=='testnet/coolify-c'
    assert page.evaluate("!window.cm03.calls.includes('rfc-cm03-deploy')")
    for key,value in {'name':'New Mail','domain':'other.example.test','host':'mail.other.example.test'}.items():area.locator('[data-cm-field='+key+']').fill(value)
    area.get_by_role('button',name='Discover placement').click();area.get_by_role('button',name='Discover environments').click();area.get_by_role('button',name='Validate configuration').click()
    area.get_by_role('button',name='Deploy Mail Server').wait_for();page.on('dialog',lambda dialog:dialog.accept());area.get_by_role('button',name='Deploy Mail Server').click()
    area.get_by_text('Last verified ready',exact=True).last.wait_for()
    assert page.evaluate("window.cm03.calls.includes('rfc-cm03-prepare')&&window.cm03.calls.includes('rfc-cm03-deploy')")


def test_uncertain_enrollment_is_only_reconciled(managed,monkeypatch):
    root,j=managed;pw='protected-new-secret';j.set(managed_mailboxes={ADDR:{'state':'READY','password':pw}})
    monkeypatch.setattr(d,'login',lambda *a:True)
    senders={}
    def op(root,p,local_only=False):
        if p['action']=='status':return {'ok':True,'senders':dict(senders)}
        senders['new-account']={'email':ADDR};raise OSError('lost response')
    remote=Mock(side_effect=op);monkeypatch.setattr(m.g,'operation',remote)
    with pytest.raises(OSError):m.enroll(root,j,ADDR,'')
    j=m.journal(root,OP);assert j.data['managed_mailboxes'][ADDR]['state']=='ENROLL_INTENT'
    assert m.enroll(root,j,ADDR,'')=={'ok':True,'account':'new-account'}
    assert sum(c.args[1]['action']=='enroll' for c in remote.call_args_list)==1


def test_registration_is_generation_bound_and_no_deployment(monkeypatch,tmp_path):
    from tools.seh_control import identity as st
    document={'networks':{'testnet':{}}}
    def mutate(root,network,generation,op,transform):
        assert network=='testnet' and generation==33
        transform(document,33,tmp_path)
    mm=Mock(side_effect=mutate);monkeypatch.setattr(st,'mutate',mm)
    monkeypatch.setattr(m,'controllers',lambda root:{'ok':True,'controllers':[],'generation':34})
    request={'action':'rfc-cm03-register','name':'coolify-c','network':'testnet','generation':33,'url':'http://controller.internal:8000','password':'test-opaque-token'}
    with pytest.raises(r.RFCError,match='HTTP_CONFIRMATION_REQUIRED'):m.operation(tmp_path,request,'session')
    assert not mm.called
    assert m.operation(tmp_path,{**request,'confirm_http':True},'session')['ok']
    assert document['networks']['testnet']['coolify']['controllers']['coolify-c']['api_token']=='test-opaque-token'
    assert 'sehs' not in document['networks']['testnet']


def test_worker_calls_proven_lifecycle_and_preserves_deployment(managed,monkeypatch):
    root,j=managed;j.set(state='PREPARED',create_intent=False,start_intent=False,resource=None)
    client=Mock();monkeypatch.setattr(m,'binding',lambda *a,**kw:client)
    def deploy(c,j,timeout,*,host_prerequisites_confirmed):
        assert c is client and host_prerequisites_confirmed
        j.set(state='READY',create_intent=True,start_intent=True,resource='service-123')
    deploy_mock=Mock(side_effect=deploy);monkeypatch.setattr(d,'deploy',deploy_mock)
    monkeypatch.setattr(d,'roundtrip',Mock());monkeypatch.setattr(d,'undeploy',Mock())
    a=Mock();a.identities.return_value={BOOT};monkeypatch.setattr(m,'admin',lambda j:a)
    m.work(root,OP,'deploy','',True)
    assert m.journal(root,OP).data['cm03_task']=={'action':'deploy','state':'PASS'}
    assert deploy_mock.call_count==1 and d.roundtrip.call_count==1 and not d.undeploy.called
