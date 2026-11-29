"""OO01A: certify native plugin startup and live reads in the authenticated real editor."""
from __future__ import annotations
import argparse
import base64
import json
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from tools.mcel_functional_auth import ORIGIN, new_context
from tools.mcel_phase2b_browser import launch_semantic_browser
from tools.mcel_onlyoffice_full_functional_acceptance import (
    open_app, import_book, editor_frame, write_fixture, require, reported_cleanup, failure_details,
)

REPORT = Path('runtime/reports/mcel_onlyoffice_oo01a_acceptance/report.json')
GUID = 'asc.{B1E4D5A2-58AB-4ABF-9DAA-34C827E8C711}'
PATH = '/sdkjs-plugins/mc-workbook-probe/'


def assert_registration(config):
    expected = {'autostart': [GUID], 'pluginsData': [config['public_url'] + PATH + 'config.json']}
    actual = config['config']
    require(actual['editorConfig'].get('plugins') == expected, 'Plugin missing from configuration')
    token = actual['token'].split('.')[1]
    claims = json.loads(base64.urlsafe_b64decode(token + '=' * (-len(token) % 4)))
    require(claims['editorConfig'].get('plugins') == expected, 'Plugin missing from signed configuration')


def wait_plugin(page, host, origin, result):
    expected = urlsplit(origin)
    deadline = time.monotonic() + 45
    result['plugin'] = {'state': 'frame-not-found'}
    while time.monotonic() < deadline:
        for f in page.frames:
            u = urlsplit(f.url)
            if (u.scheme, u.netloc, u.path) != (expected.scheme, expected.netloc, PATH + 'index.html'):
                continue
            ancestor = f.parent_frame
            while ancestor is not None and ancestor != host:
                ancestor = ancestor.parent_frame
            if ancestor != host:
                continue
            try:
                status = f.evaluate('() => window.MCWorkbookPluginProbe?.status() || {state:"script-not-loaded"}')
            except Exception:
                continue
            result['plugin'] = {k: status[k] for k in ('state', 'sdk', 'initSeen', 'pluginObject', 'commandAvailable') if k in status}
            if status['state'] == 'ready':
                return f
            if status['state'] == 'sdk-unavailable':
                raise AssertionError('Local plugin SDK bootstrap did not create Asc.plugin')
            if status['state'] == 'command-api-unavailable':
                raise AssertionError('Plugin init ran but callCommand is unavailable')
        page.wait_for_timeout(200)
    raise AssertionError('Native plugin did not initialize: ' + result['plugin']['state'])


def read_probe(frame):
    value = frame.evaluate('() => window.MCWorkbookPluginProbe.read()')
    if not value.get('ok'):
        code = value.get('error')
        allowed = {'OFFICE_READ_COMMAND_FAILED', 'PLUGIN_NOT_READY_OR_BUSY', 'PLUGIN_COMMAND_TIMEOUT', 'INVALID_PLUGIN_RESPONSE', 'PLUGIN_COMMAND_FAILED'}
        raise AssertionError('Plugin read failed: ' + (code if code in allowed else 'UNKNOWN'))
    return value


def run(report, authorize_disposable_writes=False):
    if not authorize_disposable_writes:
        raise ValueError('Explicit --authorize-disposable-writes required')
    from playwright.sync_api import sync_playwright
    name = 'OO01A-' + uuid.uuid4().hex[:12] + '.xlsx'
    result = {'schema':'mcel.onlyoffice.oo01a.v1','status':'FAIL','checks':[],'failed_stage':'setup','workbook':name,'assets':{},'sdk_asset_details':{}}
    def stage(label, fn):
        result['failed_stage'] = label
        print('OO01A', label, 'BEGIN', flush=True)
        out = fn()
        result['checks'].append(label)
        result['failed_stage'] = None
        print('OO01A', label, 'PASS', flush=True)
        return out
    try:
        with tempfile.TemporaryDirectory(prefix='mcel-oo01a-') as tmp, sync_playwright() as pw:
            fixture = Path(tmp)/name
            write_fixture(fixture, list(range(1,11)))
            browser,_ = launch_semantic_browser(pw)
            with reported_cleanup(result,'browser-close',browser.close):
                ctx = new_context(browser,ORIGIN,viewport={'width':1440,'height':900})
                with reported_cleanup(result,'session-revocation',ctx.close):
                    page = ctx.new_page()
                    def record(response):
                        u = urlsplit(response.url)
                        if u.hostname == 'onlyoffice.main-computer.localhost' and (u.path.startswith(PATH) or u.path in {'/sdkjs-plugins/plugins.js','/sdkjs-plugins/v1/plugins.js','/sdkjs-plugins/pluginBase.js'}):
                            result['assets'][u.path] = response.status
                            if u.path == '/sdkjs-plugins/v1/plugins.js':
                                headers = response.headers
                                result['sdk_asset_details'][u.path] = {
                                    'http': response.status,
                                    'content_type': headers.get('content-type', '')[:128],
                                    'nosniff': headers.get('x-content-type-options', '')[:32],
                                }
                    page.on('response', record)
                    app = stage('authenticated-native-app', lambda:open_app(page,ORIGIN))
                    config = stage('import-disposable-xlsx', lambda:import_book(page,app,fixture))
                    stage('signed-plugin-registration', lambda:assert_registration(config))
                    canvas,host = stage('real-editor-ready', lambda:editor_frame(page,app,config))
                    plugin = stage('plugin-autostart', lambda:wait_plugin(page,host,config['public_url'],result))
                    def selection():
                        box=canvas.bounding_box()
                        canvas.click(position={'x':min(140,box['width']//3),'y':min(120,box['height']//3)})
                        page.keyboard.press('Control+Home');page.keyboard.press('Shift+ArrowDown')
                        v=read_probe(plugin)
                        require(v['sheet']=='Sheet1' and v['range']=='A1:A2', 'Incorrect live selection')
                        require(float(v['a1'])==1,'Incorrect imported cell value')
                    stage('plugin-live-selection-and-cell-read',selection)
                    def edit():
                        page.keyboard.press('Control+Home');page.keyboard.press('ArrowRight')
                        page.keyboard.type('12345');page.keyboard.press('Enter')
                        v=read_probe(plugin)
                        require(float(v['b1'])==12345,'Plugin did not read live edited cell')
                    stage('plugin-live-user-edit-read',edit)
        result['status']='PASS_LIVE_OO01A'
    except Exception as exc:
        result['failed_stage']=result['failed_stage'] or 'test-infrastructure'
        result.update(failure_details(exc));print('OO01A',result['failed_stage'],'FAIL',result['failure_reason'],flush=True)
    finally:
        report=Path(report);report.parent.mkdir(parents=True,exist_ok=True)
        report.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--authorize-disposable-writes',action='store_true');p.add_argument('--report',type=Path,default=REPORT);a=p.parse_args()
    if not a.authorize_disposable_writes:p.error('--authorize-disposable-writes required')
    result=run(a.report,True);print('OO01A_OVERALL',result['status'],'report=',a.report,flush=True)
    return 0 if result['status']=='PASS_LIVE_OO01A' else 1

if __name__=='__main__':raise SystemExit(main())
