from playwright.sync_api import sync_playwright
html=open('/tmp/mth.html').read()
for i in range(3):
 with sync_playwright() as pw:
  b=pw.chromium.launch(headless=True);page=b.new_page();page.on('dialog',lambda d:d.accept())
  page.route('http://127.0.0.1:8765/mth',lambda r:r.fulfill(content_type='text/html',body=html));page.goto('http://127.0.0.1:8765/mth');page.wait_for_timeout(700)
  print(i,page.locator('body').inner_text())
  for label in ('Observe','Observe','Observe'):
   page.get_by_role('button',name=label).click();page.wait_for_timeout(500);print(page.locator('body').inner_text(),page.evaluate('window.__invocations'))
  b.close()
