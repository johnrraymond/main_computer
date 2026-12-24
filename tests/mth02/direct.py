from playwright.sync_api import sync_playwright
html=open('/tmp/mth.html').read()
def run(valid):
 with sync_playwright() as pw:
  b=pw.chromium.launch(headless=True);page=b.new_page();page.on('dialog',lambda d:d.accept())
  page.route('http://127.0.0.1:8765/mth',lambda r:r.fulfill(content_type='text/html',body=html));page.goto('http://127.0.0.1:8765/mth');page.wait_for_timeout(700)
  root=page.locator('#root-b')
  if valid:
   root.locator('input').fill('Alice');root.get_by_role('button',name='Submit').click()
  else:
   assert root.get_by_role('button',name='Submit').is_disabled()
   page.evaluate("document.querySelector('#root-b form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}))")
  page.wait_for_timeout(700)
  invB=page.evaluate('window.__invocationsB||[]');invA=page.evaluate('window.__invocations||[]');text=root.inner_text();b.close();return invA,invB,text
invA,invB,text=run(True);assert len(invB)==1 and len(invA)==0 and 'Accepted: Alice' in text,(invA,invB,text);print('positive PASS',invB)
invA,invB,text=run(False);assert len(invB)==0 and 'Accepted' not in text,(invA,invB,text);print('negative PASS')
