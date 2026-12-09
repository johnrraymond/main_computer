"""Bounded batch saturation for NJHE02. Research-only Paillier."""
import concurrent.futures
import json
import os
import statistics
import subprocess
import sys
import time
from tools import nanojev_he01_backbone_smoke as he
from tools import nanojev_he_compiler as compiler

class CapacityLimit(RuntimeError):
    pass

def available_ram():
    try:
        import psutil
        return psutil.virtual_memory().available
    except ImportError:
        if os.name == 'nt':
            import ctypes
            class Status(ctypes.Structure):
                _fields_ = [('length', ctypes.c_ulong), ('load', ctypes.c_ulong)] + [(k, ctypes.c_ulonglong) for k in ('total','available','total_page','available_page','total_virtual','available_virtual','extended')]
            s=Status(); s.length=ctypes.sizeof(s)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)): return s.available
        elif hasattr(os,'sysconf'):
            return os.sysconf('SC_AVPHYS_PAGES')*os.sysconf('SC_PAGE_SIZE')
    raise RuntimeError('AVAILABLE_MEMORY_UNAVAILABLE: install psutil')

def search_capacity(trial, maximum, repeats=2):
    attempts=[]
    def test(size,phase):
        try: metrics=trial(size)
        except CapacityLimit as exc:
            attempts.append(dict(batch_size=size,phase=phase,status='LIMIT',reason=str(exc)))
            print('NJHE02 BATCH LIMIT',size,phase,str(exc),flush=True); return False
        attempts.append(dict(batch_size=size,phase=phase,status='PASS',**metrics))
        print('NJHE02 BATCH PASS',size,phase,json.dumps(metrics),flush=True); return True
    low,high,size=0,None,1
    while True:
        if not test(size,'doubling'): high=size; break
        low=size
        if size==maximum: break
        size=min(size*2,maximum)
    def bisect(lo,hi):
        while hi-lo>1:
            mid=(lo+hi)//2
            if test(mid,'boundary_search'): lo=mid
            else: hi=mid
        return lo,hi
    if high is not None: low,high=bisect(low,high)
    while low:
        before=len(attempts)
        if all(test(low,'confirmation') for _ in range(repeats)):
            confirmed=attempts[before:]; break
        low,high=bisect(0,low)
    baseline=None
    if low:
        keys=('native_seconds','encryption_seconds','evaluation_seconds','decryption_seconds','end_to_end_seconds','request_bytes','response_bytes')
        baseline={k:statistics.median(r[k] for r in confirmed) for k in keys}
        baseline.update(batch_size=low,confirmation_runs=repeats,requests_per_second=low/baseline['end_to_end_seconds'],amortized_seconds_per_request=baseline['end_to_end_seconds']/low,evaluation_requests_per_second=low/baseline['evaluation_seconds'])
    return dict(status=('NO_STABLE_BATCH' if not low else 'BOUNDARY_CONFIRMED' if high is not None else 'CEILING_REACHED'),maximum_confirmed_batch=low,first_failed_boundary=high,attempts=attempts,baseline=baseline)

def evaluate_batch(payload):
    compiler.check(type(payload) is dict and set(payload)=={'n','plans','ciphertext_rows'},'BATCH_SCHEMA')
    plans=payload['plans']; rows=payload['ciphertext_rows']
    compiler.check(type(plans) is list and plans and type(rows) is list and rows,'BATCH_EMPTY')
    for p in plans: compiler.check(type(p) is dict and set(p)=={'plan','plan_sha256'},'BATCH_PLAN_SCHEMA')
    return {'rows':[[compiler.evaluate_public({'n':payload['n'],'ciphertexts':row,**p}) for p in plans] for row in rows]}

