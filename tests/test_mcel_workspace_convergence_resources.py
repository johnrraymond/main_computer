"""Native app convergence witnesses. Fixture substitutes URL/history transport only;
real compiled hosts, ports, address codec, runtime and operation receipts execute.
The real HTTP witness lives in test_mcel_workspace_convergence_resources_http.py.
"""
import json
from urllib.parse import urlencode
import pytest
from test_mcel_document_candidate import STUB as DOC_STUB
from test_mcel_terminal_surface import STUB as TERM_STUB, SERVICE
from test_mcel_resource_activation_pilot import browser
from test_mcel_workspace_address_authority import node
from main_computer.mcel_navigation_contract import make_destination, NavigationContractError
from main_computer.mcel_document_candidate_host import render_document_candidate
from main_computer.mcel_terminal_application import render_terminal_page
from main_computer.mcel_semantic_other_apps_host import render_semantic_page

FILE_STUB = '''<script>
window.calls=[];window.fetch=async(url,opts)=>{const q=JSON.parse(opts.body||'{}');calls.push([url,q]);let d={ok:true};
const make=(relative_path,kind='file')=>({relative_path,name:relative_path.split('/').at(-1),kind,category:'text',suggested_app:'document',bytes:12});
if(url.endsWith('/roots'))d.roots=[{id:'workspace',label:'Workspace'},{id:'other',label:'Other'}];
else if(url.endsWith('/list')){const paths={'': [make('src','directory'),make('README.md')],src:[make('src/deep','directory')],'src/deep':[make('src/deep/Alpha β.md'),make('src/deep/Beta.md')]};if(!Object.hasOwn(paths,q.relative_path))throw Error('Missing directory');Object.assign(d,{root_id:q.root_id,relative_path:q.relative_path,entries:paths[q.relative_path]});}
else if(url.endsWith('/search'))Object.assign(d,{root_id:q.root_id,results:[make('src/deep/Alpha β.md')]});
else if(url.endsWith('/read'))Object.assign(d,{readable:true,content:'Content for '+q.relative_path,entry:make(q.relative_path)});
else throw Error('Unexpected fixture '+url);return {ok:true,json:async()=>d};};
</script>'''
TERMINAL_STUB='<script>'+TERM_STUB+SERVICE.replace('window.deferRun=false;', '''window.deferRun=false;window.terminalActions=[];roster=[{id:'session-a',label:'A',cwd:'.',history:[],busy:false,mode:'command'},{id:'session-b',label:'B',cwd:'.',history:[],busy:false,mode:'command'}];''').replace("const req=JSON.parse(opts.body||'{}');", "const req=JSON.parse(opts.body||'{}');terminalActions.push(req.action||'run');")+'</script>'


def html_for(app):
    if app=='document':return render_document_candidate().replace('</head>',DOC_STUB+'</head>')
    if app=='terminal':return render_terminal_page().replace('</head>',TERMINAL_STUB+'</head>')
    if app=='file-explorer':return render_semantic_page('file-manager',promoted=True).replace('</head>',FILE_STUB+'</head>')
    raise AssertionError(app)


