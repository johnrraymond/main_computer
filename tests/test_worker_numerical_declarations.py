import json,threading
from pathlib import Path
import pytest
from main_computer.config import MainComputerConfig
from main_computer.viewport_server import ViewportServer
from main_computer.mcel_worker_application import render_worker_page
ROOT=Path(__file__).resolve().parents[1]
CASES=[
 ('worker','sellerTargetTokens','Save Seller Offer','0','1'),('worker','sellerTargetTokens','Save Seller Offer','128001','128000'),
 ('worker','sellerCreditsPerToken','Save Seller Offer','0','0.0015'),('worker','maxConcurrency','Save Seller Offer','0','1'),
 ('worker','maxConcurrency','Save Seller Offer','129','128'),('worker','minutes','Start Work Now','0','1'),
 ('worker','minutes','Start Work Now','10081','10080'),('requester','remoteCreditsPerToken','Save Requester Limits','0','0.0015'),
 ('requester','remoteMaxOutputTokens','Save Requester Limits','0','1'),('requester','remoteMaxOutputTokens','Save Requester Limits','128001','128000'),
 ('requester','remoteDailyLimit','Save Requester Limits','-1','0'),('requester','remoteDailyLimit','Save Requester Limits','1000000001','1000000000'),
]
def test_worker_numerical_eligibility(tmp_path,monkeypatch):
 monkeypatch.chdir(tmp_path);(tmp_path/'runtime').mkdir()
 vp=ViewportServer(('127.0.0.1',0),MainComputerConfig(workspace=tmp_path/'workspace'),verbose=False);t=threading.Thread(target=vp.serve_forever,daemon=True);t.start();url=f'http://127.0.0.1:{vp.server_port}'
 try:
  pw=pytest.importorskip('playwright.sync_api')
  with pw.sync_playwright() as p:
   b=p.chromium.launch(headless=True);page=b.new_page();page.route(url+'/applications/worker',lambda r:r.fulfill(content_type='text/html',body=render_worker_page(ROOT)));page.goto(url+'/applications/worker')
   for view,field,label,invalid,valid in CASES:
    page.locator(f'[data-mcel-purpose="navigation"] [data-value="{view}"]').click();
    if field=='amountCredits': page.get_by_text('Local Dev').first.click()
    loc=page.locator(f'input[name={field}]');loc.wait_for();assert loc.get_attribute('type') in ('number','text')
    loc.fill(invalid);assert page.get_by_role('button',name=label).is_disabled(),(field,invalid)
    loc.fill('');assert page.get_by_role('button',name=label).is_disabled(),(field,'empty')
    loc.fill(valid);assert not page.get_by_role('button',name=label).is_disabled(),(field,valid)
   b.close()
 finally:
  vp.shutdown();vp.server_close();t.join(timeout=3);assert not t.is_alive()
def test_amount_credits_declaration():
 src=(ROOT/'mcel_apps/worker/application.js').read_text();assert 'amountCredits:decimalText' in src and 'decimalText=dsl.field.decimal().precision(18).positive()' in src
