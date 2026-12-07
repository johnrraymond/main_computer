"""Exact user-checkout admission and actual repository-list interactions."""
from pathlib import Path
from types import SimpleNamespace
import pytest
from main_computer.revision_service import RevisionError
from main_computer.revision_service.cutover import production_target
from main_computer.viewport_routes_revision_service import ROOT, dispatch, scope_config, register_main_for_viewport
from test_revision_service_revctrl02b1 import commit_fixture, git, setup, enroll
from test_revision_service_revctrl02b2 import start, wait
from test_revision_control_revctrl03 import browser, observe, until


def call(s, method, path, body=None):
    return dispatch(s, method, ROOT+path, '', body)[1]


def test_user_checkout_exact_scope_and_lock(tmp_path, monkeypatch):
    home=tmp_path/'home';home.mkdir();root=home/'main_computer';root.mkdir();commit_fixture(root)
    sibling=home/'other';sibling.mkdir();commit_fixture(sibling)
    install=home/'installed';install.mkdir()
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
    for k in ('MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS','MAIN_COMPUTER_REVISION_ISOLATED_WRITE_ROOTS','MAIN_COMPUTER_REVISION_READ_ROOTS'):
        monkeypatch.delenv(k, raising=False)
    server=SimpleNamespace(debug_root=install,revision_discover_user_checkout=True,signal=lambda *a,**k:None)
    s=scope_config(server);p=register_main_for_viewport(server)['project'];pid=p['id']
    assert s.main_root==install and s.checkout_root==root and p['path']==str(root)
    assert p['locked'] and p['write_scope_admitted'] and p['is_main_computer']
    assert s.writable(root) and not s.writable(sibling) and not s.writable(install)
    assert s.list()['main_project']==p
    with pytest.raises(RevisionError):s.register(str(sibling),'Other')
    workspace=lambda:call(s,'GET',f'/repositories/{pid}/workspace')
    assert not workspace()['production_write_scope']
    (root/'both.txt').write_bytes(b'new source bytes\n')
    def prepare(v):return call(s,'POST','/intents',{'kind':'preserve_selected_work','project_id':pid,'expected_version':v,'paths':['both.txt'],'source':'worktree','message':'User source witness'})['plan']
    with pytest.raises(RevisionError) as e:prepare(p['version'])
    assert e.value.code=='WRITE_SCOPE_DENIED'
    unlocked=call(s,'POST',f'/projects/{pid}/unlock',{'expected_version':p['version']})['project']
    assert not unlocked['locked'] and workspace()['production_write_scope']
    assert register_main_for_viewport(server)['project']==unlocked
    with pytest.raises(RevisionError) as e:call(s,'POST','/intents',{'kind':'switch_branch','project_id':pid,'expected_version':unlocked['version']})
    assert e.value.code=='INSTALLATION_WORKTREE_PROTECTED'
    plan=prepare(unlocked['version']);op,_=start(s,plan);assert wait(s,op)['state']=='succeeded'
    assert git(root,'show','HEAD:both.txt')==b'new source bytes\n'
    # Exact checkout permission is not remote permission.
    monkeypatch.delenv('MAIN_COMPUTER_REVISION_PRODUCTION_GITEA_TARGETS',raising=False)
    with pytest.raises(RevisionError) as e:production_target(s,root,{'alias':'not-approved','kind':'gitea'},{'id':42,'private':True})
    assert e.value.code=='REMOTE_WRITE_SCOPE_DENIED'
    # Relock persists across service reconstruction, explicit operator scope wins.
    locked=call(s,'POST',f'/projects/{pid}/lock',{'expected_version':unlocked['version']})['project']
    assert locked['locked'] and not workspace()['production_write_scope']
    assert register_main_for_viewport(server)['project']==locked
    monkeypatch.setenv('MAIN_COMPUTER_REVISION_PRODUCTION_PROJECTS','')
    assert not scope_config(server).writable(root)


def test_click_locked_main_repository_and_unlock_relock(browser,setup):
    from urllib.parse import urlsplit
    from main_computer.mcel_revision_control_application import render_revision_control_page
    s,a,b=setup;commit_fixture(a);p=enroll(s,a,'Main Computer')['id'];s.transition(p,'lock',1)
    requests=[]
    def bridge(method,path,body):
        requests.append((method,path,body));u=urlsplit(path)
        try:status,value=dispatch(s,method,u.path,u.query,body)
        except RevisionError as e:status,value=e.status,e.payload()
        return {'status':status,'value':value}
    page=browser.new_page(viewport={'width':1560,'height':1000})
    page.on('dialog',lambda d:d.accept())
    try:
        page.expose_function('__revisionFixtureRequest',bridge)
        page.evaluate('''()=>{window.fetch=async(path,opts={})=>{const r=await window.__revisionFixtureRequest(opts.method||'GET',path,opts.body?JSON.parse(opts.body):null);return {ok:r.status>=200&&r.status<300,status:r.status,json:async()=>r.value}};window.confirm=()=>true;}''')
        page.set_content(render_revision_control_page(),wait_until='domcontentloaded')
        assert page.evaluate('window.__mcelAppMountReady'),page.locator('#mcel-workbench-status').inner_text()
        row=page.locator('[data-mcel-row-selectable][data-record-key="'+p+'"]')
        assert row.count()==1
        assert 'locked' in row.inner_text()
        # A disclosure ancestor must not swallow a row's click. Use the
        # actual generated row/event handler, not app.execute().
        row.evaluate('''r=>{const host=r.parentElement,d=document.createElement('details');d.open=true;host.before(d);d.append(host);}''')
        row.locator('[data-record-field="title"]').click()
        until(page,'p=>window.__mcelWorkbench.app.readState("state:project")===p&&!!window.__mcelWorkbench.app.readState("state:context")',p)
        assert 'locked' in observe(page,'context')['status']
        page.get_by_role('button',name='Unlock selected repository',exact=True).click()
        until(page,'()=>window.__mcelWorkbench.app.readState("state:context")?.authority?.includes("Isolated write scope")')
        assert not s.get(p)['locked'] and 'unlocked' in row.inner_text()
        page.get_by_role('button',name='Lock selected repository',exact=True).click()
        until(page,'()=>window.__mcelWorkbench.app.readState("state:context")?.authority?.startsWith("Locked")')
        assert s.get(p)['locked'] and observe(page,'project')==p
        assert [path for method,path,_ in requests if method=='POST']==[f'{ROOT}/projects/{p}/unlock',f'{ROOT}/projects/{p}/lock']
    finally:page.close()


def test_preflight_remote_url_does_not_disclose_credentials():
    from tools.revision_main_checkout_preflight import remote_descriptor
    assert remote_descriptor('https://user:SECRET@github.com/owner/main_computer.git?token=SECRET')=={'kind':'https','host':'github.com','repository':'owner/main_computer.git'}
    assert remote_descriptor('git@github.com:owner/main_computer.git')=={'kind':'ssh','host':'github.com','repository':'owner/main_computer.git'}
    assert remote_descriptor('C:/private/secret.git')=={'kind':'unsupported_or_local'}