def run_saturation(args,n,private,samples,heads,compiled):
    import torch
    import math
    if args.batch_max<1 or not math.isfinite(args.batch_seconds) or args.batch_seconds<=0 or args.batch_repeats<2 or args.batch_workers<1 or args.batch_ram_reserve_mib<0: raise ValueError('INVALID_BATCH_CONFIGURATION')
    names=list(heads); plans=[{'plan':compiled[k][0],'plan_sha256':compiled[k][3]['plan_sha256']} for k in names]
    dim=len(samples[0][1]); outputs=sum(p['plan']['output_dim'] for p in plans); reserve=args.batch_ram_reserve_mib*1024**2
    def trial(size):
        start=time.perf_counter(); deadline=start+args.batch_seconds; min_ram=available_ram()
        workers=min(size,args.batch_workers)
        if min_ram<reserve+size*(dim+outputs)*16384+workers*64*1024**2: raise CapacityLimit('RAM_PREFLIGHT')
        def guard(stage):
            nonlocal min_ram
            min_ram=min(min_ram,available_ram())
            if min_ram<reserve: raise CapacityLimit('RAM_RESERVE:'+stage)
            if time.perf_counter()>=deadline: raise CapacityLimit('TIME_BUDGET:'+stage)
        chosen=[samples[i%len(samples)] for i in range(size)]; X=torch.stack([x for x,_ in chosen]); guard('native')
        t=time.perf_counter()
        with torch.no_grad(): native={k:heads[k](X) for k in names}
        native_seconds=time.perf_counter()-t
        t=time.perf_counter(); ciphertext_rows=[]
        for _,qx in chosen:
            row=[]
            for v in qx:
                guard('encrypt'); row.append(str(he.encrypt(n,v)))
            ciphertext_rows.append(row)
        encryption_seconds=time.perf_counter()-t
        chunks=[ciphertext_rows[i*size//workers:(i+1)*size//workers] for i in range(workers)]
        messages=[json.dumps({'n':str(n),'plans':plans,'ciphertext_rows':c},separators=(',',':')) for c in chunks]
        def public(message):
            remaining=deadline-time.perf_counter()
            if remaining<=0: raise CapacityLimit('TIME_BUDGET:evaluate')
            try: p=subprocess.run([sys.executable,'-m','tools.nanojev_he02_compiler_smoke','--evaluate-batch'],input=message,text=True,capture_output=True,timeout=remaining)
            except subprocess.TimeoutExpired as exc: raise CapacityLimit('TIME_BUDGET:evaluate') from exc
            he.require(p.returncode==0,'BATCH_EVALUATOR_FAILED: '+p.stderr[-2000:])
            reply=json.loads(p.stdout); he.require(type(reply) is dict and set(reply)=={'rows'},'BATCH_REPLY_SCHEMA')
            return reply['rows'],len(p.stdout.encode())
        guard('evaluate'); t=time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool: replies=list(pool.map(public,messages))
        evaluation_seconds=time.perf_counter()-t
        rows=[r for chunk,_ in replies for r in chunk]; he.require(len(rows)==size,'BATCH_REPLY_COUNT')
        t=time.perf_counter(); max_error=0.; max_bound=0.
        for i,((x,qx),row) in enumerate(zip(chosen,rows)):
            he.require(len(row)==len(names),'BATCH_HEAD_COUNT')
            for name,reply in zip(names,row):
                guard('decrypt'); plan,a,b,meta=compiled[name]; s=plan['scale']
                he.require(set(reply)=={'plan_sha256','ciphertexts'} and reply['plan_sha256']==meta['plan_sha256'] and len(reply['ciphertexts'])==plan['output_dim'],'BATCH_REPLY_PLAN')
                expected=[sum(u*v for u,v in zip(qx,w))+bias for w,bias in zip(plan['weights'],plan['bias'])]
                got=[he.decrypt(n,private,int(c)) for c in reply['ciphertexts']]; he.require(got==expected,'BATCH_INTEGER_DIFFERENTIAL')
                actual=torch.tensor(got,dtype=torch.float64)/s**2; fused=a@x+b; ref=native[name][i]
                he.require(bool(torch.allclose(ref,fused,atol=1e-10,rtol=1e-10)),'BATCH_NATIVE_DIFFERENTIAL')
                err=(actual-ref).abs(); bound=(a.abs().sum(dim=1)+x.abs().sum())/(2*s)+dim/(4*s**2)+0.5/s**2+(ref-fused).abs()
                he.require(bool((err<=bound+1e-10).all()),'BATCH_ERROR_BOUND')
                max_error=max(max_error,float(err.max())); max_bound=max(max_bound,float(bound.max()))
        decryption_seconds=time.perf_counter()-t; guard('complete')
        return dict(native_seconds=native_seconds,encryption_seconds=encryption_seconds,evaluation_seconds=evaluation_seconds,decryption_seconds=decryption_seconds,end_to_end_seconds=time.perf_counter()-start-native_seconds,request_bytes=sum(len(m.encode()) for m in messages),response_bytes=sum(b for _,b in replies),minimum_available_ram_bytes=min_ram,public_workers=workers,integer_exact_outputs=size*outputs,max_absolute_error=max_error,max_analytic_error_bound=max_bound)
    result=search_capacity(trial,args.batch_max,args.batch_repeats)
    result.update(policy=dict(batch_ceiling=args.batch_max,per_attempt_seconds=args.batch_seconds,ram_reserve_mib=args.batch_ram_reserve_mib,public_workers=args.batch_workers,confirmation_repeats=args.batch_repeats),scope='Cached backbone activations; fresh ciphertext each request; both heads per request; native CPU batch; serial client encryption/decryption; parallel public evaluator subprocesses; excludes backbone and key generation.')
    return result
