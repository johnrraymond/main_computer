"""CM04 fixture-only native campaign; no real remote mutations."""
import json
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from tools import mcel_email_managed_acceptance as h
from main_computer import mcel_email_coolify_deployment as d, mcel_email_managed_servers as m
TAG='a'*24;DOMAIN='cm02-'+TAG+'.test';HOST='mail.'+DOMAIN;IP='144.126.212.9'
PLACE={'server_uuid':'server-1','project_uuid':'project-1','environment_uuid':'env-1','environment_name':'mail','environment_id':7}

@pytest.fixture
def state(tmp_path,monkeypatch):
    monkeypatch.setattr(h.g,'private_state',lambda _:tmp_path/'private'/'service.json')
    return tmp_path


def plan():
    p=d.make_plan(TAG,'coolify-b','testnet',33,'http://'+IP+':8000',PLACE,DOMAIN,HOST,IP,d.DEFAULT_PORTS,fixture_endpoint=IP)
    p.update(managed=True,admin_port=d.ADMIN_PORT,display_name='CM04 '+TAG)
    return p


def test_fixture_native_prepare_and_enrollment(state,monkeypatch):
    c=Mock();c.url='http://'+IP+':8000';c.request.return_value={'uuid':PLACE['server_uuid'],'name':'localhost','ip':'127.0.0.1'};c.services.return_value=[]
    monkeypatch.setattr(m,'client',lambda *args:(c,{},33,'testnet'))
    monkeypatch.setattr(d,'placement',lambda *args:PLACE);monkeypatch.setattr(d,'external_ports_free',lambda *args:None)
    monkeypatch.setattr(m.r,'registry',lambda *args:(None,{}))
    result=m.prepare(state,{'controller':'coolify-b','network':'testnet','name':'CM04 '+TAG,'domain':DOMAIN,'host':HOST,'tls_mode':'fixture-ca'},'owner')['server']
    assert result['id']==TAG and result['connection_host']==IP and result['ports']==d.DEFAULT_PORTS and result['mx_port'] is None
    j=m.journal(state,TAG);spec=d.spec_for(j);assert spec['services']['mail-admin']['environment']['MC_DOMAIN']==DOMAIN
    assert spec['services']['mailserver']['ports']==['19465:465','19587:587','19993:993']
    assert '/etc/letsencrypt' not in json.dumps(spec)
    assert j.data['plan']['fixture_ca'] not in json.dumps(result)
    j.set(state='READY');email='user@'+DOMAIN;j.set(managed_mailboxes={email:{'state':'READY','password':'dummy'}})
    monkeypatch.setattr(d,'login',lambda *args:True)
    def operation(root,p,local_only=False):
        if p['action']=='status':return {'senders':{}}
        assert p['imap_host']==p['smtp_host']==IP and p['imap_port']==19993 and p['smtp_port']==19465
        return {'ok':True,'account':'test-account'}
    monkeypatch.setattr(m.g,'operation',operation)
    assert m.enroll(state,j,email,'')['account']=='test-account'


def test_fixture_mode_rejects_arbitrary_domain(state,monkeypatch):
    c=Mock();c.url='http://'+IP+':8000';c.request.return_value={'uuid':PLACE['server_uuid'],'name':'localhost','ip':'127.0.0.1'}
    monkeypatch.setattr(m,'client',lambda *args:(c,{},33,'testnet'));monkeypatch.setattr(d,'placement',lambda *args:PLACE)
    with pytest.raises(m.r.RFCError,match='FIXTURE_DOMAIN_REQUIRED'):
        m.prepare(state,{'controller':'coolify-b','name':'Wrong','domain':'example.dev','host':'mail.example.dev','tls_mode':'fixture-ca'},'owner')


