"""E2B shared address validation and generated Calculator restoration witness.
Only browser transport is substituted; compiler, runtime, capability port and
mathematical core are production. No service request may be restored.
"""
import json
from urllib.parse import urlencode, urlsplit, parse_qsl
import pytest
from main_computer.mcel_navigation_contract import make_destination, NavigationContractError
from main_computer.mcel_calculator_expanded_host import render_expanded_page
from test_mcel_workspace_address_authority import node
from test_mcel_calculator_expanded import browser, select

BASE='/applications/calculator'

@pytest.mark.parametrize('params',[
    {'mode':'basic'}, {'mode':'help'}, {'mode':'symbolic'}, {'mode':'graphing'},
    {'mode':'basic','expression':'(2 + 3)*4'},
    {'mode':'graphing','expression':'x^2','xMin':'-2.5','xMax':'2e1','yMin':'-3','yMax':'10'},
])
def test_codec_acceptance(params):
    href=BASE+'?'+urlencode(params)
    make_destination('workspace.calculator',href)
    assert dict(parse_qsl(urlsplit(json.loads(node('codec',input=json.dumps([['calculator',href]])))[0]).query))==params

@pytest.mark.parametrize('query',[
    'expression=2%2B2','mode=help&expression=secret','mode=symbolic&expression=2%2B2',
    'mode=basic&xMin=-2','mode=graphing&expression=x','mode=graphing&xMin=-2',
    'mode=graphing&expression=x&xMin=2&xMax=1&yMin=0&yMax=10',
    'mode=graphing&expression=x&xMin=0&xMax=1e999&yMin=0&yMax=10',
    'mode=graphing&expression=x&xMin=0x0&xMax=2&yMin=0&yMax=10',
    'mode=basic&expression=%00','mode=basic&expression=+','mode=basic&expression=%FF',
    'mode=basic&mode=help','mode=basic&message=secret','mode=basic&expression='+'x'*513,
])
def test_codec_refusal(query):
    href=BASE+'?'+query
    with pytest.raises(NavigationContractError):make_destination('workspace.calculator',href)
    assert json.loads(node('codec',input=json.dumps([['calculator',href]])))==[None]


def open_address(browser, params):
    p=browser.new_page(viewport={'width':1280,'height':850});p.set_default_timeout(10000)
    p.on('pageerror',lambda e:print('Browser error:',e))
    p.route('**/*',lambda r:r.abort())
    href='http://mcel-navigation.test'+BASE+('?' + urlencode(params) if params else '')
    bootstrap='''<script>
    window.__probeURL=new URL(HREF);window.__commits=[];window.__serviceCalls=[];
    const store=new Map();Object.defineProperty(window,'localStorage',{configurable:true,value:{getItem:k=>store.get(String(k))??null,setItem:(k,v)=>store.set(String(k),String(v)),removeItem:k=>store.delete(String(k)),clear:()=>store.clear(),key:i=>[...store.keys()][i]??null,get length(){return store.size;}}});
    for(const k of ['pushState','replaceState'])history[k]=(s,t,h)=>{__commits.push([k,h]);__probeURL=new URL(h,__probeURL);};
    window.fetch=async(url,opts)=>{__serviceCalls.push(String(url));throw Error('Unexpected remote request: '+url);};
    window.__traverse=q=>{__probeURL=new URL('/applications/calculator?'+q,__probeURL);dispatchEvent(new PopStateEvent('popstate'));};
    </script>'''.replace('HREF',json.dumps(href))
    html=render_expanded_page(promoted=True)
    replacements={
        'global.location?.protocol?.startsWith("http")&&global.location.pathname+global.location.search!==href':'global.__probeURL.protocol.startsWith("http")&&global.__probeURL.pathname+global.__probeURL.search!==href',
        'receive(global.location.pathname+global.location.search)':'receive(global.__probeURL.pathname+global.__probeURL.search)',
        "calculatorWorkspaceAddress:location.pathname==='/applications/calculator'":"calculatorWorkspaceAddress:__probeURL.pathname==='/applications/calculator'",
        "const u=new URL(global.location.href);\n        u.searchParams.delete('mcel-shell-child');":"const u=new URL(global.__probeURL.href);\n        u.searchParams.delete('mcel-shell-child');",
    }
    for old,new in replacements.items():
        assert old in html,old
        html=html.replace(old,new,1)
    try:
        p.set_content(html.replace('<head>','<head>'+bootstrap,1),wait_until='domcontentloaded',timeout=60000)
        p.wait_for_function('window.__mcelExpanded?.appId==="calculator"')
        return p
    except Exception:
        p.close();raise