def isolated(browser,app,params=None,empty_terminal=False):
    page=browser.new_page(viewport={'width':1280,'height':850});page.set_default_timeout(10000)
    page.route('**/*',lambda r:r.abort())
    href='http://mcel-navigation.test/applications/'+app+('?' + urlencode(params) if params else '')
    html=html_for(app)
    if empty_terminal:html=html.replace("window.fetch=async(url,opts={})=>{", "roster=[];window.fetch=async(url,opts={})=>{",1)
    # Substitute only physical browser URL/history for the existing no-network lab.
    # App identity, query values, restore dispatch and commit code remain production.
    start='<script>window.__probeURL=new URL('+json.dumps(href)+');window.__commits=[];for(const k of ["pushState","replaceState"])history[k]=(s,t,h)=>{__commits.push([k,h]);__probeURL=new URL(h,__probeURL);};</script>'
    old='global.location?.protocol?.startsWith("http")&&global.location.pathname+global.location.search!==href'
    assert old in html
    html=html.replace(old,'global.__probeURL.protocol.startsWith("http")&&global.__probeURL.pathname+global.__probeURL.search!==href',1)
    if app=='document':
        old='const u=new URL(location.href);if(u.pathname!==base)return;'
        assert old in html;html=html.replace(old,'const u=new URL(__probeURL.href);if(u.pathname!==base)return;',1)
    if app=='terminal':
        old='const u=new URL(global.location.href);if(u.pathname===base)'
        assert old in html;html=html.replace(old,'const u=new URL(__probeURL.href);if(u.pathname===base)',1)
        old="terminalWorkspaceAddress:location.pathname==='/applications/terminal'"
        assert old in html;html=html.replace(old,"terminalWorkspaceAddress:__probeURL.pathname==='/applications/terminal'",1)
    if app=='file-explorer':
        old="const u=new URL(global.location.href);if(u.pathname==='/applications/file-explorer')"
        assert old in html;html=html.replace(old,"const u=new URL(__probeURL.href);if(u.pathname==='/applications/file-explorer')",1)
        old="fileWorkspaceAddress:true&&location.pathname==='/applications/file-explorer'"
        assert old in html;html=html.replace(old,"fileWorkspaceAddress:true&&__probeURL.pathname==='/applications/file-explorer'",1)
    # The generated host can contain ancillary presentation resources and
    # nested browsing contexts. Their load events are not workspace readiness.
    # Wait for the DOM, then the native mount, then the scenario's own restore
    # assertions. Keep all original deadlines and functional assertions.
    try:
        page.set_content(html.replace('<head>','<head>'+start,1), wait_until='domcontentloaded', timeout=60000)
        page.wait_for_function('window.__mcelWorkbench?.appId=== '+json.dumps(app))
        return page
    except Exception:
        page.close()
        raise


def op(page,name,args=None,expected='completed'):
    r=page.evaluate('([name,args])=>__mcelWorkbench.app.execute("intent:"+name,args)',[name,args or {}])
    assert r['disposition']==expected,r


def address(page):return page.evaluate('Object.fromEntries(__probeURL.searchParams)')


def test_resource_address_codec_parity():
    good=[('document','document=chapter%2FAlpha+%CE%B2.md'),('document','document=new%3A'+'a'*32),('document','document='),('terminal','session=session-a'),('file-explorer','root=workspace&directory=src%2Fdeep&search=Alpha+%CE%B2&preview=src%2Fdeep%2FAlpha+%CE%B2.md')]
    bad=[('document','document=..%2Fsecret'),('document','document=C%3Afoo'),('terminal','session='),('terminal','session=x&command=echo'),('file-explorer','directory=src'),('file-explorer','root=workspace&directory=..%2Fsecret'),('file-explorer','root=workspace&preview='),('file-explorer','root=workspace&search=++'),('file-explorer','root=workspace&root=other')]
    for app,q in good:make_destination('workspace.probe',f'/applications/{app}?{q}')
    for app,q in bad:
        with pytest.raises(NavigationContractError):make_destination('workspace.probe',f'/applications/{app}?{q}')
    assert all(json.loads(node('codec',input=json.dumps([(a,f'/applications/{a}?{q}') for a,q in good]))))
    assert json.loads(node('codec',input=json.dumps([(a,f'/applications/{a}?{q}') for a,q in bad])))==[None]*len(bad)


def test_document_open_address_and_fresh_restore(browser):
    p=isolated(browser,'document')
    try:
        op(p,'list-documents');op(p,'select-document',{'key':'sample.md'},'selected');op(p,'open-document')
        assert address(p)=={'document':'sample.md'}
        op(p,'select-document',{'key':'other.md'},'selected');op(p,'open-document');assert address(p)=={'document':'other.md'}
        assert p.evaluate('__commits.map(x=>x[0])')==['pushState','pushState']
        op(p,'open-scratchpad');assert address(p)=={'document':''}
    finally:p.close()
    p=isolated(browser,'document',{'document':'sample.md'})
    try:
        p.wait_for_function("__mcelWorkbench.app.readState('state:opened-document')?.includes('original source')")
        assert address(p)=={'document':'sample.md'}
        assert p.evaluate("__mcelWorkbench.app.getDocumentSurface('surface-node:document.draft').getState().html.includes('Hello world')")
        assert p.evaluate("calls.map(c=>c[0].split('/docs/')[1])")==['files','read','candidate-draft/read']
    finally:p.close()


