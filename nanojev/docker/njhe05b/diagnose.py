"""Independent terminal diagnostics, public test fixtures only. No worker decryption."""
import argparse, os, sys, time, traceback, subprocess
from pathlib import Path
sys.path.insert(0,'/baseline')
sys.path.insert(0,'/repo/docker/njhe05a')
import encrypted as e
from bench_common import *
from probe import Optimized
from math_ops import normalization_ranges, periodic_diagonal, periodic_input
from diagnostic_math import CASES, filled_tokens, query_partial, periodic_slots, compare_slots
from tools import nanojev_he_qwen_compiler as ir
import numpy as np

class Diagnostic(Optimized):
    def periodic_linear(self,x,w,offsets,compressed=False):
        if not compressed: return super().periodic_linear(x,w,offsets)
        x=self.ready(x,4); l=x.level(); baby={}; groups={}; stride=16
        for k in offsets:
            b=k%stride; g=k-b
            if b not in baby: baby[b]=self.rot(x,b)
            name=f'p{len(self.constants)}'
            self.constants[name]=(np.repeat(periodic_diagonal(w,k,g)[:1024],LANES),float(self.primes[l-1]))
            pt=self.d.PeriodicPlaintextInput(name,scale=28,level=l,period=8192)
            p=baby[b]*pt; groups[g]=p if g not in groups else groups[g]+p
        z=None
        for g,v in groups.items():
            v=self.rot(v,g); z=v if z is None else z+v
        return z.rescale()

