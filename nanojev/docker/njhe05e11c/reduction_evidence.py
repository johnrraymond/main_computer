"""Admission for independently traced single-request cold circuits."""
from statistics import median
from math import isfinite
from attention_math import schedule,admitted
from speed_math import policy
from reduction_math import METHODS,RAW_METHODS,raw_policy
from level_ledger import reconcile

def acceptable(r):
    try:
        if not admitted(r) or r['method'] not in METHODS or r.get('cleanup_warning') or r.get('terminal_checks_only') is not True or (r['main_vregs'],r['bootstrap_vregs'],r['rounds'],r['kind'])!=(2048,2048,6,'packed'): return False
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
        return r['method']!='control' or r['bootstrap_calls']==13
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
