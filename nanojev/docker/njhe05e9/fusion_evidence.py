"""Exact E8 evidence admission and live fusion/batch gates."""
import hashlib,json
from pathlib import Path
from statistics import median
from math import isfinite
from fusion import names_for
from speed_math import policy
from canonical_contract import GROUP

EXPECTED_E8 = {'canonical_backend.py': '572a1bbd0f138b2ec54400c46312534370a187fe2a3056b14cfce403f7c83733', 'canonical_contract.py': '1e8d5255a7c5703b1389502ebe067ffc593718a69d1ba6987cfcd17b329173f7', 'canonical_evidence.py': '0b63136222da40fa39ce782ab7601c78f44c7efe58217ae9f42bd3e9f424a01a', 'canonical_probe.py': 'b23f166987e0ce741dda3407616e161cf00f4b293ca2040ad5f826013da94b8a'}

def require(ok,why):
    if not ok: raise RuntimeError(why)

def verify_e8(root):
    for n,h in EXPECTED_E8.items():
        require(hashlib.sha256((Path(root)/n).read_text(encoding='utf-8').encode()).hexdigest()==h,'E8_SOURCE_DRIFT:'+n)

def request_sequence(batch_mode=False):
    return [(0,),(0,),(1,),(0,1),(1,0)] if batch_mode else [(0,),(0,),(1,),(1,),(0,)]

def validate_e8(path,current):
    from canonical_evidence import evaluate
    path=Path(path); old=json.loads(path.read_text(encoding='utf-8'))
    require(old.get('schema')=='nanojev.he05e8.canonical_bakeoff.v1' and old.get('status')=='PASS_CANONICAL_SQUARE_REUSE' and old.get('production_modified') is False,'E8_STATUS')
    for k in ('accepted_plan_sha256','image','cerium_commit','source_identity','chunk','prefix_repeats'):
        require(old.get(k)==current.get(k),'E8_IDENTITY:'+k)
    for k in ('plan_sha256','gpu','checkpoint_file_bytes','precision'):
        require(old['native'].get(k)==current['native'].get(k),'E8_NATIVE:'+k)
    require({x['offset']:x['input_sha256'] for x in old['native_attention']['rows']}=={x['offset']:x['input_sha256'] for x in current['native_attention']['rows']},'E8_INPUTS')
    require(len(old['trials'])==1,'E8_SESSION_COUNT'); session=old['trials'][0]; p=path.parent/session['case']/'session.json'
    require(json.loads(p.read_text(encoding='utf-8'))==session,'E8_SESSION_RECORD')
    ev=evaluate(session,old['native_attention'],old['accepted_plan_sha256'],old['source_identity']); require(ev==old['resident_comparison'] and ev['status']=='PASS_CANONICAL_SQUARE_REUSE','E8_EVIDENCE')
    return dict(report=str(path),report_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),session_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),comparison=ev)

def positive(x): return isinstance(x,(int,float)) and not isinstance(x,bool) and isfinite(x) and x>0

def accepted_request(r,variant,cold):
    names=names_for(variant); n=len(names); distinct=n-3; a=r.get('accuracy',{}); c=r.get('cache',{}); res=r.get('residency',{}); nodes=r.get('nodes',[]); builds=r.get('compiled_register_profiles',[]); sh=r.get('shared_probability_refresh',{}); canon=r.get('canonical',{}); ce=canon.get('events',[]); ev=res.get('events',[]); batch=r.get('batch'); per=a.get('per_request',[])
    if not (r.get('status')=='PASS_NODE' and r.get('container_exit')==0 and r.get('fusion_variant')==variant and r.get('total_nodes')==r.get('completed_nodes')==n and r.get('intermediate_decryptions')==0 and r.get('terminal_checks_only') is True and r.get('kind')=='packed' and r.get('method')=='coarse3' and r.get('rounds')==6 and r.get('public_polynomials')==policy('coarse3') and 0<=r.get('public_probability_approximation_max_abs',float('inf'))<=.001): return False
    if [x.get('node') for x in nodes]!=names or [len(x.get('output_levels',[])) for x in nodes]!=[2]+[1]*(n-1): return False
    if any(not all(isinstance(l,int) and l>=3 for l in x['output_levels']) for x in nodes): return False
    boots=r.get('bootstrap_calls',0)
    if not (0<boots<=13 and sum(x.get('bootstrap_calls',-100) for x in nodes)==boots and (variant!='control' or boots==13)): return False
    if not ((r.get('main_vregs'),r.get('bootstrap_vregs'))==(2048,2048) and builds and all(x.get('vregs')==2048 for x in builds) and any(x.get('program','').startswith('bootstrap') for x in builds) and any(x.get('program')=='main_1gpus' for x in builds)): return False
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