def diagnose(a):
    case=a.case; divisor=float(case.split('_')[1]) if case.startswith('bootstrap_') else 64.
    report=Path('/reports/trial.json'); work=Path('/work'); fixture=Path('/fixture'); os.environ['CERIUM_RUNTIME_NUM_ITERS']='1'
    stages=2 if case=='q_handoff' else 1
    r=e.new_trial(1,a.offset,divisor,stages); r.update(case=case,scope='independent terminal diagnostic fixture; not inference acceptance',cache_refresh=True,first_bad_output=None,outputs=[])
    save(report,r); started=time.perf_counter()
    try:
        require(subprocess.check_output(['git','-C','/cerium','rev-parse','HEAD'],text=True).strip()==CERIUM_COMMIT,'CERIUM_COMMIT_DRIFT')
        plan=load(fixture/'plan.json'); require(plan['revision']==REVISION and len(plan['nodes'])==365,'PLAN_SCOPE'); r['plan_sha256']=ir.digest(plan)
        with np.load(fixture/'fixtures.npz',allow_pickle=False) as f:
            emb=f['embeddings'][a.offset].astype(np.float64); qin=f['first_norm'][a.offset].astype(np.float64)
        names=[f'part{i}' for i in range(stages)]; bp=dict(plan,nodes=[dict(out=n) for n in names],polynomial_ranges=dict(plan['polynomial_ranges']))
        rr=normalization_ranges(plan,packed=True,reduce_degree=True)[0]; bp['polynomial_ranges']['probe']=rr
        B=Diagnostic(bp,work,report,r,a.threads,a.reserve_gib,divisor)
        refs=[]; labels=[]; expected=[]; tolerances=[]
        def add(label,ref,value,relative=.01,absolute=1e-7):
            labels.append(label); refs.append(ref); expected.append(np.asarray(value,dtype=np.float64)); tolerances.append((relative,absolute))
        if case=='arithmetic':
            v=filled_tokens(emb); raw=pack(v); x=e.Ref(12,initial=raw)
            B.begin(names[0]); x=B.sym(x)
            add('scalar_multiply',B.scale(x,.5),raw*.5)
            add('scalar_add',B.shift(x,.125),raw+.125)
            add('left_rotate_feature',B.rot(x,1),np.roll(raw,-LANES))
            sq=B.mul(x,x); add('ciphertext_square',sq,raw**2)
            add('variance',B.shift(B.scale(B.dot(x,x,1024),1/1024),plan['eps']),np.tile(np.mean(v*v,axis=1)+plan['eps'],WIDTH))
            B.finish(names[0],refs)
        elif case.startswith('bootstrap_'):
            # Every lane has a distinct magnitude; no magnitude outside the upstream unit fixture.
            magnitudes=np.array([.0005,.001,.01,.1,.5,1.,-.001,-.5]); raw=np.tile(magnitudes,WIDTH)
            x=e.Ref(12,initial=raw); B.begin(names[0]); add('bootstrap_roundtrip',B.refresh(B.sym(x)),raw,relative=.01,absolute=1e-7); B.finish(names[0],refs)
        elif case.startswith('norm_'):
            v=filled_tokens(emb) if case=='norm_filled' else np.concatenate((emb,np.zeros_like(emb)),axis=0)
            raw=pack(v); x=e.Ref(12,initial=raw); w=e.Weights(fixture/'weights',plan)[plan['nodes'][0]['weight']].astype(np.float64)
            var=np.mean(v*v,axis=1)+plan['eps']; t=(2*var-rr['lo']-rr['hi'])/(rr['hi']-rr['lo'])
            r['all_lane_variance']=var.tolist(); r['all_lane_transformed_argument']=t.tolist(); r['all_lanes_in_domain']=bool(np.all(np.abs(t)<=1))
            B.begin(names[0]); s=B.shift(B.scale(B.dot(x,x,1024),1/1024),plan['eps']); gain=ir.refined_rsqrt(s,B,'probe'); y=B.mul(B.mul(x,gain),B.vector(w))
            add('variance',s,np.tile(var,WIDTH)); add('inverse_rms',gain,np.tile(1/np.sqrt(var),WIDTH)); add('weighted_norm',y,pack(v/np.sqrt(var[:,None])*w)); B.finish(names[0],refs)
        else:
            w=e.Weights(fixture/'weights',plan)[plan['nodes'][1]['weight']].astype(np.float64)
            n={'q_one':1,'q_16':16,'q_128':128,'q_128_second':128,'q_128_compressed':128,'q_handoff':128}[case]
            start=128 if case=='q_128_second' else 0
            x=e.Ref(12,initial=periodic_input(qin)); previous=None
            for i,name in enumerate(names):
                offsets=range(start+i*n,start+(i+1)*n); B.begin(name)
                out=[B.periodic_linear(x,w[j:j+1024],offsets,compressed=case=='q_128_compressed') for j in (0,1024)]
                if previous is not None: out=[B.add(old,new) for old,new in zip(previous,out)]
                B.finish(name,out); previous=out
            for i,j in enumerate((0,1024)):
                add(f'query_tile_{i}',previous[i],periodic_slots(query_partial(qin,w[j:j+1024],range(start,start+stages*n))))
        require(r['completed_nodes']==stages,'PARTIAL_NO_DECRYPT'); B.checkpoint('requester_decrypt_final'); t=time.perf_counter()
        for label,ref,want,(rel,abs_) in zip(labels,refs,expected,tolerances):
            require(isinstance(ref,e.Ref) and ref.ciphertext is not None,'FINAL_CIPHERTEXT_REQUIRED')
            z=np.asarray(B.encryptor.decrypt_and_decode(ref.ciphertext,B.S)); result=compare_slots(z,want,relative=rel,absolute=abs_); result['output']=label
            r['outputs'].append(result)
            if not result['accepted'] and r['first_bad_output'] is None: r['first_bad_output']=label
        r['timing']['decrypt_seconds']=time.perf_counter()-t
        r['accuracy']={'accepted':bool(r['outputs']) and all(z['accepted'] for z in r['outputs'])}; r['status']='PASS_NODE' if r['accuracy']['accepted'] else 'FAIL_NODE_ACCURACY'; r['phase']='complete'
    except Exception as exc:
        r['status']='LIMIT_DISK' if 'DOCKER_DISK_RESERVE' in str(exc) else 'FRONTIER_NODE'; r['error']=repr(exc); traceback.print_exc()
    finally:
        r['trial_wall_seconds']=time.perf_counter()-started; save(report,r)
    return 0 if r['status']=='PASS_NODE' else 1

def main():
    p=argparse.ArgumentParser(); p.add_argument('--case',required=True,choices=CASES); p.add_argument('--offset',type=int,choices=(0,1),default=0); p.add_argument('--threads',type=int,default=2); p.add_argument('--reserve-gib',type=int,default=12); p.add_argument('--chunk',type=int,default=128); return diagnose(p.parse_args())
if __name__=='__main__': raise SystemExit(main())