@pytest.fixture
def prior_service(state,monkeypatch):
    remote=d.Journal(state,TAG);remote.create(plan());remote.set(create_intent=True,resource='resource-1',state='READY')
    j=h.Journal(state,TAG,{'tag':TAG,'controller':'coolify-b','network':'testnet','domain':DOMAIN,'placement':PLACE,'ip':IP,'prepare_intent':True,'cleanup_verified':True,'server_id':TAG})
    item={'uuid':'resource-1','name':'mc-rfc-'+TAG,'description':remote.data['plan']['description'],'environment_id':PLACE['environment_id'],**{k:PLACE[k] for k in ('server_uuid','project_uuid','environment_uuid')}}
    present={'value':True};c=Mock()
    c.services.side_effect=lambda:[dict(item)] if present['value'] else []
    def request(method,path,**kw):
        if method=='DELETE':
            assert path.startswith('/services/resource-1?') and present['value']
            # Durable delete intent must precede the remote request.
            assert d.Journal(state,TAG).data['delete_intent'] is True
            present['value']=False;return {}
        assert method=='GET'
        if path=='/services/resource-1':return dict(item) if present['value'] else None
        if path=='/servers/server-1/resources':return [{'uuid':'resource-1'}] if present['value'] else []
        raise AssertionError(path)
    c.request.side_effect=request
    monkeypatch.setattr(m,'binding',lambda *_:c)
    monkeypatch.setattr(h.g,'operation',lambda *args,**kwargs:{'senders':{'incumbent':{'email':'existing@example.com'}}})
    return j,c,item,present


def deletions(c):return [x.args[1] for x in c.request.call_args_list if x.args[0]=='DELETE']


def test_previous_service_automatically_removed(state,prior_service):
    j,c,item,present=prior_service
    h.reconcile_previous(state,j,1)
    assert not present['value'] and d.Journal(state,TAG).data['state']=='REMOVED'
    assert len(deletions(c))==1
    from urllib.parse import parse_qs,urlsplit
    assert parse_qs(urlsplit(deletions(c)[0]).query)=={'delete_volumes':['true'],'delete_configurations':['true'],'delete_connected_networks':['false'],'docker_cleanup':['false']}
    h.reconcile_previous(state,j,1)
    assert len(deletions(c))==1


def test_previous_manual_removal_reconciled(state,prior_service):
    j,c,item,present=prior_service;present['value']=False
    h.reconcile_previous(state,j,1)
    assert not deletions(c) and d.Journal(state,TAG).data['state']=='REMOVED'


def test_previous_delete_intent_observation_only(state,prior_service):
    j,c,item,present=prior_service;d.Journal(state,TAG).set(delete_intent=True,state='DELETE_INTENT')
    with pytest.raises(h.r.RFCError,match='COOLIFY_RESOURCE_REMAINS'):h.reconcile_previous(state,j,0)
    assert not deletions(c) and present['value']
    present['value']=False;h.reconcile_previous(state,j,1)
    assert not deletions(c) and d.Journal(state,TAG).data['state']=='REMOVED'


@pytest.mark.parametrize('field,value',[('description','foreign'),('environment_id',999),('server_uuid','foreign'),('uuid','foreign')])
def test_previous_service_identity_mismatch_refused(state,prior_service,field,value):
    j,c,item,present=prior_service;item[field]=value
    with pytest.raises(h.r.RFCError):h.reconcile_previous(state,j,0)
    assert not deletions(c) and present['value']


def test_previous_incomplete_cleanup_refused(state,prior_service):
    j,c,item,present=prior_service;j.set(cleanup_verified=False)
    with pytest.raises(h.f.Blocked,match='PRIOR_CLEANUP_REQUIRED'):h.reconcile_previous(state,j,1)
    assert not deletions(c) and present['value']



def test_previous_uncertain_delete_is_not_replayed(state,prior_service):
    j,c,item,present=prior_service
    request=c.request.side_effect
    def disconnect(method,path,**kw):
        if method=='DELETE':raise ConnectionError('request outcome unknown')
        return request(method,path,**kw)
    c.request.side_effect=disconnect
    with pytest.raises(ConnectionError):h.reconcile_previous(state,j,1)
    assert d.Journal(state,TAG).data['delete_intent'] is True
    with pytest.raises(h.r.RFCError,match='COOLIFY_RESOURCE_REMAINS'):h.reconcile_previous(state,j,0)
    assert len(deletions(c))==1


def test_previous_missing_resource_uuid_refused(state,prior_service):
    j,c,item,present=prior_service;d.Journal(state,TAG).set(resource=None)
    with pytest.raises(h.f.Blocked,match='PREVIOUS_DEPLOYMENT_OUTCOME_UNCERTAIN'):h.reconcile_previous(state,j,1)
    assert not deletions(c)


