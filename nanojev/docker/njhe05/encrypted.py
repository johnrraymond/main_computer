"""Experimental staged Cerium lowering of the complete accepted Qwen IR.
A stage boundary transfers ciphertext objects, never decoded activations.
Local research fixture: requester and worker roles share this Python process.
"""
from __future__ import annotations
import argparse
from collections.abc import Mapping
from contextlib import ExitStack
from dataclasses import dataclass
import gc
import math
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import time
import traceback
import numpy as np
from bench_common import *

# Use the already qualified upstream bootstrap's parameters and plaintext generator.
sys.path.insert(0, '/cerium/benchmarks/bootstrap_32K')
sys.path.insert(0, '/repo')
from tools import nanojev_he_qwen_compiler as ir

@dataclass(eq=False)
class Ref:
    level: int
    ciphertext: object = None
    initial: np.ndarray | None = None

class Weights(Mapping):
    def __init__(self, folder, plan):
        self.folder=Path(folder); self.meta=plan['weights']; self.cache={}
    def __len__(self): return len(self.meta)
    def __iter__(self): return iter(self.meta)
    def __getitem__(self,k):
        if k not in self.cache:
            v=np.load(self.folder/(k+'.npy'),mmap_mode='r',allow_pickle=False)
            m=self.meta[k]
            require(list(v.shape)==m['shape'] and ir.weight_digest(v)==m['sha256'],'PUBLIC_WEIGHT_DIGEST:'+k)
            self.cache[k]=v
        return self.cache[k]

