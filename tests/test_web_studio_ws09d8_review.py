"""Read-only incumbent review, not an adoption or publication acceptance."""
import copy
import json
import pytest
from tools import web_studio_ws09d8_review as review
from main_computer import web_studio_coolify as api, web_studio_publishing as pub

RID='resource1234'
CMS='backend1234'
LOCAL={'site':'johnrraymond','host':'johnrraymond.greatlibrary.io','domain':'https://johnrraymond.greatlibrary.io/',
       'legacy_resource_ids':[],'blog_enabled':True,'configured_cms_host':'directus-johnrraymond.greatlibrary.io',
       'cms_url':'https://directus-johnrraymond.greatlibrary.io','local_blockers':[]}
PLACEMENT=({RID:{'server123'}},{9:[('project123','environment123')]})


def item():
    return {'uuid':RID,'environment_id':9,'status':'running','applications':[{'name':'johnrraymond-site','uuid':'component1234',
        'fqdn':LOCAL['domain'],'status':'running'}],'databases':[], 'docker_compose_raw':json.dumps({'services':{'johnrraymond-site':{
        'image':'python:3.12-slim','environment':{'DATABASE_PASSWORD':'never-emit-this','DIRECTUS_URL':LOCAL['cms_url']},
        'command':['never-emit-this'],'volumes':['/private/secret:/data']}}})}


def run(root,local,rows,errors=(),placements=PLACEMENT):
    return review.review_site(root,local,rows,errors,placements,'testnet','coolify-b')


def test_exact_domain_not_substring_and_legacy_id():
    a=item(); a['applications'][0]['fqdn']='https://johnrraymond.greatlibrary.io.evil.example'
    assert not review.matches(a,'service',LOCAL['host'])
    assert review.matches(a,'service',LOCAL['host'],[RID])
    assert review.hosts('https://example.com:8080, https://other.example/')=={'example.com','other.example'}


def test_summary_retains_structure_not_secrets():
    row=review.compose_summary(item()); data=json.dumps(row)
    assert row['services'][0]['mount_count']==1
    assert 'DATABASE_PASSWORD' in data and 'never-emit-this' not in data and '/private/secret' not in data


def test_no_remote_mutation_allowed():
    # The rejection happens before the inherited transport can be invoked.
    c=object.__new__(review.ReadOnlyCoolify)
    for method,path in [('POST','/services'),('PATCH','/services/'+RID),('DELETE','/services/'+RID)]:
        with pytest.raises(RuntimeError,match='REMOTE_WRITE_REFUSED'):c.request(method,path)
    with pytest.raises(RuntimeError):c.request('GET','/services',{})


def test_canonical_gate_reused_and_no_ownership_grant(tmp_path,monkeypatch):
    called=[]; original=item();rows=[('service',original)]
    monkeypatch.setattr(review.w,'load_website_project',lambda *a:object())
    def refuse(root,project,config,rid):
        called.append((config,rid));raise ValueError('Unexpected component inventory; no adoption')
    monkeypatch.setattr(pub,'_adoption_review',refuse)
    before=copy.deepcopy(original);r=run(tmp_path,LOCAL,rows)
    assert r['status']=='BLOCKED' and r['canonical_reason']=='Unexpected component inventory; no adoption'
    assert called[0][1]==RID and called[0][0]['environment_uuid']=='environment123'
    assert original==before and 'snapshot' not in r


@pytest.mark.parametrize('change,reason', [('duplicate','AMBIGUOUS_RESOURCE'),('incomplete','INCOMPLETE_CONTROLLER_INVENTORY'),
    ('missing','NO_MATCH_IN_SELECTED_CONTROLLER'),('dormant','LOCAL_ADOPTION_BLOCKER'),('application','EXISTING_RESOURCE_TYPE_ROUTE_OR_PLACEMENT_REQUIRES_REVIEW'),
    ('unplaced','EXISTING_RESOURCE_TYPE_ROUTE_OR_PLACEMENT_REQUIRES_REVIEW'),('wrong-route','EXISTING_RESOURCE_TYPE_ROUTE_OR_PLACEMENT_REQUIRES_REVIEW')])
def test_refusals_before_canonical_review(tmp_path,monkeypatch,change,reason):
    monkeypatch.setattr(pub,'_adoption_review',lambda *a:pytest.fail('Unexpected canonical review'))
    local=copy.deepcopy(LOCAL);rows=[('service',item())];errors=[];placements=PLACEMENT
    if change=='duplicate':rows+= [('application',{'uuid':'resource5678','fqdn':LOCAL['domain']})]
    if change=='incomplete':errors=['error']
    if change=='missing':rows=[]
    if change=='dormant':local['local_blockers']=['DORMANT_CMS_BINDING_REQUIRES_REVIEW']
    if change=='application':rows=[('application',{'uuid':RID,'fqdn':LOCAL['domain']})]
    if change=='unplaced':placements=({}, {})
    if change=='wrong-route':
        rows[0][1]['applications'][0]['fqdn']='https://different.example';local['legacy_resource_ids']=[RID]
    r=run(tmp_path,local,rows,errors,placements)
    assert r['status']=='BLOCKED' and r['reason']==reason


def test_eligible_is_not_adopted(tmp_path,monkeypatch):
    monkeypatch.setattr(review.w,'load_website_project',lambda *a:object())
    monkeypatch.setattr(pub,'_adoption_review',lambda *a:{'resource_uuid':RID})
    r=run(tmp_path,LOCAL,[('service',item())])
    assert r['status']=='ELIGIBLE_FOR_EXPLICIT_REVIEW' and r['snapshot']=={'resource_uuid':RID}
    assert 'review_id' not in r and 'owner' not in r['snapshot']