def test_previous_journal_placement_mismatch_refused(state,prior_service):
    j,c,item,present=prior_service;j.set(placement={**PLACE,'environment_id':999})
    with pytest.raises(h.f.Blocked,match='PREVIOUS_SERVER_OWNERSHIP_UNVERIFIED'):h.reconcile_previous(state,j,1)
    assert not deletions(c)


def test_other_controller_incomplete_local_cleanup_still_blocks(state,prior_service):
    j,c,item,present=prior_service;j.set(cleanup_verified=False)
    with pytest.raises(h.f.Blocked,match='PRIOR_CLEANUP_REQUIRED'):h.check_prior(state,'coolify-a','mainnet',1)
    assert not deletions(c)


def test_previous_connected_mailbox_refused(state,prior_service,monkeypatch):
    j,c,item,present=prior_service
    monkeypatch.setattr(h.g,'operation',lambda *args,**kwargs:{'senders':{'new':{'email':'user@'+DOMAIN}}})
    with pytest.raises(h.f.Blocked,match='PREVIOUS_HOSTED_ACCOUNTS_CONNECTED'):h.reconcile_previous(state,j,1)
    assert not deletions(c) and present['value']


def test_previous_running_operation_refused(state,prior_service):
    j,c,item,present=prior_service;d.Journal(state,TAG).set(cm03_task={'state':'RUNNING'})
    with pytest.raises(h.f.Blocked,match='PREVIOUS_OPERATION_UNCERTAIN'):h.reconcile_previous(state,j,1)
    assert not deletions(c) and present['value']


def test_prior_cleanup_scoped_to_selected_controller_and_network(state,prior_service):
    j,c,item,present=prior_service
    h.check_prior(state,'coolify-a','mainnet',1)
    h.check_prior(state,'coolify-b','mainnet',1)
    assert not deletions(c) and present['value']
    h.check_prior(state,'coolify-b','testnet',1)
    assert len(deletions(c))==1 and not present['value']



def test_local_cleanup_never_deletes_remote(state,monkeypatch):
    j=h.Journal(state,TAG,{'tag':TAG,'controller':'coolify-b','prepare_intent':True,'enrollment_attempts':['a@'+DOMAIN],'baseline':{},'gofer_identity':{}})
    monkeypatch.setattr(h.f,'remove_accounts',Mock());monkeypatch.setattr(h,'remove_trust',Mock());monkeypatch.setattr(h.f,'client',lambda *_:SimpleNamespace(sending_accounts=lambda:{}));monkeypatch.setattr(h,'gofer_identity',lambda _: {})
    remote=Mock(side_effect=AssertionError('remote cleanup forbidden'));monkeypatch.setattr(d,'undeploy',remote);monkeypatch.setattr(m,'binding',remote)
    report=h.Report(state,TAG);h.cleanup(state,j,report)
    assert j.data['cleanup_verified'] and report.data['remote_cleanup']=='RETAINED_UNTIL_NEXT_AUTHORIZED_RUN' and not remote.called


def test_cleanup_does_not_remove_ca_if_accounts_remain(state,monkeypatch):
    j=h.Journal(state,TAG,{'tag':TAG,'enrollment_attempts':['a@'+DOMAIN]});monkeypatch.setattr(h.f,'remove_accounts',Mock(side_effect=h.f.Blocked('GOFER_BLOCKED')));remove=Mock();monkeypatch.setattr(h,'remove_trust',remove)
    with pytest.raises(h.f.Blocked,match='GOFER_BLOCKED'):h.cleanup(state,j,h.Report(state,TAG))
    assert not remove.called


def test_fixture_trust_refuses_foreign_ca(state,monkeypatch):
    j=h.Journal(state,TAG,{'tag':TAG,'ca_attempted':True,'fixture_ca':'expected','gofer_identity':{}})
    monkeypatch.setattr(h,'trust_target',lambda *_:({},'container','/ca.crt'));monkeypatch.setattr(h,'trust_absent',lambda *_:False)
    docker=Mock(return_value='foreign');monkeypatch.setattr(h.g,'docker',docker)
    with pytest.raises(h.f.Blocked,match='CA_OWNERSHIP_UNVERIFIED'):h.remove_trust(state,j)
    assert docker.call_count==1 and 'cat' in docker.call_args.args


def test_cli_requires_explicit_restart_authority():
    with pytest.raises(SystemExit) as e:h.main(['--host','coolify-b','--authorize-disposable-writes'])
    assert e.value.code==2

