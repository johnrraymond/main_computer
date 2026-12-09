"""Isolated live encrypted node trials, with terminal requester differential only."""
import argparse, gc, os, sys, time, traceback, subprocess
from pathlib import Path
sys.path.insert(0,'/baseline')
import encrypted as e
from bench_common import *
from math_ops import *
from tools import nanojev_he_qwen_compiler as ir

class Optimized(e.Backend):
    def begin(self,name):
        super().begin(name); self.refresh_cache={}
    def refresh(self,x):
        if not self.r['cache_refresh']: return super().refresh(x)
        k=id(x)
        if k not in self.refresh_cache: self.refresh_cache[k]=(x,super().refresh(x))
        return self.refresh_cache[k][1]
    def finish(self,name,out):
        e.TOKENS=len(out)
        try: super().finish(name,out)
        finally: self.refresh_cache.clear()
    def periodic_linear(self,x,w,offsets):
        x=self.ready(x,4); l=x.level(); baby={}; groups={}; stride=16
        for k in offsets:
            b=k%stride; g=k-b
            if b not in baby: baby[b]=self.rot(x,b)
            # Same BSGS identity as NJHE05, but square 1024-row tiles,
            # each with four repeated feature periods. No padded diagonals.
            pt=self.pt(periodic_diagonal(w,k,g),28,l,self.primes[l-1])
            p=baby[b]*pt; groups[g]=p if g not in groups else groups[g]+p
        z=None
        for g,v in groups.items():
            v=self.rot(v,g); z=v if z is None else z+v
        return z.rescale()

