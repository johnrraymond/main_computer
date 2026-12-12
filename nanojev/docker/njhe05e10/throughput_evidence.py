"""E10 evidence: E9 gates with explicit bootstrap register profile, same control circuit."""
import hashlib, math
from pathlib import Path
from statistics import median
from math import isfinite
from fusion import names_for
from speed_math import policy
from canonical_contract import GROUP
from fusion_evidence import require, request_sequence, validate_e8

PROFILES=(2048,1536,3072,1024,4096)
EXPECTED_E9 = {'fusion.py': '776fd960d427159e3250e0d47a580e3fa79a66c6126ac48d11118145ae0445a4', 'fusion_evidence.py': 'dd05df5551b51bee42bba0ac99ee27235de3e6124228587602755b323584d725', 'fusion_probe.py': '251bf91886404f376a6d938dea3c9212ab21c4e42c0b0de8141c8571233ab526', 'host.py': '9ec47d66de8a58014a0cbba2582083058319b34ac7c4c7bb8a7f02feafa624a2'}

def verify_e9(root):
    for n,h in EXPECTED_E9.items():
        require(hashlib.sha256((Path(root)/n).read_text(encoding='utf-8').encode()).hexdigest()==h,'E9_SOURCE_DRIFT:'+n)

def stage_metrics(r):
    rows=[]
    for n in r['nodes']:
        t=n['timing']; b=n['bootstrap_calls']; w=t['worker_seconds']; l=t['worker_load_seconds']
        require(isfinite(w) and w>=0 and isfinite(l) and l>=0 and isinstance(b,int) and b>=0,'STAGE_TIMING')
        rows.append(dict(node=n['node'],bootstraps=b,worker_seconds=w,load_seconds=l))
    boots=sum(x['bootstraps'] for x in rows); require(boots==13,'BOOTSTRAP_COUNT')
    heavy=sum(x['worker_seconds'] for x in rows if x['bootstraps'])
    return dict(nodes=rows,bootstrap_bearing_worker_seconds=heavy,bootstrap_bearing_load_seconds=sum(x['load_seconds'] for x in rows if x['bootstraps']),nonbootstrap_worker_seconds=sum(x['worker_seconds'] for x in rows if not x['bootstraps']),stage_seconds_per_bootstrap=heavy/boots,note='Includes other arithmetic and ciphertext transfers, not isolated bootstrap kernel timing.')

def positive(x): return isinstance(x,(int,float)) and not isinstance(x,bool) and isfinite(x) and x>0

