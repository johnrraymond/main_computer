"""Remote push command contract: no live network or Docker in this suite."""
from contextlib import nullcontext
import json
from types import SimpleNamespace
import pytest
from tools import website_coolify_acceptance as cli

SITE='alpha-site';RID='a'*32;RESOURCE='resource1234'

def receipt(**updates):
    return {'site_id':SITE,'receipt_id':RID,'resource_uuid':RESOURCE,'lane':'remote-prod','target':{'mode':'coolify-api'},'verified':False,'remote_intent':'start',**updates}

@pytest.fixture
def authority(monkeypatch):
    w=SimpleNamespace(_PROJECT_LOCK=nullcontext(),validate_site_id=lambda s:s,load_website_project=lambda root,site:SimpleNamespace(id=site),_website_revision=lambda p:'saved-revision')
    calls=[]
    def operation(root,site,body):
        calls.append(body.copy());op=body['operation']
        if op=='plan':return {'site_id':site,'read_only':True,'plan_id':'one-use','target':{'mode':'coolify-api'}}
        if op=='publish':return {'receipt':receipt(verified=True)}
        if op=='reconcile':return {'receipt':receipt(verified=True)}
        raise AssertionError(op)
    pub=SimpleNamespace(operation=operation)
    monkeypatch.setattr(cli,'authority',lambda:(None,pub,w))
    return pub,w,calls


def test_push_calls_canonical_publisher_once(tmp_path,authority):
    pub,w,calls=authority
    result=cli.push(tmp_path,SITE,0)
    assert result['verified']
    assert calls==[
        {'site_id':SITE,'revision':'saved-revision','operation':'plan','lane':'remote-prod'},
        {'site_id':SITE,'revision':'saved-revision','operation':'publish','lane':'remote-prod','plan_id':'one-use','confirm':True},
    ]


def test_refuse_legacy_plan(tmp_path,authority):
    pub,_,calls=authority
    pub.operation=lambda root,site,body: {'site_id':site,'read_only':True,'plan_id':'one-use','target':{'mode':'scp'}}
    with pytest.raises(cli.h.WebsiteCoolifyError,match='COOLIFY_API_PLAN_REQUIRED'):cli.push(tmp_path,SITE,0)


def write_receipt(root,data):
    folder=root/'runtime/reports/web-studio/publishing';folder.mkdir(parents=True,exist_ok=True)
    (folder/(RID+'.json')).write_text(json.dumps(data),encoding='utf-8')


def test_existing_uncertain_release_refuses_new_publish(tmp_path,authority):
    write_receipt(tmp_path,receipt())
    with pytest.raises(cli.h.WebsiteCoolifyError,match='EXISTING_UNVERIFIED_RELEASE_RECONCILE_FIRST'):cli.push(tmp_path,SITE,0)
    assert authority[2]==[]


def test_reconcile_is_not_publish(tmp_path,authority):
    write_receipt(tmp_path,receipt())
    assert cli.reconcile(tmp_path,RID,0)['verified']
    assert authority[2]==[{'site_id':SITE,'revision':'saved-revision','operation':'reconcile','receipt_id':RID}]


def test_unknown_publish_outcome_not_retried(tmp_path,authority):
    pub,_,calls=authority;original=pub.operation
    def op(root,site,body):
        if body['operation']=='publish':calls.append(body);raise TimeoutError('uncertain')
        return original(root,site,body)
    pub.operation=op
    with pytest.raises(TimeoutError):cli.push(tmp_path,SITE,360)
    assert [r['operation'] for r in calls]==['plan','publish']


def test_explicit_confirmation_required(monkeypatch):
    monkeypatch.setattr(cli,'push',lambda *a:pytest.fail('unconfirmed push'))
    for args in (['push','--site-id',SITE],['push','--from-receipt',RID,'--confirm'],['push','--site-id',SITE,'--confirm','--admit-disposable']):
        with pytest.raises(SystemExit) as exc:cli.main(args)
        assert exc.value.code==2


def test_disposable_copies_only_verified_target(tmp_path,monkeypatch,authority):
    pub,w,calls=authority;cfg={'controller_id':'coolify-b','network':'testnet','server_uuid':'server123','project_uuid':'project123','environment_uuid':'environment123','domain':'https://alpha-site.192.0.2.1.sslip.io/','cms_url':''}
    old=SimpleNamespace(id=SITE,manifest={'web_studio_coolify':cfg});created=[]
    monkeypatch.setattr(cli,'authority',lambda:(SimpleNamespace(observed_spec=lambda item:'digest'),pub,w))
    monkeypatch.setattr(cli,'bound_resource',lambda root,rid:(receipt(compose_digest='digest'),old,None,{}))
    w.create_website_project=lambda root,site,name:created.append(site)
    pub.operation=lambda root,site,body:calls.append(body.copy()) or {}
    site=cli.disposable_from_receipt(tmp_path,RID)
    assert site!=SITE and created==[site] and len(calls)==1
    new=json.loads(calls[0]['config']);assert new==dict(cfg,domain='https://'+site+'.192.0.2.1.sslip.io/')
    assert calls[0]['operation']=='configure-target' and calls[0]['confirm'] is True
    assert old.manifest['web_studio_coolify']==cfg