def decode(B,outs,case):
    B.checkpoint('requester_decrypt_final'); start=time.perf_counter(); arr=[]
    for ref in outs:
        require(isinstance(ref,e.Ref) and ref.ciphertext is not None,'FINAL_CIPHERTEXT_REQUIRED')
        z=np.asarray(B.encryptor.decrypt_and_decode(ref.ciphertext,B.S)).real
        require(np.isfinite(z).all(),'NONFINITE')
        if case.startswith('norm'):
            arr.append(unpack(z,4 if case=='norm_packed' else 1,1024))
        elif case in ('q_periodic','q_chunked'):
            arr.append(unpack(z,4,1024))
        else: arr.append(unpack(z,4 if case=='q_packed' else 1,2048))
    B.r['timing']['decrypt_seconds']=time.perf_counter()-start
    if case in ('q_periodic','q_chunked'): return np.concatenate(arr,axis=1)
    return np.concatenate(arr,axis=0)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--case',choices=CASES,required=True); p.add_argument('--offset',type=int,choices=(0,1),default=0); p.add_argument('--threads',type=int,default=2); p.add_argument('--reserve-gib',type=int,default=12); p.add_argument('--refresh-divisor',type=float,default=64.); p.add_argument('--chunk',type=int,choices=(64,128,256),default=128); a=p.parse_args()
    case=a.case; norm=case.startswith('norm'); packed=case in ('norm_packed','q_packed','q_periodic','q_chunked'); periodic=case in ('q_periodic','q_chunked'); chunk=a.chunk if case=='q_chunked' else 1024
    report=Path('/reports/trial.json'); work=Path('/work'); fixture=Path('/fixture'); os.environ['CERIUM_RUNTIME_NUM_ITERS']='1'
    stages=len(groups_for(chunk)) if periodic else 1
    r=e.new_trial(1,a.offset,a.refresh_divisor,stages); r.update(case=case,scope='four token first Qwen RMSNorm or query projection; independent terminal differential, not full backbone',cache_refresh=case in ('norm_cache','norm_degree','norm_common','norm_packed'),input_ciphertexts=1 if packed else 4,output_ciphertexts=2 if periodic else 1 if packed else 4,periodic_slot_period=8192 if periodic else None,compressed_encoding='NOT_EXPLICITLY_ENABLED',chunk_diagonals=chunk if periodic else None)
    save(report,r); started=time.perf_counter()
    try:
        require(subprocess.check_output(['git','-C','/cerium','rev-parse','HEAD'],text=True).strip()==CERIUM_COMMIT,'CERIUM_COMMIT_DRIFT')
        plan=load(fixture/'plan.json'); r['plan_sha256']=ir.digest(plan); require(plan['revision']==REVISION and len(plan['nodes'])==365,'PLAN_SCOPE')
        weight=e.Weights(fixture/'weights',plan)[plan['nodes'][0 if norm else 1]['weight']]
        with np.load(fixture/'fixtures.npz',allow_pickle=False) as f:
            x=f['embeddings' if norm else 'first_norm'][a.offset]; expected=f['first_norm' if norm else 'query'][a.offset]
        names=[f'part{i}' for i in range(stages)]; bplan=dict(plan,nodes=[dict(out=n) for n in names],polynomial_ranges=dict(plan['polynomial_ranges']))
        if norm:
            ranges=normalization_ranges(plan,packed=case in ('norm_common','norm_packed'),reduce_degree=case in ('norm_degree','norm_common','norm_packed'))
            if case=='norm_common': ranges=[dict(ranges[0]) for _ in range(4)]
            r['approximation_ranges']=ranges
            for i,rr in enumerate(ranges): bplan['polynomial_ranges'][f'probe{i}']=rr
            # Public domain diagnostic only; it does not choose a circuit or alter worker execution.
            v=np.mean(x.astype(np.float64)**2,axis=-1)+plan['eps']; bounds=[ranges[0]]*4 if packed else ranges
            r['fixture_in_public_domain']=all(rr['lo']<=float(z)<=rr['hi'] for z,rr in zip(v,bounds))
        B=Optimized(bplan,work,report,r,a.threads,a.reserve_gib,a.refresh_divisor)
        xs=[e.Ref(12,initial=periodic_input(x) if periodic else pack(x))] if packed else [e.Ref(12,initial=pack(x[i:i+1])) for i in range(4)]
        if norm:
            B.begin(names[0]); out=[]
            for i,v in enumerate(xs):
                s=B.shift(B.scale(B.dot(v,v,1024),1/1024),plan['eps'])
                out.append(B.mul(B.mul(v,ir.refined_rsqrt(s,B,f'probe{i}')),B.vector(weight)))
            B.finish(names[0],out)
        elif periodic:
            out=None
            for name,offsets in zip(names,groups_for(chunk)):
                B.begin(name); partial=[B.periodic_linear(xs[0],weight[j:j+1024],offsets) for j in (0,1024)]
                if out is not None: partial=[B.add(old,new) for old,new in zip(out,partial)]
                B.finish(name,partial); out=partial
        else:
            B.begin(names[0]); out=[B.linear(v,weight) for v in xs]; B.finish(names[0],out)
        require(r['completed_nodes']==stages,'PARTIAL_NO_DECRYPT'); actual=decode(B,out,case); r['accuracy']=accuracy(actual,expected)
        r['accuracy']['original_njhe05_threshold_accepted']=r['accuracy']['accepted']; r['accuracy']['accepted']=r['accuracy']['worst_token_relative_l2']<=.01 and r['accuracy']['min_token_cosine']>=.999
        r['accuracy']['thresholds']=dict(relative_l2=.01,cosine=.999)
        r['status']='PASS_NODE' if r['accuracy']['accepted'] else 'FAIL_NODE_ACCURACY'; r['phase']='complete'
        r['cumulative_runtime_with_shared_bytes']=r['sum_generated_runtime_bytes']+r.get('shared_bootstrap_runtime_bytes',0)
    except Exception as exc:
        r['status']='LIMIT_DISK' if 'DOCKER_DISK_RESERVE' in str(exc) else 'FRONTIER_NODE'; r['error']=repr(exc); traceback.print_exc()
    finally:
        r['trial_wall_seconds']=time.perf_counter()-started; save(report,r)
    return 0 if r['status']=='PASS_NODE' else 1
if __name__=='__main__': raise SystemExit(main())
