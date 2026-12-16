"""HUD/replay separation. No GPU or native game execution required."""
import json
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import threading
import os
import pytest
from tools import nanojev_sc26a_live_replay as R
from tools import nanojev_sc26a_play as P


def put(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(obj),encoding='utf-8')


def record(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a',encoding='utf-8') as f:f.write(json.dumps(obj)+'\n')


def receipt_fixture(root):
    a=dict(kind='action',actor=0,key='research:0:-1::',capitalHeld=True,detail=dict(mathWinner='wait:-1:-1::',experimental=dict(neuralRecommendedKey='wait:-1:-1::',appliedWinner=1,orderSource='player',expressionCategory='none')))
    t=dict(kind='tick',capitalHeld=True,summary=dict(totals=[dict(id=0,fleet=14,territory=6,population=80,capacity=7,effectiveCapacity=7,credits=118,stocks={'energy':171},legitimacy=100)]))
    d=dict(round=1,actor=0,selectedKey=a['key'],appliedWinner=1,mathScoreDeficit=.001,pairs=[dict(expressionStage='execution',x='wait',y='research',gain=20,aggregate={'separationPP':33},clippedArms=[])])
    future=dict(d,round=2,actor=1,selectedKey='expand:1:-1::')
    record(root/'play/game/records.jsonl',a);record(root/'play/game/records.jsonl',t)
    put(root/'play/decisions.json',[d,future]);put(root/'report.json',dict(status='RUNNING',precheck={'status':'PASS','cache':{'status':'HIT'},'modelCalls':0},calibration={'status':'PASS'},math={'ticks':[t['summary'],t['summary']]}))
    return a,t,d


def test_live_review_only_committed_transitions(tmp_path):
    a,t,d=receipt_fixture(tmp_path)
    with (tmp_path/'play/game/records.jsonl').open('a') as f:f.write('{"kind":"action",')
    r=R.review(tmp_path,1)
    assert len(r['events'])==2 and len(r['mathRounds'])==len(r['rounds'])==1
    assert r['detail']['decision']==d and r['detail']['native']==a
    assert r['events'][0]['source']=='player' and r['precheck']['cache']['status']=='HIT'
    assert R.review(tmp_path,2)['detail']['decision'] is None
    assert R.review(tmp_path,3)['detail'] is None
    assert R.review(None)['events']==[]
    # A pre-apply decision is not promoted on its own; mismatched receipt
    # identity also cannot be displayed as executed inference evidence.
    put(tmp_path/'play/decisions.json',[dict(d,selectedKey='wait:-1:-1::')]);assert R.review(tmp_path,1)['detail']['decision'] is None


def pending_fixture():
    obs=dict(actor=dict(id=2,role='military',objective='preserve-security'),polity=dict(id=0,legitimacy=69),systems=[dict(id=0,name='Union Prime',owner=0,kind='capital',x=0,y=0,verified=True,observedAt=0,fleet=8,population=50,capacity=3,stock={'energy':60,'ore':20}),dict(id=1,name='Union Frontier',owner=0,kind='mine',x=1,y=1,verified=True,observedAt=0,fleet=7,population=30,capacity=3,stock={'energy':55}),dict(id=2,name='Unknown system',owner=None,kind='mine',x=2,y=0,verified=False,observedAt=None,fleet=None,population=None,stock=None)],links=[dict(a=0,b=1),dict(a=1,b=2)])
    return dict(id=5,round=2,phase='beginning',role='military',observation=obs,math=0,recommended=0,choices=[dict(index=0,key='recruit:0:-1::',order={'k':'recruit','i':0},score=.9),dict(index=1,key='recruit:1:-1::',order={'k':'recruit','i':1},score=.899)],stages=[dict(stage='execution',arm='plus',anchorKey='recruit:0:-1::',selectedKey='recruit:0:-1::',reason='SAMPLED')],comparisons=[dict(stage='execution',x='recruit:0:-1::',y='recruit:1:-1::',separationPP=33.2)],gain=85.9,targetPP=33)


@pytest.fixture
def local(tmp_path):
    receipt_fixture(tmp_path);s=P.Session(tmp_path);s.folder=tmp_path;s.config=P.defaults();s.status='AWAITING_ORDER';s.pending=pending_fixture();s.observation=s.pending['observation'];server=P.server_for(s);t=threading.Thread(target=server.serve_forever,daemon=True);t.start();url=f'http://127.0.0.1:{server.server_port}'
    try:yield s,url
    finally:s.close();server.shutdown();server.server_close();t.join(2)


def test_review_http_read_only(local):
    s,url=local;body=urlopen(url).read().decode();assert 'Game HUD' in body and 'Campaign replay' in body
    p=json.load(urlopen(url+'/api/state'));r=json.load(urlopen(url+'/api/review?step=1'))
    assert p['precheckCache']['status']=='HIT' and p['pending']['id']==5
    assert r['detail']['event']['step']==1 and s.pending['id']==5 and s.answer is None
    with pytest.raises(HTTPError) as exc:urlopen(url+'/api/review?step=999')
    assert exc.value.code==400
    with pytest.raises(HTTPError) as exc:urlopen(Request(url+'/api/review',data=b'{}',method='POST'))
    assert exc.value.code==403
    with pytest.raises(ValueError):s.choose(6,1)
    with pytest.raises(ValueError):s.choose(5,9)
    s.choose(5,1);assert s.answer==(1,'player');assert s.snapshot()['pending'] is None


def test_browser_switch_preserves_order(local):
    executable=os.getenv('SC26_HUD_CHROMIUM')
    if not executable:pytest.skip('Set SC26_HUD_CHROMIUM for browser smoke')
    from playwright.sync_api import sync_playwright
    s,url=local
    pending=s.pending;s.pending=None;s.status='PRECHECK'
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=executable,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1360,'height':900});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        if os.getenv('SC26_HUD_BROWSER_BRIDGE'):
            def bridge(path,opts):
                request=Request(url+path,data=opts.get('body','').encode() if opts.get('method')=='POST' else None,headers=opts.get('headers',{}),method=opts.get('method','GET'))
                try:
                    with urlopen(request) as response:return dict(status=response.status,body=response.read().decode())
                except HTTPError as ex:return dict(status=ex.code,body=ex.read().decode())
            page.expose_function('testHTTP',bridge)
            page.evaluate("()=>{window.fetch=async(path,opts={})=>{let r=await window.testHTTP(path,opts);return {ok:r.status===200,json:async()=>JSON.parse(r.body)}};}")
            page.set_content(urlopen(url).read().decode())
        else:page.goto(url)
        page.locator('#network svg').wait_for();assert 'Verifying autonomous advisers' in page.locator('#commandStatus').inner_text()
        assert not page.locator('#decision').is_visible() and '15' in page.locator('#stats').inner_text()
        page.locator('#network svg g[role=button]').nth(1).locator('.node-hit').click();assert 'Union Frontier' in page.locator('#systemInfo').inner_text()
        s.pending=pending;s.status='AWAITING_ORDER'
        page.locator('#decision').wait_for(state='visible');assert page.locator('#network svg').count()==1
        assert 'Military' in page.locator('#institutionName').inner_text() and 'Recruit at Union Frontier' in page.locator('#orders').inner_text()
        assert not page.locator('#review').is_visible();assert '85.9' not in page.locator('#hud').inner_text()
        assert page.locator('#orders input').count()==1
        assert 'Union Frontier' in page.locator('#orders').inner_text()
        assert page.locator('#network .order-count').count()==2
        assert page.locator('#globalOrders input').count()==0
        page.locator('#orders input').check()
        assert page.locator('#orders input').is_checked()
        assert 'Union Frontier' in page.locator('#chosenOrder').inner_text()
        assert s.answer is None
        assert 'Union Frontier' in page.locator('#systemInfo').inner_text()
        if os.getenv('SC26_HUD_SCREENSHOT'):page.screenshot(path=os.environ['SC26_HUD_SCREENSHOT'],full_page=True)
        page.locator('#replayTab').click();page.locator('#events tbody tr').first.wait_for();assert 'Cache: HIT' in page.locator('#gates').inner_text()
        assert '33.20' in page.locator('#pendingAnalysis').inner_text()
        page.locator('#events tbody tr').first.click();page.locator('#eventDetail').get_by_text('research:0:-1::',exact=True).first.wait_for()
        assert 'player' in page.locator('#eventDetail').inner_text() and s.answer is None
        page.locator('#hudTab').click();assert page.locator('#orders input').is_checked()
        assert 'Union Frontier' in page.locator('#systemInfo').inner_text();assert s.pending['id']==5
        assert page.locator('#orders [data-order-index="1"]').is_enabled()
        page.locator('#orders [data-order-index="1"]').click();page.wait_for_function("document.getElementById('decision').hidden")
        assert s.answer==(1,'player') and not errors,errors
        browser.close()


