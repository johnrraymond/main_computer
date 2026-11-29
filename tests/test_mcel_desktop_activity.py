"""Canonical desktop activity cards, task navigation, and observation boundaries."""
from __future__ import annotations

import shutil

import pytest
from playwright.sync_api import sync_playwright, expect

from main_computer.mcel_applications_shell_host import render_applications_shell_candidate


@pytest.fixture
def browser():
    with sync_playwright() as api:
        browser = api.chromium.launch(headless=True, executable_path=shutil.which('chromium') or None)
        yield browser
        browser.close()


def open_desktop(browser, width=1440, *, choice='none', configured=False, mail='empty'):
    page = browser.new_page(viewport={'width':width,'height':800})
    state = page
    page.evaluate("""([choice,configured,mail])=>{
      window.activityFixture={choice,configured,mail,requests:[]};
      const x=window.activityFixture, prefs=new Map();
      Object.defineProperty(window,'localStorage',{value:{getItem:k=>prefs.get(k)||null,setItem:(k,v)=>prefs.set(k,v)}});
      history.pushState=()=>{};
      window.fetch=async(path,options)=>{
        const body=options.body?JSON.parse(options.body):null;
        x.requests.push([options.method||'GET',path,body]);
        const response=(data,ok=true)=>({ok,json:async()=>data});
        if(path.includes('/worker/'))return response({ok:true,schema:'mcel.worker.observation.v1',hubChoice:x.choice,hubChoiceConfigured:x.configured});
        if(x.mail==='unavailable')return response({ok:false},false);
        if(x.mail==='partial')return response({ok:true,done:true,errors:{atomic:'unavailable'},result:{senders:{},observed_sources:['gofer']}});
        return response({ok:true,done:true,errors:{},result:{senders:x.mail==='empty'?{}:{example:{email:'example@example.test'}},observed_sources:['gofer','atomic']}});
      };
    }""", [choice,configured,mail])
    html = render_applications_shell_candidate(canonical_promoted=True)
    # Offline fixture: permit its injected read port without attempting real network access.
    html = html.replace('if(!/^https?:$/.test(location.protocol)){render();return;}', '')
    page.set_content(html)
    expect(page.locator('body')).to_have_attribute('data-mcel-shell-ready','true')
    expect(page.locator('#desktop-activity-refresh')).to_be_enabled()
    return page,state


@pytest.mark.parametrize('width',[390,820,1040,1440,1920])
def test_spatial_territories_and_activity_center(browser,width):
    page,_=open_desktop(browser,width)
    result=page.evaluate('''() => {
      const overlay=document.querySelector('#mcel-shell-desktop-overlay');
      const items=[...overlay.querySelectorAll('.desktop-cluster,.desktop-activity')];
      const rect=e=>e.getBoundingClientRect();
      const a=rect(items.at(-1));const p=rect(items[0]);const d=rect(items[1]);
      return {count:overlay.querySelectorAll('.desktop-icon').length,
        overflow:overlay.scrollWidth>overlay.clientWidth+1,
        central:a.left>=p.right-1&&a.right<=d.left+1,
        nonoverlap:items.every((e,i)=>items.every((f,j)=>{if(i>=j)return true;const x=rect(e),y=rect(f);return x.right<=y.left+1||y.right<=x.left+1||x.bottom<=y.top+1||y.bottom<=x.top+1;}))};
    }''')
    assert result['count'] == 22
    assert not result['overflow'] and result['nonoverlap']
    if width>=1040: assert result['central']
    page.close()


def test_worker_email_deep_links_and_state_reconciliation(browser):
    page,state=open_desktop(browser)
    title=page.locator('#desktop-activity-card-title')
    # Provider completion order can vary; browse deterministically to Worker.
    for _ in range(5):
        if title.inner_text()=='Configure your Worker': break
        page.locator('#desktop-activity-next').click()
    expect(title).to_have_text('Configure your Worker')
    page.locator('#desktop-activity-action').click()
    expect(page.locator('#mcel-shell-frame')).to_have_attribute('src','/applications/worker?mcel-task=hub-choice&mcel-shell-child=1')
    page.evaluate("window.activityFixture.configured=true; window.__mcelApplicationsShell.select('desktop',true)")
    expect(page.locator('#desktop-activity-refresh')).to_be_enabled()
    expect(page.locator('#desktop-activity-summary')).to_contain_text('1 setup')
    for _ in range(5):
        if title.inner_text()=='Connect your email': break
        page.locator('#desktop-activity-next').click()
    expect(title).to_have_text('Connect your email')
    page.locator('#desktop-activity-action').click()
    expect(page.locator('#mcel-shell-frame')).to_have_attribute('src','/applications/email?mcel-task=add-account&mcel-shell-child=1')
    page.evaluate("window.activityFixture.mail='connected'; window.__mcelApplicationsShell.select('desktop',true)")
    expect(page.locator('#desktop-activity-refresh')).to_be_enabled()
    expect(page.locator('#desktop-activity-summary')).to_contain_text('0 setup')
    assert all(method=='GET' or body['action'] in ('read-start','read-poll') for method,_,body in page.evaluate('window.activityFixture.requests'))
    page.close()


@pytest.mark.parametrize('mail',['unavailable','partial'])
def test_unknown_email_inventory_is_notification_not_setup(browser,mail):
    page,_=open_desktop(browser,choice='mainnet',mail=mail)
    expect(page.locator('#desktop-activity-summary')).to_contain_text('0 setup · 1 notifications')
    expect(page.locator('#desktop-activity-card-title')).to_have_text('Email inventory unavailable')
    page.close()


def test_none_acknowledgment_and_hint_dismissal(browser):
    page,_=open_desktop(browser,mail='connected')
    expect(page.locator('#desktop-activity-card-title')).to_have_text('Configure your Worker')
    page.locator('#desktop-activity-confirm').click()
    expect(page.locator('#desktop-activity-summary')).to_contain_text('0 setup')
    page.locator('#desktop-activity-dismiss').click()
    expect(page.locator('#desktop-activity-summary')).to_contain_text('2 hints')
    page.locator('#desktop-activity-refresh').click()
    expect(page.locator('#desktop-activity-refresh')).to_be_enabled()
    expect(page.locator('#desktop-activity-summary')).to_contain_text('0 setup · 0 notifications · 2 hints')
    page.close()