def session_rows(session,native,plan,identity,variant,batch_mode=False):
    require(session.get('status')=='PASS_WARM_SESSION' and session.get('container_exit')==0 and not session.get('cleanup_warning') and session.get('source_identity')==identity and session.get('plan_sha256')==plan and session.get('variant')==variant and session.get('batch_mode')==batch_mode,'SESSION_NOT_ACCEPTED')
    rows=session['trials']; require([tuple(x.get('offsets',[])) for x in rows]==request_sequence(batch_mode),'REQUEST_SET')
    require(len({r.get('request_ciphertext_sha256') for r in rows})==len(rows),'REQUEST_CIPHERTEXT_REUSED')
    require(len({r['canonical']['events'][0]['artifact'] for r in rows})==1 and len({r['canonical']['events'][0]['signature'] for r in rows})==1 and len({r['cache']['bootstrap_manifest_sha256'] for r in rows})==1,'CONTEXT_ARTIFACT_DRIFT')
    native={r['offset']:r for r in native['rows']}; out=[]
    for i,r in enumerate(rows):
        require(accepted_request(r,variant,i==0) and r['plan_sha256']==plan and r['input_sha256s']==[native[o]['input_sha256'] for o in r['offsets']],'REQUEST_NOT_ACCEPTED:'+r['case'])
        t=r['timing']; wall=r['trial_wall_seconds']; nw=sum(native[o]['eager']['wall_seconds'] for o in r['offsets']); require(positive(nw),'NATIVE_TIME')
        out.append(dict(case=r['case'],offsets=r['offsets'],batch=r['batch'],cold=i==0,wall_seconds=wall,worker_seconds=t['worker_seconds'],load_seconds=t['worker_load_seconds'],other_seconds=wall-t['worker_seconds']-t['worker_load_seconds'],native_serial_wall_seconds=nw,wall_percent_of_native=100*wall/nw,worker_percent_of_native=100*t['worker_seconds']/nw,requests_per_second=r['batch']/wall,loads=r['residency']['loads'],bootstraps=r['bootstrap_calls'],peak_gpu_bytes=r['peak_gpu_device_used_bytes'],worst_token_relative_l2=r['accuracy']['worst_token_relative_l2']))
    return out

def compare(control,candidate):
    pairs=[]
    for offset in (0,1):
        a=[x for x in control if not x['cold'] and x['offsets']==[offset]]; b=[x for x in candidate if not x['cold'] and x['offsets']==[offset]]
        require(len(a)==len(b)==2,'REPEAT_SET')
        base=median(x['wall_seconds'] for x in a); now=median(x['wall_seconds'] for x in b)
        load=median(x['load_seconds'] for x in a); newload=median(x['load_seconds'] for x in b)
        pairs.append(dict(offset=offset,control_wall_seconds=base,fused_wall_seconds=now,wall_reduction_percent=100*(1-now/base),load_reduction_percent=100*(1-newload/load),repeat_wall_seconds=[x['wall_seconds'] for x in b],accepted=all(x['loads']<min(y['loads'] for y in a) and x['wall_seconds']<=.9*base for x in b) and newload<=.9*load))
    return dict(status='PASS_STAGE_FUSION' if all(x['accepted'] for x in pairs) else 'FRONTIER_FUSION_SPEED_GAIN',pairs=pairs,control_median_wall_seconds=median(x['wall_seconds'] for x in control if not x['cold']),fused_median_wall_seconds=median(x['wall_seconds'] for x in candidate if not x['cold']),target_under_60_seconds=all(x['wall_seconds']<60 for x in candidate if not x['cold']))

def batch_comparison(rows):
    singles=[x for x in rows if not x['cold'] and x['batch']==1]; doubles=[x for x in rows if x['batch']==2]; require(len(singles)==len(doubles)==2,'BATCH_SET')
    serial=sum(x['wall_seconds'] for x in singles); times=[x['wall_seconds'] for x in doubles]; speed=serial/median(times)
    return dict(status='PASS_TWO_REQUEST_PACKING' if all(t<serial for t in times) else 'FRONTIER_BATCH_THROUGHPUT',maximum_confirmed_batch=2,physical_layout_limit=2,single_serial_wall_seconds=serial,batch_wall_seconds=times,throughput_speedup=speed,requests_per_second=2/median(times),note='Two distinct requests under one key context. No claim about independent keys, larger batches or production security.')