def test_worker_monetary_capability_arguments(tmp_path,monkeypatch):
 monkeypatch.chdir(tmp_path);(tmp_path/'runtime').mkdir();vp=ViewportServer(('127.0.0.1',0),MainComputerConfig(workspace=tmp_path/'workspace'),verbose=False);t=threading.Thread(target=vp.serve_forever,daemon=True);t.start();url=f'http://127.0.0.1:{vp.server_port}';posts=[]
 try:
  pw=pytest.importorskip('playwright.sync_api')
  with pw.sync_playwright() as p:
   b=p.chromium.launch(headless=True);page=b.new_page();page.on('dialog',lambda d:d.accept());page.on('request',lambda r:posts.append(r.post_data) if r.method=='POST' and '/settings' in r.url else None);page.route(url+'/applications/worker',lambda r:r.fulfill(content_type='text/html',body=render_worker_page(ROOT)));page.goto(url+'/applications/worker');page.wait_for_timeout(1000)
   page.evaluate("""()=>{window.__fundingReady=true;window.__fundArgs=[];const row=()=>({sessionReady:true,connected:true,connectReady:false,disconnectReady:true,faucetReady:false,recoveryConfirmReady:false,keyRequestReady:false,keyRevokeReady:false,balanceCheckReady:true,fundingReady:window.__fundingReady,sessionReason:'',faucetReason:'',keyReason:'',fundingReason:'',walletAddress:'0x0',chainId:'1',walletPhase:'ready',walletStatus:'ready',recoveryConfirmed:true,keyState:'ready',faucetStatus:'',faucetTransaction:'',faucetFrom:'',faucetTo:'',faucetAmount:'',faucetChain:'',faucetRuntime:'',recoveryEmails:[],recoveryWallets:[],keyId:'',keyCreated:'',keyRevoked:'',walletBalance:'0',bridgeBalance:'0',bridgeHeld:'0',bridgeSpent:'0',escrowAddress:'0x0',fundingStatus:'',fundingTransaction:'',fundingAmount:''});window.McelWorkerWalletAuthority={observe:row,execute:async(cmd,args)=>{window.__fundArgs.push([cmd,args]);return row();}};}""")
   page.get_by_text('Local Dev').first.click();page.evaluate("window.__mcelWorker.app.execute('intent:wallet-read-guards',{})");page.wait_for_timeout(500)
   amt=page.locator('input[name=amountCredits]');btn=page.get_by_role('button',name='Fund my bridge account')
   for value in ['0.000000000000000001','0.123456789012345678','123456789.123456789','1.000000000000000001']:
    amt.fill(value);assert not btn.is_disabled();btn.click();page.wait_for_timeout(300)
   assert page.evaluate('window.__fundArgs')==[['fund',{'amountCredits':v}] for v in ['0.000000000000000001','0.123456789012345678','123456789.123456789','1.000000000000000001']]
   amt.fill('0');assert btn.is_disabled();amt.fill('');assert btn.is_disabled();amt.fill('0.0015');assert not btn.is_disabled()
   page.evaluate("window.__fundingReady=false;window.__mcelWorker.app.execute('intent:wallet-read-guards',{})");page.wait_for_timeout(500);assert btn.is_disabled()
   # seller/requester exact arguments via settings POST capture
   page.locator('[data-mcel-purpose="navigation"] [data-value="worker"]').click();page.locator('input[name=sellerCreditsPerToken]').fill('0.123456789012345678');page.locator('input[name=sellerTargetTokens]').fill('12345');page.locator('input[name=maxConcurrency]').fill('7');page.get_by_role('button',name='Save Seller Offer').click();page.wait_for_timeout(1000)
   page.locator('[data-mcel-purpose="navigation"] [data-value="requester"]').click();page.locator('input[name=remoteCreditsPerToken]').fill('1.000000000000000001');page.locator('input[name=remoteMaxOutputTokens]').fill('54321');page.locator('input[name=remoteDailyLimit]').fill('987654');page.get_by_role('button',name='Save Requester Limits').click();page.wait_for_timeout(1000)
   bodies=[json.loads(x) for x in posts if x];settings=[x.get('settings',{}) for x in bodies]
   assert any(s.get('sellerCreditsPerToken')=='0.123456789012345678' and s.get('sellerTargetTokens')==12345 and s.get('maxConcurrency')==7 for s in settings),settings
   assert any(s.get('remoteCreditsPerToken')=='1.000000000000000001' and s.get('remoteMaxOutputTokens')==54321 and s.get('remoteDailyLimit')==987654 for s in settings),settings
   b.close()
 finally:
  vp.shutdown();vp.server_close();t.join(timeout=3);assert not t.is_alive()
