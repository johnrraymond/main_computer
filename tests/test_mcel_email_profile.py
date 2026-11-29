import json
import time
from pathlib import Path
from main_computer import mcel_email_profile as prof, mcel_email_read_jobs as jobs, gofer_service as g
from main_computer.mcel_email_application import render_email_page
from tools.mcel_email_profile import summarize, interval_union
from test_mcel_email_native import page, browser, wait_view


def test_trace_opt_in_scope_and_redaction(tmp_path,monkeypatch):
    @prof.timed('gofer.test_span')
    def provider(root,request,**kw):
        return {'messages':[{'id':'secret-message','account':'secret-account','subject':'private subject'}], 'available':1,'total':1,'offset':0,'page_size':20,'truncated':False}
    monkeypatch.setattr(g,'operation',provider)
    payload={'action':'read-start','request':{'action':'list','account':'secret-account','folder':'inbox','query':'private query','offset':0},'profile':True}
    initial=jobs.operation(tmp_path,payload,owner='private-owner')
    for i in range(100):
        result=jobs.operation(tmp_path,{'action':'read-poll','job':initial['job'],'profile':True},owner='private-owner')
        if result['done']:break
        time.sleep(.01)
    assert result['done']
    trace=result['profile'];assert trace['trace_id']!=initial['job']
    assert trace['complete_age_ms']<=trace['snapshot_age_ms']
    assert {e['stage'] for e in trace['events']} >= {'provider.total','gofer.test_span','worker.dispatch'}
    assert all(e['start_ms']<=e['end_ms'] for e in trace['events'])
    for secret in ['secret-account','secret-message','private-owner','private subject','private query',initial['job']]:assert secret not in json.dumps(trace)
    assert 'profile' not in jobs.operation(tmp_path,{'action':'read-poll','job':initial['job']},owner='private-owner')
    import pytest
    with pytest.raises(g.GoferError):jobs.operation(tmp_path,{'action':'read-poll','job':initial['job'],'profile':True},owner='another-owner')


def test_nested_parallel_timings_and_missing_projection():
    assert interval_union([(1,10),(2,5),(4,11),(20,22)])==12
    target={'account':'gofer-1','folder':'inbox'}
    events=[{'stage':'case.start','t_ms':0,**target}, {'stage':'mail.cache','t_ms':10,'rows':2,**target},
            {'stage':'ui.frame','t_ms':20,'rows':2,'dom_rows':2,'visible':True,'view':'mail',**target},
            {'stage':'mail.snapshot','t_ms':80,'done':True,'has_result':True,'errors':0,'rows':3,'trace_id':'diagnostic',**target},
            {'stage':'http.end','t_ms':79,'profile':{'trace_id':'diagnostic','snapshot_age_ms':75,'complete_age_ms':30,'events':[{'source':'gofer-1','stage':'gofer.http','start_ms':1,'end_ms':5},{'source':'gofer-1','stage':'gofer.http','start_ms':2,'end_ms':7}]}},
            {'stage':'ui.frame','t_ms':100,'rows':3,'dom_rows':3,'visible':True,'view':'mail',**target}]
    summary=summarize(events,target)
    assert summary['status']=='COMPLETE' and summary['cache_hit'] and summary['first_visible_ms']==20 and summary['fresh_visible_ms']==100
    assert summary['backend_traces'][0]['completion_to_server_snapshot_ms']==45
    assert summary['backend_traces'][0]['ranked_overlapping_stages'][0]['wall_ms']==6
    assert summarize(events[:-1],target)['status']=='RESULT_NOT_VISIBLY_PROJECTED'
    assert summarize([e for e in events if e['stage']!='http.end'],target)['status']=='PROFILE_INCOMPLETE'


def test_native_profile_records_real_visible_projection(page):
    page.evaluate('''()=>{window.__mcEmailProfileEnabled=true;window.__mcEmailProfileCase=1;
      window.testMail.senders={alpha:{email:'private@example.test',default_identity:''},beta:{email:'second@example.test',default_identity:''}};
      const old=window.fetch;window.fetch=async(...args)=>{const q=JSON.parse(args[1].body);if(!q.profile)throw Error('expected profile opt-in');
       const r=await old(...args), v=await r.json();return {ok:r.ok,status:200,json:async()=>({...v,profile:{trace_id:q.request?.action==='status'?'inventory':'diagnostic',complete_age_ms:1,snapshot_age_ms:2,events:[],dropped:0}})};};}''')
    page.set_content(render_email_page());wait_view(page,'mail')
    page.evaluate('''()=>{window.__mcEmailProfile.drain();window.__mcEmailProfileCase=2;window.__mcEmailProfile.emit('case.start',{account:window.__mcEmailProfile.slot('alpha'),folder:'inbox'});}''')
    page.locator('[data-select-key="account:alpha"]').click()
    page.wait_for_function('''()=>window.__mcelEmail.app.readState('state:mail-view')==='mail'&&window.__mcelEmail.app.readState('state:selected-account')==='account:alpha'&&window.__mcelEmail.app.readState('state:messages')?.length===1''')
    page.wait_for_timeout(200)
    events=page.evaluate('window.__mcEmailProfile.drain().events');target={'account':page.evaluate("window.__mcEmailProfile.slot('alpha')"),'folder':'inbox'}
    case=[e for e in events if e['case']==2]
    out=summarize(case,target)
    assert out['status']=='COMPLETE', (out,case)
    assert out['fresh_messages']==1 and out['first_visible_ms'] is not None
    assert 'private@example.test' not in json.dumps(events) and 'Weekly report' not in json.dumps(events) and 'fixture' not in json.dumps(events)
