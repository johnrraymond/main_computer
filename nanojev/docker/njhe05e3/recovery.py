"""Re-admit only exact historical register-profile and prefix evidence."""
from pathlib import Path
from reuse import read, digest, require
from evidence import recover
from attention_math import admitted, schedule

PROFILES=((2048,2048),(2048,4096))
METHODS=('newton','chebyshev')

def validate_prior(path,current,native):
    old=read(path)
    require(old.get('schema')=='nanojev.he05e2.attention_bakeoff.v1' and old.get('status')=='FRONTIER_PACKED_ATTENTION' and old.get('production_modified') is False,'PRIOR_E2_SCOPE')
    for key in ('accepted_plan_sha256','cerium_commit','image','chunk','prefix_repeats'):
        require(old.get(key)==current.get(key),'PRIOR_E2_MISMATCH:'+key)
    for key in ('plan_sha256','gpu','checkpoint_file_bytes','precision'):
        require(old['native'].get(key)==native.get(key),'PRIOR_E2_NATIVE_MISMATCH:'+key)
    require(old['native'].get('status')=='PASS_NATIVE' and native.get('status')=='PASS_NATIVE','PRIOR_E2_NATIVE_STATUS')
    prefix=old['prior_qkv_evidence']; parent=Path(prefix['report'])
    require(digest(parent)==prefix['report_sha256'],'PRIOR_E1_REPORT_HASH')
    verified=recover(parent,current,native)
    require(verified==prefix,'PRIOR_E2_PREFIX_MISMATCH')
    profiles=[]
    for main,boot in PROFILES:
        case=f'profile_{main}_{boot}_6_chebyshev_0_r1'; rows=[r for r in old['trials'] if r.get('case')==case]
        require(len(rows)==1,'PRIOR_PROFILE_MISSING:'+case); row=rows[0]; p=path.parent/case/'trial.json'
        require(read(p)==row,'PRIOR_PROFILE_RECORD:'+case)
        require(admitted(row) and row.get('kind')=='profile' and row.get('plan_sha256')==current['accepted_plan_sha256'] and row.get('total_nodes')==3 and row.get('bootstrap_calls',0)>0 and row.get('accuracy',{}).get('bootstrap_exercised') is True and row.get('peak_gpu_device_used_bytes') is not None and not row.get('cleanup_warning'),'PRIOR_PROFILE_NOT_ACCEPTED:'+case)
        builds=row.get('compiled_register_profiles',[])
        require(any(b['program'].startswith('bootstrap') for b in builds) and any(b['program']=='main_1gpus' for b in builds) and all(b['vregs']==(boot if b['program'].startswith('bootstrap') else main) for b in builds),'PRIOR_PROFILE_BUILD_MISMATCH:'+case)
        profiles.append(dict(case=case,main_vregs=main,bootstrap_vregs=boot,source_trial=str(p),source_trial_sha256=digest(p),worker_seconds=row['timing']['worker_seconds'],peak_gpu_device_used_bytes=row['peak_gpu_device_used_bytes']))
    return dict(report=str(path),report_sha256=digest(path),profiles=profiles,prior_qkv_evidence=verified,provenance='historical profile evidence; no prior ciphertext reuse')

def accepted(row):
    if not admitted(row) or row.get('kind')!='packed' or row.get('rounds')!=6 or row.get('method') not in METHODS or (row.get('main_vregs'),row.get('bootstrap_vregs')) not in PROFILES: return False
    if row.get('total_nodes')!=len(schedule('packed',6)) or row.get('terminal_checks_only') is not True or row.get('peak_gpu_device_used_bytes') is None or row.get('cleanup_warning'): return False
    nodes=row.get('nodes',[]); builds=row.get('compiled_register_profiles',[])
    if [n.get('node') for n in nodes]!=schedule('packed',6) or [len(n.get('output_levels',[])) for n in nodes]!=[2]+[1]*17: return False
    if row.get('bootstrap_calls',0)<=0 or not any(b.get('program','').startswith('bootstrap') for b in builds) or not any(b.get('program')=='main_1gpus' for b in builds): return False
    if not all(b.get('vregs')==(row['bootstrap_vregs'] if b.get('program','').startswith('bootstrap') else row['main_vregs']) for b in builds): return False
    ing=row.get('ingress',{}); a=row.get('accuracy',{})
    if ing!={'stage':'score0','q_ciphertext':True,'k_ciphertext':True,'v_ciphertext':True,'v_identity_output':True,'later_requester_plaintext_allowed':False}: return False
    if not all(a.get(k,{}).get('accepted') is True for k in ('v_identity_slot_checks','probability_slot_checks','context_slot_checks')): return False
    return 0<=a.get('worst_token_relative_l2',float('inf'))<=.01 and .999<=a.get('min_token_cosine',-1)<=1.000000000001