# Drive the actual CM03 native renderer using an isolated simulated backend.
from test_mcel_email_native import browser, page, wait_view

def test_native_deploy_harness_browser(page,tmp_path,monkeypatch):
    from main_computer.mcel_email_application import render_email_page
    from tools.mcel_email_full_functional_acceptance import UI
    uid=TAG
    j=SimpleNamespace(data={'tag':TAG,'controller':'coolify-b','network':'testnet','name':'CM04 '+TAG,'domain':DOMAIN,'host':HOST,'ip':IP})
    j.set=lambda **kw:j.data.update(kw)
    page.evaluate("""([place,domain,host,uid,name,ports])=>{const original=window.fetch;window.cm04={calls:[],server:null};window.fetch=async(url,options)=>{const q=JSON.parse(options.body),x=window.cm04;if(!q.action.startsWith('rfc-cm03-'))return original(url,options);let result={ok:true};const action=q.action.slice(9);x.calls.push({action,q});switch(action){
    case 'list':result.servers=x.server?[x.server]:[];result.legacy=[];break;
    case 'controllers':result.controllers=[{name:'coolify-b',network:'testnet',url:'http://fixture'}];result.generation=33;break;
    case 'discover':result.servers=[{uuid:place.server_uuid,name:'localhost'}];result.projects=[{uuid:place.project_uuid,name:'My first project'}];result.environments=q.project_uuid?[{uuid:place.environment_uuid,name:'mail'}]:[];break;
    case 'prepare':x.server={id:uid,name,domain,host,controller:'coolify-b',network:'testnet',placement:place,ports,tls_mode:q.tls_mode,connection_host:'144.126.212.9',admin_port:19443,state:'PREPARED',create_intent:false,delete_intent:false,task:{},pending:{},checks:{},bootstrap_email:'boot@'+domain,authority:true};result.server=x.server;break;
    case 'deploy':x.server.state='READY';x.server.create_intent=true;x.server.task={action:'deploy',state:'RUNNING'};result.server=x.server;break;
    case 'status':x.server.task={action:x.server.task.action,state:'PASS'};result.server=x.server;break;
    case 'identities':result.server=x.server;result.identities=['boot@'+domain,...Object.keys(x.server.pending)];if(x.delayIdentities||x.server.task.action==='create-mailbox'&&x.server.task.state==='PASS')await new Promise(r=>setTimeout(r,2500));break;
    case 'create-mailbox':x.server.pending[q.email]='READY';x.server.task={action:'create-mailbox',state:'RUNNING'};result.server=x.server;break;
    default:throw Error(action);}
    x.calls[x.calls.length-1].result=JSON.parse(JSON.stringify(result));return {ok:true,json:async()=>JSON.parse(JSON.stringify(result))};};} """,[PLACE,DOMAIN,HOST,uid,j.data['name'],h.PORTS])
    page.set_content(render_email_page());wait_view(page,'add')
    ui=UI.__new__(UI);ui.page=ui.frame=page;ui.confirm=False;page.on('dialog',lambda dialog:dialog.accept() if ui.confirm else dialog.dismiss())
    def response(ui,action,click,expected=None,confirm=False):
        before=page.evaluate('window.cm04.calls.length');ui.confirm=confirm
        try:click();page.wait_for_function('([n,a])=>window.cm04.calls.slice(n).some(x=>x.action===a&&x.result)',arg=[before,action])
        finally:ui.confirm=False
        call=page.evaluate('([n,a])=>window.cm04.calls.slice(n).find(x=>x.action===a&&x.result)',[before,action]);assert all(call['q'][k]==v for k,v in (expected or {}).items());return call['result']
    monkeypatch.setattr(h,'response',response)
    monkeypatch.setattr(h.m,'journal',lambda root,id:SimpleNamespace(data=page.evaluate('()=>({state:window.cm04.server.state,cm03_task:window.cm04.server.task,managed_mailboxes:Object.fromEntries(Object.keys(window.cm04.server.pending).map(email=>[email,{state:"READY",password:"dummy-protected"}]))})')))
    # Browser mock supplies synthetic receipts, not a protected deployment journal.
    monkeypatch.setattr(h.m,'reconcile_task',lambda root,j:j)
    remote=h.deploy_native(ui,tmp_path,j,PLACE,20)
    assert remote.data['state']=='READY' and remote.data['cm03_task']['state']=='PASS'
    calls=page.evaluate('window.cm04.calls.map(x=>x.action)');assert calls.count('deploy')==1 and calls.count('prepare')==1
    assert page.evaluate("window.cm04.calls.find(x=>x.action==='prepare').q.tls_mode")== 'fixture-ca'


    # Re-enter the workspace as a fresh administration workflow, then drive
    # actual native create controls and the structured console receipt.
    ui.nav('add').click();wait_view(page,'add');h.open_servers(ui);h.pick(ui,uid)
    # Reproduce the live race: reselect the already displayed server while
    # its identity query is slow. The old UI left Add Mailbox enabled but
    # silently dropped the click at the busy admission gate.
    page.evaluate('window.cm04.delayIdentities=true')
    h.act(ui,'server:'+uid).click()
    assert h.area(ui).get_attribute('data-cm-busy')=='true'
    assert h.area(ui).get_attribute('data-cm-identities')=='unverified'
    assert h.act(ui,'create').is_disabled()
    # Actual harness must await readiness, then admit exactly one creation.
    h.workspace_ready(ui,uid,identities=True)
    assert h.act(ui,'create').is_enabled()
    page.evaluate('window.cm04.delayIdentities=false')
    email='new@'+DOMAIN;report=h.Report(tmp_path,uid)
    assert h.create_ui(ui,tmp_path,uid,email,20,report)=='dummy-protected'
    assert all(x['status']=='PASS' for x in report.data['checks'].values())
    assert page.evaluate("window.cm04.calls.filter(x=>x.action==='create-mailbox').length")==1
    assert 'dummy-protected' not in json.dumps(report.data)

