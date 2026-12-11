"""Admit only actual same-fixture load and wall improvements."""
from pathlib import Path
from math import isfinite
from statistics import median
import hashlib,json
from resident_contract import GROUP

def validate_e6(path,current):
    path=Path(path); old=json.loads(path.read_text(encoding='utf-8-sig'))
    if old.get('schema')!='nanojev.he05e6.warm_bakeoff.v1' or old.get('status')!='PASS_WARM_ARTIFACT_REUSE' or old.get('production_modified') is not False: raise RuntimeError('PRIOR_E6_SCOPE')
    for k in ('source_identity','accepted_plan_sha256','cerium_commit','image','chunk','prefix_repeats'):
        if old.get(k)!=current.get(k): raise RuntimeError('PRIOR_E6_DRIFT:'+k)
    from warm_evidence import evaluate as check
    if len(old['trials'])!=1: raise RuntimeError('PRIOR_E6_SESSION_COUNT')
    actual=check(old['trials'][0],old['native_attention'],old['prior_evidence']['control'],old['accepted_plan_sha256'],old['source_identity'])
    if actual!=old['warm_comparison'] or actual['status']!='PASS_WARM_ARTIFACT_REUSE': raise RuntimeError('PRIOR_E6_COMPARISON')
    for n in current['native_attention']['rows']:
        if n['input_sha256']!=next(x['input_sha256'] for x in old['native_attention']['rows'] if x['offset']==n['offset']): raise RuntimeError('PRIOR_E6_INPUT_DRIFT')
    return dict(report=str(path),report_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),warm_comparison=actual,provenance='historical evidence only; fresh context and ciphertexts used')

def evaluate(session,native,plan,source_identity,accept=None):
    if accept is None:
        from speed_evidence import acceptable as accept
    def fail(reason): return dict(status='FRONTIER_RESIDENT_REUSE',reason=reason)
    if session.get('status')!='PASS_WARM_SESSION' or session.get('container_exit')!=0 or session.get('cleanup_warning') or session.get('source_identity')!=source_identity or session.get('plan_sha256')!=plan: return fail('SESSION_NOT_ACCEPTED')
    rows=session.get('trials',[])
    if len(rows)!=5 or [ (r.get('offset'),r.get('residency',{}).get('variant')) for r in rows]!=[(0,'cold'),(0,'reload'),(0,'resident'),(1,'resident'),(1,'reload')]: return fail('REQUEST_SET')
    hashes=[r.get('request_ciphertext_sha256') for r in rows]
    if not all(hashes) or len(set(hashes))!=5: return fail('REQUEST_CIPHERTEXTS')
    out=[]
    for i,r in enumerate(rows):
        c=r.get('cache',{}); res=r['residency']; n=next(x for x in native['rows'] if x['offset']==r['offset']); t=r['timing']; w=r['trial_wall_seconds']; nw=n['eager']['wall_seconds']; mode=res['variant']
        if not accept(r) or r.get('plan_sha256')!=plan or r.get('input_sha256')!=n['input_sha256'] or r.get('bootstrap_calls')!=13 or sum(x.get('bootstrap_calls',-1) for x in r['nodes'])!=13 or r.get('intermediate_decryptions')!=0 or c.get('compile_hits')!=(18 if i else 0) or c.get('compile_misses')!=(0 if i else 18) or c.get('encoding_hits')!=(18 if i else 0) or (i and not c.get('bootstrap_hit')) or not all(isfinite(x) and x>0 for x in (w,nw,t['worker_seconds'],t['worker_load_seconds'])): return fail('REQUEST_ADMISSION:'+r['case'])
        ev=res.get('events',[]); actions=[e['action'] for e in ev if e['action'] in ('load','reuse')]; hits=[e for e in ev if e['action']=='reuse']
        if len(actions)!=18 or res['loads']!=actions.count('load') or res['hits']!=len(hits) or (mode!='resident' and hits) or any(e['node'] not in GROUP[1:] or e['loaded_from'] not in GROUP[:-1] or not e.get('artifact') or not e.get('signature') for e in hits): return fail('RESIDENT_EVENT_CONTRACT:'+r['case'])
        out.append(dict(case=r['case'],offset=r['offset'],variant=mode,wall_seconds=w,load_seconds=t['worker_load_seconds'],worker_seconds=t['worker_seconds'],native_wall_seconds=nw,worker_percent_of_native=100*t['worker_seconds']/nw,wall_percent_of_native=100*w/nw,loads=res['loads'],resident_hits=res['hits'],bootstrap_calls=13,peak_gpu_bytes=r.get('peak_gpu_device_used_bytes'),worst_token_relative_l2=r['accuracy']['worst_token_relative_l2']))
    pairs=[]
    for off in (0,1):
        a=next(x for x in out if x['offset']==off and x['variant']=='reload'); b=next(x for x in out if x['offset']==off and x['variant']=='resident')
        pairs.append(dict(offset=off,load_reduction_percent=100*(1-b['load_seconds']/a['load_seconds']),wall_reduction_percent=100*(1-b['wall_seconds']/a['wall_seconds']),wall_speedup=a['wall_seconds']/b['wall_seconds'],resident_hits=b['resident_hits']))
    ok=all(p['resident_hits']==3 and p['load_reduction_percent']>=10 and p['wall_reduction_percent']>=10 for p in pairs)
    return dict(status='PASS_RESIDENT_SQUARE_REUSE' if ok else 'FRONTIER_RESIDENT_SPEED_GAIN',rows=out,pairs=pairs,median_resident_wall_seconds=median(x['wall_seconds'] for x in out if x['variant']=='resident'),median_reload_wall_seconds=median(x['wall_seconds'] for x in out if x['variant']=='reload'),note='Paired warm requests, unchanged mathematics, one live GPU program; not a standalone persistent bootstrap loader.')
