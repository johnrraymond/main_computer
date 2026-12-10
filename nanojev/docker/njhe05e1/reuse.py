"""Admit prior prefix evidence only for the exact NJHE05E report and scope."""
import hashlib, json, math
from pathlib import Path


def read(path): return json.loads(path.read_text(encoding='utf-8-sig'))


def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()


def require(ok, reason):
    if not ok: raise ValueError(reason)


def source_check(directory, expected):
    for name,want in expected.items():
        require(hashlib.sha256((directory/name).read_text(encoding='utf-8').encode('utf-8')).hexdigest()==want,'NJHE05E_SOURCE_DRIFT:'+name)


def qualified(row, digest_, names, stages):
    if not (row.get('status')=='PASS_NODE' and row.get('container_exit')==0 and row.get('scope_kind')=='qkv' and row.get('plan_sha256')==digest_ and row.get('total_nodes')==stages and row.get('completed_nodes')==stages and row.get('intermediate_decryptions')==0 and row.get('terminal_checks_only') is True and row.get('requested_ir_nodes')==names and not row.get('cleanup_warning')): return False
    packing=row.get('packing',{})
    if not (packing.get('replicated_tokens') is True and packing.get('distinct_tokens')==4 and packing.get('independent_requests')==1): return False
    a=row.get('accuracy',{}); observed=a.get('nodes',{})
    if a.get('accepted') is not True or list(observed)!=names: return False
    for v in observed.values():
        if not (v.get('accepted') is True and 0<=v.get('worst_token_relative_l2',math.inf)<=.01 and .999<=v.get('min_token_cosine',-math.inf)<=1.000000000001 and v.get('slot_checks') and all(c.get('accepted') is True for c in v['slot_checks'])): return False
    return True


def load_prior(path, current, names, stages):
    """No numerical acceptance override; failed prior row is not imported."""
    old=read(path)
    require(old.get('schema')=='nanojev.he05e.continuous_block.v1' and old.get('status')=='FRONTIER_CONTINUOUS_QKV','PRIOR_SCOPE')
    require(old.get('production_modified') is False and old.get('resource_guard_stopped') is False,'PRIOR_GUARD')
    for k in ('accepted_plan_sha256','cerium_commit','image','chunk','prefix_repeats'):
        require(old.get(k)==current.get(k),'PRIOR_MISMATCH:'+k)
    require(old.get('native',{}).get('status')=='PASS_NATIVE','PRIOR_NATIVE_STATUS')
    for k in ('plan_sha256','gpu','checkpoint_file_bytes','precision'):
        require(old['native'].get(k)==current['native'].get(k),'PRIOR_NATIVE_MISMATCH:'+k)
    require(all(x.get('prefix_accepted') is True for x in old['native']['public_fixture_domains']),'PRIOR_DOMAINS')
    rows=old['trials']; keys={(r.get('offset'),r.get('repeat')) for r in rows}
    required={(o,i) for o in (0,1) for i in range(1,current['prefix_repeats']+1)}
    require(keys==required and len(rows)==len(required),'PRIOR_TRIAL_SET')
    accepted=[]; failed=[]
    for r in rows:
        case=f"qkv_{r['offset']}_r{r['repeat']}"; require(r.get('case')==case,'PRIOR_CASE_ID')
        trial=path.parent/case/'trial.json'; require(read(trial)==r,'PRIOR_TRIAL_RECORD_MISMATCH:'+case)
        if qualified(r,current['accepted_plan_sha256'],names,stages):
            accepted.append(dict(r,reused_evidence=True,prior_report=str(path),prior_trial_sha256=digest(trial)))
        else:
            require(r.get('status')=='FRONTIER_NODE' and r.get('phase')=='worker_load' and r.get('error')=="PermissionError(13, 'Permission denied')",'PRIOR_FAILURE_NOT_REPORT_RENAME:'+case)
            log=(trial.parent/'run.log').read_text(encoding='utf-8',errors='replace')
            require('os.replace(tmp, path)' in log and "PermissionError: [Errno 13] Permission denied: '/reports/trial.json.tmp' -> '/reports/trial.json'" in log,'PRIOR_RENAME_TRACE_NOT_FOUND')
            failed.append(case)
    require(len(failed)==1 and len(accepted)==len(required)-1,'PRIOR_EXPECTED_SINGLE_RENAME_FAILURE')
    return accepted,dict(report=str(path),sha256=digest(path),reused=[r['case'] for r in accepted],retry=failed,provenance='prior report + per-trial report equality + matching plan/image/parameters; old runtime source hashes not recorded')
