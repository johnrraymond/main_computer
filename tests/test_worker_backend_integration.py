import json,threading
from pathlib import Path
from urllib.request import urlopen
import pytest
from main_computer.config import MainComputerConfig
from main_computer.viewport_server import ViewportServer
from main_computer.mcel_worker_application import render_worker_page
from main_computer.worker_calibration_dial import record_from_result
ROOT=Path(__file__).resolve().parents[1]
def test_worker_backend_settlement(tmp_path,monkeypatch):
 monkeypatch.chdir(tmp_path);(tmp_path/'runtime').mkdir()
 rows=[{'context_tokens':c,'prefill_seconds':2.333+0.001173*c,'measured_tps':1/(0.10196+2.19e-6*c)} for c in (0,1000,2000,4000,8000,16000)]
 rec=record_from_result({'model':'qwen4:35b-a3b-q4_K_M','fake':True,'rows':rows},slug='test-calibration',report='runtime/reports/test/report.html')
 (tmp_path/'runtime/worker-calibration-record.json').write_text(json.dumps(rec))
 vp=ViewportServer(('127.0.0.1',0),MainComputerConfig(workspace=tmp_path/'workspace'),verbose=False);t=threading.Thread(target=vp.serve_forever,daemon=True);t.start();url=f'http://127.0.0.1:{vp.server_port}'
 try:
  initial=json.loads(urlopen(url+'/api/applications/worker/settings').read())['settings'];assert initial=={}
  pw=pytest.importorskip('playwright.sync_api')
  with pw.sync_playwright() as p:
   b=p.chromium.launch(headless=True);page=b.new_page();page.on('dialog',lambda d:d.accept())
   page.route(url+'/applications/worker',lambda r:r.fulfill(content_type='text/html',body=render_worker_page(ROOT)))
   page.goto(url+'/applications/worker');page.locator('[data-mcel-purpose="navigation"] [data-value="worker"]').click();page.locator('input[name=speedPromiseBucket]').wait_for()
   page.locator('input[name=speedPromiseBucket]').fill('8.5');page.locator('input[name=discountDial]').fill('0.6');page.locator('input[name=basePrice]').fill('12.5')
   page.get_by_role('button',name='Save Market Preferences').click();page.get_by_text('Market preferences saved').first.wait_for()
   page.goto(url+'/applications/worker');page.locator('[data-mcel-purpose="navigation"] [data-value="worker"]').wait_for(timeout=30000);page.locator('[data-mcel-purpose="navigation"] [data-value="worker"]').click();page.locator('input[name=speedPromiseBucket]').wait_for(timeout=30000)
   page.wait_for_function("document.querySelector('input[name=speedPromiseBucket]').value==='8.5' && document.querySelector('input[name=discountDial]').value==='0.6' && document.querySelector('input[name=basePrice]').value==='12.5'")
   assert page.locator('input[name=discountDial]').input_value()=='0.6'
   assert page.locator('input[name=basePrice]').input_value()=='12.5'
   b.close()
  persisted=json.loads(urlopen(url+'/api/applications/worker/settings').read())['settings']
  assert persisted['discountDial']==0.6 and persisted['basePrice']==12.5 and persisted['speedPromiseBucket']==8.5
 finally:
  vp.shutdown();vp.server_close();t.join(timeout=3);assert not t.is_alive()
