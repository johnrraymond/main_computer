"""NJHE05D: rotation scale lift, followed by gated real-Qwen node tests."""
import argparse, os, sys, time, traceback, subprocess, math
from pathlib import Path
sys.path[:0]=['/baseline','/repo/docker/njhe05a','/repo/docker/njhe05c','/repo/docker/njhe05b']
import encrypted as e
from bench_common import *
from probe_arithmetic import Arithmetic
from arithmetic_math import fixture, reference, compare as full_compare, diagonals
from math_ops import normalization_ranges, periodic_diagonal, periodic_input
from diagnostic_math import filled_tokens
from tools import nanojev_he_qwen_compiler as ir
from scale_math import *
import numpy as np

class Lifted(Arithmetic):
    input_bits=56
    main_vregs=4096
    def sym(self,x):
        if not isinstance(x,e.Ref): return x
        if x not in self.symbols:
            name=f'x{len(self.inputs)}'; self.inputs[name]=x
            self.symbols[x]=self.d.CiphertextInput(name,scale=self.input_bits if x.ciphertext is None else 56,level=x.level)
        return self.symbols[x]
    def compile_one(self,fn,root,name,vregs):
        return super().compile_one(fn,root,name,self.main_vregs if name=='main_1gpus' else vregs)
    def lift(self,x):
        x=self.ready(x,4); l=x.level()
        require(x.scale()==56,'LIFT_INPUT_SCALE')
        # Multiply by represented 1, at the actual modulus about to be dropped.
        y=x*self.pt(1.,28,l,self.primes[l-1])
        require(y.scale()==84 and y.level()==l,'LIFT_METADATA')
        return y
    def unlift(self,y):
        l=y.level(); z=y.rescale()
        require(z.scale()==56 and z.level()==l-1,'UNLIFT_METADATA')
        return z
    def raw_rotate(self,x,k):
        k=int(k)%SLOTS; return x if not k else x << k
    def rotate_slots(self,x,k):
        x=self.sym(x); k=int(k)%SLOTS
        if not k: return x
        require(x.scale() in (56,84),'ROTATION_SCALE_UNSUPPORTED')
        # Already-lifted products preserve their scale and level on rotation.
        if x.scale()==84: return self.raw_rotate(x,k)
        return self.unlift(self.raw_rotate(self.lift(x),k))
    def rot(self,x,k): return self.rotate_slots(x,k*LANES)
    def reduce_lifted(self,x,count):
        require(count>0 and count&(count-1)==0 and count<=WIDTH,'REDUCE_COUNT')
        z=self.lift(x)
        for i in range(count.bit_length()-1): z=z+self.raw_rotate(z,LANES*(1<<i))
        return self.unlift(z)
    def dot(self,x,y,width):
        z=self.mul(x,y); mask=np.zeros(WIDTH); mask[:width]=1.
        return self.reduce_lifted(self.scale(z,mask),WIDTH)
    def periodic_linear(self,x,w,offsets):
        # All baby terms at the same level; one level consumed by scale lift.
        x=self.ready(x,5); l=x.level()-1; baby={}; groups={}
        for k in offsets:
            b=k%16; g=k-b
            if b not in baby: baby[b]=self.mod(self.rot(x,b),l)
            name=f'p{len(self.constants)}'
            self.constants[name]=(np.repeat(periodic_diagonal(w,k,g)[:1024],LANES),float(self.primes[l-1]))
            pt=self.d.PeriodicPlaintextInput(name,scale=28,level=l,period=8192)
            p=baby[b]*pt; groups[g]=p if g not in groups else groups[g]+p
        z=None
        for g,v in groups.items():
            v=self.raw_rotate(v,g*LANES); z=v if z is None else z+v
        return self.unlift(z)
    def diagnostic_diagonal(self,s):
        l=s.level()-1; groups={}; baby={}
        for k,w in diagonals().items():
            g=k-k%16; b=k%16
            if b not in baby: baby[b]=self.mod(self.rot(s,b),l)
            p=baby[b]*self.pt(np.roll(w,g),28,l,self.primes[l-1]); groups[g]=p if g not in groups else groups[g]+p
        y=None
        for g,z in groups.items():
            z=self.raw_rotate(z,g*LANES); y=z if y is None else y+z
        return self.unlift(y)

def decode(B,ref,scale):
    require(isinstance(ref,e.Ref) and ref.ciphertext is not None,'FINAL_CIPHERTEXT_REQUIRED')
    return np.asarray(B.encryptor.decrypt_and_decode(ref.ciphertext,scale))

