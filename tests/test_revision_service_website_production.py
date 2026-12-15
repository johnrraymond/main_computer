"""GLR10B2: exact local production authority for independent website checkouts."""
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from main_computer.revision_service import RevisionError
from main_computer.revision_service.cutover import production_target, authorize_plan
from main_computer.revision_service.remote_ops import RemoteOperations
from main_computer.revision_service.selected import SelectedRevisions
from main_computer.viewport_routes_revision_service import ROOT, dispatch, scope_config
from test_revision_service_revctrl02b1 import commit_fixture, git
from test_revision_service_revctrl02b2 import start, wait


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    install = (tmp_path/'main_computer').resolve(); install.mkdir(); commit_fixture(install)
    (install/'.gitignore').write_text('/runtime/websites/*\n/runtime/revision-service/\n')
    git(install,'add','.gitignore'); git(install,'commit','-m','website exclusion')
    websites = install/'runtime/websites'; websites.mkdir(parents=True)
    def website(name):
        path=websites/name; path.mkdir(); commit_fixture(path)
        (path/'site.json').write_text(json.dumps({'id':name,'name':name}))
        (path/'.git/info').mkdir(exist_ok=True)
        with (path/'.git/info/exclude').open('a') as stream: stream.write('\n/site.json\n')
        return path
    site=website('great-library'); other=website('other-site')
    for key in ('MAIN_COMPUTER_REVISION_READ_ROOTS','MAIN_COMPUTER_REVISION_ISOLATED_WRITE_ROOTS','MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS'):
        monkeypatch.delenv(key,raising=False)
    server=SimpleNamespace(debug_root=install)
    def configured(*paths):
        monkeypatch.setenv('MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS',os.pathsep.join(map(str,paths)))
        return scope_config(server)
    return install,site,other,configured


def refuse(code, fn):
    with pytest.raises(RevisionError) as exc: fn()
    assert exc.value.code == code


def intent(s,p,kind='preserve_selected_work',**kwargs):
    return dispatch(s,'POST',ROOT+'/intents','',{'project_id':p['id'],'expected_version':p['version'],'kind':kind,**kwargs})[1]['plan']


def test_explicit_exact_admission_and_real_selected_commit(workspace):
    install,site,other,configure=workspace
    s=configure(install,site)
    p,_=s.register(str(site),'Great Library'); sibling,_=s.register(str(other),'Other')
    assert p['locked'] and p['write_scope_admitted'] and not sibling['write_scope_admitted']
    assert s.writable(install) and s.writable(site) and not s.writable(other)
    def select(project,paths=['both.txt']): return intent(s,project,paths=paths,source='worktree',message='Selected source')
    (site/'both.txt').write_bytes(b'new source\n'); (other/'both.txt').write_bytes(b'untouched\n')
    refuse('WRITE_SCOPE_DENIED',lambda:select(p)); refuse('WRITE_SCOPE_DENIED',lambda:select(sibling))
    p=s.transition(p['id'],'unlock',p['version'])
    scope=dispatch(s,'GET',ROOT+'/website-scope','site=great-library',None)[1]
    assert scope['project_id']==p['id'] and scope['path_prefix']==''
    assert dispatch(s,'GET',ROOT+'/repositories/'+p['id']+'/workspace','',None)[1]['production_write_scope']
    parent_head=git(install,'rev-parse','HEAD'); parent_index=(install/'.git/index').read_bytes(); sibling_head=git(other,'rev-parse','HEAD'); manifest=(site/'site.json').read_bytes()
    refuse('IGNORED_SELECTION',lambda:select(p,['site.json']))
    op,_=start(s,select(p)); result=wait(s,op,timeout=90); assert result['state']=='succeeded',result
    assert git(site,'show','HEAD:both.txt')==b'new source\n' and (site/'site.json').read_bytes()==manifest
    assert git(install,'rev-parse','HEAD')==parent_head and (install/'.git/index').read_bytes()==parent_index
    assert git(other,'rev-parse','HEAD')==sibling_head and (other/'both.txt').read_bytes()==b'untouched\n'
    assert not configure(install).writable(site)


def test_no_remote_or_worktree_expansion(workspace,monkeypatch):
    install,site,_,configure=workspace; s=configure(site)
    p,_=s.register(str(site),'Great Library'); p=s.transition(p['id'],'unlock',p['version'])
    for kind in ('switch_branch','restore_historical_file','publish_revision','publish_all','fetch_remote_revision','provision_gitea_repository','edit_ignore_rules'):
        refuse('WEBSITE_PRODUCTION_INTENT_REFUSED',lambda:intent(s,p,kind))
    refuse('REMOTE_WRITE_SCOPE_DENIED',lambda:RemoteOperations(SelectedRevisions(s)).context(p['id'],p['version'],write=True))
    monkeypatch.setenv('MAIN_COMPUTER_REVISION_PRODUCTION_GITEA_TARGETS',json.dumps({'test':{'project':str(site),'repository_id':123}}))
    refuse('REMOTE_WRITE_SCOPE_DENIED',lambda:production_target(s,site,{'alias':'test','kind':'gitea'},{'id':123,'private':True}))


@pytest.mark.parametrize('defect',['parent-tracked','manifest-tracked','manifest-unignored','parent-unignored','wrong-id','linked-metadata','arbitrary-descendant'])
def test_fail_closed_admission(workspace,defect):
    install,site,_,configure=workspace
    if defect=='parent-tracked': git(install,'add','-f','runtime/websites/great-library')
    elif defect=='manifest-tracked': git(site,'add','-f','site.json')
    elif defect=='manifest-unignored': (site/'.git/info/exclude').write_text('')
    elif defect=='parent-unignored': (install/'.gitignore').write_text('')
    elif defect=='wrong-id': (site/'site.json').write_text('{"id":"other-site"}')
    elif defect=='linked-metadata':
        (site/'.git').rename(site/'actual-git'); (site/'.git').write_text('gitdir: actual-git\n')
    else:
        site=install/'arbitrary'; site.mkdir(); commit_fixture(site)
    refuse('INVALID_PRODUCTION_SCOPE',lambda:configure(site))


def test_revoked_boundary_blocks_existing_plan(workspace):
    install,site,_,configure=workspace; s=configure(site); p,_=s.register(str(site),'Great Library'); p=s.transition(p['id'],'unlock',p['version'])
    (site/'both.txt').write_bytes(b'changed\n'); plan=intent(s,p,paths=['both.txt'],source='worktree',message='Preserve source')
    (site/'.git/info/exclude').write_text('')
    assert not s.writable(site)
    refuse('WRITE_SCOPE_DENIED',lambda:start(s,plan))
    assert git(site,'show','HEAD:both.txt')==b'original\n'
    revoked=configure(install)
    refuse('WRITE_SCOPE_DENIED',lambda:authorize_plan(revoked,site,plan))


def test_committed_manifest_even_if_staged_deleted_refused(workspace):
    install,site,_,configure=workspace
    git(site,'add','-f','site.json'); git(site,'commit','-m','wrong metadata ownership')
    git(site,'rm','--cached','site.json')
    refuse('INVALID_PRODUCTION_SCOPE',lambda:configure(site))


def test_native_gitlink_even_if_staged_deleted_refused(workspace):
    install,site,_,configure=workspace
    git(install,'add','-f','runtime/websites/great-library'); git(install,'commit','-m','wrong parent ownership')
    git(install,'rm','--cached','runtime/websites/great-library')
    refuse('INVALID_PRODUCTION_SCOPE',lambda:configure(site))
