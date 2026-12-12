"""Five native wallet work areas, isolated selections and background observation."""
import shutil
import json
from pathlib import Path
import pytest
from main_computer.mcel_wallet_application import compile_wallet_application, render_wallet_page
VIEWS = ['portfolio', 'wallet-details', 'transfer', 'organization-slh', 'history']

MOCK_WALLET_BACKEND = r'''wallet=>{const network={network:'dev',hub:'http://127.0.0.1:8871',chain_id:'42424242',wallets:[wallet]};const networks=[network,...[['mainnet','42424240'],['testnet','42424241'],['test','42424241']].map(([network,chain_id])=>({network,chain_id,hub:'https://'+network+'.fixture',wallets:[wallet]}))];const binding={wallet_address:'0x'+'3'.repeat(40),hub_url:'https://mainnet.fixture',cluster_id:'mainnet',chain_id:'42424240',revision:1};const inventory={networks,orgTargets:[],localOrg:{state:'BOUND',binding},watches:[]};window.walletFixtureInventory=inventory;window.walletRequests=[];const record={id:'event1',scope:{wallet,network:'dev',target:'user'},type:'wallet-observation',status:'CURRENT',source:'fixture',time:Math.floor(Date.now()/1000),evidence:{available_credit_wei:'1000000000000000000'}};window.fetch=async(url,opt={})=>{const body=JSON.parse(opt.body||'{}');window.walletRequests.push({url,body});let result;const profile=networks.find(n=>n.network===body.network)||network;switch(body.operation){case 'inventory':result=inventory;break;case 'local-observe':result={binding,state:'CURRENT',portfolio:{wallet_address:binding.wallet_address,cluster_id:binding.cluster_id,chain_id:binding.chain_id,balance:{available_credit_wei:'1000000000000000000'},transactions:[]}};break;case 'observe':result={network:profile.network,wallet_address:body.wallet,hub:profile.hub,chain_id:profile.chain_id,cluster_id:profile.network,creditState:'CURRENT',nativeState:'CURRENT',nativeWei:'2000000000000000000',currency:'MCXLAG',portfolio:{balance:{available_credit_wei:'1000000000000000000',held_credit_wei:'0'},observed_at:Date.now()/1000,transactions:[]}};break;case 'review':result={scope:{wallet,network:'dev',target:'user',cluster_id:'dev',chain_id:network.chain_id},recipient:body.recipient,asset:body.asset,amount_wei:body.amount_wei,available_wei:'1000000000000000000',fee_wei:'0',fee_state:'HUB_INTERNAL_NO_NATIVE_FEE',total_debit_wei:body.amount_wei,max_estimate_wei:'1000000000000000000',blockers:[],reviewable:true};break;case 'summary':result={credit_totals:[{cluster_id:'dev',chain_id:network.chain_id,available_wei:'1000000000000000000'}],native_totals:[{network:'dev',chain_id:network.chain_id,currency:'MCXLAG',balance_wei:'2000000000000000000'}],coverage:'RECENT_OBSERVED_SCOPES_ONLY',observed_at:Date.now()/1000};break;case 'pending':result={pending:window.walletFixturePending||null};break;case 'organization':result={localOrg:inventory.localOrg,orgTargets:[],diagnostics:[],coverage:'OBSERVED_ONLY'};break;case 'network-health':result={hub_state:'SCOPE_VERIFIED',native_state:'CHAIN_VERIFIED'};break;case 'history':case 'history-export':{const matched=!body.filters?.network||body.filters.network==='dev';result={records:matched?[record]:[],total:matched?1:0,counts:matched?{'wallet-observation':1}:{},next_cursor:'',coverage:'OBSERVED_ONLY',native_history:'SUBMITTED_RECEIPTS_ONLY'};break;}case 'record':result=record;break;default:if(url.endsWith('/identities'))return {ok:true,json:async()=>({schema:'mcel.slh.identities.v4b',state:'AVAILABLE',identities:[]})};throw Error('unexpected '+url+' '+JSON.stringify(body));}return {ok:true,status:200,json:async()=>({ok:true,result})};};}'''


