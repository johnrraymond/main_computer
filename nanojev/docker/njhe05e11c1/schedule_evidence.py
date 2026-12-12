"""Admission for a globally planned, independently traced cold circuit."""
from statistics import median
from math import isfinite
from attention_math import schedule,admitted
from speed_math import policy
from reduction_math import METHODS,RAW_METHODS,raw_policy
from level_ledger import reconcile
from planner import compare_trace,schedule_id,build,control_path,simulate,STAGES
from reduction_evidence import acceptable as legacy_acceptable
import json,hashlib
from pathlib import Path

def acceptable(r):
    try:
        if not admitted(r) or not r['method'].startswith('global_') or r.get('cleanup_warning') or r.get('terminal_checks_only') is not True or (r['main_vregs'],r['bootstrap_vregs'],r['rounds'],r['kind'])!=(2048,2048,6,'packed'): return False
        nodes=r['nodes']; names=schedule('packed',6)
        if [n['node'] for n in nodes]!=names or len(nodes)!=18 or [len(n['output_levels']) for n in nodes]!=[2]+[1]*17 or any(l<3 for n in nodes for l in n['output_levels']): return False
        if r['bootstrap_calls']<0 or any(n['bootstrap_calls'] for n in nodes if n['node'].startswith(('score','context')) or n['node']=='pack_scores'): return False
        if r['public_polynomials']!=policy('coarse3') or r['raw_policy']!=(raw_policy() if r['method'] in RAW_METHODS else None) or not 0<=r['public_probability_approximation_max_abs']<=.001: return False
        if r['ingress']!=dict(stage='score0',q_ciphertext=True,k_ciphertext=True,v_ciphertext=True,v_identity_output=True,later_requester_plaintext_allowed=False): return False
        sh=r['shared_probability_refresh']; a=r['accuracy']; builds=r['compiled_register_profiles']
        if sh['stage']!='square5' or sh['minimum_level']!=10 or sh['actual_level']<10 or sh['consumer_count']!=4 or sh['actual_level']!=next(n['output_levels'][0] for n in nodes if n['node']=='square5'): return False
        if not builds or not all(b['vregs']==2048 for b in builds) or (r['bootstrap_calls']>0 and not any(b['program'].startswith('bootstrap') for b in builds)): return False
        if not all(a[k]['accepted'] is True for k in ('v_identity_slot_checks','probability_slot_checks','context_slot_checks')) or not (0<=a['worst_token_relative_l2']<=.01 and .999<=a['min_token_cosine']<=1.000000000001): return False
        if not all(isfinite(r['timing'][k]) and r['timing'][k]>0 for k in ('worker_seconds','worker_load_seconds')) or not r['peak_gpu_device_used_bytes']: return False
        if r['ledger_summary']!=reconcile(r): return False
        p=r['global_schedule']; return (p['sha256']==schedule_id(p['stages']) and p['predicted_bootstraps']==r['bootstrap_calls']<13 and compare_trace(p['stages'],r) and r['schedule_checked_stages']==list(STAGES))
    except (KeyError,TypeError,ValueError,StopIteration,IndexError): return False

def comparison(row,native):
    n=next(x for x in native['rows'] if x['offset']==row['offset']); w=row['timing']['worker_seconds']; nw=n['eager']['wall_seconds']
    if not isfinite(nw) or nw<=0: raise ValueError('NATIVE_TIMING')
    return dict(native_wall_seconds=nw,worker_seconds=w,worker_percent_of_native=100*w/nw,worker_throughput_percent_of_native=100*nw/w,bootstraps=row['bootstrap_calls'],cold_host_seconds=row['host_trial_seconds'],note='Cold standalone probe: no warm or resident latency claim.')

def gain(rows,controls):
    if not rows or any(not acceptable(r) or r['bootstrap_calls']>=13 for r in rows): return False
    for o in (0,1):
        a=[r['timing']['worker_seconds'] for r in rows if r['offset']==o]; b=[r['timing']['worker_seconds'] for r in controls if r['offset']==o]
        if not a or not b or any(x>.9*median(b) for x in a): return False
    return True


def calibrate(report):
    if report.get('schema')!='nanojev.he05e11c.bootstrap_reduction.v1' or report.get('status')!='FRONTIER_BOOTSTRAP_REDUCTION': raise ValueError('E11C_REPORT_REQUIRED')
    controls=[r for r in report['trials'] if r.get('method')=='control']
    if len(controls)!=4 or {(r['offset'],r['repeat']) for r in controls}!={(0,1),(0,2),(1,1),(1,2)}: raise ValueError('E11C_CONTROL_COVERAGE')
    if any(not legacy_acceptable(r) or not compare_trace(control_path(),r) for r in controls): raise ValueError('CONTROL_MODEL_MISMATCH')
    # Validate the abstract transfer model beyond the control, against the
    # real executed fused and early-refresh alternatives (including accuracy
    # failures, which are evidence about metadata, not qualified arithmetic).
    checked=[]
    for r in report['trials']:
        method=r.get('method')
        if method not in ('fused_affine','fused_pack','fused_pack_early'): continue
        l=6 if method.startswith('fused_pack') else 5; path=[]
        for n in STAGES:
            row=simulate(n,l,{'fused':n!='exp_mask','sites':['entry'] if method=='fused_pack_early' and n=='exp_mask' else []}); l=row['output_level']; path.append(row)
        if r['ledger_summary']!=reconcile(r) or not compare_trace(path,r): raise ValueError('ALTERNATIVE_MODEL_MISMATCH:'+r['case'])
        checked.append(r['case'])
    if len(checked)!=6: raise ValueError('ALTERNATIVE_MODEL_COVERAGE')
    return controls,checked

def admit_history(path,current):
    path=Path(path); report=json.loads(path.read_text(encoding='utf-8-sig'))
    controls,checked=calibrate(report)
    for k in ('source_identity','accepted_plan_sha256','cerium_commit','image'):
        if report[k]!=current[k]: raise ValueError('HISTORY_IDENTITY:'+k)
    for k in ('gpu','checkpoint_file_bytes','precision'):
        if report['native'][k]!=current['native'][k]: raise ValueError('HISTORY_NATIVE_IDENTITY:'+k)
    native={x['offset']:x['input_sha256'] for x in current['native_attention']['rows']}
    for r in controls:
        if r['plan_sha256']!=current['accepted_plan_sha256'] or r['source_identity']!=current['source_identity'] or native[r['offset']]!=r['input_sha256']: raise ValueError('HISTORY_INPUT_DRIFT')
        f=path.parent/r['case']/'trial.json'
        if json.loads(f.read_text(encoding='utf-8-sig'))!=r: raise ValueError('HISTORY_TRIAL_MISMATCH:'+r['case'])
    return controls,dict(path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest(),control_cases=[r['case'] for r in controls],alternative_model_cases=checked)