def test_document_missing_no_fallback_or_write(browser):
    p=isolated(browser,'document',{'document':'missing.md'})
    try:
        p.wait_for_function("document.querySelector('#mcel-workbench-status').textContent.includes('Addressed document unavailable')")
        assert address(p)=={'document':'missing.md'}
        assert p.evaluate("calls.map(c=>c[0].split('/docs/')[1])")==['files']
    finally:p.close()


def test_terminal_existing_session_selection_and_missing(browser):
    for target in ('session-a','session-missing'):
        p=isolated(browser,'terminal',{'session':target})
        try:
            p.wait_for_function("document.querySelector('[data-mcel-terminal-add]')?.disabled===false")
            assert p.evaluate('terminalActions')==['list']
            if target=='session-a':
                assert p.locator('[data-mcel-terminal-select="session-a"]').get_attribute('aria-pressed')=='true'
                p.locator('[data-mcel-terminal-select="session-b"]').click();assert address(p)=={'session':'session-b'}
            else:
                assert p.locator('[data-mcel-terminal-select][aria-pressed="true"]').count()==0
                assert 'unavailable' in p.locator('[data-mcel-terminal-empty]').inner_text().lower()
                assert address(p)=={'session':target}
            assert p.evaluate('runRequests')==[]
        finally:p.close()


def test_explorer_restore_listing_search_preview_without_handoff(browser):
    wanted={'root':'workspace','directory':'src/deep','search':'Alpha β','preview':'src/deep/Alpha β.md'}
    p=isolated(browser,'file-explorer',wanted)
    try:
        p.wait_for_function("__mcelWorkbench.app.readState('state:preview')?.content?.includes('Alpha β')")
        p.wait_for_function("!document.querySelector('#mcel-workbench').inert")
        assert address(p)==wanted
        assert p.locator('form[data-intent="intent:search"] input[name="query"]').input_value()=='Alpha β'
        assert p.evaluate("calls.map(c=>c[0].split('/file-explorer/')[1])")==['roots','list','list','list','search','read']
        assert p.evaluate("calls.filter(c=>c[0].endsWith('/list')).map(c=>c[1].relative_path)")==['','src','src/deep']
        op(p,'enter-directory',{'relativePath':'src'});assert address(p)=={'root':'workspace','directory':'src'}
        assert p.evaluate("__mcelWorkbench.app.readState('state:preview')") is None
    finally:p.close()


def test_explorer_unknown_root_and_directory_no_fallback(browser):
    for params,expected in [({'root':'missing'},['roots']),({'root':'workspace','directory':'missing'},['roots','list'])]:
        p=isolated(browser,'file-explorer',params)
        try:
            p.locator('[data-mcel-file-address-error]').wait_for()
            assert address(p)==params
            assert p.evaluate("calls.map(c=>c[0].split('/file-explorer/')[1])")==expected
            assert p.evaluate("__mcelWorkbench.app.readState('state:entries')") is None
        finally:p.close()


def test_terminal_empty_address_does_not_create_session(browser):
    p=isolated(browser,'terminal',empty_terminal=True)
    try:
        p.wait_for_function("document.querySelector('[data-mcel-terminal-add]')?.disabled===false")
        assert p.evaluate('terminalActions')==['list']
        assert p.locator('[data-mcel-terminal-select]').count()==0
        assert address(p)=={}
        p.locator('[data-mcel-terminal-add]').click()
        p.wait_for_function("document.querySelector('[data-mcel-terminal-select][aria-pressed=true]')!==null")
        assert p.evaluate('terminalActions')==['list','create']
        assert address(p)=={'session':'session-1'}
    finally:p.close()