def test_history_semantic_navigation():
    ir, _ = compile_wallet_application()
    view = next(s for s in ir['states'] if s['id'] == 'state:view')
    assert view['initial'] == 'portfolio' and view['schema']['enum'] == VIEWS
    nodes = ir['surfaces'][0]['nodes']
    node = next(n for n in nodes if n.get('sourceName') == 'observed-records')
    assert node['visibleWhen'] == {'state': {'ref': 'state:view'}, 'equals': 'history'}
    assert node['selectionIntent'] == {'ref': 'intent:choose-record'}
    assert next(n for n in nodes if n.get('sourceName') == 'all-wallets')['visibleWhen']['equals'] == 'portfolio'
    send = next(i for i in ir['intents'] if i['id'] == 'intent:send-credits')
    assert send['confirmationRequired']
    assert {a['name'] for a in send['requestArguments'] if a.get('allowEmpty')} == {'recipient','destination'}
    assert not any(n.get('intent', {}).get('ref') == 'intent:background-refresh' for n in nodes)
    for name, intent in [('detail-hub-choice','choose-wallet-hub'),('transfer-hub-choice','choose-wallet-hub'),('history-hub-choice','choose-history-hub')]:
        hub=next(n for n in nodes if n.get('sourceName')==name)
        assert hub['selectionPresentation']=='radio'
        assert hub['selectionIntent']=={'ref':'intent:'+intent}
    assert next(n for n in nodes if n.get('sourceName')=='history-query')['fields'].get('network') is None
    choices = ['mainnet', 'testnet', 'test', 'dev']
    for state_id, expected in [('wallet-hub-choices', choices), ('history-hub-choices', ['all', *choices])]:
        state = next(s for s in ir['states'] if s['id'] == 'state:'+state_id)
        assert [row['network'] for row in state['initial']] == expected


def test_workarea_presentation_preserves_all_conditioned_nodes():
    ir, _ = compile_wallet_application()
    config = json.loads((Path(__file__).resolve().parents[1] / 'mcel_apps/wallet/workarea-presentation.json').read_text())
    modes = config['workAreaPresentation']
    assert [v['value'] for v in modes['views']] == VIEWS
    expected = {n['id'].rsplit('.',1)[-1]: n['visibleWhen']['equals'] for n in ir['surfaces'][0]['nodes'] if n.get('visibleWhen', {}).get('state') == {'ref': 'state:view'}}
    seen = {}
    for view in modes['views']:
        for panel in view['panels']:
            for name in panel['members']:
                assert name not in seen
                seen[name] = view['value']
    assert expected == seen
    assert all(next(i for i in ir['intents'] if i['id'] == 'intent:'+name)['risk'] == 'external-read' for name in ['portfolio-preview','detail-preview','transfer-preview','organization-preview'])

