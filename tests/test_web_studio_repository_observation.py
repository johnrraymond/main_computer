"""GLR10B5: scoped Git evidence, no new write or enrollment authority."""
from urllib.parse import urlsplit
import pytest
from main_computer.revision_service import RevisionService, RevisionError
from main_computer.viewport_routes_revision_service import dispatch, ROOT as API
from main_computer.website_project_manifest import read_website_project_files
from main_computer.mcel_web_studio_application import render_web_studio_page
from test_mcel_web_studio_ws07 import websites, call, refuse, ALPHA, BETA, ROOT, setup, git, enroll


def observe(s, root, site='alpha-site'):
    revision=read_website_project_files(root,site)['revision']
    return call(s,'GET','website-observation',{'site':site,'revision':revision})


def test_native_counts_are_website_scoped(websites):
    s,a,b,p,q=websites
    git(a,'add','--','runtime/websites/alpha-site','runtime/websites/beta-site')
    git(a,'commit','-m','complete website baseline')
    assert observe(s,a)['change_state']=='clean'
    (a/ALPHA).write_bytes(b'first');git(a,'add','--',ALPHA);(a/ALPHA).write_bytes(b'second')
    (a/BETA).write_bytes(b'unrelated');(a/'old.txt').write_bytes(b'unrelated')
    (a/'runtime/websites/alpha-site/new.txt').write_bytes(b'new')
    head=git(a,'rev-parse','HEAD');index=(a/'.git/index').read_bytes()
    v=observe(s,a)
    assert v['ownership']=='native' and v['repository']==str(a) and v['path_prefix']=='runtime/websites/alpha-site'
    assert v['branch']=='main' and v['head_oid']==head.decode().strip()
    assert v['counts']==dict(total=2,staged=1,unstaged=1,untracked=1,conflicted=0,cross_scope=0)
    assert v['change_state']=='changes' and v['atomic_snapshot'] is False
    assert git(a,'rev-parse','HEAD')==head and (a/'.git/index').read_bytes()==index
    assert len(s.list()['projects'])==2


@pytest.mark.parametrize('line_ending', [b'\n', b'\r\n'], ids=['lf', 'crlf'])
def test_nested_unregistered_observed_without_enrollment(websites, tmp_path, monkeypatch, line_ending):
    # Simulate a Windows user-level Git setting without modifying the user's
    # config. Revision Service deliberately reads without global configuration.
    global_config=tmp_path/'fixture-global.gitconfig'
    global_config.write_bytes(b'[core]\n\tautocrlf = true\n')
    monkeypatch.setenv('GIT_CONFIG_GLOBAL', str(global_config))
    s,a,b,p,q=websites; nested=a/'runtime/websites/alpha-site'
    git(nested,'init','--template=','--initial-branch=main')
    git(nested,'config','user.name','Fixture Author');git(nested,'config','user.email','fixture@example.invalid');git(nested,'config','core.autocrlf','false')
    (nested/'.git/info').mkdir(exist_ok=True)
    (nested/'.git/info/exclude').write_text('/site.json\n')
    for name in ('index.html','builder.json','style.css','script.js','runtime.js'):
        path=nested/name
        path.write_bytes(path.read_bytes().replace(b'\r\n',b'\n').replace(b'\n',line_ending))
    git(nested,'add','--','.');git(nested,'commit','-m','independent site')
    baseline=observe(s,a)
    assert baseline['change_state']=='clean' and baseline['counts']['total']==0, baseline
    (nested/'new.txt').write_text('new')
    fresh=RevisionService(s.state_root.parent/'fresh-readout',s.roots,main_root=a)
    v=observe(fresh,a)
    assert v['ownership']=='independent' and v['repository']==str(nested) and v['path_prefix']==''
    assert v['registration']=='unregistered'
    assert v['counts']==dict(total=1,staged=0,unstaged=0,untracked=1,conflicted=0,cross_scope=0), v
    assert not fresh.state_root.exists()
    assert observe(s,a)['registration']=='unregistered'
    refuse('WEBSITE_REPOSITORY_UNREGISTERED',lambda:call(s,'GET','website-scope',{'site':'alpha-site'}))
    n=enroll(s,nested,'Independent')['id']; assert observe(s,a)['registration']=='registered'
    s.transition(n,'lock',1); assert observe(s,a)['registration']=='locked'
    s.transition(n,'unlock',2); assert observe(s,a)['registration']=='registered'
    git(nested,'checkout','--detach');assert observe(s,a)['head_state']=='detached' and observe(s,a)['branch'] is None