def address(p):return p.evaluate('Object.fromEntries(__probeURL.searchParams)')

def execute(p, name, args):
    result=p.evaluate('([name,args])=>__mcelExpanded.app.execute("intent:"+name,args)',[name,args])
    assert result['disposition']=='completed',result


def test_calculator_arithmetic_address_and_history(browser):
    p=open_address(browser,{'mode':'basic','expression':'2+3'})
    try:
        p.wait_for_function("__mcelExpanded.app.readState('state:arithmetic-result')==='5'")
        form=p.locator('form[data-intent="intent:evaluate"] input[name="expression"]')
        assert form.input_value()=='2+3'
        form.fill('7*8')
        assert address(p)=={'mode':'basic','expression':'2+3'},address(p)
        execute(p,'evaluate',{'expression':'7*8'})
        assert address(p)=={'mode':'basic','expression':'7*8'},address(p)
        p.evaluate("__traverse('mode=basic&expression=2%2B3')")
        p.wait_for_function("__mcelExpanded.app.readState('state:arithmetic-result')==='5'")
        assert form.input_value()=='2+3'
        p.evaluate("__traverse('mode=basic')")
        assert form.input_value()==''
        assert p.evaluate("__mcelExpanded.app.readState('state:arithmetic-result')")==''
        assert p.evaluate('__commits.map(c=>c[0])')==['pushState']
        # Explicit Clear revokes the last calculation, including its address.
        form.fill('3+4');execute(p,'evaluate',{'expression':'3+4'})
        p.locator('[data-pad-action="clear"]').click()
        assert address(p)=={'mode':'basic'},address(p)
        assert p.evaluate("__mcelExpanded.app.readState('state:arithmetic-result')")==''
        assert p.evaluate('__serviceCalls')==[]
    finally:p.close()


def test_graph_and_private_modes_restore_without_services(browser):
    params={'mode':'graphing','expression':'x^2','xMin':'-2','xMax':'2','yMin':'-1','yMax':'5'}
    p=open_address(browser,params)
    try:
        p.wait_for_function("__mcelExpanded.app.readState('state:graph-points').length>10")
        assert address(p)==params
        form=p.locator('form[data-intent="intent:draw-graph"]')
        assert form.locator('input[name="expression"]').input_value()=='x^2'
        assert form.locator('input[name="xMin"]').input_value()=='-2'
        select(p,'help');assert address(p)=={'mode':'help'}
        p.evaluate("__traverse('mode=symbolic')")
        assert p.evaluate("__mcelExpanded.app.readState('state:mode')")=='symbolic'
        assert p.evaluate('__serviceCalls')==[]
        p.evaluate("__traverse('mode=graphing')")
        assert p.evaluate("__mcelExpanded.app.readState('state:graph-points')")==[]
        assert form.locator('input[name="expression"]').input_value()==''
        execute(p,'draw-graph',{'expression':'x','xMin':-2,'xMax':2,'yMin':-4,'yMax':4})
        assert address(p)=={'mode':'graphing','expression':'x','xMin':'-2','xMax':'2','yMin':'-4','yMax':'4'}
        assert p.evaluate('__serviceCalls')==[]
    finally:p.close()


@pytest.mark.parametrize('mode',['symbolic','help'])
def test_fresh_private_mode_is_inert(browser,mode):
    p=open_address(browser,{'mode':mode})
    try:
        assert p.evaluate("__mcelExpanded.app.readState('state:mode')")==mode
        assert p.evaluate('__serviceCalls')==[]
    finally:p.close()


def test_invalid_address_refused_without_dispatch(browser):
    p=open_address(browser,{'mode':'symbolic','expression':'private'})
    try:
        assert 'Invalid Calculator workspace address' in p.locator('[data-mcel-calculator-address-error]').inner_text()
        assert p.evaluate("__mcelExpanded.app.readState('state:mode')")=='basic'
        assert p.evaluate('__serviceCalls')==[]
        assert p.evaluate('__commits')==[]
    finally:p.close()

