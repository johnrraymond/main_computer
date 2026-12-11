"""Exact predecessor admission, same-fixture timing and unchanged accuracy gates."""
from pathlib import Path
from statistics import median
from math import isfinite
from reuse import read,digest,require
from speed_evidence import acceptable as accepted_e4, validate_prior as validate_e3
from attention_math import admitted,schedule
from depth_math import METHODS,policy,rounds_for

CONTROL='coarse3'

def validate_prior(path,current,native):
    old=read(path)
    require(old.get('schema')=='nanojev.he05e4.speed_bakeoff.v1' and old.get('status')=='PASS_ACCELERATED_ATTENTION' and old.get('production_modified') is False,'PRIOR_E4_SCOPE')
    for k in ('accepted_plan_sha256','cerium_commit','image','chunk','prefix_repeats'): require(old.get(k)==current.get(k),'PRIOR_E4_MISMATCH:'+k)
    for k in ('plan_sha256','gpu','checkpoint_file_bytes','precision'): require(old['native'].get(k)==native.get(k),'PRIOR_E4_NATIVE_MISMATCH:'+k)
    winner=old['selected_candidate']; require((winner['main_vregs'],winner['bootstrap_vregs'],winner['rounds'],winner['method'])==(2048,2048,6,CONTROL),'PRIOR_CONTROL_DRIFT')
    previous=old['prior_evidence']; parent=Path(previous['report']); require(digest(parent)==previous['report_sha256'],'PRIOR_E3_REPORT_HASH'); require(validate_e3(parent,current,native)==previous,'PRIOR_E3_EVIDENCE_MISMATCH')
    control=[]
    for o in (0,1):
        inp=next(x['input_sha256'] for x in old['native_attention']['rows'] if x['offset']==o)
        for rep in (1,2):
            name=f'packed_2048_2048_6_coarse3_{o}_r{rep}'; rows=[r for r in old['trials'] if r.get('case')==name]; require(len(rows)==1,'PRIOR_CONTROL_CASE:'+name); r=rows[0]; p=path.parent/name/'trial.json'
            require(read(p)==r and accepted_e4(r) and r.get('plan_sha256')==current['accepted_plan_sha256'] and r.get('input_sha256')==inp,'PRIOR_CONTROL_NOT_ACCEPTED:'+name)
            require(r['offset']==o and r['repeat']==rep and r['bootstrap_calls']==13,'PRIOR_CONTROL_TIMING:'+name)
            control.append(dict(case=name,offset=o,repeat=rep,worker_seconds=r['timing']['worker_seconds'],bootstrap_calls=r['bootstrap_calls'],timing=r['timing'],input_sha256=inp,source_trial=str(p),source_trial_sha256=digest(p)))
    return dict(report=str(path),report_sha256=digest(path),prior_qkv_evidence=old['prior_qkv_evidence'],control=control,provenance='historical E4 control, exact source trial equality, same plan and input digests; no ciphertext reuse')

def acceptable(row):
    method=row.get('method')
    if method not in METHODS or not admitted(row) or (row.get('main_vregs'),row.get('bootstrap_vregs'))!=(2048,2048) or row.get('kind')!='packed': return False
    rounds=rounds_for(method); names=schedule('packed',rounds)
    if row.get('rounds')!=rounds or row.get('total_nodes')!=len(names) or row.get('terminal_checks_only') is not True or row.get('peak_gpu_device_used_bytes') is None or row.get('cleanup_warning'): return False
    nodes=row.get('nodes',[]); builds=row.get('compiled_register_profiles',[])
    if [n.get('node') for n in nodes]!=names or [len(n.get('output_levels',[])) for n in nodes]!=[2]+[1]*(len(names)-1): return False
    if row.get('bootstrap_calls',-1)<0 or sum(n.get('bootstrap_calls',-1) for n in nodes)!=row['bootstrap_calls']: return False
    if (row['bootstrap_calls']>0 and not any(b.get('program','').startswith('bootstrap') for b in builds)) or not any(b.get('program')=='main_1gpus' for b in builds) or not all(b.get('vregs')==2048 for b in builds): return False
    if row.get('public_polynomials')!=policy(method) or not 0<=row.get('public_probability_approximation_max_abs',1)<=.001: return False
    if row.get('ingress')!={'stage':'score0','q_ciphertext':True,'k_ciphertext':True,'v_ciphertext':True,'v_identity_output':True,'later_requester_plaintext_allowed':False}: return False
    shared=row.get('shared_probability_refresh',{})
    if shared.get('stage')!=f'square{rounds-1}' or shared.get('minimum_level')!=10 or shared.get('actual_level',0)<10 or shared.get('consumer_count')!=4: return False
    if any(n['bootstrap_calls']!=0 for n in nodes if n['node'].startswith(('score','context'))): return False
    a=row['accuracy']; t=row.get('timing',{}).get('worker_seconds',0)
    return all(a.get(k,{}).get('accepted') is True for k in ('v_identity_slot_checks','probability_slot_checks','context_slot_checks')) and 0<=a.get('worst_token_relative_l2',float('inf'))<=.01 and .999<=a.get('min_token_cosine',-1)<=1.000000000001 and isfinite(t) and t>0

def comparison(row,native,control):
    n=next(x for x in native['rows'] if x['offset']==row['offset']); prev=[r for r in control if r['offset']==row['offset']]; t=row['timing']; w=t['worker_seconds']; base=median(x['worker_seconds'] for x in prev)
    nw=n['eager']['wall_seconds']; ne=n['eager']['cuda_event_seconds']; require(nw>0 and ne>0,'NATIVE_TIMING')
    return dict(native_eager_wall_seconds=nw,native_eager_cuda_event_seconds=ne,native_sdpa_wall_seconds=n['sdpa'].get('wall_seconds'),encrypted_worker_seconds=w,encrypted_worker_percent_of_native_wall=100*w/nw,encrypted_worker_percent_of_native_cuda_event=100*w/ne,encrypted_worker_throughput_percent_of_native_wall=100*nw/w,encrypted_cold_host_percent_of_native_wall=100*row['host_trial_seconds']/nw,encrypted_staged_load_and_worker_percent_of_native_wall=100*(w+t['worker_load_seconds'])/nw,historical_coarse3_worker_seconds=base,worker_reduction_percent=100*(1-w/base),bootstrap_reduction_percent=100*(1-row['bootstrap_calls']/13),context_bootstraps=sum(x['bootstrap_calls'] for x in row['nodes'] if x['node'].startswith('context')),note='Same fixture scope; historical Coarse3, fresh native timing; cold compile/load/worker kept separate.')

def gain(rows,control):
    if not rows or any(not acceptable(r) or r['bootstrap_calls']>=13 for r in rows): return False
    for offset in (0,1):
        a=[r['timing']['worker_seconds'] for r in rows if r['offset']==offset]; b=[r['worker_seconds'] for r in control if r['offset']==offset]
        if not a or not b or median(a)>.9*median(b): return False
    return True
