"""Test the actual SC07AB browser laboratory; --embedded is an explicit local-navigation fallback."""
from pathlib import Path
import argparse, os, re, shutil
from playwright.sync_api import sync_playwright

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--embedded',action='store_true');p.add_argument('--screenshot',type=Path);a=p.parse_args()
    root=Path(__file__).resolve().parent;page_file=root/'index.html'
    with sync_playwright() as pw:
        executable=os.environ.get('SC07_CHROMIUM') or shutil.which('chromium') or shutil.which('chrome')
        browser=pw.chromium.launch(executable_path=executable,headless=True,args=['--no-sandbox'] if executable else [])
        page=browser.new_page(viewport={'width':1500,'height':1050});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        if a.embedded:
            html=re.sub(r'<script src="([^"]+)"></script>',lambda m:'<script>'+ (root/m.group(1)).read_text(encoding='utf-8').replace('</script>',r'<\/script>')+'</script>',page_file.read_text(encoding='utf-8'))
            page.set_content(html)
        else:page.goto(page_file.as_uri())
        page.wait_for_selector('#map [data-node]');assert page.locator('#map [data-node]').count()==36
        assert page.locator('#polity option').count()==6 and page.locator('#role option').count()==6
        assert page.locator('#scenario option').count()==13
        assert page.locator('#orders').input_value()=='0'
        initial=page.locator('#map').inner_html();page.locator('#yaw').evaluate('(e)=>{e.value=90;e.dispatchEvent(new Event("input"));}');assert page.locator('#map').inner_html()!=initial
        page.locator('#map [data-node="11"] circle').click();assert 'Private inventory unknown' in page.locator('#inspector').inner_text()
        page.select_option('#systemPicker','5');assert 'Union 5' in page.locator('#inspector').inner_text()
        page.select_option('#role','military');assert page.locator('#orders option').count()>1;page.click('#delegate');assert page.locator('#execute').is_disabled()
        page.click('#advance');assert 'Turn 1' in page.locator('#status').inner_text()
        page.click('#advance5');assert 'Turn 6' in page.locator('#status').inner_text()
        page.select_option('#scenario','regime-survival');page.click('#refA');assert 'PASS' in page.locator('#status').inner_text();assert page.locator('#advance').is_disabled();page.click('#refB');assert 'PASS' in page.locator('#status').inner_text()
        page.click('#restart');assert 'Turn 0' in page.locator('#status').inner_text();page.check('#observer');assert page.locator('#metrics .metric').count()>10
        assert not errors,errors
        if a.screenshot:
            page.uncheck('#observer');page.select_option('#scenario','sandbox');page.click('#advance5');page.screenshot(path=str(a.screenshot),full_page=True)
        browser.close();print('SC07AB BROWSER PASS 15 checks', 'embedded' if a.embedded else 'file navigation')
if __name__=='__main__':main()
