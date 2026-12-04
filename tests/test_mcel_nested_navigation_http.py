"""Actual HTTP history veto witness. Isolated external workbook/API fixtures only."""
from datetime import datetime, timezone
from pathlib import Path
import json
import uuid
from test_mcel_resource_activation_pilot import browser
from test_mcel_nested_navigation_enrollment import mock_office, open_workbook, open_chat
import test_mcel_resource_activation_http as http
from test_mcel_shell_history_restoration import history_entries


def test_real_http_dirty_nested_back_restores_committed_entry(browser,monkeypatch):
    render=http.render_onlyoffice_page
    monkeypatch.setattr(http,'render_onlyoffice_page',lambda:mock_office(render()))
    with http.host() as origin:
        p=browser.new_page(viewport={'width':1280,'height':800});p.set_default_timeout(20000)
        trace=[];passed=False
        try:
            p.goto(origin+'/applications',wait_until='domcontentloaded')
            p.wait_for_function('!!window.__mcelApplicationsShell')
            assert p.evaluate('()=>__mcelApplicationsShell.select("onlyoffice",true)')
            f=p.locator('#mcel-shell-frame').element_handle().content_frame()
            f.wait_for_function('window.__mcelWorkbench?.navigationReport?.().root?.live===true && __mcelWorkbench.app.readState("state:server-status")?.startsWith("Document Server reachable")')
            open_workbook(f,'Probe.xlsx');open_chat(f)
            f.evaluate('()=>window.retainedEditor=document.querySelector("#onlyoffice-editor-host iframe")')
            key=p.evaluate('()=>navigation.currentEntry.key');assert key
            cdp=p.context.new_cdp_session(p);before=history_entries(p,cdp)
            trace.append({"phase":"before-back","url":p.url,"history":before,"key":key})
            p.go_back(wait_until='domcontentloaded')
            p.wait_for_function('k=>navigation.currentEntry.key===k&&__mcelApplicationsShell.getActive()==="onlyoffice"',arg=key)
            p.wait_for_url(origin+'/applications/onlyoffice?workbook=Probe.xlsx',wait_until='domcontentloaded')
            after=history_entries(p,cdp);trace.append({"phase":"restored","url":p.url,"history":after});assert after==before
            assert f.evaluate('()=>retainedEditor.isConnected&&__mcelWorkbench.navigationReport().child.live')
            # Native explicit discard consent must come from a real UI click.
            p.evaluate('()=>document.getElementById("mcel-shell-launcher-panel").dataset.open="true"')
            dialogs=[]
            def refuse(dialog):
                dialogs.append(dialog.type);dialog.dismiss()
            p.once('dialog',refuse)
            launcher=p.locator('#mcel-shell-launcher-items a[href="/applications"]')
            launcher.click(force=True)
            assert dialogs==['confirm'] and p.evaluate('()=>__mcelApplicationsShell.getActive()')=='onlyoffice'
            p.once('dialog',lambda dialog:dialog.accept())
            launcher.click(force=True)
            p.wait_for_function('__mcelApplicationsShell.getActive()==="desktop"')
            trace.append({"phase":"consent-accepted","url":p.url});passed=True
        except Exception as e:
            trace.append({"phase":"failure","error":str(e)[:1000]});raise
        finally:
            report=Path(__file__).resolve().parents[1]/'runtime/reports/mcel_navigation_nested_http'/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8])/'report.json'
            report.parent.mkdir(parents=True,exist_ok=False)
            report.write_text(json.dumps({'schema':'mcel.navigation-nested-http.v1','status':'PASS' if passed else 'FAIL','trace':trace},indent=2)+'\n',encoding='utf-8')
            print('MCEL NESTED NAVIGATION HTTP','PASS' if passed else 'FAIL','report='+str(report),flush=True)
            p.close()
