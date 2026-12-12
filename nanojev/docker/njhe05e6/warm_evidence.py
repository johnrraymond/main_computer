"""Admission and timing comparison for same-context replay."""
from statistics import median
from math import isfinite

def evaluate(session,native,control,plan,source_identity):
    from speed_evidence import acceptable
    def fail(reason): return dict(status='FRONTIER_WARM_REUSE',reason=reason)
    if session.get('status')!='PASS_WARM_SESSION' or session.get('container_exit')!=0 or session.get('cleanup_warning') or session.get('source_identity')!=source_identity or session.get('plan_sha256')!=plan: return fail('SESSION_NOT_ACCEPTED')
    rows=session.get('trials',[])
    if len(rows)!=4 or [r.get('offset') for r in rows]!=[0,1,0,1] or len({r.get('request_ciphertext_sha256') for r in rows})!=4 or any(not r.get('request_ciphertext_sha256') for r in rows): return fail('REQUEST_SET')
    comparisons=[]
    for i,r in enumerate(rows):
        cache=r.get('cache',{}); mode='cold' if i==0 else 'warm'; n=next(x for x in native['rows'] if x['offset']==r['offset']); b=[x for x in control if x['offset']==r['offset']]; t=r['timing']; w=t['worker_seconds']; nw=n['eager']['wall_seconds']; wall=r['trial_wall_seconds']; cold_phase=median(sum(x['timing'][k] for k in ('compile_seconds','public_encoding_and_evalkeys_seconds','worker_load_seconds','worker_seconds')) for x in b)
        if not acceptable(r) or r.get('plan_sha256')!=plan or r.get('input_sha256')!=n['input_sha256'] or r.get('bootstrap_calls')!=13 or sum(x.get('bootstrap_calls',-1) for x in r['nodes'])!=13 or cache.get('mode')!=mode or cache.get('compile_hits')!=(18 if i else 0) or cache.get('compile_misses')!=(0 if i else 18) or cache.get('encoding_hits')!=(18 if i else 0) or (i and cache.get('bootstrap_hit') is not True) or not all(isfinite(x) and x>0 for x in (w,nw,wall,cold_phase)): return fail('REQUEST_ADMISSION:'+r.get('case','unknown'))
        comparisons.append(dict(case=r['case'],offset=r['offset'],mode=mode,wall_seconds=wall,compile_seconds=t['compile_seconds'],encoding_seconds=t['public_encoding_and_evalkeys_seconds'],load_seconds=t['worker_load_seconds'],worker_seconds=w,native_wall_seconds=nw,worker_percent_of_native=100*w/nw,wall_percent_of_native=100*wall/nw,historical_cold_four_phase_seconds=cold_phase,wall_reduction_vs_historical_four_phase_percent=100*(1-wall/cold_phase),bootstrap_calls=r['bootstrap_calls']))
    cold=comparisons[0]; same=comparisons[2]; warm=comparisons[1:]; speedup=cold['wall_seconds']/same['wall_seconds']; improvement=100*(1-1/speedup)
    # Actual wall-clock gain must occur, not merely cache hit counts. Fixture 1
    # has only historical cold comparison in this session, explicitly labeled.
    ok=speedup>=1/0.9 and all(x['wall_reduction_vs_historical_four_phase_percent']>=10 for x in warm)
    return dict(status='PASS_WARM_ARTIFACT_REUSE' if ok else 'FRONTIER_WARM_SPEED_GAIN',rows=comparisons,same_fixture_cold_to_warm_speedup=speedup,same_fixture_wall_reduction_percent=improvement,warm_median_wall_seconds=median(x['wall_seconds'] for x in warm),warm_median_worker_seconds=median(x['worker_seconds'] for x in warm),note='Worker programs reloaded each stage; actual wall includes manifest hashing, fresh ingress and terminal checks. Historical comparator is sum of four phases, not historical wall. Only fixture 0 has contemporaneous cold/warm wall comparison.')