def test_unversioned_and_unsupported_not_clean(websites):
    s,a,b,p,q=websites
    (a/'.gitignore').write_text('runtime/websites/hub-site/\n')
    v=observe(s,a,'hub-site');assert v['change_state']=='not_versioned' and v['counts'] is None
    nested=a/'runtime/websites/alpha-site';(nested/'.git').write_text('gitdir: missing\n')
    v=observe(s,a);assert v['ownership']=='unavailable' and v['counts'] is None and v['repository'] is None


def test_cross_scope_rename_is_not_clean(websites):
    s,a,b,p,q=websites
    git(a,'add','--','runtime/websites/alpha-site','runtime/websites/beta-site');git(a,'commit','-m','complete baseline')
    git(a,'mv',ALPHA,'runtime/websites/beta-site/renamed-alpha.html')
    v=observe(s,a)
    assert v['change_state']=='changes' and v['counts']['cross_scope']==1
    assert v['counts']['total']==0


def test_stale_and_malformed_requests(websites):
    s,a,b,p,q=websites;rev=read_website_project_files(a,'alpha-site')['revision']
    (a/ALPHA).write_bytes(b'changed')
    refuse('STALE_WEBSITE_REVISION',lambda:call(s,'GET','website-observation',{'site':'alpha-site','revision':rev}))
    refuse('INVALID_WEBSITE_SCOPE',lambda:call(s,'GET','website-observation',{'site':'alpha-site'}))
    refuse('INVALID_WEBSITE_SCOPE',lambda:call(s,'GET','website-observation',{'site':'../alpha-site','revision':rev}))
    refuse('INVALID_QUERY',lambda:call(s,'GET','website-observation',{'site':'alpha-site','revision':rev,'path':str(b)}))


def test_browser_actual_mcel_readout_and_selection_reset(websites):
    from playwright.sync_api import sync_playwright, expect
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from test_mcel_web_studio_ws02 import call as project_call
    from tools.mcel_test_intent_witness import install_intent_witness, execute_intent
    s,a,b,p,q=websites
    def bridge(path,body):
        if path.startswith(API+'/'):
            u=urlsplit(path)
            try:return dispatch(s,'GET',u.path,u.query)
            except RevisionError as e:return e.status,e.payload()
        return project_call(a,path,body)
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=browser.new_page(viewport={'width':1400,'height':900});page.expose_function('repoReadout',bridge)
            shim='''<script>window.fetch=async(path,opts={})=>{const [status,value]=await window.repoReadout(String(path),opts.body?JSON.parse(opts.body):null);return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});};</script>'''
            page.set_content(render_web_studio_page(ROOT).replace('</head>',shim+'</head>',1),wait_until='load')
            assert page.evaluate('window.__mcelAppMountReady') is True
            witness=install_intent_witness(page,'web-studio','GLR10B5 readout')
            run=lambda n,args=None:execute_intent(page,witness,n,args)
            assert run('choose-site',{'key':'alpha-site'})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="alpha-site"')
            page.get_by_role('tab',name='Revision Control',exact=True).click()
            region=page.locator('[data-mcel-region="interface-region:web-studio.revisions"]')
            region.get_by_role('button',name='Refresh repository state').click()
            expect(region.locator('[data-mcel-metric="owner"]')).to_contain_text('Main Computer',timeout=15000)
            expect(region.locator('[data-mcel-metric="branch"]')).to_contain_text('main')
            assert run('choose-site',{'key':'beta-site'})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="beta-site"')
            assert page.evaluate('window.__mcelWorkbench.app.readState("state:repository-report")??null') is None
            nested=a/'runtime/websites/beta-site';git(nested,'init','--template=','--initial-branch=main')
            git(nested,'config','user.name','Fixture Author');git(nested,'config','user.email','fixture@example.invalid');git(nested,'config','core.autocrlf','false')
            git(nested,'add','--','.');git(nested,'commit','-m','independent site')
            (nested/'new.txt').write_text('new')
            page.get_by_role('tab',name='Revision Control',exact=True).click()
            region.get_by_role('button',name='Refresh repository state').click()
            expect(region.locator('[data-mcel-metric="owner"]')).to_contain_text('Independent website repository',timeout=15000)
            expect(region.locator('[data-mcel-metric="total"]')).to_contain_text('1')
            expect(region.locator('[data-mcel-metric="registration"]')).to_contain_text('Not registered')
        finally: browser.close()


