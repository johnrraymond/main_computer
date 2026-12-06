"""Exercise the real HTML and scripts with Chromium. File or local HTTP via a disposable server."""
from pathlib import Path
import argparse, threading, functools, json, os, shutil, re
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from playwright.sync_api import sync_playwright

def main():
    p=argparse.ArgumentParser();p.add_argument('--screenshot',type=Path);p.add_argument('--embedded',action='store_true',help='Explicitly inline retained script sources if local navigation is blocked');a=p.parse_args()
    root=Path(__file__).resolve().parent.parent
    server=ThreadingHTTPServer(('127.0.0.1',0),functools.partial(SimpleHTTPRequestHandler,directory=str(root)))
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        with sync_playwright() as w:
            executable=os.environ.get('SC06_CHROMIUM') or shutil.which('chromium') or shutil.which('chrome')
            browser=w.chromium.launch(executable_path=executable,headless=True,args=['--no-sandbox'] if executable else [])
            page=browser.new_page(viewport={'width':1500,'height':1050});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            if a.embedded:
                entry=root/'galaxy/index.html';html=entry.read_text(encoding='utf-8');html=re.sub(r'<script src="([^"]+)"></script>',lambda m:'<script>'+ (entry.parent/m.group(1)).read_text(encoding='utf-8').replace('</script>',r'<\/script>')+'</script>',html);page.set_content(html)
            else: page.goto(f'http://127.0.0.1:{server.server_port}/galaxy/index.html')
            page.wait_for_selector('#stats .stat')
            assert '10,000' in page.locator('#stats').inner_text(), 'mesh count not rendered'
            assert page.locator('#powers .faction').count()==12,'power count'
            assert page.locator('#grand option').count()>10,'missing manual strategic orders'
            initial=page.locator('#map').screenshot();page.locator('#rotation').evaluate('(el)=>{el.value=140;el.dispatchEvent(new Event("input"));}')
            assert initial!=page.locator('#map').screenshot(),'rotation did not change map'
            for value in ['Military','Logistics','Intelligence','Political']:page.select_option('#overlay',value)
            page.locator('#map').click(position={'x':300,'y':200});assert page.locator('#region').inner_text(),'missing selected region'
            page.select_option('#localOrder','wait');page.click('#advance');assert 'Shared turn 1' in page.locator('#status').inner_text(),page.locator('#status').inner_text()
            page.click('#advance5');assert 'Shared turn 6' in page.locator('#status').inner_text(),page.locator('#status').inner_text()
            page.select_option('#profile','intel:deception');page.click('#restart');assert 'New galaxy' in page.locator('#status').inner_text()
            assert not errors,errors
            if a.screenshot:a.screenshot.parent.mkdir(parents=True,exist_ok=True);page.screenshot(path=str(a.screenshot),full_page=True)
            browser.close();print('SC06 BROWSER PASS 9 checks', 'embedded' if a.embedded else 'http')
    finally:server.shutdown();server.server_close()
if __name__=='__main__':main()