def test_timeout_is_stage_specific_and_safe():
    from playwright.sync_api import TimeoutError
    def fail():raise TimeoutError('private payload must never be reported')
    with pytest.raises(h.f.Blocked,match='CM04_MAILBOX_EDITOR_TIMEOUT') as e:h.ui_step('MAILBOX_EDITOR',fail)
    assert 'private payload' not in str(e.value)


@pytest.mark.parametrize('already_removed',[False,True])
def test_campaign_preflight_preserves_coolify_client_after_gofer_probe(state,prior_service,monkeypatch,already_removed):
    """Exercise the real CLI preflight, not only the individual helpers.

    Coolify and Gofer are deliberately different client types. Stop before
    browser launch so the regression cannot create any remote resources.
    """
    from test_mcel_email_coolify_cm02 import Client, PLACE as NEW_PLACE
    prior,previous_client,_,present=prior_service
    if already_removed:present['value']=False
    coolify=Client();coolify.url='http://'+IP+':8000'
    gofer=SimpleNamespace(sending_accounts=lambda:{'incumbent':{'email':'existing@example.com'}})
    monkeypatch.chdir(state)
    monkeypatch.setattr(m,'client',lambda *_:(coolify,{},33,'testnet'))
    monkeypatch.setattr(h.g,'local_store_mode',lambda _:True)
    monkeypatch.setattr(h,'gofer_witness',lambda _:None)
    monkeypatch.setattr(h.f,'client',lambda _:gofer)
    monkeypatch.setattr(h,'gofer_identity',lambda _:{'id':'gofer-fixture'})
    monkeypatch.setattr(d,'external_ports_free',lambda _:None)
    import playwright.sync_api as pw
    stop=Mock(side_effect=h.f.Blocked('CM04_TEST_PREFLIGHT_COMPLETE'))
    monkeypatch.setattr(pw,'sync_playwright',stop)
    assert h.main(['--host','coolify-b','--authorize-disposable-writes','--authorize-gofer-restart'])==1
    path,= (state/'runtime'/'reports'/'mcel_email_managed_acceptance').glob('*/report.json')
    report=json.loads(path.read_text())
    assert report['checks']['CM04-PRE-prior-cleanup']['status']=='PASS'
    assert report['checks']['CM04-PRE-gofer']['status']=='PASS'
    assert report['checks']['CM04-PRE-controller-placement']['status']=='PASS'
    assert report['checks']['campaign']['error']=='CM04_TEST_PREFLIGHT_COMPLETE'
    assert stop.call_count==1
    assert all(method=='GET' for method,_ in coolify.calls)
    assert len(deletions(previous_client))==(0 if already_removed else 1)
    assert not present['value'] and d.Journal(state,TAG).data['state']=='REMOVED'
    current=h.Journal(state,report['run_id'])
    assert current.data['placement']==NEW_PLACE
    assert current.data['baseline']=={'incumbent':'existing@example.com'}
    assert current.data['cleanup_verified'] is True


