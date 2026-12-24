from playwright.sync_api import sync_playwright
html=open('/tmp/h1.html').read()
with sync_playwright() as pw:
 b=pw.chromium.launch(headless=True);page=b.new_page();page.on('pageerror',lambda e:print('err',e))
 page.route('http://127.0.0.1:8765/h',lambda r:r.fulfill(content_type='text/html',body=html));page.goto('http://127.0.0.1:8765/h');page.wait_for_timeout(700)
 print(page.locator('body').inner_text())
 page.locator('input[name=name]').fill('Alice')
 for q in ('5','1.5','0','1','5'):
  page.locator('input[name=quantity]').fill(q);page.wait_for_timeout(300)
  print(q,page.locator('input[name=quantity]').input_value(),'disabled',page.get_by_role('button',name='Submit').is_disabled(),'inv',page.evaluate('window.__inv.length'))
 b.close()
