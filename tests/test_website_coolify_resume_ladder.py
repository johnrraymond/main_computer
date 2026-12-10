"""Regression for the actual Coolify 3-field status and read-only continuation."""
import hashlib
import json
import pytest
from tools import web_studio_ws09d2a as h
from tools import website_coolify_acceptance as cli

@pytest.mark.parametrize('raw,expected',[('running:unknown:excluded','running:unknown:excluded'),('running:healthy','running:healthy'),('exited:unknown:excluded','exited:unknown:excluded'),('unknown','unknown'),('running:unknown:unexpected','unknown'),('running:unknown:excluded:bad','unknown'),('running:secret','unknown'),(None,'unknown')])
def test_status(raw,expected):
    assert h.safe_state(raw)==expected

@pytest.fixture
def existing(tmp_path,monkeypatch):
    monkeypatch.setattr(h,'ROOT',tmp_path)
    # Older source export lacks the marker constant; the live worker's exact
    # private marker path is established by the supplied Docker request log.
    monkeypatch.setattr(h.protocol,'MARKER','.main-computer/remote-release.json',raising=False)
    p={'server_uuid':'server1234','project_uuid':'project1234','environment_uuid':'environment1234','environment_name':'website-harness','environment_id':23}
    parent='eea8218f4de94526';tag='55716857b6fc459a'
    def target(c,s,site,suffix):return {'site':site,'domain':'https://'+site+'.8.8.8.8.sslip.io/','server_ip':'8.8.8.8'}
    monkeypatch.setattr(h,'target_for',target)
    def make(t,profile,rid):
        t0=target(None,None,'ws09d2-'+t,None)
        release={'profile':profile,'index_sha256':hashlib.sha256(b'homepage').hexdigest()}
        if profile=='runtime':release.update(receipt_id='a'*32,artifact_digest='b'*64,runtime_sha256='c'*64)
        return h.Journal(tmp_path/h.REPORTS/t/'report.json',{'schema':'ws09d2a.api.v2','run_id':t,'controller':'coolify-b','network':'testnet','generation':'33','origin_digest':'digest','management_transport':'OPERATOR_ACCEPTED_HTTP','transport':'COOLIFY_API_ONLY','placement':p,'target':t0,'resource':rid,'profile':profile,'initial_release':release,'status':'FAIL','error':'HTTPS_RELEASE_VERIFICATION_TIMEOUT','stage':'reconcile-'+profile+'-release','create_intent':True,'start_intent':True,'checks':{'controller-resource-identity':'PASS'}})
    j=make(parent,'static','blly7s6segfqfkts5fxh4pfd');child=make(tag,'runtime','bfcimgs7p8z3gjljuwrxp9le');child.set(parent_run_id=parent)
    j.set(campaign='website-deployment-ladder',stage='gate-runtime',gates={'static':{'status':'PASS','run_id':parent,'resource':j.data['resource'],'domain':j.data['target']['domain']},'runtime':{'status':'FAIL','run_id':tag,'resource':child.data['resource'],'domain':child.data['target']['domain'],'error':'HTTPS_RELEASE_VERIFICATION_TIMEOUT'}})
    calls=[];control={'state':'running:unknown:excluded','private_status':404,'bad_identity':False}
    monkeypatch.setattr(h,'owned',lambda c,w:w.data['resource'])
    def api(c,method,path,*a,**kw):
        calls.append((method,path));assert method=='GET'
        if path.startswith('/projects/'):return {'uuid':p['environment_uuid'],'id':23,'name':'website-harness'}
        if path.startswith('/servers/'):return {'uuid':p['server_uuid']}
        w=child if path.endswith(child.data['resource']) else j
        d=w.data
        return {'uuid':d['resource'],'name':d['target']['site'],'description':'WS09D2A API disposable '+d['target']['site'],'environment_id':23,'status':control['state'],'applications':[{'name':'web','uuid':'component1234','status':control['state']}]}
    monkeypatch.setattr(h,'api_call',api)
    def public(t,path):
        if path=='/':return 200,b'homepage'
        if path.startswith('/api/site/status'):
            r=child.data['initial_release'];return 200,json.dumps({'ok':True,'site_id':t['site'] if not control['bad_identity'] else 'other-site','site_lane':'production','remote_release':{'receipt':r['receipt_id'],'digest':r['artifact_digest']},'runtime_sha256':r['runtime_sha256']}).encode()
        return control['private_status'],b''
    monkeypatch.setattr(h,'public_request',public)
    monkeypatch.setattr(h,'collect_logs',lambda *a,**k:[])
    def cms(c,w,timeout):
        calls.append(('CREATE_CMS',w.data['run_id']));assert w.data['profile']=='cms' and w.data['placement']==p
        assert json.loads(child.path.read_text())['status']=='PASS'
        assert json.loads(j.path.read_text())['gates']['runtime']['status']=='PASS'
        w.set(status='PASS',resource='cms123456',stage='first-release-running')
    monkeypatch.setattr(h,'push_website',cms)
    return j,child,calls,control

def test_resume_existing_runtime_then_only_cms(existing):
    j,child,calls,control=existing
    h.resume_ladder(object(),j,0)
    assert j.data['status']=='PASS' and all(g['status']=='PASS' for g in j.data['gates'].values())
    assert json.loads(child.path.read_text())['initial_evidence']['https_verified']
    assert len([x for x in calls if x[0]=='CREATE_CMS'])==1
    with pytest.raises(h.Refused,match='LADDER_RESUME_NOT_ADMITTED'):h.resume_ladder(object(),j,0)
    assert len([x for x in calls if x[0]=='CREATE_CMS'])==1

@pytest.mark.parametrize('field,value,reason',[('state','exited:unknown:excluded','HTTPS_RELEASE_VERIFICATION_TIMEOUT'),('state','unknown','HTTPS_RELEASE_VERIFICATION_TIMEOUT'),('private_status',200,'PRIVATE_PUBLIC_RESOURCE'),('bad_identity',True,'PUBLIC_RELEASE_IDENTITY_MISMATCH')])
def test_refuse_cms_when_evidence_fails(existing,field,value,reason):
    j,child,calls,control=existing;control[field]=value
    with pytest.raises(h.Refused,match=reason):h.resume_ladder(object(),j,0)
    assert all(x[0]=='GET' for x in calls) and 'cms' not in j.data['gates']

def test_wrong_parent_refused(existing):
    j,child,calls,_=existing;child.set(parent_run_id='f'*16)
    with pytest.raises(h.Refused,match='RUNTIME_GATE_IDENTITY_CHANGED'):h.resume_ladder(object(),j,0)
    assert not calls

def test_cli_requires_confirmation(monkeypatch):
    calls=[];monkeypatch.setattr(h,'main',lambda args:calls.append(args) or 0)
    command=['resume-ladder','--run-id','eea8218f4de94526']
    with pytest.raises(SystemExit):cli.main(command)
    assert not calls
    assert cli.main(command+['--confirm'])==0
    assert calls==[command+['--admit-disposable','--timeout','360']]
