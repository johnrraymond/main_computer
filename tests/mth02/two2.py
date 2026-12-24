from playwright.sync_api import sync_playwright
html=open('/tmp/mth.html').read()
for i in range(3):
 with sync_playwright() as pw:
  b=pw.chromium.launch(headless=True);page=b.new_page();page.route('http://127.0.0.1:8765/mth',lambda r:r.fulfill(content_type='text/html',body=html));page.goto('http://127.0.0.1:8765/mth');page.wait_for_timeout(700)
  a=page.locator('#root-a');bb=page.locator('#root-b')
  print(i,'init',a.locator('input').input_value(),a.locator('button').is_disabled(),bb.locator('input').input_value(),bb.locator('button').is_disabled())
  a.locator('input').fill('Alice');page.wait_for_timeout(200);print('alice',a.locator('input').input_value(),a.locator('button').is_disabled(),bb.locator('input').input_value(),bb.locator('button').is_disabled())
  bb.locator('input').fill('Bob');page.wait_for_timeout(200);print('bob',a.locator('input').input_value(),bb.locator('input').input_value(),bb.locator('button').is_disabled())
  a.locator('input').fill('');page.wait_for_timeout(200);print('clear',a.locator('input').input_value(),a.locator('button').is_disabled(),bb.locator('input').input_value(),bb.locator('button').is_disabled(),page.evaluate('window.__invocations'))
  b.close()
