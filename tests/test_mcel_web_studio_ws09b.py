"""WS09B actual shared writer admission and process-crash source recovery."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest
from main_computer import website_project_manifest as w
from main_computer import website_mutation_authority as m
from main_computer.viewport_routes_applications import ViewportApplicationRoutesMixin
from main_computer.revision_service.selected import SelectedRevisions
from test_mcel_web_studio_ws02 import BASE, call, seed

ROOT = Path(__file__).resolve().parents[1]
SITE = 'alpha-site'


class Legacy(ViewportApplicationRoutesMixin):
    def __init__(self, root, body, path=''):
        self.server = SimpleNamespace(debug_root=root, signal=lambda *a, **k: None)
        self.body = body
        self.path = path
        self.responses = []

    def _read_json(self):
        return self.body

    def _send_json(self, result, status=200):
        self.responses.append((int(status), result))


def legacy(root, method, body, path=''):
    handler = Legacy(root, body, path)
    getattr(handler, method)()
    assert len(handler.responses) == 1
    return handler.responses[0]


def read(root):
    return w.read_website_project_files(root, SITE)


def save(root, revision, text):
    return call(root, BASE+'/save', {'site_id':SITE,'revision':revision,'files':{'css':text}})


def incumbent(root, revision, text):
    return legacy(root, '_handle_websites_site_save', {'site_id':SITE,'revision':revision,'css':text})


@pytest.fixture
def repo(tmp_path):
    seed(tmp_path)
    return tmp_path


def test_two_apps_refuse_stale_in_both_directions(repo):
    original = read(repo)
    beta = w.read_website_project_files(repo, 'beta-site')
    assert incumbent(repo, original['revision'], '/* incumbent */')[0] == 200
    assert save(repo, original['revision'], '/* stale successor */')[0] == 409
    newer = read(repo)
    assert save(repo, newer['revision'], '/* successor */')[0] == 200
    assert incumbent(repo, newer['revision'], '/* stale incumbent */')[0] == 409
    assert incumbent(repo, None, '/* blind */')[0] == 409
    assert read(repo)['css'] == '/* successor */'
    assert w.read_website_project_files(repo, 'beta-site') == beta


def test_actual_mixed_route_race(repo):
    revision = read(repo)['revision']
    with ThreadPoolExecutor(max_workers=2) as pool:
        one = pool.submit(incumbent, repo, revision, '/* first */')
        two = pool.submit(save, repo, revision, '/* second */')
        result = [one.result(), two.result()]
    assert sorted(code for code, _ in result) == [200,409]
    assert read(repo)['css'] == ('/* first */' if result[0][0]==200 else '/* second */')


def test_all_incumbent_mutation_routes_fail_before_side_effects(repo, monkeypatch):
    import main_computer.viewport_routes_applications as routes
    revision = read(repo)['revision']
    assert save(repo, revision, '/* updated */')[0] == 200
    original = read(repo)
    for function in ('upsert_deployment_controller','publish_website','save_website_directus_connection','install_blog_layer','persist_blog_intent'):
        monkeypatch.setattr(routes,function,lambda *a, **k:pytest.fail('Stale mutation reached execution'))
    for method,path in [('_handle_websites_site_archive',''),('_handle_websites_site_publish_target',''),('_handle_websites_site_publish',''),('_handle_blog_intent','/api/sites/alpha-site/blog/intent'),('_handle_blog_layer_install','/api/sites/alpha-site/blog/layers/database/install')]:
        for observed in (None,revision):
            status,_ = legacy(repo,method,{'site_id':SITE,'revision':observed,'controller_id':'demo','controller_base_url':'http://test','token_ref':'T','html':'lost','directus_connection':{'x':1}},path)
            assert status == 409,(method,status)
    assert legacy(repo,'_handle_websites_site_publish',{'site_id':SITE,'revision':original['revision'],'dry_run':True,'html':'not saved'})[0] == 400
    assert legacy(repo,'_handle_websites_site_publish',{'site_id':SITE,'revision':original['revision'],'lane':'remote-prod','html':'not saved'})[0] == 400
    assert legacy(repo,'_handle_websites_site_git',{'site_id':SITE,'action':'restore','commit':'abcdef1234'})[0] == 409
    assert legacy(repo,'_handle_website_builder_rag_apply',{'site_id':SITE,'payloads':[]})[0] == 409
    assert read(repo)==original


def test_valid_legacy_runtime_admission_updates_revision(repo):
    before = read(repo)
    code, result = legacy(repo,'_handle_blog_intent',{'revision':before['revision'],'runtime_lane':'local'},'/api/sites/alpha-site/blog/intent')
    assert code == 200 and result['ok'],result
    assert result['revision'] == read(repo)['revision'] != before['revision']
    assert save(repo,before['revision'],'/* stale */')[0] == 409


def proc(code, repo, *args):
    return subprocess.Popen([sys.executable,'-c',code,str(repo),*args],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)


def finished(p, expected=0):
    stdout,stderr=p.communicate(timeout=45)
    assert p.returncode == expected,(p.returncode,stdout,stderr)
    return stdout.strip()


RACE = '''
from pathlib import Path
import sys
from main_computer.website_project_manifest import save_website_project_files, WebsiteRevisionConflict
try:
    save_website_project_files(Path(sys.argv[1]),'alpha-site',css=sys.argv[3],expected_revision=sys.argv[2])
except WebsiteRevisionConflict:
    print('CONFLICT')
else:
    print('SAVED')
'''


def test_independent_processes_have_one_winner(repo):
    revision=read(repo)['revision']
    a=proc(RACE,repo,revision,'/* process A */'); b=proc(RACE,repo,revision,'/* process B */')
    assert sorted([finished(a),finished(b)])==['CONFLICT','SAVED']
    assert read(repo)['css'] in ('/* process A */','/* process B */')


CRASH = '''
from pathlib import Path
import os,sys
from main_computer import website_mutation_authority as m
from main_computer.website_project_manifest import save_website_project_files
original=m.atomic_bytes
count=0
point=int(sys.argv[3])
def interrupted(path,data):
    global count
    original(path,data)
    count+=1
    if count==point: os._exit(73)
m.atomic_bytes=interrupted
save_website_project_files(Path(sys.argv[1]),'alpha-site',expected_revision=sys.argv[2],html='<p>transaction</p>',css='/* transaction */',js='// transaction')
raise AssertionError('Crash point not reached')
'''


@pytest.mark.parametrize('point',[1,2,4])
def test_process_death_recovers_committed_intent_before_read(repo,point):
    before=read(repo)
    finished(proc(CRASH,repo,before['revision'],str(point)),73)
    journal=repo/'runtime/.website-mutations/alpha-site.json'
    assert journal.is_file()
    assert (repo/'runtime/websites/alpha-site/style.css').read_bytes() != b'/* transaction */' if point <= 2 else True
    after=read(repo)
    assert after['html']=='<p>transaction</p>' and after['css']=='/* transaction */' and after['js']=='// transaction'
    assert not journal.exists() and after['revision']!=before['revision']
    assert read(repo)==after
    assert incumbent(repo,before['revision'],'/* stale */')[0]==409


def test_recovery_refuses_unexpected_external_bytes_without_writing_other_files(repo):
    before=read(repo)
    finished(proc(CRASH,repo,before['revision'],'2'),73)
    site=repo/'runtime/websites/alpha-site'
    (site/'style.css').write_bytes(b'outside edit')
    js=(site/'script.js').read_bytes()
    journal=repo/'runtime/.website-mutations/alpha-site.json'
    code, response=call(repo,BASE+'/open?site='+SITE)
    assert code==409 and 'unexpected bytes' in response['error']
    assert journal.exists() and (site/'style.css').read_bytes()==b'outside edit' and (site/'script.js').read_bytes()==js


def test_missing_runtime_source_fails_before_any_mutation(repo):
    before=read(repo)
    builder=json.loads(before['builder']);builder['page_runtime']=w.page_runtime_builder_config('mcel')
    with pytest.raises(w.WebsiteProjectError,match='runtime source is missing'):
        w.save_website_project_files(repo,SITE,html='<p>must not write</p>',builder=json.dumps(builder),expected_revision=before['revision'])
    assert read(repo)==before
    assert not list((repo/'runtime/.website-mutations').glob('*.json'))


def test_revision_control_uses_same_authority_for_website_repositories(repo):
    selected=SelectedRevisions(SimpleNamespace(main_root=repo))
    with selected.website_authority(repo/'runtime/websites/alpha-site'):
        assert repo.resolve() in m._LOCAL.held
        with selected.website_authority(repo):
            assert repo.resolve() in m._LOCAL.held
    assert repo.resolve() not in m._LOCAL.held
    with selected.website_authority(repo.parent/'unrelated'):
        assert repo.resolve() not in m._LOCAL.held


def test_deployment_admission_survives_process_death(repo):
    # Real plan/receipt path; the execution seam deliberately terminates before
    # it can return. This is not evidence of a real Docker deployment.
    w.ensure_website_project_local_platform(repo, w.load_website_project(repo,SITE))
    code = '''
from pathlib import Path
import os,sys
from main_computer import website_project_manifest as w
from main_computer.web_studio_publishing import operation
from main_computer.website_mutation_authority import authority
root=Path(sys.argv[1]); site='alpha-site'
w._site_web_port_preflight=lambda *a:{'ok':True,'docker_checked':True,'owners':[]}
with authority(root):
    observed=w.read_website_project_files(root,site)['revision']
    p=operation(root,site,{'site_id':site,'revision':observed,'operation':'plan','lane':'local'})
    w.publish_website=lambda *a,**k: os._exit(74)
    operation(root,site,{'site_id':site,'revision':observed,'operation':'publish','lane':'local','plan_id':p['plan_id'],'confirm':True})
raise AssertionError('Crash not reached')
'''
    finished(proc(code,repo),74)
    receipts=list((repo/'runtime/reports/web-studio/publishing').glob('*.json'))
    assert len(receipts)==1
    receipt=json.loads(receipts[0].read_text(encoding='utf-8'))
    assert receipt['site_id']==SITE and receipt['state']=='execution_admitted'
    assert receipt['action']=='deployment_outcome_uncertain' and not receipt['verified'] and not receipt['command_completed']
    assert read(repo)['revision']==receipt['observed_revision']
    assert not list((repo/'runtime/.website-mutations').glob('*.json'))