def test_status_readout_skips_diff_summaries(websites,monkeypatch):
    s,a,b,p,q=websites
    actual=s.git.run
    def no_diff(root,*args,**kwargs):
        assert args[0]!='diff', 'Readout should not compute diff summaries'
        return actual(root,*args,**kwargs)
    monkeypatch.setattr(s.git,'run',no_diff)
    assert observe(s,a)['counts'] is not None


from test_great_library_web_studio_lifecycle import adopted, docker


def test_adopted_great_library_readout_and_existing_handoff(tmp_path,docker):
    from playwright.sync_api import sync_playwright, expect
    from tools.mcel_phase2b_browser import launch_semantic_browser
    from test_mcel_web_studio_ws02 import call as project_call
    from tools.mcel_test_intent_witness import install_intent_witness, execute_intent
    root=tmp_path.resolve();project=adopted(root);nested=project.path
    git(nested,'init','--template=','--initial-branch=main')
    git(nested,'config','user.name','Fixture Author');git(nested,'config','user.email','fixture@example.invalid');git(nested,'config','core.autocrlf','false')
    (nested/'.git/info').mkdir(exist_ok=True);(nested/'.git/info/exclude').write_text('/site.json\n')
    (nested/'README.md').write_text('initial');git(nested,'add','--','README.md');git(nested,'commit','-m','base');(nested/'README.md').write_text('changed')
    s=RevisionService(root/'revision-state',[root],main_root=root)
    p=enroll(s,nested,'Great Library')['id']; requests=[]
    def bridge(path,body):
        requests.append(path)
        if path.startswith(API+'/'):
            u=urlsplit(path)
            try:return dispatch(s,'GET',u.path,u.query)
            except RevisionError as e:return e.status,e.payload()
        return project_call(root,path,body)
    with sync_playwright() as pw:
        browser,_=launch_semantic_browser(pw)
        try:
            page=browser.new_page(viewport={'width':1400,'height':900});page.expose_function('repoReadout',bridge)
            shim='''<script>window.fetch=async(path,opts={})=>{const [status,value]=await window.repoReadout(String(path),opts.body?JSON.parse(opts.body):null);return new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});};</script>'''
            page.set_content(render_web_studio_page(ROOT).replace('</head>',shim+'</head>',1),wait_until='load');assert page.evaluate('window.__mcelAppMountReady') is True
            witness=install_intent_witness(page,'web-studio','GLR10B5 adopted repository readout')
            run=lambda n,args=None:execute_intent(page,witness,n,args)
            assert run('choose-site',{'key':'great-library'})['disposition']=='selected'
            page.wait_for_function('window.__mcelWorkbench.app.readState("state:source")?.site==="great-library"')
            assert page.evaluate('window.__mcelWorkbench.app.readState("state:source").editable') is False
            page.get_by_role('tab',name='Revision Control',exact=True).click()
            region=page.locator('[data-mcel-region="interface-region:web-studio.revisions"]')
            region.get_by_role('button',name='Refresh repository state').click()
            expect(region.locator('[data-mcel-metric="owner"]')).to_contain_text('Independent website repository',timeout=15000)
            expect(region.locator('[data-mcel-metric="unstaged"]')).to_contain_text('1')
            assert run('open-revisions',{'view':'changes'})['disposition']=='completed'
            assert any(path.startswith(API+'/website-scope?') for path in requests)
            assert not docker[1], 'Observation and handoff must not operate Docker'
        finally: browser.close()
