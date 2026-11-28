"""Task port evidence follows accepted observations, not network completion order.
All process and schedule effects in this suite are fixture-only.
"""
import pytest
from test_mcel_async_lifecycle_patch_plan import page, browser, TASK_TRANSPORT
from main_computer.mcel_semantic_generated_host import render_p3_generated_page


def mount(page):
    anchor = 'const app=McelSemanticOperationalRuntime.mount('
    html = render_p3_generated_page()
    assert anchor in html
    page.set_content(html.replace(anchor, 'window.fixturePort=port;'+anchor, 1))


PROBE = '''async()=>{const req=pid=>({appId:__mcelP3.appId,intentId:'intent:terminate-process',effectId:'effect:terminate-process.request',capabilityId:'capability:task-control',operation:'terminate',runtimeMethod:'terminateObservedProcess',risk:'consequential',arguments:{selected:pid+':2026-11-01T12:00:00+00:00'}});return {old:await fixturePort.authorize(req(501)),fresh:await fixturePort.authorize(req(502))};}'''


@pytest.mark.parametrize('scenario', ['unmount','newer-failure','other-process-view','invalid-schema'])
def test_rejected_or_obsolete_process_evidence_cannot_grant_admission(page, scenario):
    page.evaluate(TASK_TRANSPORT)
    if scenario == 'invalid-schema':
        page.evaluate('''()=>{const original=fetch;window.fetch=async(url,opts)=>{
          const result=await original(url,opts);
          if(JSON.parse(opts.body).query!=='old')return result;
          const data=await result.json();data.processes[0].memory_rss=1.5;
          return {...result,json:async()=>data};};}''')
    mount(page)
    assert page.evaluate('()=>readTask("new")')['disposition']=='completed'
    assert page.evaluate(PROBE)=={'old':False,'fresh':True}
    page.evaluate('()=>{window.oldRead=readTask("old")}')
    page.wait_for_function('!!window.releaseOld')
    if scenario=='unmount':
        page.evaluate('()=>__mcelP3.app.unmount()')
    elif scenario=='newer-failure':
        page.evaluate('()=>{window.newFails=true}')
        assert page.evaluate('()=>readTask("new")')['disposition']=='failed'
    elif scenario=='other-process-view':
        page.evaluate('()=>__mcelP3.app.execute("intent:switch-view",{choice:"all-processes"})')
        assert page.evaluate('()=>__mcelP3.app.execute("intent:refresh-all",{query:"new",limit:"100",includeConnections:"false"})')['disposition']=='completed'
    page.evaluate('()=>window.releaseOld()')
    stale=page.evaluate('()=>window.oldRead')
    if scenario in ('unmount','newer-failure','other-process-view'):
        assert stale['disposition']=='superseded',stale
    elif scenario=='invalid-schema':
        assert stale['disposition']=='failed',stale
    # No rejected result may replace the last accepted admission inventory.
    assert page.evaluate(PROBE)=={'old':False,'fresh':True}


SCHEDULE_FIXTURE = '''()=>{
 const gen='revision-1';window.scheduleCalls=0;window.deferList=false;
 const schedule=id=>({id,revision:gen,action:'server_restart',run_at:'2026-11-01T12:00:00+00:00',note:''});
 window.fetch=async(url,opts)=>{
   let data;
   if(url.endsWith('/authority/session'))data={csrf:'fixture-token'};
   else if(url.endsWith('/overview'))data={ok:true,processes:[]};
   else if(url.endsWith('/schedules')){
     if(window.deferList){window.deferList=false;await new Promise(r=>window.releaseList=r);data={ok:true,schedules:[schedule('old')]};}
     else data={ok:true,schedules:[schedule(window.scheduleId||'old')]};
   }else if(url.endsWith('/schedule/delete')){
     const body=JSON.parse(opts.body);if(body.schedule_id!=='old'||body.expected_revision!==gen)throw Error('BAD_FIXTURE_DELETE');
     data={ok:true,schedules:[]};
   }else throw Error('UNEXPECTED_FIXTURE_ROUTE:'+url);
   return {ok:true,status:200,json:async()=>data};
 };
 window.scheduleProbe=async()=>{const req=id=>({appId:__mcelP3.appId,intentId:'intent:delete-schedule',effectId:'effect:delete-schedule.request',capabilityId:'capability:task-scheduling',operation:'delete',runtimeMethod:'deleteSchedule',risk:'consequential',arguments:{scheduleId:id}});return {old:await fixturePort.authorize(req('old')),fresh:await fixturePort.authorize(req('new'))};};
}'''


@pytest.mark.parametrize('scenario',['newer-list','delete-receipt'])
def test_stale_schedule_evidence_cannot_replace_current_admission(page,scenario):
    page.evaluate(SCHEDULE_FIXTURE)
    mount(page)
    assert page.evaluate('()=>__mcelP3.app.execute("intent:list-schedules")')['disposition']=='completed'
    assert page.evaluate('()=>scheduleProbe()')=={'old':True,'fresh':False}
    page.evaluate('()=>{window.deferList=true;window.oldList=__mcelP3.app.execute("intent:list-schedules")}')
    page.wait_for_function('!!window.releaseList')
    if scenario=='newer-list':
        page.evaluate('()=>{window.scheduleId="new"}')
        assert page.evaluate('()=>__mcelP3.app.execute("intent:list-schedules")')['disposition']=='completed'
        expected={'old':False,'fresh':True}
    else:
        # Exercise only the capability port against our in-memory fake server.
        receipt=page.evaluate('''()=>fixturePort.invoke({appId:__mcelP3.appId,intentId:'intent:delete-schedule',effectId:'effect:delete-schedule.request',capabilityId:'capability:task-scheduling',operation:'delete',runtimeMethod:'deleteSchedule',risk:'consequential',arguments:{scheduleId:'old'}})''')
        assert receipt['outcome']=='recorded',receipt
        expected={'old':False,'fresh':False}
    page.evaluate('()=>window.releaseList()')
    page.evaluate('()=>window.oldList')
    assert page.evaluate('()=>scheduleProbe()')==expected
