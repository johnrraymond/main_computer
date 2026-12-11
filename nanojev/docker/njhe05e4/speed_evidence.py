"""Prior evidence and speed acceptance. Never reuse an old ciphertext."""
from pathlib import Path
from statistics import median
from math import isfinite
from reuse import read, digest, require
from recovery import accepted as accepted_e3, validate_prior as validate_e2
from speed_math import METHODS, policy

CONTROL='newton'

def validate_prior(path,current,native):
    old=read(path)
    require(old.get('schema')=='nanojev.he05e3.attention_ingress_recovery.v1' and old.get('status')=='PASS_ISOLATED_PACKED_ATTENTION' and old.get('production_modified') is False,'PRIOR_E3_SCOPE')
    for k in ('accepted_plan_sha256','cerium_commit','image','chunk','prefix_repeats'): require(old.get(k)==current.get(k),'PRIOR_E3_MISMATCH:'+k)
    for k in ('plan_sha256','gpu','checkpoint_file_bytes','precision'): require(old['native'].get(k)==native.get(k),'PRIOR_E3_NATIVE_MISMATCH:'+k)
    winner=old['selected_candidate']; require((winner['main_vregs'],winner['bootstrap_vregs'],winner['rounds'],winner['method'])==(2048,2048,6,CONTROL),'PRIOR_CONTROL_DRIFT')
    previous=old['prior_evidence']; parent=Path(previous['report']); require(digest(parent)==previous['report_sha256'],'PRIOR_E2_REPORT_HASH'); require(validate_e2(parent,current,native)==previous,'PRIOR_E2_EVIDENCE_MISMATCH')
    control=[]
    for o in (0,1):
        for rep in (1,2):
            name=f'packed_2048_2048_6_newton_{o}_r{rep}'; rows=[r for r in old['trials'] if r.get('case')==name]; require(len(rows)==1,'PRIOR_CONTROL_CASE:'+name); r=rows[0]; p=path.parent/name/'trial.json'
            require(read(p)==r and accepted_e3(r) and r.get('plan_sha256')==current['accepted_plan_sha256'],'PRIOR_CONTROL_NOT_ACCEPTED:'+name)
            require(r['offset']==o and r['repeat']==rep and r['bootstrap_calls']==34 and isfinite(r['timing']['worker_seconds']) and r['timing']['worker_seconds']>0,'PRIOR_CONTROL_TIMING:'+name)
            control.append(dict(case=name,offset=o,repeat=rep,worker_seconds=r['timing']['worker_seconds'],bootstrap_calls=r['bootstrap_calls'],timing=r['timing'],source_trial=str(p),source_trial_sha256=digest(p)))
    return dict(report=str(path),report_sha256=digest(path),prior_qkv_evidence=old['prior_qkv_evidence'],control=control,provenance='historical same-plan, image, fixtures and device; no prior ciphertext reuse; historical fixture content hashes unavailable')

def acceptable(row):
    method=row.get('method'); shared=row.get('shared_probability_refresh',{})
    if method not in METHODS or (row.get('main_vregs'),row.get('bootstrap_vregs'))!=(2048,2048): return False
    # Reuse the complete E3 admission logic, with the new method name translated only for its enum check.
    if not accepted_e3(dict(row,method=CONTROL)): return False
    if row.get('public_polynomials')!=policy(method) or row.get('public_probability_approximation_max_abs',1)>.001: return False
    if shared.get('stage')!='square5' or shared.get('minimum_level')!=10 or shared.get('actual_level',0)<10 or shared.get('consumer_count')!=4: return False
    t=row.get('timing',{}).get('worker_seconds',0)
    return isfinite(t) and t>0

def comparison(row,native,control):
    n=next(x for x in native['rows'] if x['offset']==row['offset']); prev=[r for r in control if r['offset']==row['offset']]; t=row['timing']; w=t['worker_seconds']; base=median(x['worker_seconds'] for x in prev)
    native_wall=n['eager']['wall_seconds']; native_event=n['eager']['cuda_event_seconds']; assert native_wall>0 and native_event>0
    return dict(native_eager_wall_seconds=native_wall,native_eager_cuda_event_seconds=native_event,native_sdpa_wall_seconds=n['sdpa'].get('wall_seconds'),encrypted_worker_seconds=w,encrypted_worker_percent_of_native_wall=100*w/native_wall,encrypted_worker_percent_of_native_cuda_event=100*w/native_event,encrypted_worker_throughput_percent_of_native_wall=100*native_wall/w,encrypted_cold_host_percent_of_native_wall=100*row['host_trial_seconds']/native_wall,encrypted_staged_load_and_worker_percent_of_native_wall=100*(w+t['worker_load_seconds'])/native_wall,historical_newton_worker_seconds=base,worker_reduction_percent=100*(1-w/base),bootstrap_reduction_percent=100*(1-row['bootstrap_calls']/34),context_bootstraps=sum(x['bootstrap_calls'] for x in row['nodes'] if x['node'].startswith('context') and x['node']!='context_sum'),note='Matching attention scope, inputs resident for native; cold, staged load and worker separated. Historical Newton timing measured in prior run.')

def gain(rows,control):
    """Require >=10% median reduction on each fixture and fewer bootstraps."""
    if not rows or any(not acceptable(r) or r['bootstrap_calls']>=34 for r in rows): return False
    for offset in (0,1):
        a=[r['timing']['worker_seconds'] for r in rows if r['offset']==offset]; b=[r['worker_seconds'] for r in control if r['offset']==offset]
        if not a or not b or median(a)>.9*median(b): return False
    return True