def elementary(B,case,names):
    lookup={'raw_rotation':'rotate_8','fresh_matched_scale':'rotate_8','fresh_tutorial_scale':'rotate_8','fresh_tutorial_vregs':'rotate_8','lift_rotate_1':'rotate_1','lift_rotate_8':'rotate_8','lift_rotate_negative':'rotate_negative','lift_rotate_128':'rotate_128','lift_low_level':'rotate_low_level','lift_inverse':'inverse','lift_reduce':'reduce_16','lift_diagonal':'diagonal_direct','lift_handoff':'handoff','lift_variance':'variance','bootstrap_normalized':'bootstrap_normalized'}
    raw,want=reference(lookup[case]); l=5 if case=='lift_low_level' else 12
    scale=B.S; factor=1.
    if case.startswith('fresh_'):
        B.input_bits=84; B.S=lifted_scale(scale,B.primes[l-1]) if case=='fresh_matched_scale' else float(2**84)
        if case=='fresh_tutorial_vregs': B.main_vregs=1024
        scale=lowered_scale(B.S,B.primes[l-1])
    B.r.update(input_level=l,input_nominal_bits=B.input_bits,input_numeric_scale=B.S,expected_output_numeric_scale=scale,main_vregs=B.main_vregs)
    B.begin(names[0]); s=B.sym(e.Ref(l,initial=raw))
    if case=='raw_rotation': y=B.raw_rotate(s,8)
    elif case.startswith('fresh_'): y=B.unlift(B.raw_rotate(s,8))
    elif case in ('lift_rotate_8','lift_low_level'): y=B.rot(s,1)
    elif case=='lift_rotate_1': y=B.rotate_slots(s,1)
    elif case=='lift_rotate_negative': y=B.rot(s,-1)
    elif case=='lift_rotate_128': y=B.rot(s,16)
    elif case=='lift_inverse': y=B.rot(B.rot(s,1),-1)
    elif case=='lift_reduce': y=B.reduce_lifted(s,16)
    elif case=='lift_diagonal': y=B.diagnostic_diagonal(s)
    elif case=='lift_handoff': y=B.scale(s,1.)
    elif case=='lift_variance':
        # Keep variance near unity until terminal decoding; 1024 * variance.
        factor=1024.; y=B.shift(B.dot(s,s,1024),factor*1e-6)
    elif case=='bootstrap_normalized':
        gains=np.tile(np.array([1024.,512.,64.,4.,1.,1.,512.,1.]),WIDTH)
        def gain(v,values):
            l=v.level(); name=f'p{len(B.constants)}'; B.constants[name]=(values,float(B.primes[l-1])); pt=B.d.PlaintextInput(name,28,l,scalar=False); return (v*pt).rescale()
        y=gain(B.refresh(gain(s,gains)),1/gains)
    else: raise ValueError(case)
    out=[y]; B.finish(names[0],out)
    if case=='lift_handoff':
        B.begin(names[1]); out=[B.rot(out[0],1)]; B.finish(names[1],out)
    require(B.r['completed_nodes']==len(names),'PARTIAL_NO_DECRYPT'); B.checkpoint('requester_decrypt_final'); t=time.perf_counter()
    m=full_compare(decode(B,out[0],scale)/factor,want); B.r['timing']['decrypt_seconds']=time.perf_counter()-t
    return m