def accepted_request(r,variant,cold,profile=2048):
    names=names_for(variant); n=len(names); distinct=n-3; a=r.get('accuracy',{}); c=r.get('cache',{}); res=r.get('residency',{}); nodes=r.get('nodes',[]); builds=r.get('compiled_register_profiles',[]); sh=r.get('shared_probability_refresh',{}); canon=r.get('canonical',{}); ce=canon.get('events',[]); ev=res.get('events',[]); batch=r.get('batch'); per=a.get('per_request',[])
    if not (r.get('status')=='PASS_NODE' and r.get('container_exit')==0 and r.get('fusion_variant')==variant and r.get('total_nodes')==r.get('completed_nodes')==n and r.get('intermediate_decryptions')==0 and r.get('terminal_checks_only') is True and r.get('kind')=='packed' and r.get('method')=='coarse3' and r.get('rounds')==6 and r.get('public_polynomials')==policy('coarse3') and 0<=r.get('public_probability_approximation_max_abs',float('inf'))<=.001): return False
    if [x.get('node') for x in nodes]!=names or [len(x.get('output_levels',[])) for x in nodes]!=[2]+[1]*(n-1): return False
    if any(not all(isinstance(l,int) and l>=3 for l in x['output_levels']) for x in nodes): return False
    boots=r.get('bootstrap_calls',0)
    if not (0<boots<=13 and sum(x.get('bootstrap_calls',-100) for x in nodes)==boots and (variant!='control' or boots==13)): return False
    if not ((r.get('main_vregs'),r.get('bootstrap_vregs'))==(2048,profile) and builds and all(x.get('vregs')==(profile if x.get('program','').startswith('bootstrap') else 2048) for x in builds) and any(x.get('program','').startswith('bootstrap') for x in builds) and any(x.get('program')=='main_1gpus' for x in builds)): return False
    if r.get('ingress')!=dict(stage='score0',q_ciphertext=True,k_ciphertext=True,v_ciphertext=True,v_identity_output=True,later_requester_plaintext_allowed=False): return False
    if sh.get('stage')!='square5' or sh.get('minimum_level')!=10 or sh.get('actual_level',0)<10 or sh.get('consumer_count')!=4 or sh['actual_level']!=next(x['output_levels'][0] for x in nodes if x['node']=='square5'): return False
    if batch not in (1,2) or r.get('packing',{}).get('independent_requests')!=batch or r.get('packing',{}).get('replicated_tokens')!=(batch==1) or len(per)!=batch or len(r.get('offsets',[]))!=batch or len(r.get('input_sha256s',[]))!=batch: return False
    if not a.get('accepted') or not all(a.get(k,{}).get('accepted') is True for k in ('v_identity_slot_checks','probability_slot_checks','context_slot_checks')): return False
    if not all(0<=x.get('worst_token_relative_l2',float('inf'))<=.01 and .999<=x.get('min_token_cosine',-1)<=1.000000000001 for x in [a]+per): return False
    if not (c.get('mode')==('cold' if cold else 'warm') and c.get('compile_hits')==(3 if cold else n) and c.get('compile_misses')==(distinct if cold else 0) and c.get('encoding_hits')==(3 if cold else n) and (cold or c.get('bootstrap_hit') is True) and canon.get('cache_entries')==distinct): return False
    if [x.get('node') for x in ce]!=list(GROUP) or any(x.get('cache_key')!='square0' for x in ce) or [x.get('compiled') for x in ce]!=([True,False,False,False] if cold else [False]*4): return False
    ids={(x.get('signature'),x.get('artifact')) for x in ce}
    if len(ids)!=1 or not all(next(iter(ids))): return False
    if [x.get('node') for x in ev]!=names or res.get('variant')!=('cold' if cold else 'resident') or res.get('hits')!=(0 if cold else 3) or res.get('loads')!=(n if cold else distinct): return False
    for e in ev:
        name=e['node']; action='reuse' if not cold and name in GROUP[1:] else 'load'
        if e.get('action')!=action or (action=='reuse' and e.get('loaded_from')!='square0'): return False
        if name in GROUP and (e.get('signature'),e.get('artifact')) not in ids: return False
    return all(positive(x) for x in (r.get('peak_gpu_device_used_bytes'),r.get('trial_wall_seconds'),r.get('timing',{}).get('worker_seconds'),r.get('timing',{}).get('worker_load_seconds'))) and bool(r.get('request_ciphertext_sha256'))

def session_rows(session,native,plan,identity,variant,batch_mode=False,profile=2048):
    require(session.get('status')=='PASS_WARM_SESSION' and session.get('container_exit')==0 and not session.get('cleanup_warning') and session.get('source_identity')==identity and session.get('plan_sha256')==plan and session.get('variant')==variant and session.get('batch_mode')==batch_mode and session.get('bootstrap_vregs')==profile,'SESSION_NOT_ACCEPTED')
    rows=session['trials']; require([tuple(x.get('offsets',[])) for x in rows]==request_sequence(batch_mode),'REQUEST_SET')
    require(len({r.get('request_ciphertext_sha256') for r in rows})==len(rows),'REQUEST_CIPHERTEXT_REUSED')
    require(len({r['canonical']['events'][0]['artifact'] for r in rows})==1 and len({r['canonical']['events'][0]['signature'] for r in rows})==1 and len({r['cache']['bootstrap_manifest_sha256'] for r in rows})==1,'CONTEXT_ARTIFACT_DRIFT')
    native={r['offset']:r for r in native['rows']}; out=[]
    for i,r in enumerate(rows):
        require(accepted_request(r,variant,i==0,profile) and r['plan_sha256']==plan and r['input_sha256s']==[native[o]['input_sha256'] for o in r['offsets']],'REQUEST_NOT_ACCEPTED:'+r['case'])
        t=r['timing']; wall=r['trial_wall_seconds']; nw=sum(native[o]['eager']['wall_seconds'] for o in r['offsets']); require(positive(nw),'NATIVE_TIME')
        stage_profile=stage_metrics(r); out.append(dict(bootstrap_vregs=profile,stage_profile=stage_profile,case=r['case'],offsets=r['offsets'],batch=r['batch'],cold=i==0,wall_seconds=wall,worker_seconds=t['worker_seconds'],load_seconds=t['worker_load_seconds'],other_seconds=wall-t['worker_seconds']-t['worker_load_seconds'],native_serial_wall_seconds=nw,wall_percent_of_native=100*wall/nw,worker_percent_of_native=100*t['worker_seconds']/nw,requests_per_second=r['batch']/wall,loads=r['residency']['loads'],bootstraps=r['bootstrap_calls'],peak_gpu_bytes=r['peak_gpu_device_used_bytes'],worst_token_relative_l2=r['accuracy']['worst_token_relative_l2']))
    return out