def test_history_browser_navigation():
    browser_api = pytest.importorskip('playwright.sync_api')
    wallet = '0x' + '1' * 40
    with browser_api.sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=shutil.which('chromium') or None)
        try:
            page = browser.new_page(viewport={'width':1600,'height':1000})
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.evaluate("""()=>{const memory=new Map();Object.defineProperty(window,'localStorage',{value:{getItem:k=>memory.get(k)||null,setItem:(k,v)=>memory.set(k,v)}});} """)
            page.evaluate(MOCK_WALLET_BACKEND, wallet)
            page.set_content(render_wallet_page())
            tabs = page.locator('[data-mcel-purpose="navigation"] [data-mcel-mode-tabs] button')
            browser_api.expect(tabs).to_have_count(len(VIEWS))
            def assert_presentation():
                status = page.evaluate("""() => {
                    const root = document.getElementById('mcel-workbench');
                    const anchors = [...root.querySelectorAll('[data-mcel-workarea-region-anchors]')];
                    return {report: McelUnifiedPresentationController.operationalReport(root),
                        color: __mcelWallet.app.colorPresentation(),
                        diagnostic: window.__mcelPresentationDiagnostic || null,
                        exactRegions: __mcelWallet.composition.regions.every(r =>
                            [...root.querySelectorAll('[data-mcel-region]')].filter(e => e.dataset.mcelRegion === r.id).length === 1),
                        anchorsHidden: anchors.length > 0 && anchors.every(e =>
                            e.hidden && getComputedStyle(e).display === 'none' && !e.querySelector('[data-mcel-node]')),
                        navigationPainted: [...root.querySelectorAll('[data-mcel-mode-tabs] button')].every(e =>
                            e.getAttribute('data-mcel-color-role') === 'navigation.item' && e.hasAttribute('data-mcel-color-state'))};
                }""")
                assert status['diagnostic'] is None, status
                assert status['report']['status'] == 'applied', status
                assert status['report']['steps'] == {'theme':'applied','form':'applied','chrome':'applied'}, status
                assert status['color']['status'] == 'applied' and status['color']['coverage'] == 'source-complete', status
                assert status['exactRegions'] and status['anchorsHidden'] and status['navigationPainted'], status
            assert_presentation()
            assert tabs.evaluate_all('(els) => els.map(el => el.dataset.value)') == VIEWS
            browser_api.expect(tabs.last).to_have_text('History')
            records = page.locator('[data-mcel-node="surface-node:wallet.observed-records"]')
            browser_api.expect(records).to_be_hidden()
            source = page.locator('[data-mcel-node="surface-node:wallet.all-wallets"] [data-record-key="user:dev:'+wallet+'"]')
            browser_api.expect(source).to_be_visible()
            browser_api.expect(page.locator('[data-mcel-workarea]:visible')).to_have_count(1)
            browser_api.expect(page.locator('[data-mcel-workarea="portfolio"] [data-mcel-text-metric]')).to_have_count(4)
            group = page.locator('[data-mcel-node="surface-node:wallet.all-wallets"] [data-mcel-table-group="dev"]')
            browser_api.expect(group).to_have_attribute('open','')
            group.locator('summary').first.click()
            browser_api.expect(source).to_be_hidden()
            from tools.mcel_test_intent_witness import install_intent_witness, execute_intent
            witness=install_intent_witness(page,"wallet","Wallet history navigation",app_owner="__mcelWallet")
            result=execute_intent(page,witness,"background-refresh")
            assert result['disposition'] == 'completed'
            browser_api.expect(source).to_be_hidden()
            group.locator('summary').first.click()
            browser_api.expect(source).to_be_visible()
            browser_api.expect(page.locator('[data-mcel-node="surface-node:wallet.portfolio-preview"] [data-record-key="event1"]')).to_be_visible()
            assert source.get_by_role('button',name='Copy Wallet',exact=False).count() == 1 or source.locator('[data-mcel-copy-field=wallet]').count() == 1

            source.get_by_role('button', name='Select', exact=True).click()
            for view, node in [('wallet-details','detail-wallets'),('transfer','transfer-funds'),('organization-slh','organization-status'),('history','observed-records')]:
                page.locator(f'[data-mcel-mode-tabs] button[data-value="{view}"]').click()
                browser_api.expect(page.locator(f'[data-mcel-node="surface-node:wallet.{node}"]')).to_be_visible()
                if view != 'history': browser_api.expect(records).to_be_hidden()
                browser_api.expect(page.locator('[data-mcel-workarea]:visible')).to_have_count(1)
                browser_api.expect(page.locator(f'[data-mcel-workarea="{view}"]')).to_be_visible()
                if view == 'wallet-details':
                    picker = page.locator('[data-mcel-node="surface-node:wallet.detail-wallets"] select')
                    browser_api.expect(picker).to_have_value('user:dev:'+wallet)
                    assert picker.locator('option').count() == 2  # scoped to Dev, not all four networks
                    detail_hub = page.locator('[data-mcel-node="surface-node:wallet.detail-hub-choice"]')
                    browser_api.expect(detail_hub.locator('input[value=dev]')).to_be_checked()
                    assert detail_hub.locator('input[type=radio]').evaluate_all('(es)=>es.map(e=>e.value)') == ['mainnet','testnet','test','dev']
                    detail_hub.locator('input[value=mainnet]').check()
                    browser_api.expect(picker.locator('option[value="org:local"]')).to_contain_text('ORG-SLH (This Computer) · mainnet')
                    picker.select_option('org:local')
                    detail_hub.locator('input[value=dev]').check()
                    picker.select_option('user:dev:'+wallet)

                if view == 'transfer':
                    form = page.locator('[data-mcel-node="surface-node:wallet.transfer-funds"]')
                    form.locator('[data-field="recipient"] input').fill('0x'+'2'*40)
                    form.locator('[data-field="amount"] input').fill('0.1')
                    review = form.get_by_role('button', name='Review transfer (no signing)')
                    browser_api.expect(review).to_be_enabled()
                    review.click()
                    browser_api.expect(page.locator('[data-mcel-node="surface-node:wallet.transfer-review"]')).to_contain_text('REVIEWED')
                    form.locator('[data-field="amount"] input').fill('0.2')
                    refused = execute_intent(page,witness,"send-credits")
                    assert refused['disposition'] != 'completed' 
                    # Native radios must filter both pickers and revoke the previous review.
                    hub = page.locator('[data-mcel-node="surface-node:wallet.transfer-hub-choice"]')
                    source_picker = page.locator('[data-mcel-node="surface-node:wallet.source-wallets"] select')
                    recipient_picker = page.locator('[data-mcel-node="surface-node:wallet.recipient-wallets"] select')
                    form.locator('[data-field="amount"] input').fill('0.1')
                    review.click()
                    browser_api.expect(page.locator('[data-mcel-node="surface-node:wallet.transfer-review"]')).to_contain_text('REVIEWED')
                    assert hub.locator('input[type=radio]').evaluate_all('(es)=>es.map(e=>e.value)') == ['mainnet','testnet','test','dev']
                    hub.locator('input[value=mainnet]').check()
                    browser_api.expect(source_picker).to_have_value('')
                    assert source_picker.locator('option').evaluate_all('(es)=>es.map(e=>e.value)') == ['', 'org:local', 'user:mainnet:'+wallet]
                    assert recipient_picker.locator('option').evaluate_all('(es)=>es.map(e=>e.value)') == ['', 'org:local', 'user:mainnet:'+wallet]
                    assert page.evaluate('__mcelWallet.app.readState("state:transfer-review")') is None
                    browser_api.expect(page.locator('[data-mcel-node="surface-node:wallet.submit-transfer"] button')).to_be_disabled()
                    browser_api.expect(form.locator('[data-field="recipient"] input')).to_have_value('')
                    browser_api.expect(form.locator('[data-field="amount"] input')).to_have_value('')
                    result = execute_intent(page,witness,"choose-recipient",{"key":"user:dev:"+wallet})
                    assert result['disposition'] != 'selected'
                    source_picker.select_option('user:mainnet:'+wallet)
                    recipient_picker.select_option('user:mainnet:'+wallet)
                    page.evaluate("""wallet=>{window.walletFixturePending={kind:'native',id:'pending-original',status:'SUBMISSION_OUTCOME_UNKNOWN',scope:{network:'dev',wallet},recipient:'0x'+'2'.repeat(40),amount_wei:'100000000000000000'}}""",wallet)
                    result=execute_intent(page,witness,"background-pending")
                    assert result['disposition']=='completed'
                    pending_before=page.evaluate('__mcelWallet.app.readState("state:pending-transfer")')
                    hub.locator('input[value=testnet]').check()
                    browser_api.expect(source_picker).to_have_value('')
                    browser_api.expect(recipient_picker).to_have_value('')
                    assert page.evaluate('__mcelWallet.app.readState("state:pending-transfer")') == pending_before
                    assert pending_before['transferId']=='pending-original'
                    assert source_picker.locator('option').evaluate_all('(es)=>es.map(e=>e.value)') == ['', 'user:testnet:'+wallet]
                    hub.locator('input[value=mainnet]').check()
                    browser_api.expect(source_picker.locator('option[value="org:local"]')).to_contain_text('ORG-SLH (This Computer) · mainnet')
                    source_picker.select_option('org:local')
                    # Portfolio selection adopts its network automatically even if it was not the prior choice.
                    tabs.first.click()
                    source.get_by_role('button',name='Select',exact=True).click()
                    page.locator('[data-mcel-mode-tabs] button[data-value="transfer"]').click()
                    browser_api.expect(hub.locator('input[value=dev]')).to_be_checked()
                    browser_api.expect(source_picker).to_have_value('user:dev:'+wallet)
            row = records.locator('[data-record-key="event1"]')
            browser_api.expect(row).to_be_visible()
            row.get_by_role('button', name='Select', exact=True).click()
            browser_api.expect(row).to_have_attribute('aria-selected','true')
            assert page.evaluate('window.__mcelWallet.app.readState("state:selected-wallet")') == 'user:dev:'+wallet
            assert page.evaluate('window.__mcelWallet.app.readState("state:selected-record")') == 'event1'
            history_hub=page.locator('[data-mcel-node="surface-node:wallet.history-hub-choice"]')
            browser_api.expect(history_hub.locator('input[value=all]')).to_be_checked()
            assert history_hub.locator('input[type=radio]').evaluate_all('(es)=>es.map(e=>e.value)') == ['all','mainnet','testnet','test','dev']
            history_form=page.locator('[data-mcel-node="surface-node:wallet.history-query"]')
            history_form.locator('[data-field="search"] input').fill('fixture')
            history_form.get_by_role('button',name='Query / clear filters').click()
            page.wait_for_function("()=>walletRequests.some(x=>x.body.operation==='history'&&x.body.filters?.search==='fixture')")
            history_hub.locator('input[value=mainnet]').check()
            browser_api.expect(row).to_have_count(0)
            page.wait_for_function("""()=>walletRequests.some(x=>x.body.operation==='history'&&x.body.filters?.network==='mainnet'&&x.body.filters?.search==='fixture')""")
            assert page.evaluate('__mcelWallet.app.readState("state:selected-record")') == ''
            assert page.evaluate('__mcelWallet.app.readState("state:wallet-hub-choice")') == 'dev'
            assert page.evaluate('__mcelWallet.app.readState("state:selected-wallet")') == 'user:dev:'+wallet
            page.locator('[data-mcel-node="surface-node:wallet.history-export"] button').click()
            page.wait_for_function("()=>walletRequests.some(x=>x.body.operation==='history-export'&&x.body.filters?.network==='mainnet'&&x.body.filters?.search==='fixture')")
            history_hub.locator('input[value=all]').check()
            browser_api.expect(row).to_be_visible()
            result = execute_intent(page,witness,"background-refresh")
            assert result['disposition'] == 'completed'
            tabs.first.click()
            browser_api.expect(records).to_be_hidden()
            for width in (1600, 1000, 640):
                page.set_viewport_size({'width':width,'height':900})
                for view in VIEWS:
                    page.locator(f'[data-mcel-mode-tabs] button[data-value="{view}"]').click()
                    board=page.locator(f'[data-mcel-workarea="{view}"]')
                    browser_api.expect(board).to_be_visible()
                    assert board.evaluate('(el)=>el.scrollWidth <= el.clientWidth + 2'), (width,view)
                    assert board.locator('[data-mcel-workarea-panel]').evaluate_all('(els)=>els.every(el=>el.getBoundingClientRect().width>0 && el.scrollWidth<=el.clientWidth+2)'), (width,view)
            tabs.first.click()

            assert_presentation()
            assert not errors
        finally:
            browser.close()