def test_work_duration_capability_argument(tmp_path,monkeypatch):
 monkeypatch.chdir(tmp_path);(tmp_path/'runtime').mkdir();vp=ViewportServer(('127.0.0.1',0),MainComputerConfig(workspace=tmp_path/'workspace'),verbose=False);t=threading.Thread(target=vp.serve_forever,daemon=True);t.start();url=f'http://127.0.0.1:{vp.server_port}'
 try:
  pw=pytest.importorskip('playwright.sync_api')
  with pw.sync_playwright() as p:
   b=p.chromium.launch(headless=True);page=b.new_page();page.on('dialog',lambda d:d.accept())
   def obs(route):
    resp=route.fetch();data=resp.json();data['hubChoice']='dev';data['destination']['selectedNetwork']='dev';data['destination']['connectionStatus']='connected';route.fulfill(content_type='application/json',body=json.dumps(data))
   page.route('**/api/applications/worker/mcel-observation',obs);page.route(url+'/applications/worker',lambda r:r.fulfill(content_type='text/html',body=render_worker_page(ROOT)));page.goto(url+'/applications/worker');page.wait_for_timeout(1000)
   page.evaluate("""()=>{window.__workNow=[];window.McelWorkerLegacyMarketplace={register:async()=>({status:'accepted'}),workNow:async(sec)=>{window.__workNow.push(sec);return{ok:true};},finish:async()=>({status:'ok'}),setSeller:()=>{},refresh:async()=>{}};}""")
   # settings sellerEnabled true via backend API
   page.evaluate("fetch('/api/applications/worker/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({settings:{sellerEnabled:true},changed_fields:['sellerEnabled']})}).then(r=>r.text())");page.wait_for_timeout(500)
   page.get_by_text('Local Dev').first.click();page.wait_for_timeout(1000)
   page.locator('[data-mcel-purpose="navigation"] [data-value="worker"]').click();page.locator('input[name=minutes]').fill('123');btn=page.get_by_role('button',name='Start Work Now');assert not btn.is_disabled();btn.click();page.wait_for_timeout(1500)
   assert page.evaluate('window.__workNow')==[123*60]
   b.close()
 finally:
  vp.shutdown();vp.server_close();t.join(timeout=3);assert not t.is_alive()
def test_worker_text_selection_validation(tmp_path,monkeypatch):
 monkeypatch.chdir(tmp_path);(tmp_path/'runtime').mkdir();vp=ViewportServer(('127.0.0.1',0),MainComputerConfig(workspace=tmp_path/'workspace'),verbose=False);t=threading.Thread(target=vp.serve_forever,daemon=True);t.start();url=f'http://127.0.0.1:{vp.server_port}'
 try:
  pw=pytest.importorskip('playwright.sync_api')
  with pw.sync_playwright() as p:
   b=p.chromium.launch(headless=True);page=b.new_page();page.route(url+'/applications/worker',lambda r:r.fulfill(content_type='text/html',body=render_worker_page(ROOT)))
   page.goto(url+'/applications/worker');page.wait_for_timeout(1000)
   refused=page.evaluate("window.__mcelWorker.app.execute('intent:save-slh-target',{hubUrl:'http://bad'}).then(r=>JSON.stringify(r)).catch(e=>String(e.message||e))");assert 'refused' in refused or 'failed' in refused or 'pattern' in refused
   page.locator('[data-mcel-purpose="navigation"] [data-value="hub-choice"]').click();page.wait_for_timeout(500);page.get_by_text('Local Dev').first.click();page.wait_for_timeout(500)
   vals=page.locator('input[name=value]');vals.nth(0).fill('bad');assert page.get_by_role('button',name='Add recovery email').is_disabled();vals.nth(0).fill('a@example.com');assert not page.get_by_role('button',name='Add recovery email').is_disabled()
   vals.nth(1).fill('0x123');assert page.get_by_role('button',name='Add recovery wallet').is_disabled();vals.nth(1).fill('0x'+'a'*40);assert not page.get_by_role('button',name='Add recovery wallet').is_disabled()
   assert page.get_by_role('button',name='Remove selected email').is_disabled();assert page.get_by_role('button',name='Remove selected wallet').is_disabled()
   page.locator('[data-mcel-purpose="navigation"] [data-value="worker"]').click();models=page.locator('input[name=models]');models.fill('bad!');assert page.get_by_role('button',name='Save Seller Offer').is_disabled();models.fill('gemma4:26b');assert not page.get_by_role('button',name='Save Seller Offer').is_disabled()
   b.close()
 finally:
  vp.shutdown();vp.server_close();t.join(timeout=3);assert not t.is_alive()
