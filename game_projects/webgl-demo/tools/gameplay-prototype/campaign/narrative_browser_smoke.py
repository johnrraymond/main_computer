"""Exercise SC05 in Chromium; inline assets so no server is required."""
from pathlib import Path
import argparse, re, json, traceback, sys
from playwright.sync_api import sync_playwright

def main():
    p=argparse.ArgumentParser();p.add_argument('--chromium',default=None);p.add_argument('--screenshot',type=Path);a=p.parse_args()
    root=Path(__file__).resolve().parent
    html=(root/'narrative-index.html').read_text(encoding='utf-8')
    html=re.sub(r'<script src="([^"]+)"></script>',lambda m:'<script>'+ (root/m.group(1)).read_text(encoding='utf-8').replace('</script','<\\/script')+'</script>',html)
    errors=[]
    with sync_playwright() as w:
        browser=w.chromium.launch(executable_path=a.chromium,headless=True,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1440,'height':1000});page.set_default_timeout(5000);page.on('pageerror',lambda e:errors.append(str(e)));page.set_content(html,wait_until='load')
        assert 'The counterfeit mandate' in page.locator('#storyBoard').inner_text()
        assert 'EVIDENCE' not in page.locator('#storyBoard').inner_text()
        def click(order):
            page.locator(f'[data-order="{order}"]').first.click();assert not page.locator('#notice').inner_text(),page.locator('#notice').inner_text()
        click('jump:relay');click('story:case1:record')
        assert 'duplicate clearance signature' in page.locator('#storyBoard').inner_text()
        assert '2 / 3' in page.locator('#storyBoard').inner_text()
        # Use actual displayed map route from the browser; no test state injection.
        for stage,action in [(1,'corroborate'),(2,'public')]:
            for _ in range(10):
                b=page.locator(f'[data-order="story:case1:{action}"]')
                if b.count(): break
                page.locator('#storyBoard article').filter(has_text='The counterfeit mandate').get_by_role('button',name=re.compile('Plot route')).click()
                page.locator('#mapinfo').get_by_role('button',name=re.compile('Execute next jump')).click()
                assert not page.locator('#notice').inner_text(),page.locator('#notice').inner_text()
            click(f'story:case1:{action}')
        assert 'The price of knowing' in page.locator('#storyBoard').inner_text()
        assert '1 player settlements' in page.locator('#storyBoard').inner_text()
        page.locator('details').evaluate_all('(xs) => xs.forEach(x => x.open = true)');page.locator('#save').click();r=page.locator('#snapshot').input_value();assert 'sc05.replay.v1' in r;before=page.locator('#stats').inner_text();click('wait');page.locator('#snapshot').fill(r);page.locator('#load').click();assert page.locator('#stats').inner_text()==before
        assert 'Harbor access authorized' in page.locator('#storyHistory').inner_text()
        if a.screenshot: a.screenshot.parent.mkdir(parents=True,exist_ok=True);page.screenshot(path=str(a.screenshot))
        assert not errors,errors;browser.close()
    print('SC05 BROWSER PASS: navigation, record, corroboration, settlement, reprisal, replay, no page errors')
if __name__=='__main__':
    try:main()
    except Exception:traceback.print_exc();sys.exit(1)
