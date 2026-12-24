from playwright.sync_api import sync_playwright
html=open('/tmp/mth.html').read()
for mode in ('accept','dismiss'):
 for i in range(3):
  with sync_playwright() as pw:
   b=pw.chromium.launch(headless=True);page=b.new_page();dialogs=[]
   page.on('dialog',lambda d:(dialogs.append((d.type,d.message)),getattr(d,mode)()))
   page.route('http://127.0.0.1:8765/mth',lambda r:r.fulfill(content_type='text/html',body=html));page.goto('http://127.0.0.1:8765/mth');page.wait_for_timeout(700)
   page.locator('input').first.fill('Alice');page.get_by_role('button',name='Submit').click();page.wait_for_timeout(700)
   print(mode,i,dialogs,page.evaluate('window.__invocations'),page.locator('body').inner_text());b.close()
