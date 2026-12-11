"""Historical QKV evidence only. No reuse of a failed block or ciphertexts."""
import hashlib,json
from pathlib import Path
from reuse import qualified, require, read, digest

def recover(path,current,native):
    old=read(path); require(old.get('schema')=='nanojev.he05e1.report_transport_recovery.v1' and old.get('prefix_gate') is True and old.get('production_modified') is False and old.get('resource_guard_stopped') is False,'PRIOR_SCOPE')
    for k in ('accepted_plan_sha256','cerium_commit','image','chunk','prefix_repeats'): require(old.get(k)==current.get(k),'PRIOR_MISMATCH:'+k)
    for k in ('plan_sha256','gpu','checkpoint_file_bytes','precision'): require(old['native'].get(k)==native.get(k),'NATIVE_MISMATCH:'+k)
    require(old['native'].get('status')=='PASS_NATIVE' and native.get('status')=='PASS_NATIVE','NATIVE_STATUS'); require(all(d.get('prefix_accepted') is True for d in old['native']['public_fixture_domains']),'PRIOR_DOMAINS')
    rows=[r for r in old['trials'] if r.get('scope_kind')=='qkv']; required={(o,r) for o in (0,1) for r in (1,2)}; require(len(rows)==4 and {(r['offset'],r['repeat']) for r in rows}==required,'PRIOR_TRIAL_SET')
    out=[]
    for r in rows:
        case=f"qkv_{r['offset']}_r{r['repeat']}"; require(r['case']==case and qualified(r,current['accepted_plan_sha256'],['pre_attn','q','k','v'],33),'PRIOR_QKV_NOT_ACCEPTED:'+case)
        if r.get('reused_evidence'):
            p=Path(r['prior_report']).parent/case/'trial.json'; require(digest(p)==r['prior_trial_sha256'],'PRIOR_TRIAL_HASH:'+case); original=read(p); require(original=={k:v for k,v in r.items() if k not in ('reused_evidence','prior_report','prior_trial_sha256')},'PRIOR_TRIAL_RECORD:'+case)
        else:
            p=path.parent/case/'trial.json'; require(read(p)==r,'PRIOR_TRIAL_RECORD:'+case)
        out.append(dict(case=case,offset=r['offset'],repeat=r['repeat'],status=r['status'],completed_nodes=33,worst_token_relative_l2=r['accuracy']['worst_token_relative_l2'],source_trial=str(p),source_trial_sha256=digest(p)))
    return dict(report=str(path),report_sha256=digest(path),rows=out,provenance='historical evidence only; original source hashes absent; no ciphertext continuation')
