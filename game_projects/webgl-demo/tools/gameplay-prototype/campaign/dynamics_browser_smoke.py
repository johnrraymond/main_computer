"""SC04 browser wiring smoke: actual HTML and JS, embedded for restricted file navigation."""
from pathlib import Path
import argparse, re, sys
from playwright.sync_api import sync_playwright

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--chromium',default=None);a=parser.parse_args()
    root=Path(__file__).resolve().parent;html=(root/'dynamics-index.html').read_text(encoding='utf-8')
    html=re.sub(r'<script src="([^"]+)"></script>',lambda m:'<script>'+ (root/m.group(1)).read_text(encoding='utf-8').replace('</script','<\\/script')+'</script>',html)
    errors=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=a.chromium,headless=True,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1440,'height':1000});page.set_default_timeout(5000);page.on('pageerror',lambda e:errors.append(str(e)));page.set_content(html,wait_until='load')
        assert page.locator('#stats').inner_text().find('0/120')>=0, 'initial stats absent'
        page.locator('[data-order="wait"]').click();assert '1/120' in page.locator('#stats').inner_text(), 'wait not committed'
        assert 'completed plans' in page.locator('#dynamicsSummary').inner_text(), 'strategic summary absent'
        page.locator('#observer').check();assert page.locator('#observer').is_checked();page.locator('#observer').uncheck();assert page.locator('#privatePlans').inner_text()=='', 'private plans leak'
        page.locator('details').evaluate_all('(xs) => xs.forEach(x => x.open = true)');page.locator('#save').click();r=page.locator('#snapshot').input_value();assert 'sc04.replay.v1' in r
        page.locator('[data-order="wait"]').click();page.locator('#snapshot').fill(r);page.locator('#load').click();assert '1/120' in page.locator('#stats').inner_text(), 'restore failed'
        page.locator('#provider').select_option('legacy');assert '0/120' in page.locator('#stats').inner_text(), 'provider did not restart'
        page.locator('[data-order="jump:relay"]').click();assert '1/120' in page.locator('#stats').inner_text(), 'jump not committed';assert 'Listening Relay' in page.locator('#location').inner_text()
        assert not errors, errors
        browser.close()
    print('SC04 BROWSER PASS: render, wait, observer, replay, provider switch, jump, no page errors')
if __name__=='__main__':
    try: main()
    except Exception:
        import traceback;traceback.print_exc();sys.exit(1)