def batch_result(rows,native_batch):
    singles=[r for r in rows if not r['cold'] and r['batch']==1]
    doubles=[r for r in rows if not r['cold'] and r['batch']==2]
    require(len(singles)==len(doubles)==2 and {tuple(r['offsets']) for r in singles}=={(0,),(1,)} and {tuple(r['offsets']) for r in doubles}=={(0,1),(1,0)},'BATCH_SET')
    serial=sum(r['wall_seconds'] for r in singles); sw=sum(r['worker_seconds'] for r in singles)
    times=[r['wall_seconds'] for r in doubles]; med=median(times)
    native={tuple(x['offsets']):x for x in native_batch['rows']}
    for r in doubles:
        n=native[tuple(r['offsets'])]['eager']['wall_seconds']; require(positive(n),'NATIVE_BATCH_TIME')
        r.update(native_batch_wall_seconds=n,batch_wall_percent_of_native=100*r['wall_seconds']/n,batch_worker_percent_of_native=100*r['worker_seconds']/n,throughput_percent_of_native=100*n/r['wall_seconds'])
    return dict(status='PASS_TWO_REQUEST_PACKING' if all(t<serial for t in times) else 'FRONTIER_BATCH_THROUGHPUT',maximum_confirmed_batch=2,physical_layout_limit=2,single_serial_wall_seconds=serial,single_serial_worker_seconds=sw,batch_wall_seconds=times,batch_worker_seconds=[r['worker_seconds'] for r in doubles],throughput_speedup=serial/med,worker_throughput_speedup=sw/median(r['worker_seconds'] for r in doubles),requests_per_second=2/med,amortized_seconds_per_request=med/2,rows=rows,note='Batch latency is not single-request latency; two same-key requests, not independent cryptographic principals.')

def profile_comparison(control,candidate):
    # Compare like batch and order, using medians for repeats. Require improvement on both batch orders (or both single fixtures), no wall regression.
    a=[r for r in control if not r['cold']]; b=[r for r in candidate if not r['cold']]
    keys={tuple(r['offsets']) for r in a}; require(keys and keys=={tuple(r['offsets']) for r in b},'PROFILE_MATCH')
    pairs=[]
    for k in sorted(keys):
        aa=[r for r in a if tuple(r['offsets'])==k]; bb=[r for r in b if tuple(r['offsets'])==k]; require(len(aa)==len(bb),'PROFILE_REPEAT_SET')
        x=median(r['stage_profile']['bootstrap_bearing_worker_seconds'] for r in aa); y=median(r['stage_profile']['bootstrap_bearing_worker_seconds'] for r in bb)
        w=median(r['wall_seconds'] for r in aa); z=median(r['wall_seconds'] for r in bb)
        require(positive(x) and positive(y) and positive(w) and positive(z),'PROFILE_TIMING')
        pairs.append(dict(offsets=list(k),control_bootstrap_bearing_seconds=x,candidate_bootstrap_bearing_seconds=y,bootstrap_bearing_reduction_percent=100*(1-y/x),control_wall_seconds=w,candidate_wall_seconds=z,wall_reduction_percent=100*(1-z/w),accepted=all(r['stage_profile']['bootstrap_bearing_worker_seconds']<=.9*x and r['wall_seconds']<=w for r in bb)))
    return dict(status='PASS_BOOTSTRAP_PROFILE_SPEED' if all(x['accepted'] for x in pairs) else 'FRONTIER_BOOTSTRAP_PROFILE_SPEED',pairs=pairs,control_median_worker_seconds=median(r['worker_seconds'] for r in a),candidate_median_worker_seconds=median(r['worker_seconds'] for r in b),candidate_median_wall_seconds=median(r['wall_seconds'] for r in b),note='Fresh contexts per profile; bootstrap-bearing stage cost, not pure kernel cost. Timing variability can affect comparisons.')
