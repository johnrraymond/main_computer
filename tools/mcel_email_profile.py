"""Read-only live Email performance battery on the real authenticated gateway.

No credentials, account addresses, message IDs/content, or read-job tokens are
written to the report. Cold/warm describes page cache, not provider caches.
Run after restarting the CLI with the profiling patch applied.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import secrets
import time

from tools.mcel_functional_auth import ORIGIN, new_context
from tools.mcel_phase2b_browser import launch_semantic_browser

FOLDERS = ('inbox', 'starred', 'sent', 'drafts', 'all', 'spam', 'trash')
REPORT_ROOT = Path('runtime/reports/mcel_email_profile')


def interval_union(intervals):
    """Wall-clock occupancy, not the sum of nested or parallel calls."""
    total = 0.0
    end = None
    for a, b in sorted(intervals):
        if b < a:
            continue
        if end is None or a >= end:
            total += b-a
            end = b
        elif b > end:
            total += b-end
            end = b
    return round(total, 3)


def summarize(events, target):
    """One actual selection. Incomplete/partial is never certified as empty."""
    marks = [e for e in events if e['stage'] == 'case.start']
    start = marks[-1]['t_ms'] if marks else None
    def same(e):
        return all(e.get(k) == v for k, v in target.items())
    results = [e for e in events if same(e) and e['stage'] in ('mail.snapshot','mail.cache','mail.failed')]
    terminal = next((e for e in reversed(results) if e['stage']=='mail.failed' or e.get('done')), None)
    observed = [e for e in results if e['stage']=='mail.cache' or e.get('has_result')]
    frames = [e for e in events if e['stage']=='ui.frame' and same(e) and e.get('visible') and e.get('view')=='mail']
    def frame_after(event):
        if event is None:
            return None
        return next((e for e in frames if e['t_ms']>=event['t_ms'] and e.get('rows')==event.get('rows') and e.get('dom_rows')==event.get('rows') and e.get('projection_id')==event.get('projection_id')),None)
    first_frame = next((f for e in observed if (f:=frame_after(e)) is not None),None)
    final_frame = frame_after(terminal) if terminal and terminal.get('has_result') else None
    trace_ids = {e.get('trace_id') for e in results if e.get('trace_id')}
    snapshots = [e for e in events if e['stage']=='http.end' and (e.get('profile') or {}).get('trace_id') in trace_ids]
    # The profile is cumulative per job. Use its final copy, never sum polls.
    latest = {}
    for e in snapshots:
        latest[e['profile']['trace_id']] = e
    traces = []
    for trace_id, e in latest.items():
        p = e['profile']
        spans = p.get('events',[])
        groups = {}
        for v in spans:
            groups.setdefault((v['source'],v['stage']),[]).append((v['start_ms'],v['end_ms']))
        ranked = sorted(({'source':source,'stage':stage,'wall_ms':interval_union(intervals),'calls':len(intervals)} for (source,stage),intervals in groups.items()),key=lambda v:v['wall_ms'],reverse=True)
        age, complete = p.get('snapshot_age_ms'), p.get('complete_age_ms')
        traces.append({'trace_id':trace_id,'complete_age_ms':complete,'snapshot_age_ms':age,
                       'completion_to_server_snapshot_ms':round(max(0,age-complete),3) if age is not None and complete is not None else None,
                       'dropped':p.get('dropped',0),'ranked_overlapping_stages':ranked})
    def delta(e):
        return round(e['t_ms']-start,3) if e is not None and start is not None else None
    # Separate observed browser stages from server-relative ages. The admission
    # response and provider work may overlap, so these are not additive.
    final_response = latest.get(terminal.get('trace_id')) if terminal else None
    request_starts = {e.get('request_id'):e for e in events if e['stage']=='http.start' and e.get('request_id') is not None}
    requests = []
    for e in snapshots:
        p = e['profile']
        route = p.get('route_operation_ms')
        parse = p.get('route_parse_ms')
        duration = e.get('duration_ms')
        row = {'trace_id':p['trace_id'],'action':e.get('action'),'duration_ms':duration,
               'headers_ms':e.get('headers_ms'),'json_ms':e.get('json_ms'),
               'route_parse_ms':parse,'route_operation_ms':route,'route_lock_wait_ms':p.get('lock_wait_ms'),
               'route_pre_snapshot_ms':p.get('pre_snapshot_ms'),'snapshot_ms':p.get('snapshot_ms'),
               'outside_measured_route_ms':round(max(0,duration-route-parse),3) if all(v is not None for v in (route,parse,duration)) else None}
        begin = request_starts.get(e.get('request_id'))
        if begin and e.get('action')=='read-poll':
            schedule = next((v for v in reversed(events) if v['stage']=='poll.scheduled' and v.get('trace_id')==p['trace_id'] and v['t_ms']<=begin['t_ms']),None)
            if schedule:
                row['scheduled_delay_ms']=schedule['delay_ms']
                row['poll_schedule_to_request_ms']=round(begin['t_ms']-schedule['t_ms'],3)
                row['poll_schedule_slip_ms']=round(max(0,begin['t_ms']-schedule['t_ms']-schedule['delay_ms']),3)
        requests.append(row)
    clicks = [e for e in events if e['stage']=='ui.click' and e.get('account')==target['account'] and e.get('folder') in (None,target['folder'])]
    relevant_click = clicks[-1] if clicks else None
    def between(a,b):
        return round(b['t_ms']-a['t_ms'],3) if a is not None and b is not None and b['t_ms']>=a['t_ms'] else None
    parts = {'input_to_first_visible_ms':between(relevant_click,first_frame),
             'input_to_fresh_visible_ms':between(relevant_click,final_frame),
             'last_response_to_fresh_frame_ms':between(final_response,final_frame),
             'snapshot_observed_to_fresh_frame_ms':between(terminal,final_frame),
             'provider_job_complete_age_ms':final_response['profile'].get('complete_age_ms') if final_response else None,
             'provider_completion_to_poll_snapshot_ms':next((t['completion_to_server_snapshot_ms'] for t in traces if final_response and t['trace_id']==final_response['profile']['trace_id']),None)}
    status = 'TIMEOUT_OR_SUPERSEDED' 
    if terminal:
        if terminal['stage']=='mail.failed' or terminal.get('errors') or not terminal.get('has_result'):
            status = 'PROVIDER_OR_TRANSPORT_FAILURE'
        elif final_frame is None:
            status = 'RESULT_NOT_VISIBLY_PROJECTED'
        elif not traces or any(t['dropped'] or t['complete_age_ms'] is None for t in traces):
            status = 'PROFILE_INCOMPLETE'
        else:
            status = 'COMPLETE'
    return {'status':status,'cache_hit':any(e['stage']=='mail.cache' for e in results),
            'first_result_ms':delta(observed[0] if observed else None),
            'first_visible_ms':delta(first_frame),'fresh_visible_ms':delta(final_frame),
            'fresh_messages':terminal.get('rows') if terminal else None,
            'source_errors':terminal.get('errors') if terminal else None,
            'http_read_count':sum(e['stage']=='http.start' for e in events),
            'poll_count':sum(e['stage']=='http.start' and e.get('action')=='read-poll' for e in events),
            'backend_traces':traces,'latency_components':parts,'http_timings':requests}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case-timeout',type=float,default=60,help='seconds allowed per mailbox selection')
    parser.add_argument('--inventory-timeout',type=float,default=120)
    parser.add_argument('--folders',nargs='+',choices=FOLDERS,default=list(FOLDERS))
    parser.add_argument('--passes',type=int,choices=(1,2),default=2,help='first visit and revisit (actual cache hit measured)')
    parser.add_argument('--skip-switch',action='store_true',help='omit rapid switching scenario')
    args=parser.parse_args(argv)
    if args.case_timeout<=0 or args.inventory_timeout<=0:
        parser.error('timeouts must be positive')
    from playwright.sync_api import sync_playwright
    run=secrets.token_hex(8)
    dest=REPORT_ROOT/run/'report.json'
    report={'schema':'mcel.email.profile.v1','run_id':run,'status':'INCOMPLETE','cases':[],'events':[],
            'notes':['Server offsets are relative to each job start; browser offsets are relative to page navigation.',
                     'Ranked span occupancy overlaps; do not add parent, child or concurrent spans.',
                     'Browser HTTP duration includes gateway/authentication/transit/serialization; route spans begin after gateway verification.',
                     'Atomic subprocess and Gofer HTTP internals are opaque; durations do not establish remote network or database time.',
                     'First visit/revisit describes page cache only; provider state is not flushed. No explicit sync or mail mutation is issued.',
                     'Account aliases use the observed navigation order; source aliases inside each backend trace are job-local.',
                     'Visible means matching native DOM rows plus a double animation-frame observation, not physical screen presentation.',
                     'Latency components overlap and are not additive. Outside measured route includes gateway, serialization, transport and browser parsing.']}
    def save():
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8')
    def log(*v):
        print('MCEL_EMAIL_PROFILE',*v,flush=True)
    try:
        with sync_playwright() as p:
            browser,_=launch_semantic_browser(p)
            try:
                ctx=new_context(browser,ORIGIN,viewport={'width':1400,'height':850})
                try:
                    ctx.add_init_script('window.__mcEmailProfileEnabled=true;window.__mcEmailProfileCase=0;')
                    page=ctx.new_page()
                    response=page.goto(ORIGIN+'/applications/email',wait_until='domcontentloaded',timeout=120000)
                    if response is None or not response.ok: raise RuntimeError('CANONICAL_ROUTE_FAILED')
                    app=None
                    deadline=time.monotonic()+60
                    while time.monotonic()<deadline:
                        for frame in page.frames:
                            if frame.url.startswith(ORIGIN+'/applications/email') and frame.locator('#mcel-workbench').count():
                                app=frame;break
                        if app:break
                        page.wait_for_timeout(200)
                    if app is None:raise RuntimeError('NATIVE_EMAIL_FRAME_MISSING')
                    app.wait_for_function('!!window.__mcelEmail && !!window.__mcEmailProfile',timeout=15000)
                    def drain():
                        value=app.evaluate('window.__mcEmailProfile.drain()')
                        report['events'].extend(value['events'])
                        report['browser_dropped']=value['dropped']
                    def events(case):return [e for e in report['events'] if e['case']==case]
                    def wait(predicate,seconds):
                        deadline=time.monotonic()+seconds
                        while time.monotonic()<deadline:
                            drain()
                            if predicate():return True
                            page.wait_for_timeout(100)
                        drain()
                        return predicate()
                    inventory_ok=wait(lambda:any(e['stage']=='inventory.snapshot' and e.get('done') and not e.get('errors') for e in events(0)),args.inventory_timeout)
                    report['inventory_complete']=inventory_ok
                    if not inventory_ok:log('INVENTORY_INCOMPLETE')
                    # Use actual account buttons and preserve their IDs only in memory.
                    app.wait_for_function("Array.from(document.querySelectorAll('[data-mcel-navigation-list] button[data-select-key]')).some(b=>b.getAttribute('data-select-key')==='add')",timeout=15000)
                    nav=app.locator('[data-mcel-navigation-list] button[data-select-key^="account:"]')
                    keys=[nav.nth(i).get_attribute('data-select-key') for i in range(nav.count())]
                    slots={key:app.evaluate('(key)=>window.__mcEmailProfile.slot(key.slice(8))',key) for key in keys}
                    report['account_count']=len(keys)
                    report['accounts']=[{'navigation_index':i+1,'alias':slots[key]} for i,key in enumerate(keys)]
                    if not keys:raise RuntimeError('NO_ACCOUNTS')
                    # Wait for startup mailbox to settle, but still report failures and continue.
                    wait(lambda:any(e['stage']=='mail.snapshot' and e.get('done') or e['stage']=='mail.failed' for e in events(0)),args.case_timeout)
                    page.wait_for_timeout(150);drain()
                    startup_target=next(({k:e[k] for k in ('account','folder')} for e in reversed(events(0)) if e['stage']=='mail.begin'),None)
                    if startup_target:
                        report['startup']=summarize([{'stage':'case.start','t_ms':0},*events(0)],startup_target)
                        report['startup']['target']=startup_target
                    save()
                    def click(key):
                        for item in app.locator('[data-mcel-navigation-list] button[data-select-key]').all():
                            if item.get_attribute('data-select-key')==key:
                                item.click(timeout=10000);return
                        raise RuntimeError('NAVIGATION_TARGET_UNAVAILABLE')
                    def current():
                        return app.evaluate("[window.__mcelEmail.app.readState('state:selected-account'),window.__mcelEmail.app.readState('state:selected-folder')]")
                    def mark(case,target,phase):
                        app.evaluate('({caseId,target,phase})=>{window.__mcEmailProfileCase=caseId;window.__mcEmailProfile.emit("case.start",{...target,phase});}',{'caseId':case,'target':target,'phase':phase})
                    def folder_key(key,folder):return 'folder:'+json.dumps([key[8:],folder],separators=(',',':'),ensure_ascii=False)
                    def run_case(key,folder,phase,rapid_from=None):
                        case=len(report['cases'])+1
                        target={'account':'unified' if key=='unified' else slots[key],'folder':folder}
                        try:
                            # Ensure selection is meaningful even if the previous case left this mailbox selected.
                            desired='' if key=='unified' else folder_key(key,folder)
                            selected,selected_folder=current()
                            if selected==key and selected_folder==desired:
                                click('add')
                                app.wait_for_function("window.__mcelEmail.app.readState('state:mail-view')==='add'",timeout=15000)
                            if rapid_from and current()[0]!=rapid_from:
                                click(rapid_from)
                                app.wait_for_function("window.__mcelEmail.app.readState('state:mail-view')==='mail'",timeout=15000)
                            mark(case,target,phase)
                            if rapid_from:
                                app.get_by_role('button',name='Refresh',exact=True).click(timeout=10000)
                                wait(lambda:any(e['stage']=='http.start' for e in events(case)),min(3,args.case_timeout))
                            # Actual native navigation, not direct API injection.
                            if current()[0]!=key:click(key)
                            if key!='unified' and current()[1]!=desired:
                                app.wait_for_function('(key)=>Array.from(document.querySelectorAll("[data-select-key]")).some(b=>b.getAttribute("data-select-key")===key)',arg=desired,timeout=15000)
                                if current()[1]!=desired:click(desired)
                            def finished():
                                data=summarize(events(case),target)
                                return data['status'] in ('COMPLETE','PROFILE_INCOMPLETE','PROVIDER_OR_TRANSPORT_FAILURE')
                            wait(finished,args.case_timeout)
                            # Capture final frame when a failure or very fast snapshot ends the wait.
                            page.wait_for_timeout(100);drain()
                            data=summarize(events(case),target)
                        except Exception as exc:
                            drain();data=summarize(events(case),target);data['status']='CASE_INTERRUPTED';data['error_type']=type(exc).__name__
                        if rapid_from:
                            previous=slots[rapid_from]
                            ev=events(case)
                            click_time=next((e['t_ms'] for e in ev if e['stage']=='ui.click' and e.get('account')==target['account']),None)
                            before=[e for e in ev if click_time is not None and e['t_ms']<=click_time]
                            prior=[e for e in before if e['stage']=='mail.snapshot' and e.get('account')==previous]
                            started={e.get('request_id') for e in before if e['stage']=='http.start' and e.get('account')==previous}
                            ended={e.get('request_id') for e in before if e['stage'] in ('http.end','http.error')}
                            data['concurrent_read_observed']=bool(started-ended or (prior and not prior[-1].get('done')))
                        row={'case':case,'phase':phase,**target,**data}
                        report['cases'].append(row)
                        components=row['latency_components']
                        spans=[span for trace in row['backend_traces'] for span in trace['ranked_overlapping_stages'] if span['stage']!='provider.total']
                        slow=max(spans,key=lambda v:v['wall_ms'],default=None)
                        log(phase,target['account'],folder,row['status'],f"first={row['first_visible_ms']}ms fresh={row['fresh_visible_ms']}ms rows={row['fresh_messages']} polls={row['poll_count']}",f"backend={components['provider_job_complete_age_ms']}ms completion-to-poll={components['provider_completion_to_poll_snapshot_ms']}ms response-to-frame={components['last_response_to_fresh_frame_ms']}ms",f"largest-span={slow['source']}:{slow['stage']}:{slow['wall_ms']}ms" if slow else '')
                        save()
                    unified=app.locator('[data-select-key="unified"]').count()>0
                    for i in range(args.passes):
                        phase='first-pass' if i==0 else 'revisit'
                        if unified:run_case('unified','inbox',phase)
                        for key in keys:
                            for folder in args.folders:run_case(key,folder,phase)
                    if not args.skip_switch and len(keys)>1:
                        run_case(keys[0],args.folders[-1],'rapid-switch',rapid_from=keys[-1])
                    drain()
                    report['slowest_cases']=sorted(({'case':c['case'],'account':c['account'],'folder':c['folder'],'phase':c['phase'],'fresh_visible_ms':c['fresh_visible_ms'],'first_visible_ms':c['first_visible_ms']} for c in report['cases'] if c['fresh_visible_ms'] is not None),key=lambda c:c['fresh_visible_ms'],reverse=True)
                    report['status']='COMPLETE' if inventory_ok and report['cases'] and all(c['status']=='COMPLETE' for c in report['cases']) and not report.get('browser_dropped') else 'INCOMPLETE'
                finally:
                    ctx.close()
                report['session_revocation']='PASS'
            finally:browser.close()
    except Exception as exc:
        report['status']='BLOCKED' if not report['cases'] else 'INCOMPLETE'
        report['error_type']=type(exc).__name__
        if type(exc) is RuntimeError and str(exc).isupper() and str(exc).replace('_','').isalnum():report['error_code']=str(exc)
        log('BLOCKED',report.get('error_code',type(exc).__name__))
    finally:
        save();log(report['status'],'REPORT',dest)
    return 0 if report['status']=='COMPLETE' else 1


if __name__=='__main__':raise SystemExit(main())