class Backend:
    def __init__(self, plan, work, report_path, report, threads, reserve_gib, refresh_divisor):
        import cerium.dsl as dsl
        import cerium.runtime as rt
        from cerium.compiler import cerium_compile_function
        import bootstrap as boot
        from bootstrap_values import get_bootstrap_runner_inputs
        from primes import Primes
        self.d=dsl; self.rt=rt; self.compile_fn=cerium_compile_function; self.boot=boot
        self.boot_inputs=get_bootstrap_runner_inputs('b33',18)
        self.primes=Primes; self.S=float(Primes[0]*Primes[1])/32
        self.plan=plan; self.work=work; self.report_path=report_path; self.r=report
        self.threads=threads; self.reserve=reserve_gib*1024**3; self.refresh_divisor=refresh_divisor
        self.node_names={n['out'] for n in plan['nodes']}; self.active=None
        t=time.perf_counter()
        # Do not use upstream deterministic tutorial keys.
        rng=random.SystemRandom()
        def key(weight):
            k=[0]*(2*SLOTS)
            for i in rng.sample(range(len(k)),weight): k[i]=rng.choice((-1,1))
            return k
        seed=[rng.getrandbits(32) for _ in range(8)]
        self.context=rt.Context(SLOTS,Primes)
        self.enc_context=rt.CKKSEncryptorContext(self.context,key(SLOTS),key(32),seed)
        self.encryptor=rt.CKKSEncryptor(self.enc_context,seed)
        self.io=rt.IOGenerator(self.context)
        self.r['timing']['context_key_seconds']=time.perf_counter()-t
        self.shared=work/'bootstrap-shared'; self.shared.mkdir()
        self.boot_ready=False
    def checkpoint(self, phase):
        self.r['phase']=phase
        try:
            import resource
            self.r['peak_process_rss_bytes']=int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)*1024
        except ImportError: pass
        try:
            self.r['peak_container_cgroup_memory_bytes']=int(Path('/sys/fs/cgroup/memory.peak').read_text().strip())
        except (OSError,ValueError): pass
        save(self.report_path,self.r)
        require(shutil.disk_usage(self.work).free>=self.reserve,'DOCKER_DISK_RESERVE')
    def begin(self, name):
        if name not in self.node_names: return  # attention sub-head progress
        require(self.active is None,'NESTED_STAGE')
        self.active=name; self.r['current_node']=name; self.checkpoint('lowering')
        self.inputs={}; self.symbols={}; self.constants={}; self.ptcache={}; self.diagcache={}; self.bootstrap_calls=0
        self.t0=time.perf_counter(); self.timing_start=dict(self.r['timing'])
        self.stack=ExitStack(); self.program=self.d.CeriumProgram('nanojev_qwen_stage',rns_bit_size=28,num_gpus=1)
        self.stack.enter_context(self.program)
        # The upstream standalone function uses named inputs/outputs. Its exact
        # circuit is reused with the DSL's callable argument/output interface.
        old_in,old_out=self.boot.CiphertextInput,self.boot.Output
        try:
            self.boot.CiphertextInput=self.d.CiphertextArgument
            self.boot.Output=self.d.FunctionOutput
            self.boot.bootstrap_32K_33_function_single_gpu_init()
            self.boot_fn=getattr(self.boot,'__bootstrap_32K_33_function__')
        finally:
            self.boot.CiphertextInput=old_in; self.boot.Output=old_out
        self.main=self.d.CeriumFunction('main_1gpus',1,0)
        self.stack.enter_context(self.main)
    def sym(self,x):
        if not isinstance(x,Ref): return x
        if x not in self.symbols:
            name=f'x{len(self.inputs)}'; self.inputs[name]=x
            self.symbols[x]=self.d.CiphertextInput(name,scale=56,level=x.level)
        return self.symbols[x]
    def vector(self,x): return np.asarray(x,dtype=np.float64)
    def pt(self, v, bits, level, numeric_scale, cache=None):
        if cache is not None and cache in self.ptcache: return self.ptcache[cache]
        name=f'p{len(self.constants)}'
        if np.isscalar(v):
            raw=float(v); scalar=True
        else:
            a=np.asarray(v,dtype=np.float64)
            require(a.ndim==1 and len(a)<=WIDTH,'PUBLIC_VECTOR_SHAPE')
            raw=np.repeat(np.pad(a,(0,WIDTH-len(a))),LANES); scalar=False
        self.constants[name]=(raw,float(numeric_scale))
        pt=self.d.PlaintextInput(name,bits,level,scalar=scalar)
        if cache is not None: self.ptcache[cache]=pt
        return pt
    def mod(self,x,level):
        require(x.level()>=level,'MODSWITCH_DIRECTION')
        while x.level()>level: x=x.modswitch()
        return x
    def pmul_raw(self,x,v,numeric_scale=None,cache=None):
        level=x.level(); require(level>=3,'PLAINTEXT_MULTIPLY_LEVEL')
        scale=self.primes[level-1] if numeric_scale is None else numeric_scale
        return (x*self.pt(v,28,level,scale,cache)).rescale()
    def refresh(self,x):
        require(x.level()>=3 and x.scale()==56,'BOOTSTRAP_INPUT_LEVEL_OR_SCALE')
        # Fixed public scaling; no secret-dependent branching. The final
        # differential must detect overflow/precision failure. Not certified.
        x=self.pmul_raw(x,1/self.refresh_divisor)
        x=self.mod(x,2)
        y=self.d.CeriumFunctionCall(self.boot_fn,{'x':x})['z']
        require(y.scale()==56 and y.level()>=8,'BOOTSTRAP_OUTPUT_METADATA')
        self.bootstrap_calls+=1
        return self.pmul_raw(y,self.refresh_divisor)
    def ready(self,x,need):
        x=self.sym(x)
        require(x.scale()==56,'CIPHERTEXT_SCALE_MISMATCH')
        return x if x.level()>=need else self.refresh(x)
    def add(self,x,y):
        x,y=self.sym(x),self.sym(y)
        l=min(x.level(),y.level()); return self.mod(x,l)+self.mod(y,l)
    def shift(self,x,s):
        x=self.sym(x); return x+self.pt(s,56,x.level(),self.S)
    def scale(self,x,s):
        x=self.ready(x,4); return self.pmul_raw(x,s)
    def mul(self,x,y):
        if isinstance(y,np.ndarray) or np.isscalar(y): return self.scale(x,y)
        x,y=self.ready(x,6),self.ready(y,6)
        l=min(x.level(),y.level()); x,y=self.mod(x,l),self.mod(y,l)
        z=(x*y).relinearize().doubleRescale()
        # Track actual RNS scaling, not just the nominal DSL exponent.
        actual=self.S*self.S/(self.primes[l-1]*self.primes[l-2])
        return self.pmul_raw(z,1.,self.S*self.primes[z.level()-1]/actual)
    def rot(self,x,k):
        x=self.sym(x); k=(k%WIDTH)*LANES
        return x if k==0 else x << k
    def linear(self,x,w):
        x=self.ready(x,4); l=x.level(); rows,cols=w.shape
        # BSGS on the full padded feature width, with independent SIMD lanes.
        # Rotate each input once per baby step and reuse across giant steps.
        baby={}; groups={}; stride=64
        for k in diagonal_offsets(rows,cols,period=WIDTH):
            b=k%stride; g=k-b
            if b not in baby: baby[b]=self.rot(x,b)
            key=('linear',id(w),l,k)
            if key not in self.diagcache:
                self.diagcache[key]=self.pt(diagonal(w,k,g,period=WIDTH),28,l,self.primes[l-1],key)
            product=baby[b]*self.diagcache[key]
            groups[g]=product if g not in groups else groups[g]+product
        z=None
        for g,v in groups.items():
            v=self.rot(v,g); z=v if z is None else z+v
        return z.rescale()
    def split(self,x,start,width):
        mask=np.zeros(WIDTH); mask[:width]=1.
        return self.scale(self.rot(x,start),mask)
    def join(self,xs,width):
        result=None; mask=np.zeros(WIDTH); mask[:width]=1.
        for j,v in enumerate(xs):
            v=self.rot(self.scale(v,mask),-j*width)
            result=v if result is None else self.add(result,v)
        return result
    def dot(self,x,y,width):
        z=self.mul(x,y); mask=np.zeros(WIDTH); mask[:width]=1.
        z=self.scale(z,mask)
        for i in range(WIDTH.bit_length()-1): z=self.add(z,self.rot(z,1<<i))
        return z
    def rope(self,x,pos,theta,width):
        ang=pos*theta**(-np.arange(0,width,2,dtype=np.float64)/width)
        cos=np.tile(np.cos(ang),2); sin=np.tile(np.sin(ang),2)
        lo=np.r_[-sin[:width//2],np.zeros(width//2)]
        hi=np.r_[np.zeros(width//2),sin[width//2:]]
        return self.add(self.scale(x,cos),self.add(self.scale(self.rot(x,width//2),lo),self.scale(self.rot(x,-width//2),hi)))
    def poly(self,name,x,key):
        r=self.plan['polynomial_ranges'][key]; lo,hi=r['lo'],r['hi']
        c=ir.coefficients(name,lo,hi,r.get('degree',self.plan['degree']))
        t=self.shift(self.scale(x,2/(hi-lo)),-(lo+hi)/(hi-lo))
        # Balanced Chebyshev identities, avoiding an unstable monomial conversion.
        memo={1:t}
        def T(n):
            if n not in memo:
                a=n//2; b=n-a
                p=self.scale(self.mul(T(a),T(b)),2.)
                memo[n]=self.shift(p,-1.) if a==b else self.add(p,self.scale(T(b-a),-1.))
            return memo[n]
        result=None
        for n,v in enumerate(c[1:],1):
            if v==0: continue
            term=self.scale(T(n),float(v)); result=term if result is None else self.add(result,term)
        require(result is not None,'EMPTY_POLYNOMIAL')
        return self.shift(result,float(c[0]))
    def compile_one(self,fn,root,name,vregs):
        os.environ['CERIUM_PRINT_GRAPHS']='0'
        self.compile_fn(fn,1,vregs,128,str(root))
        # The upstream examples Makefile resolves paths relative to examples/.
        cwd=Path('/cerium/examples'); rel=os.path.relpath(root,cwd)
        nvcc=shutil.which('nvcc'); require(nvcc,'NVCC_MISSING')
        args=['make','-C',str(cwd),f'FNAME={name}',f'DIRNAME={rel}',f'NVCC={nvcc}','CUDA_ARCHITECTURES=86']
        subprocess.run(args+['-j1','build_dir','output_dir'],check=True)
        subprocess.run(args+[f'-j{self.threads}','all'],check=True)
        dest=root/'compiled'/name; dest.parent.mkdir(exist_ok=True)
        shutil.copytree(root/name/'output',dest)
        return dest
    def finish(self,name,out):
        require(name==self.active and len(out)==TOKENS,'STAGE_OUTPUT_SHAPE')
        ys=[self.sym(v) for v in out]
        for i,v in enumerate(ys):
            require(v.scale()==56 and v.level()>=3,'STAGE_OUTPUT_LEVEL_OR_SCALE')
            self.d.Output(f'y{i}',v)
        levels=[v.level() for v in ys]; self.stack.close()
        self.r['timing']['lowering_seconds']+=time.perf_counter()-self.t0
        stage=self.work/'active'; stage.mkdir()
        try:
            self.checkpoint('compile'); t=time.perf_counter()
            if self.bootstrap_calls and not self.boot_ready:
                boot_dir=self.compile_one(self.boot_fn,self.shared,'bootstrap_32Kslots_33levels_1gpus',4096)
            else: boot_dir=self.shared/'compiled'/'bootstrap_32Kslots_33levels_1gpus'
            main_dir=self.compile_one(self.main,stage,'main_1gpus',4096)
            if self.bootstrap_calls:
                (stage/'compiled'/boot_dir.name).symlink_to(boot_dir,target_is_directory=True)
            self.r['timing']['compile_seconds']+=time.perf_counter()-t
            self.checkpoint('encode_public_weights_and_keys')
            t=time.perf_counter()
            public=dict(self.constants)
            if self.bootstrap_calls: public.update(self.boot_inputs)
            wrapper=self.rt.RawInputsWrapper(public)
            if self.bootstrap_calls and not self.boot_ready:
                self.io.generate_and_serialize_evalkeys(str(boot_dir/'evalkeys'),str(boot_dir/'program_inputs'),self.enc_context)
                self.io.generate_and_serialize_plaintexts(str(boot_dir/'plaintexts'),str(boot_dir/'program_inputs'),wrapper)
                self.boot_ready=True
                self.r['shared_bootstrap_runtime_bytes']=bytes_under(boot_dir)
                self.r['shared_bootstrap_breakdown']=self.breakdown(boot_dir)
            self.io.generate_and_serialize_evalkeys(str(main_dir/'evalkeys'),str(main_dir/'program_inputs'),self.enc_context)
            self.io.generate_and_serialize_plaintexts(str(main_dir/'plaintexts'),str(main_dir/'program_inputs'),wrapper)
            self.r['timing']['public_encoding_and_evalkeys_seconds']+=time.perf_counter()-t
            runtime_bytes=bytes_under(main_dir)
            breakdown=self.breakdown(main_dir)
            for k,v in breakdown.items(): self.r['runtime_breakdown'][k]+=v
            self.r['sum_generated_runtime_bytes']+=runtime_bytes
            self.r['peak_stage_runtime_bytes']=max(self.r['peak_stage_runtime_bytes'],runtime_bytes+self.r.get('shared_bootstrap_runtime_bytes',0))
            self.checkpoint('ciphertext_input')
            fresh={k:(v.initial,self.S) for k,v in self.inputs.items() if v.ciphertext is None}
            if fresh:
                require(len(fresh)==len(self.inputs) and self.r['completed_nodes']==0,'UNEXPECTED_PLAINTEXT_AT_STAGE_BOUNDARY')
                t=time.perf_counter(); wrap=self.rt.RawInputsWrapper(fresh)
                cpath=stage/'request_ciphertexts'
                self.io.generate_and_serialize_ciphertexts(str(cpath),str(main_dir/'program_inputs'),wrap,self.enc_context)
                self.r['request_ciphertext_bytes']=bytes_under(cpath) if cpath.is_dir() else cpath.stat().st_size
                self.r['timing']['encrypt_seconds']+=time.perf_counter()-t
                t=time.perf_counter(); initial=self.io.deserialize_ciphertexts(self.context,str(cpath))
                for k,v in self.inputs.items(): v.ciphertext=initial[k]; v.initial=None
                self.r['timing']['worker_seconds']+=time.perf_counter()-t
                del wrap,initial,fresh
            encrypted={k:v.ciphertext for k,v in self.inputs.items()}
            require(all(v is not None for v in encrypted.values()),'MISSING_CIPHERTEXT')
            self.checkpoint('worker_load'); t=time.perf_counter()
            program=self.rt.FusedKernelProgram(self.context,str(stage/'compiled'),'main_1gpus')
            funcs=program.make_program(1,{'default':{'use_cudagraph':'False'},'main_1gpus':{'use_cudagraph':'False'}},wrapper)
            self.r['timing']['worker_load_seconds']+=time.perf_counter()-t
            self.checkpoint('worker_evaluate'); t=time.perf_counter()
            entry=funcs['main_1gpus']
            entry.copy_ciphertext_inputs_to_gpu(str(main_dir/'inputs'),1,encrypted)
            program.run()
            result=entry.get_program_outputs()
            carry=[Ref(levels[i],ciphertext=result[f'y{i}']) for i in range(TOKENS)]
            self.r['timing']['worker_seconds']+=time.perf_counter()-t
            # The IR interpreter stores the same list; replace its symbolic
            # values with ciphertext handles before any subsequent node.
            out[:]=carry
            self.r['completed_nodes']+=1; self.r['bootstrap_calls']+=self.bootstrap_calls
            self.r['nodes'].append(dict(node=name,output_levels=levels,bootstrap_calls=self.bootstrap_calls,runtime_bytes=runtime_bytes,runtime_breakdown=breakdown,worker_seconds_total=self.r['timing']['worker_seconds'],timing={k:self.r['timing'][k]-self.timing_start[k] for k in self.r['timing']}))
            self.checkpoint('stage_complete')
            del result,entry,funcs,program,wrapper,public,encrypted
            print('NJHE05 NODE',self.r['completed_nodes'],name,'PASS_ENCRYPTED_EXECUTION',flush=True)
        finally:
            # Only this run's active-stage workspace, never the qualified checkout.
            self.inputs.clear(); self.symbols.clear(); self.constants.clear(); self.ptcache.clear(); self.diagcache.clear()
            self.active=None; self.main=None; self.program=None; self.boot_fn=None
            gc.collect(); shutil.rmtree(stage,ignore_errors=True)
    @staticmethod
    def breakdown(folder):
        def size(p): return bytes_under(p) if p.is_dir() else p.stat().st_size if p.is_file() else 0
        keys=size(folder/'evalkeys'); pts=size(folder/'plaintexts'); total=bytes_under(folder)
        return dict(evalkeys_bytes=keys,encoded_plaintexts_bytes=pts,library_and_metadata_bytes=total-keys-pts)
    def decode_final(self,outputs,batch,*,expected_nodes=365):
        require(self.r['completed_nodes']==expected_nodes,'INCOMPLETE_GRAPH_NO_DECRYPT')
        self.checkpoint('requester_decrypt_final'); t=time.perf_counter()
        decoded=[]
        for v in outputs:
            require(isinstance(v,Ref) and v.ciphertext is not None,'FINAL_CIPHERTEXT_MISSING')
            z=np.asarray(self.encryptor.decrypt_and_decode(v.ciphertext,self.S))
            require(np.isfinite(z).all(),'DECRYPT_NONFINITE')
            decoded.append(unpack(z.real,batch,1024))
        self.r['timing']['decrypt_seconds']=time.perf_counter()-t
        return np.stack(decoded,axis=1)

def new_trial(batch,offset,divisor,total=365):
    return dict(status='RUNNING',batch=batch,offset=offset,completed_nodes=0,total_nodes=total,intermediate_decryptions=0,bootstrap_calls=0,nodes=[],phase='preflight',sum_generated_runtime_bytes=0,peak_stage_runtime_bytes=0,runtime_breakdown=dict(evalkeys_bytes=0,encoded_plaintexts_bytes=0,library_and_metadata_bytes=0),security_audit='NOT_PERFORMED',requester_worker_process_isolation=False,bootstrap_public_divisor=divisor,packing={'slots':SLOTS,'feature_width':WIDTH,'independent_requests':LANES,'ciphertext_per_token':True},timing={k:0. for k in ('context_key_seconds','lowering_seconds','compile_seconds','public_encoding_and_evalkeys_seconds','encrypt_seconds','worker_load_seconds','worker_seconds','decrypt_seconds')})

def handoff_preflight(plan,work,reports,args):
    # Independent, tiny ciphertext-only carry across two generated programs.
    # Include a called bootstrap (the standalone qualification is insufficient
    # evidence for the function-call ABI). This is NOT a model inference result.
    p=work/'handoff'; p.mkdir(); dest=reports/'handoff.json'
    r=new_trial(1,0,args.refresh_divisor,2); r['scope']='diagnostic only; not a backbone pass'
    save(dest,r)
    try:
        B=Backend(dict(plan,nodes=[dict(out='handoff_a'),dict(out='handoff_b')]),p,dest,r,args.threads,args.reserve_gib,args.refresh_divisor)
        rng=np.random.default_rng(405); original=rng.uniform(-1,1,(1,TOKENS,1024))
        xs=[Ref(12,initial=pack(original[:,i,:])) for i in range(TOKENS)]
        B.begin('handoff_a'); out=[B.scale(x,.5) for x in xs]; B.finish('handoff_a',out)
        B.begin('handoff_b'); out2=[B.scale(B.refresh(B.sym(x)),2.) for x in out]; B.finish('handoff_b',out2)
        actual=B.decode_final(out2,1,expected_nodes=2); r['accuracy']=accuracy(actual,original)
        require(r['accuracy']['accepted'],'CIPHERTEXT_HANDOFF_DIFFERENTIAL')
        r['status']='PASS_CIPHERTEXT_HANDOFF_WITH_BOOTSTRAP'; r['phase']='complete'; save(dest,r)
        del B,out,out2,xs; gc.collect()
        return r
    except Exception as exc:
        r['status']='FAIL_HANDOFF'; r['error']=repr(exc); save(dest,r); raise
    finally: shutil.rmtree(p,ignore_errors=True)

def main():
    p=argparse.ArgumentParser(); p.add_argument('--batch',type=int,required=True); p.add_argument('--offset',type=int,default=0); p.add_argument('--threads',type=int,default=2); p.add_argument('--reserve-gib',type=int,default=12); p.add_argument('--refresh-divisor',type=float,default=64.)
    a=p.parse_args(); require(1<=a.batch<=LANES and a.refresh_divisor>=1,'BENCHMARK_ARGUMENTS')
    report=Path('/reports/trial.json'); work=Path('/work'); scratch=Path('/fixture')
    os.environ['CERIUM_RUNTIME_NUM_ITERS']='1'
    r=new_trial(a.batch,a.offset,a.refresh_divisor)
    r['response_ciphertext_wire_bytes']=None
    r['response_ciphertext_wire_bytes_note']='Final ciphertext returned in-process; independent worker transport serialization not yet admitted.'
    save(report,r); t=time.perf_counter()
    try:
        require(subprocess.check_output(['git','-C','/cerium','rev-parse','HEAD'],text=True).strip()==CERIUM_COMMIT,'CERIUM_COMMIT_DRIFT')
        plan=load(scratch/'plan.json'); require(plan['layers']==28 and len(plan['nodes'])==365 and plan['sequence_tokens']==TOKENS and plan['revision']==REVISION,'FULL_PLAN_REQUIRED')
        r['plan_sha256']=ir.digest(plan)
        r['phase']='ciphertext_handoff_preflight'; save(report,r)
        r['handoff_preflight']=handoff_preflight(plan,work,report.parent,a)
        r['phase']='handoff_pass'; save(report,r)
        with np.load(scratch/'fixtures.npz',allow_pickle=False) as fixtures:
            ids=(np.arange(a.batch)+a.offset)%len(fixtures['embeddings']); embeds=fixtures['embeddings'][ids]; reference=fixtures['reference'][ids]
        B=Backend(plan,work,report,r,a.threads,a.reserve_gib,a.refresh_divisor)
        xs=[Ref(12,initial=pack(embeds[:,i,:])) for i in range(TOKENS)]
        result=ir.execute(plan,Weights(scratch/'weights',plan),xs,B,progress=B.begin,observe=B.finish)
        actual=B.decode_final(result,a.batch); r['accuracy']=accuracy(actual,reference)
        r['status']='PASS_FULL' if r['accuracy']['accepted'] else 'FAIL_FULL_ACCURACY'
        r['phase']='complete'; r['sum_generated_runtime_bytes']+=r.get('shared_bootstrap_runtime_bytes',0)
        for k,v in r.get('shared_bootstrap_breakdown',{}).items(): r['runtime_breakdown'][k]+=v
    except Exception as exc:
        r['status']='LIMIT_DISK' if 'DOCKER_DISK_RESERVE' in str(exc) else 'FRONTIER_ENCRYPTED'; r['error']=repr(exc); traceback.print_exc()
    finally:
        r['trial_wall_seconds']=time.perf_counter()-t; save(report,r)
    print('NJHE05',r['status'],r['completed_nodes'],r.get('current_node'),flush=True)
    return 0 if r['status']=='PASS_FULL' else 1

if __name__=='__main__': raise SystemExit(main())