def test_hub_preferences_restore_on_fresh_mount():
    pw = pytest.importorskip('playwright.sync_api')
    wallet = '0x' + '1'*40
    with pw.sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=shutil.which('chromium') or None)
        try:
            html = render_wallet_page()
            page = None
            def remount():
                nonlocal page
                # New document and runtime, retaining only the browser-origin
                # preference storage (mocked because about:blank has no origin).
                saved = page.evaluate('window.fixtureStorage()') if page else []
                if page: page.close()
                page = browser.new_page(viewport={'width':1600,'height':900})
                page.evaluate("""saved=>{const memory=new Map(saved);window.fixtureStorage=()=>[...memory.entries()];Object.defineProperty(window,'localStorage',{value:{getItem:k=>memory.get(k)||null,setItem:(k,v)=>memory.set(k,v)}});}""", saved)
                page.evaluate(MOCK_WALLET_BACKEND,wallet)
                page.set_content(html)
            remount()
            def view(name):
                page.locator(f'[data-mcel-mode-tabs] button[data-value="{name}"]').click()
            def assert_financial(network):
                view('wallet-details')
                hub = page.locator('[data-mcel-node="surface-node:wallet.detail-hub-choice"]')
                pw.expect(hub.locator(f'input[value={network}]')).to_be_checked()
                picker = page.locator('[data-mcel-node="surface-node:wallet.detail-wallets"] select')
                pw.expect(picker.locator(f'option[value="user:{network}:{wallet}"]')).to_have_count(1)
                assert all(network in label for label in picker.locator('option').all_text_contents()[1:])
                assert page.evaluate('__mcelWallet.app.readState("state:wallet-hub-choice")') == network
            assert_financial('dev')
            page.locator('[data-mcel-node="surface-node:wallet.detail-hub-choice"] input[value=mainnet]').check()
            assert_financial('mainnet')
            view('history')
            page.locator('[data-mcel-node="surface-node:wallet.history-hub-choice"] input[value=testnet]').check()
            assert page.evaluate('localStorage.getItem("mcel.wallet.hub-choice.v1")') == 'mainnet'
            assert page.evaluate('localStorage.getItem("mcel.wallet.history-hub-choice.v1")') == 'testnet'
            remount()
            assert_financial('mainnet')
            view('transfer')
            pw.expect(page.locator('[data-mcel-node="surface-node:wallet.transfer-hub-choice"] input[value=mainnet]')).to_be_checked()
            for name in ('source-wallets','recipient-wallets'):
                picker = page.locator(f'[data-mcel-node="surface-node:wallet.{name}"] select')
                pw.expect(picker.locator(f'option[value="user:mainnet:{wallet}"]')).to_have_count(1)
                assert all('mainnet' in label for label in picker.locator('option').all_text_contents()[1:])
                pw.expect(picker).to_have_value('')
            from tools.mcel_test_intent_witness import install_intent_witness, execute_intent
            witness=install_intent_witness(page,"wallet","Wallet preference remount",app_owner="__mcelWallet")
            execute_intent(page,witness,"background-refresh")
            assert_financial('mainnet')
            view('history')
            pw.expect(page.locator('[data-mcel-node="surface-node:wallet.history-hub-choice"] input[value=testnet]')).to_be_checked()
            page.wait_for_function("()=>walletRequests.some(x=>x.body.operation==='history'&&x.body.filters?.network==='testnet')")
            # Portfolio-driven selection also persists the resulting network.
            view('portfolio')
            page.locator(f'[data-mcel-node="surface-node:wallet.all-wallets"] [data-record-key="user:dev:{wallet}"]').get_by_role('button',name='Select',exact=True).click()
            assert page.evaluate('localStorage.getItem("mcel.wallet.hub-choice.v1")') == 'dev'
            remount()
            assert_financial('dev')
            # Obsolete preferences from previous versions are safely discarded.
            page.evaluate('localStorage.setItem("mcel.wallet.hub-choice.v1","org");localStorage.setItem("mcel.wallet.history-hub-choice.v1","org")')
            remount()
            assert_financial('dev')
            view('history')
            pw.expect(page.locator('[data-mcel-node="surface-node:wallet.history-hub-choice"] input[value=all]')).to_be_checked()
        finally:
            browser.close()