def test_live_update_only_reuses_witness_without_other_campaign_checks(state,monkeypatch):
    from contextlib import contextmanager
    report=h.Report(state,TAG);pair=[('aid','a@'+DOMAIN,{}),('bid','b@'+DOMAIN,{})]
    calls=[]
    @contextmanager
    def native(*args):
        yield SimpleNamespace(send=lambda *args:calls.append(('seed',args[1])))
    def delivery(report,stage,*args):
        with report.stage(stage):calls.append(('delivery',stage))
    def update(report,browser,client,accounts,subject,timeout,ui_timeout,**kwargs):
        assert accounts==pair and kwargs=={'min_open_seconds':61}
        assert subject=='MCEL live seed '+TAG and ui_timeout==90
        calls.append(('update',subject))
        report.check('open-inbox-autonomous-ui-update','PASS')
    def witness(report,*args):
        calls.append(('witness',None));report.data['live_update_delivery_witness']={'status':'VERIFIED'}
    monkeypatch.setattr(h,'native',native);monkeypatch.setattr(h,'observe_delivery',delivery)
    monkeypatch.setattr(h,'live_update',update);monkeypatch.setattr(h.f,'client',lambda _:None)
    monkeypatch.setattr(h.f,'record_live_update_delivery_witness',witness)
    for name in ('core','attachments'):
        monkeypatch.setattr(h,name,Mock(side_effect=AssertionError('unrelated test executed')))
    h.exercise_live_update(None,state,report,pair,None,{},300)
    assert [x[0] for x in calls]==['seed','delivery','update','witness']
    assert report.finish()==0
    assert set(report.data['checks'])=={'CM04-LIVE-seed-submission','CM04-LIVE-seed-delivery','open-inbox-autonomous-ui-update','CM04-LIVE-independent-delivery'}


def test_live_update_only_requires_independent_delivery(state,monkeypatch):
    from contextlib import contextmanager
    report=h.Report(state,TAG);pair=[('aid','a@'+DOMAIN,{}),('bid','b@'+DOMAIN,{})]
    @contextmanager
    def native(*args):yield SimpleNamespace(send=lambda *args:None)
    monkeypatch.setattr(h,'native',native);monkeypatch.setattr(h,'observe_delivery',lambda *args:None)
    monkeypatch.setattr(h,'live_update',lambda *args,**kwargs:None)
    monkeypatch.setattr(h.f,'client',lambda _:None)
    monkeypatch.setattr(h.f,'record_live_update_delivery_witness',lambda *args:None)
    with pytest.raises(Exception,match='CM04_LIVE_INDEPENDENT_DELIVERY_UNVERIFIED'):
        h.exercise_live_update(None,state,report,pair,None,{},300)
    assert report.data['checks']['CM04-LIVE-independent-delivery']['status']=='FAIL'


