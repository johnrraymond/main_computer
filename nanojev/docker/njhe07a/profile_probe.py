"""Matched raw-bootstrap / adapter refresh / exact square / no-bootstrap controls."""
import argparse,os,sys,time,traceback,subprocess
from pathlib import Path
sys.path[:0]=['/repo/docker/'+n for n in ('njhe05e11c1','njhe05e11c','njhe05e4','njhe05e6','njhe05e3','njhe05e2','njhe05e1','njhe05e','njhe05d','njhe05c','njhe05b','njhe05a')]+['/baseline','/repo','/profile']
import numpy as np
import encrypted as e
from bench_common import require,save,CERIUM_COMMIT,SLOTS
from telemetry import emit,progress,finish_report
from schedule_probe import Backend
from planner import build
from source_guard import verify
from schedule_guard import identity
from speed_math import policy,evaluate
from attention_math import pack_probs
from runtime_profile import Runtime,aggregate

CASES=('no_boot','raw_boot','scaled_refresh','square0')
def run(a):
    work=Path('/work');report=work/'telemetry'/'trial.json';report.parent.mkdir();os.environ['CERIUM_RUNTIME_NUM_ITERS']='1'
    node=a.kind;r=e.new_trial(1,0,8.,1);r.update(case=a.case,kind=node,scope='isolated same-parameter primitive; synthetic public input, not SC26A attention',cache_refresh=True,level_ledger=[],gpu_lifecycle=[],compiled_register_profiles=[],schedule_checked_stages=[],runtime_calls=[])
    start=time.perf_counter();emit('progress',progress(r))
    try:
        require(subprocess.check_output(['git','-C','/cerium','rev-parse','HEAD'],text=True).strip()==CERIUM_COMMIT,'CERIUM_COMMIT_DRIFT')
        r['source_identity']=verify('/repo/docker');r['schedule_source_identity']=identity('/repo/docker')
        B=Backend(dict(nodes=[dict(out=node)]),work,report,r,a.threads,a.reserve_gib,8.);B.main_vregs=B.bootstrap_vregs=2048;B.scheduled={};B.rt=Runtime(B.rt,r['runtime_calls'],lambda:B.active)
        raw=np.random.default_rng(707).uniform(-.5,.5,SLOTS); level=6;want=raw
        if node=='raw_boot':raw=raw/8;want=raw;level=2
        if node=='square0':
            p=np.random.default_rng(707).uniform(.1,1,(16,4,4))*np.tril(np.ones((4,4)));p/=p.sum(axis=-1,keepdims=True)
            row=next(x for x in build()['candidates']['global_1']['stages'] if x['node']=='square0');B.scheduled={node:row};r['schedule_stage']=row;level=row['input_level'];raw=pack_probs(p);z=p*p;want=pack_probs(z*evaluate(z.sum(axis=-1,keepdims=True),policy('coarse3')['squares'][0]))
        B.begin(node);s=B.sym(e.Ref(level,initial=raw))
        if node=='no_boot': y=B.scale(B.scale(s,1/8),8.)
        elif node=='raw_boot':
            y=B.d.CeriumFunctionCall(B.boot_fn,{'x':s})['z']; B.bootstrap_calls+=1
        elif node=='scaled_refresh':y=B.refresh(s)
        else:y=B.fast_normalize(s,policy('coarse3')['squares'][0],True)
        # Use qualified base finish (not the schedule guard for the diagnostic
        # raw/refresh calls); verify square metadata explicitly before lowering.
        count=0 if node=='no_boot' else 1
        require(B.bootstrap_calls==count,'UNEXPECTED_BOOTSTRAP_COUNT')
        if node=='square0':require(y.level()==row['output_level'],'SQUARE_LEVEL_DIVERGENCE')
        # The scheduled Backend requires unplanned stages to have no bootstrap.
        # Supply an exact, local predicted row for the two explicit primitives.
        if node!='square0': B.scheduled[node]=dict(output_level=y.level(),bootstraps=count)
        out=[y];B.finish(node,out);require(r['completed_nodes']==1 and r['intermediate_decryptions']==0,'INCOMPLETE')
        B.checkpoint('requester_decrypt_final');t=time.perf_counter();decoded=np.asarray(B.encryptor.decrypt_and_decode(out[0].ciphertext,B.S));r['timing']['decrypt_seconds']=time.perf_counter()-t
        err=float(np.max(np.abs(decoded-want)));rel=float(np.linalg.norm(decoded-want)/np.linalg.norm(want));r['accuracy']=dict(accepted=bool(np.isfinite(decoded).all() and err<=.01 and rel<=.01),max_abs=err,relative_l2=rel)
        r['runtime_call_seconds']=aggregate(r['runtime_calls']);r['timing_scope']='host API wall time; run may include GPU synchronization or asynchronous work; not CUDA kernel durations';r['status']='PASS_NODE' if r['accuracy']['accepted'] else 'FAIL_NODE_ACCURACY';r['phase']='complete'
    except Exception as exc:r.update(status='FRONTIER_NODE',error=repr(exc));traceback.print_exc()
    finally:r['trial_wall_seconds']=time.perf_counter()-start;finish_report(r,save,report)
    return int(r['status']!='PASS_NODE')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--kind',choices=CASES,required=True);p.add_argument('--case',required=True);p.add_argument('--threads',type=int,default=2);p.add_argument('--reserve-gib',type=int,default=12);raise SystemExit(run(p.parse_args()))