def model(B,case,names,plan,raw,expected,weight):
    if case.startswith('norm'):
        # All eight packed lanes are valid tokens; public calibration bounds.
        v=filled_tokens(raw); rr=normalization_ranges(plan,packed=True,reduce_degree=True)[0]
        require(np.all((np.mean(v*v,axis=1)+plan['eps']>=rr['lo']) & (np.mean(v*v,axis=1)+plan['eps']<=rr['hi'])),'PUBLIC_FIXTURE_OUTSIDE_RANGE')
        B.plan['polynomial_ranges']['probe']=normalized_range(rr)
        B.r['normalized_variance_range']=B.plan['polynomial_ranges']['probe']; B.r['padding']='replicated public tokens'; B.r['variance_gain']=1024.
        B.begin(names[0]); x=B.sym(e.Ref(12,initial=pack(v)))
        variance=B.shift(B.dot(x,x,1024),1024*plan['eps'])
        # rsqrt(1024*v)*32 == rsqrt(v); fold 32 into the public weight.
        inv=ir.refined_rsqrt(variance,B,'probe'); y=B.mul(x,B.scale(inv,weight*32.)); out=[y]; B.finish(names[0],out)
        expected_slots=[pack(v/np.sqrt(np.mean(v*v,axis=1)[:,None]+plan['eps'])*weight)]
    else:
        x=e.Ref(12,initial=periodic_input(raw)); out=None
        for i,name in enumerate(names):
            B.begin(name); offsets=range(i*128,(i+1)*128)
            partial=[B.periodic_linear(x,weight[j:j+1024],offsets) for j in (0,1024)]
            if out is not None: partial=[B.add(old,new) for old,new in zip(out,partial)]
            B.finish(name,partial); out=partial
        expected_slots=[periodic_input(expected[:,j:j+1024]) for j in (0,1024)]
    require(B.r['completed_nodes']==len(names),'PARTIAL_NO_DECRYPT'); B.checkpoint('requester_decrypt_final'); t=time.perf_counter()
    zs=[decode(B,ref,B.S) for ref in out]; actual=np.concatenate([unpack(z.real,4,1024) for z in zs],axis=1)
    m=accuracy(actual,expected); m['slot_checks']=[full_compare(z,w,relative=.01) for z,w in zip(zs,expected_slots)]
    m['accepted']=m['worst_token_relative_l2']<=.01 and m['min_token_cosine']>=.999 and all(s['accepted'] for s in m['slot_checks'])
    m['thresholds']=dict(relative_l2=.01,cosine=.999,full_slot_check=True); B.r['timing']['decrypt_seconds']=time.perf_counter()-t
    return m

def run(a):
    case=a.case; real=case in MODEL; isq=case.startswith('q_lift'); offset=int(case[-1]) if real else 0
    stages=8 if isq else 2 if case=='lift_handoff' else 1
    report=Path('/reports/trial.json'); work=Path('/work'); os.environ['CERIUM_RUNTIME_NUM_ITERS']='1'
    r=e.new_trial(1,offset,8.,stages); r.update(case=case,scope='actual first Qwen node' if real else 'public synthetic elementary arithmetic',cache_refresh=True,rotation_strategy='scale_lift',first_bad_output=None)
    save(report,r); t=time.perf_counter()
    try:
        require(subprocess.check_output(['git','-C','/cerium','rev-parse','HEAD'],text=True).strip()==CERIUM_COMMIT,'CERIUM_COMMIT_DRIFT')
        names=[f'part{i}' for i in range(stages)]; bp=dict(nodes=[dict(out=n) for n in names]); plan=None
        if real:
            f=Path('/fixture'); plan=load(f/'plan.json'); require(plan['revision']==REVISION and len(plan['nodes'])==365,'PLAN_SCOPE'); r['plan_sha256']=ir.digest(plan)
            weight=e.Weights(f/'weights',plan)[plan['nodes'][1 if isq else 0]['weight']].astype(np.float64)
            with np.load(f/'fixtures.npz',allow_pickle=False) as v: raw=v['first_norm' if isq else 'embeddings'][offset].astype(np.float64); expected=v['query' if isq else 'first_norm'][offset].astype(np.float64)
            bp=dict(plan,nodes=bp['nodes'],polynomial_ranges=dict(plan['polynomial_ranges']))
        B=Lifted(bp,work,report,r,a.threads,a.reserve_gib,8.)
        from examples.primes import Primes as tutorial_primes
        r['tutorial_prime_chain_matches']=list(B.primes)==list(tutorial_primes); require(r['tutorial_prime_chain_matches'],'TUTORIAL_PRIME_CHAIN_MISMATCH')
        r['base_numeric_scale']=B.S; r['base_actual_scale_bits']=math.log2(B.S); r['lifted_actual_scale_bits_at_12']=math.log2(lifted_scale(B.S,B.primes[11])); r['bootstrap_scaling_policy']='public fixture only; no production bound proof'
        m=model(B,case,names,plan,raw,expected,weight) if real else elementary(B,case,names)
        r['accuracy']=m; r['first_bad_output']=None if m['accepted'] else case; r['status']='PASS_NODE' if m['accepted'] else 'FAIL_NODE_ACCURACY'; r['phase']='complete'
    except Exception as exc:
        r['status']='LIMIT_DISK' if 'DOCKER_DISK_RESERVE' in str(exc) else 'FRONTIER_NODE'; r['error']=repr(exc); traceback.print_exc()
    finally: r['trial_wall_seconds']=time.perf_counter()-t; save(report,r)
    return 0 if r['status']=='PASS_NODE' else 1

def main():
    p=argparse.ArgumentParser(); p.add_argument('--case',choices=CASES,required=True); p.add_argument('--threads',type=int,default=2); p.add_argument('--reserve-gib',type=int,default=12); return run(p.parse_args())
if __name__=='__main__': raise SystemExit(main())