def test_focused_pair_uses_bootstrap_and_one_new_mailbox(state,monkeypatch):
    from contextlib import contextmanager
    p=plan();a=p['initial_email'];b='b-'+TAG+'@'+DOMAIN
    j=h.Journal(state,TAG,{'tag':TAG,'server_id':TAG,'domain':DOMAIN,'host':HOST,'ip':IP,'emails':['unused@'+DOMAIN,b,'reset@'+DOMAIN],'baseline':{},'enrollment_attempts':[]})
    remote=SimpleNamespace(data={'plan':p,'password':'bootstrap-secret'})
    monkeypatch.setattr(m,'journal',lambda *_:remote)
    monkeypatch.setattr(d,'tls_context',lambda _:None)
    witness=SimpleNamespace(accepted=Mock());monkeypatch.setattr(h.f,'Witness',lambda *_:witness)
    rejected=Mock();monkeypatch.setattr(d,'old_credential_rejected',rejected)
    @contextmanager
    def browser_ui(_):yield object()
    monkeypatch.setattr(h,'browser_ui',browser_ui);monkeypatch.setattr(h,'open_servers',Mock());monkeypatch.setattr(h,'pick',Mock())
    create=Mock(return_value='new-secret');monkeypatch.setattr(h,'create_ui',create)
    def enroll(browser,root,j,payload,report):
        assert payload['imap_host']==payload['smtp_host']==IP
        assert payload['smtp_tls_mode']==('tls' if payload['email']==a else 'starttls')
        assert payload['smtp_port']==h.PORTS[payload['smtp_tls_mode']]
        j.data['enrollment_attempts'].append(payload['email']);j.save()
        return ('id-'+payload['email'],payload['email'],{})
    monkeypatch.setattr(h.f,'enroll',enroll)
    report=h.Report(state,TAG);pair,w,pws=h.account_pair(None,state,j,report,300,only_live_update=True)
    assert [x[1] for x in pair]==[a,b] and pws=={a:'bootstrap-secret',b:'new-secret'}
    assert create.call_count==1 and create.call_args.args[3]==b
    assert j.data['enrollment_attempts']==[a,b]
    assert w is witness and witness.accepted.call_count==2
    rejected.assert_called_once_with(p,a,'new-secret')
    assert set(report.data['checks'])=={'CM04-ADM-create-independent','CM04-LIVE-enroll-sender','CM04-LIVE-enroll-receiver','CM04-LIVE-independent-authentication'}
    assert 'bootstrap-secret' not in json.dumps(report.data) and 'new-secret' not in json.dumps(report.data)


@pytest.fixture
def recovered_fixture(state,prior_service,monkeypatch):
    j,c,item,present=prior_service
    identity={'id':'gofer-fixture'};base={'incumbent':'existing@example.com'}
    j.set(deploy_intent=True,baseline=base,gofer_identity=identity,enrollment_attempts=[])
    remote=d.Journal(state,TAG)
    remote.set(start_intent=True,admin_token='fixture-token',cm03_task={'action':'recover','state':'PASS'})
    for k in ('smtp-imap-tls-readiness','roundtrip-tls','roundtrip-starttls','mailbox-administration-ready'):remote.check(k)
    monkeypatch.setattr(h,'gofer_identity',lambda _:identity)
    monkeypatch.setattr(h,'trust_target',lambda *_:({},'gofer-fixture','fixture-cert'))
    monkeypatch.setattr(h,'trust_absent',lambda *_:True)
    monkeypatch.setattr(d,'login',lambda *_:True)
    monkeypatch.setattr(m,'admin',lambda r:SimpleNamespace(identities=lambda:{r.data['plan']['initial_email']}))
    return j,c,base


def test_resume_recovered_fixture_read_only(state,recovered_fixture):
    j,c,base=recovered_fixture
    remote=h.resume_fixture(state,j,'coolify-b','testnet',base)
    assert remote.data['resource']=='resource-1'
    assert remote.data['state']=='READY'
    assert all(call.args[0]=='GET' for call in c.request.call_args_list)
    assert h.Journal(state,TAG).data['cleanup_verified'] is True


@pytest.mark.parametrize('problem,code',[
    ('stale-task','CM04_RESUME_RECOVERY_NOT_VERIFIED'),
    ('enrollment','CM04_RESUME_MUTATION_HISTORY'),
    ('gofer','CM04_RESUME_GOFER_CHANGED'),
    ('mailbox','CM04_RESUME_MAILBOX_HISTORY'),
    ('delete-intent','CM04_RESUME_RECOVERY_NOT_VERIFIED'),
    ('resource','CM04_RESUME_RESOURCE_NOT_VERIFIED'),
])
def test_resume_refuses_uncertain_fixture(state,recovered_fixture,problem,code):
    j,c,base=recovered_fixture;remote=d.Journal(state,TAG)
    if problem=='stale-task':remote.set(cm03_task={'action':'deploy','state':'RUNNING'})
    if problem=='enrollment':j.set(enrollment_attempts=['a@'+DOMAIN])
    if problem=='gofer':base={}
    if problem=='mailbox':remote.set(managed_mailboxes={'a@'+DOMAIN:{'state':'READY'}})
    if problem=='delete-intent':remote.set(delete_intent=True)
    if problem=='resource':c.services.side_effect=lambda:[]
    with pytest.raises(Exception,match=code):h.resume_fixture(state,j,'coolify-b','testnet',base)
    assert all(call.args[0]=='GET' for call in c.request.call_args_list)
    assert h.Journal(state,TAG).data['cleanup_verified'] is True