def test_map_first_mixed_orders(local):
    executable=os.getenv('SC26_HUD_CHROMIUM')
    if not executable:pytest.skip('Set SC26_HUD_CHROMIUM for browser smoke')
    from playwright.sync_api import sync_playwright
    s,url=local;p=s.pending
    p['choices'] += [dict(index=2,key='move:0:1::',order={'k':'move','i':0,'j':1},score=.8),
                     dict(index=3,key='offer:0:1::',order={'k':'offer','i':0,'j':1},score=.7),
                     dict(index=4,key='wait:-1:-1::',order={'k':'wait'},score=.6),
                     dict(index=5,key='future-action:0:1::',order={'k':'future-action','i':0,'j':1},score=.5),
                     dict(index=6,key='trade:0:99:ore:',order={'k':'trade','i':0,'j':99,'g':'ore'},score=.4)]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=executable,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1360,'height':900});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        if os.getenv('SC26_HUD_BROWSER_BRIDGE'):
            def bridge(path,opts):
                req=Request(url+path,data=opts.get('body','').encode() if opts.get('method')=='POST' else None,headers=opts.get('headers',{}),method=opts.get('method','GET'))
                try:
                    with urlopen(req) as response:return dict(status=response.status,body=response.read().decode())
                except HTTPError as ex:return dict(status=ex.code,body=ex.read().decode())
            page.expose_function('testHTTP',bridge)
            page.evaluate("()=>{window.fetch=async(path,opts={})=>{let r=await window.testHTTP(path,opts);return {ok:r.status===200,json:async()=>JSON.parse(r.body)}};}")
            page.set_content(urlopen(url).read().decode())
        else:page.goto(url)
        page.locator('#decision').wait_for(state='visible')
        assert page.locator('#orders input').count()==2
        assert page.locator('#globalOrders input').count()==2
        assert page.locator('#otherOrders input').count()==2
        assert 'Offer a pact' in page.locator('#globalOrders').inner_text()
        assert page.locator('#network [data-system="0"] .order-count').text_content()=='2'
        assert page.locator('#network [data-system="1"] .order-count').text_content()=='2'
        assert page.locator('#network [data-system="2"] .order-count').count()==0
        page.locator('#network [data-system="1"] .node-hit').click()
        assert page.locator('#orders input').count()==2
        page.locator('#orders input[value="2"]').check();assert page.locator('#network .route-preview').count()==1
        page.locator('#zoomIn').click();assert page.locator('#network svg').get_attribute('viewBox')!='0 0 840 520'
        page.locator('#zoomReset').click();assert page.locator('#network svg').get_attribute('viewBox')=='0 0 840 520'
        page.locator('#network [data-system="2"] .node-hit').click();assert page.locator('#orders input').count()==0
        assert 'Move fleet' in page.locator('#chosenOrder').inner_text() and s.answer is None
        assert page.locator('#orders .direct-command').count()==0
        page.locator('#locateRecommendation').click();assert page.locator('#network [data-system="0"]').get_attribute('aria-pressed')=='true'
        assert page.locator('#orders input[value="2"]').is_checked()
        page.locator('#globalOrders input[value="3"]').check();assert page.locator('#network .route-preview').count()==0
        assert s.answer is None
        page.locator('#commit').click();assert page.locator('#confirmOrder').is_visible() and s.answer is None;page.locator('#confirmExecute').click();page.wait_for_function("document.getElementById('decision').hidden")
        assert s.answer==(3,'player') and not errors,errors
        browser.close()


