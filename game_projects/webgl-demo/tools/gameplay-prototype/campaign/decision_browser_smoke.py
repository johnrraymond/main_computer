"""SC03 browser wiring test. No qualified model is fabricated."""
from pathlib import Path
import json, os, shutil, traceback, time
from playwright.sync_api import sync_playwright
here=Path(__file__).resolve().parent
out=here.parents[4]/'runtime'/'reports'/'space-captain-sc03-browser'/f'{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{os.getpid()}'
out.mkdir(parents=True); checks=[]
def check(name,ok):
    if not ok: raise AssertionError(name+' expected true; observed false')
    checks.append(name);print('SC03 BROWSER PASS',name,flush=True)
try:
    with sync_playwright() as p:
        exe=shutil.which('chromium') or shutil.which('chromium-browser');b=p.chromium.launch(headless=True,**({'executable_path':exe} if exe else {}));page=b.new_page(viewport={'width':1440,'height':1000});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        html=(here/'decision-index.html').read_text(encoding='utf-8')
        for f in ['core.js','decision.js']:html=html.replace(f'<script src="{f}"></script>',f'<script>{(here/f).read_text(encoding="utf-8")}</script>')
        page.set_content(html);check('exact default',page.locator('#provider').input_value()=='exact');check('learned locked without checkpoint',page.locator('#provider option[value=learned]').is_disabled());page.locator('#orders [data-order="wait"]').click();check('exact advances','1/120' in page.locator('#stats').inner_text());page.locator('summary').click();page.locator('#save').click();r=page.locator('#snapshot').input_value();check('provider-bound replay',json.loads(r)['mode']=='exact');page.locator('#provider').select_option('legacy');check('provider change resets','0/120' in page.locator('#stats').inner_text());page.locator('#snapshot').fill(r);page.locator('#load').click();check('mismatched provider refused','Restore refused' in page.locator('#notice').inner_text());page.locator('#provider').select_option('exact');page.locator('#snapshot').fill(r);page.locator('#load').click();check('exact replay restored','1/120' in page.locator('#stats').inner_text());page.locator('#model').set_input_files({'name':'fixture.json','mimeType':'application/json','buffer':b'{"kind":"fixture"}'});page.wait_for_function("document.querySelector('#notice').textContent.includes('Model refused')");check('fixture rejected',page.locator('#provider option[value=learned]').is_disabled());check('no JS errors',not errors);b.close()
    result={'status':'PASS','checks':checks,'transport':'embedded exact HTML and scripts'}
except Exception as e:
    result={'status':'FAIL','checks':checks,'error':traceback.format_exc()};print(result['error'],flush=True)
(out/'report.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print('SC03 BROWSER',result['status'],'REPORT',out/'report.json',flush=True);raise SystemExit(result['status']!='PASS')
