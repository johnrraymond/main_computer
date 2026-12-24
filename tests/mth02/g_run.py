from playwright.sync_api import sync_playwright
html=open('/tmp/g.html').read()
with sync_playwright() as pw:
 b=pw.chromium.launch(headless=True);page=b.new_page();page.on('dialog',lambda d:d.accept());page.on('pageerror',lambda e:print('err',e))
 page.route('http://127.0.0.1:8765/g',lambda r:r.fulfill(content_type='text/html',body=html));page.goto('http://127.0.0.1:8765/g');page.wait_for_timeout(700)
 def snap(label):print(label,page.locator('body').inner_text().replace('\n',' | '),'submitDisabled',page.get_by_role('button',name='Submit').is_disabled(),'inv',page.evaluate('window.__inv.length'))
 snap('init');page.get_by_role('button',name='Observe').click();page.wait_for_timeout(400);snap('ready empty')
 page.locator('input').fill('Alice');page.wait_for_timeout(300);snap('ready Alice')
 page.locator('input').fill('');page.wait_for_timeout(300);snap('ready clear')
 page.get_by_role('button',name='Observe').click();page.wait_for_timeout(400);snap('busy empty')
 page.get_by_role('button',name='Observe').click();page.wait_for_timeout(400);snap('ready empty2')
 page.locator('input').fill('Alice');page.wait_for_timeout(300);snap('ready Alice2')
 page.get_by_role('button',name='Observe').click();page.wait_for_timeout(400);snap('busy Alice')
 b.close()