def test_hud_commit_projection(tmp_path):
    s=P.Session(tmp_path);s.folder=tmp_path
    path=tmp_path/'play/game/records.jsonl'
    record(path,dict(kind='action',actor=2,key='recruit:1:-1::',detail={'experimental':{'orderSource':'player'}}))
    record(path,dict(kind='action',actor=7,key='expand:9:-1::'))
    record(path,dict(kind='tick',summary={'totals':[]}))
    record(path,dict(kind='action',actor=4,key='recon:1:-1::'))
    with path.open('a') as f:f.write(json.dumps(dict(kind='action',actor=0,key='research:0:-1::')))
    result=s.snapshot()
    assert result['committedOrders']==[dict(step=1,round=1,role='military',key='recruit:1:-1::',source='player'),dict(step=4,round=2,role='intelligence',key='recon:1:-1::',source=None)]
    assert len(result['rounds'])==1


def test_strategic_deck_crowded_map_and_direct_commands(local):
    executable=os.getenv('SC26_HUD_CHROMIUM')
    if not executable:pytest.skip('Set SC26_HUD_CHROMIUM for browser smoke')
    from playwright.sync_api import sync_playwright
    import copy, math
    s,url=local;p=s.pending;obs=p['observation'];systems=[]
    for i in range(18):
        owner=i//6;angle=owner*2*math.pi/3
        # Deliberately crowded three clusters resembling the smoke topology.
        x=math.cos(angle)*2+math.cos(i%6)*.17;y=math.sin(angle)*2+math.sin(i%6)*.17
        systems.append(dict(id=i,name=('Union','League','Directorate')[owner]+' '+str(i%6),owner=owner if i!=17 else None,kind='capital' if i%6==5 else 'mine',x=x,y=y,verified=i<16,observedAt=1 if i<17 else None,fleet=i+1 if i<17 else None,capacity=i%5+1 if i<17 else None,stock={'energy':10+i,'food':5+i,'ore':0 if i==0 else 20+i,'parts':3+i,'equipment':6+i} if i<17 else None))
    obs['systems']=systems;obs['links']=[dict(a=i,b=i+1) for i in range(17)];s.observation=obs
    p['choices'].append(dict(index=2,key='attack:0:1::',order={'k':'attack','i':0,'j':1},score=.8))
    # Round 2 has one committed subject order; a selected order is not evidence.
    path=s.folder/'play/game/records.jsonl';record(path,dict(kind='action',actor=1,key='expand:0:-1::',capitalHeld=True,detail={'experimental':{'orderSource':'auto'}}))
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=executable,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1440,'height':1000});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        if os.getenv('SC26_HUD_BROWSER_BRIDGE'):
            def bridge(path,opts):
                req=Request(url+path,data=opts.get('body','').encode() if opts.get('method')=='POST' else None,headers=opts.get('headers',{}),method=opts.get('method','GET'))
                try:
                    with urlopen(req) as response:return dict(status=response.status,body=response.read().decode())
                except HTTPError as ex:return dict(status=ex.code,body=ex.read().decode())
            page.expose_function('testHTTP',bridge)
            page.evaluate("()=>{window.fetch=async(path,opts={})=>{let r=await window.testHTTP(path,opts);return {ok:r.status===200,json:async()=>JSON.parse(r.body)}};}")
            page.set_content(urlopen(url).read().decode())
        else:page.goto(url)
        page.locator('#decision').wait_for(state='visible')
        assert page.locator('#network .map-node').count()==18
        assert page.locator('#institutionProgress [data-role=industry]').inner_text().endswith('Completed')
        assert 'Current command' in page.locator('#institutionProgress [data-role=military]').inner_text()
        assert page.locator('#network [data-system="0"] .committed-ring').count()==1
        assert 'Expand Union 0' in page.locator('#mapFeedback').inner_text()
        # SVG label boxes are disjoint; positions occupy the schematic viewport.
        geometry=page.evaluate("""()=>{const a=[...document.querySelectorAll('.node-name')].map(n=>n.getBBox()),p=[...document.querySelectorAll('.node-core')].map(n=>[+n.getAttribute('cx'),+n.getAttribute('cy')]);return {overlap:a.some((r,i)=>a.slice(i+1).some(q=>r.x<q.x+q.width&&q.x<r.x+r.width&&r.y<q.y+q.height&&q.y<r.y+r.height)),width:Math.max(...p.map(x=>x[0]))-Math.min(...p.map(x=>x[0])),height:Math.max(...p.map(x=>x[1]))-Math.min(...p.map(x=>x[1]))}}""")
        assert not geometry['overlap'] and geometry['width']>=500 and geometry['height']>=300,geometry
        # Every system shows all seven glyph/value pairs before optional emphasis.
        assert page.locator('#network .resource-badge').count()==18*7
        assert page.locator('#resourceLegend svg').count()==7
        assert not page.locator('#overlayBar').is_visible()
        assert page.locator('#network [data-system="0"] [data-resource="ore"]').get_attribute('data-state')=='zero'
        assert page.locator('#network [data-system="0"] [data-resource="ore"] .resource-value').text_content()=='0'
        assert page.locator('#network [data-system="16"] [data-resource="fleet"] .resource-value').text_content()=='17*'
        assert page.locator('#network [data-system="17"] [data-resource="energy"]').get_attribute('data-state')=='unknown'
        assert page.locator('#network [data-system="17"] [data-resource="energy"] .resource-value').text_content()=='—'
        assert page.locator('#network [data-system="0"] [data-resource="parts"] .resource-value').text_content()=='3'
        assert page.locator('#network [data-system="0"] [data-resource="equipment"] .resource-value').text_content()=='6'
        # Full node footprints, not just names, must stay within the map and not overlap.
        footprints=page.evaluate("""()=>{const a=[...document.querySelectorAll('#network .map-node')].map(n=>n.getBBox());return {overlap:a.some((r,i)=>a.slice(i+1).some(q=>r.x<q.x+q.width&&q.x<r.x+r.width&&r.y<q.y+q.height&&q.y<r.y+r.height)),outside:a.some(r=>r.x<0||r.y<0||r.x+r.width>840||r.y+r.height>520)}}""")
        assert not footprints['overlap'] and not footprints['outside'],footprints
        if os.getenv('SC26_ICONS_SCREENSHOT'):page.screenshot(path=os.environ['SC26_ICONS_SCREENSHOT'],full_page=True)
        page.locator('#network [data-system="1"] [data-resource="energy"] .resource-bg').click()
        assert page.locator('#network [data-system="1"]').get_attribute('aria-pressed')=='true' and s.answer is None
        page.locator('#network [data-system="0"] .node-hit').click()
        page.locator('.mapEmphasis summary').click()
        page.locator('[data-overlay=fleet]').click();assert page.locator('#network .metric-label').count()==18
        assert page.locator('#network [data-system="17"] .metric-label').text_content()=='—'
        assert page.locator('#network [data-system="16"] .metric-label').text_content()=='17*'
        page.locator('[data-overlay=energy]').click();assert page.locator('#network [data-system="0"] .metric-label').text_content()=='10'
        # A verified updated observation supplies the delta, not a prediction.
        newer=copy.deepcopy(obs);newer['systems'][0]['stock']['energy']=14;newer['systems'][0]['stock']['food']=3;newer['systems'][16]['stock']['energy']=999;s.observation=newer;s.pending=dict(p,observation=newer)
        page.locator('#network [data-system="0"] .change-label').wait_for();assert page.locator('#network [data-system="0"] .change-label').text_content()=='+4'
        assert 'Observed changes' in page.locator('#mapFeedback').inner_text()
        assert page.locator('#network [data-system="0"] [data-resource="energy"]').get_attribute('data-delta')=='4'
        assert page.locator('#network [data-system="0"] .resource-up').count()==1
        assert page.locator('#network [data-system="0"] [data-resource="food"].resource-down').get_attribute('data-delta')=='-2'
        assert page.locator('#network [data-system="16"] [data-resource="energy"]').get_attribute('data-delta') is None
        assert page.locator('#network [data-system="16"] [data-resource="energy"] .resource-value').text_content()=='999*'
        assert page.locator('#network .resource-badge').count()==18*7
        # Direct sensitive command requires confirmation and cancel is inert.
        page.locator('#orders [data-order-index="2"]').click();assert page.locator('#confirmOrder').is_visible() and s.answer is None
        page.locator('#cancelConfirm').click();assert not page.locator('#confirmOrder').is_visible() and s.answer is None
        page.locator('#replayTab').click();page.locator('#events tbody tr').first.wait_for();page.locator('#hudTab').click()
        assert page.locator('[data-overlay=energy]').get_attribute('aria-pressed')=='true'
        assert page.locator('#network [data-system="0"]').get_attribute('aria-pressed')=='true'
        if os.getenv('SC26_HUD_SCREENSHOT'):page.screenshot(path=os.environ['SC26_HUD_SCREENSHOT'],full_page=True)
        # Direct benign command does not require a second click.
        page.locator('#orders [data-order-index="0"]').click();page.wait_for_function("document.getElementById('decision').hidden")
        assert s.answer==(0,'player') and not errors,errors
        assert 'Recruit' not in page.locator('#mapFeedback').inner_text() # no native receipt yet
        browser.close()
