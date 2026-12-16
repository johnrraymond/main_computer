"""Contemporaneous primitive profile with reversed order, optional kernel trace."""
import argparse,statistics,math,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from runner import root_for,qualify,trial,arguments,limits,save,load,require,REPORTS
import hashlib
CASES=('no_boot','raw_boot','scaled_refresh','square0')

def accepted(r):
    try:return (r['status']=='PASS_NODE' and r['container_exit']==0 and not r.get('cleanup_warning') and r['completed_nodes']==r['total_nodes']==1 and r['intermediate_decryptions']==0 and r['bootstrap_calls']==int(r['kind']!='no_boot') and r['accuracy']['accepted'] is True and all(math.isfinite(r['runtime_call_seconds'][k]) and r['runtime_call_seconds'][k]>=0 for k in ('program_construct','make_program','input_copy_call','program_run_call','output_collection_call')))
    except (KeyError,TypeError):return False

def summary(rows):
    out={}
    for k in CASES:
        group=[r for r in rows if r.get('kind')==k and accepted(r)]
        if len(group)!=2:raise ValueError('PROFILE_COVERAGE:'+k)
        med=lambda key:statistics.median(r['runtime_call_seconds'][key] for r in group)
        out[k]=dict(cases=[r['case'] for r in group],run_call_median_seconds=med('program_run_call'),run_call_samples=[r['runtime_call_seconds']['program_run_call'] for r in group],load_seconds=med('program_construct')+med('make_program'),input_copy_seconds=med('input_copy_call'),output_collection_seconds=med('output_collection_call'),worker_seconds=statistics.median(r['timing']['worker_seconds'] for r in group))
    return out

def main():
    p=argparse.ArgumentParser(description=__doc__);arguments(p);p.add_argument('--kernel-trace',action='store_true');p.add_argument('--schedule-report');a=p.parse_args();root=root_for('NJHE07A');r=dict(schema='nanojev.he07a.bootstrap_profile.v1',status='RUNNING',scope='same-parameter isolated primitive wall timings and optional CUDA kernel trace; not full SC26A inference',trials=[],trace_trials=[],production_modified=False,security_audit='NOT_PERFORMED')
    def persist():save(root/'report.json',r)
    persist()
    try:
        limits(a)
        candidates=[Path(a.schedule_report)] if a.schedule_report else sorted((REPORTS/'NJHE05E11C1').glob('resume-*/report.json'),reverse=True)
        selected=None
        for path in candidates:
            history=load(path)
            if history.get('status')=='PASS_GLOBAL_REFRESH_SCHEDULE' and history.get('selected_candidate',{}).get('method')=='global_1' and history.get('confirmed_max_bootstraps')==10:
                selected=history['symbolic_search']['candidates']['global_1'];r['historical_schedule']=dict(path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),schedule_sha256=selected['sha256']);break
        require(selected is not None,'QUALIFIED_GLOBAL_1_REPORT_REQUIRED')
        square=next(x for x in selected['stages'] if x['node']=='square0');r['square_stage']=square
        qp,q=qualify(a,root);r.update(qualification=str(qp),cerium_commit=q['source_commit'],image=q['image']);persist()
        for rep,order in enumerate((CASES,CASES[::-1]),1):
            for k in order:
                data=trial(a,q,root,'NJHE07A',f'{k}-r{rep}','/profile/profile_probe.py',['--kind',k]);r['trials'].append(data);persist()
                if not accepted(data) or (k=='square0' and data.get('schedule_stage')!=square):r['status']='FRONTIER_BOOTSTRAP_PROFILE';return 1
        r['summary']=summary(r['trials']);r['status']='PASS_BOOTSTRAP_BOUNDARY_PROFILE';persist()
        if a.kernel_trace:
            for k in ('raw_boot','scaled_refresh','square0'):
                data=trial(a,q,root,'NJHE07A',k+'-trace','/profile/profile_probe.py',['--kind',k],kernel_trace=True);r['trace_trials'].append(data);persist()
            r['kernel_trace_status']='PASS' if all(accepted(x) and x.get('kernel_trace_status')=='AVAILABLE_IN_RUN_LOG' for x in r['trace_trials']) else 'UNAVAILABLE_OR_FAILED'
        else:r['kernel_trace_status']='NOT_REQUESTED'
        return 0
    except Exception as exc:r.update(status='BLOCKED_BOOTSTRAP_PROFILE',error=repr(exc));return 1
    finally:persist();print('NJHE07A REPORT',root/'report.json',r['status'],flush=True)

if __name__=='__main__':raise SystemExit(main())
