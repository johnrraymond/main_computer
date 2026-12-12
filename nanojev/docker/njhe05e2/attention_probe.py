"""NJHE05E2: isolated live GPU attention experiments, terminal decryption only."""
import argparse, gc, os, sys, time, traceback, subprocess
from pathlib import Path
sys.path[:0]=['/repair','/bench','/repo/docker/njhe05e1','/repo','/repo/docker/njhe05d','/repo/docker/njhe05c','/repo/docker/njhe05b','/repo/docker/njhe05a','/baseline']
import encrypted as e
from bench_common import require, save, load, accuracy, REVISION, CERIUM_COMMIT
from probe_scale import Lifted
from arithmetic_math import compare as full_compare
from tools import nanojev_he_qwen_compiler as ir
from block_algebra import BlockAlgebra
from telemetry import emit, progress, finish_report
from attention_algebra import PackedAttention, run_packed
from attention_math import *

def gpu_snapshot():
    try:
        s=subprocess.check_output(['nvidia-smi','--id=0','--query-gpu=memory.used,memory.free','--format=csv,noheader,nounits'],text=True,timeout=5).strip().split(','); return {'used_bytes':int(s[0])*1024**2,'free_bytes':int(s[1])*1024**2}
    except (OSError,ValueError,IndexError,subprocess.SubprocessError): return None

class Backend(PackedAttention,BlockAlgebra,Lifted):
    def compile_one(self,fn,root,name,vregs):
        if name.startswith('bootstrap'): vregs=self.bootstrap_vregs
        self.r.setdefault('compiled_register_profiles',[]).append(dict(node=self.r.get('current_node'),program=name,vregs=self.main_vregs if name=='main_1gpus' else vregs))
        return super().compile_one(fn,root,name,vregs)
    def checkpoint(self,phase):
        result=super().checkpoint(phase); stamp=(self.r.get('current_node'),self.r.get('phase'),self.r.get('completed_nodes'))
        if stamp!=getattr(self,'_last_telemetry',None):
            if phase in ('worker_load','worker_evaluate','stage_complete'):
                sample=dict(node=stamp[0],phase=phase,gpu=gpu_snapshot()); self.r.setdefault('gpu_lifecycle',[]).append(sample); print('NJHE05E2_GPU',sample,flush=True)
            emit('progress',progress(self.r)); self._last_telemetry=stamp
        return result
    def finish(self,name,out):
        super().finish(name,out)
        before=gpu_snapshot(); gc.collect(); after=gpu_snapshot()
        sample=dict(node=name,phase='after_finish_gc',before=before,after=after); self.r.setdefault('gpu_lifecycle',[]).append(sample); print('NJHE05E2_GPU',sample,flush=True)

def decode(B,x):
    require(isinstance(x,e.Ref) and x.ciphertext is not None,'FINAL_CIPHERTEXT_REQUIRED'); return np.asarray(B.encryptor.decrypt_and_decode(x.ciphertext,B.S))

def profile(B,scores,cycles):
    p,want=profile_inputs(scores); # same numerical predecessor for each replay; independent from full block
    inputs=[e.Ref(5,initial=full_slots(np.repeat(p[:,j:j+1],128,axis=1))) for j in range(4)]
    results=[]
    for name in schedule('profile',cycles=cycles):
        B.begin(name); out=B.probabilities(inputs,specs(6)['square']); B.finish(name,out); results.append(out)
    require(B.r['completed_nodes']==cycles and B.r['intermediate_decryptions']==0,'PARTIAL_NO_DECRYPT')
    B.checkpoint('requester_decrypt_final'); t=time.perf_counter(); checks=[]
    for out in results:
        # Compare every slot in every output, across the complete key distribution.
        z=np.stack([decode(B,x) for x in out]); w=np.stack([full_slots(np.repeat(want[:,j:j+1],128,axis=1)) for j in range(4)]); checks.append(distribution_compare(z,w))
    B.r['timing']['decrypt_seconds']=time.perf_counter()-t
    return dict(accepted=all(c['accepted'] for c in checks) and B.r['bootstrap_calls']>0,checks=checks,bootstrap_exercised=B.r['bootstrap_calls']>0,worst_relative_l2=max(c['worst_relative_l2'] for c in checks))

def distribution_compare(z,w):
    z=np.asarray(z).reshape(-1,LANES); w=np.asarray(w).reshape(-1,LANES); rows=[]
    for lane in range(LANES):
        x=z[:,lane]; y=w[:,lane]; err=np.abs(x-y); n=float(np.linalg.norm(y)); m=float(np.max(np.abs(y))); l2=float(np.linalg.norm(err)); mx=float(err.max()); ok=bool(np.isfinite(x).all() and l2<=.01*n+1e-7*np.sqrt(len(y)) and mx<=.01*m+1e-7)
        rows.append(dict(lane=lane,relative_l2=l2/n if n else None,max_abs=mx,accepted=ok))
    return dict(accepted=all(r['accepted'] for r in rows),lanes=rows,worst_relative_l2=max((r['relative_l2'] for r in rows if r['relative_l2'] is not None),default=0.))

def run(a):
    work=Path('/work'); report=work/'telemetry'/'trial.json'; report.parent.mkdir(); f=Path('/fixture'); os.environ['CERIUM_RUNTIME_NUM_ITERS']='1'; names=schedule(a.kind,a.rounds,a.cycles)
    r=e.new_trial(1,a.offset,8.,len(names)); r.update(case=a.case,kind=a.kind,rounds=a.rounds,method=a.method,main_vregs=a.main_vregs,bootstrap_vregs=a.bootstrap_vregs,cache_refresh=True,terminal_checks_only=True,public_polynomials=specs(a.rounds),scope='isolated probability square' if a.kind=='profile' else 'encrypted post-head-normalization/RoPE Q,K and V to attention context',gpu_lifecycle=[],compiled_register_profiles=[])
    save(report,r); emit('progress',progress(r)); start=time.perf_counter()
    try:
        require(subprocess.check_output(['git','-C','/cerium','rev-parse','HEAD'],text=True).strip()==CERIUM_COMMIT,'CERIUM_COMMIT_DRIFT'); plan=load(f/'plan.json'); require(plan['revision']==REVISION and len(plan['nodes'])==365,'PLAN_SCOPE'); r['plan_sha256']=ir.digest(plan)
        W=e.Weights(f/'weights',plan); W={k:W['layers.0.'+k].astype(np.float64) for k in ('q_norm','k_norm')}
        with np.load(f/'fixtures.npz',allow_pickle=False) as z: raw={k:z[k][a.offset] for k in ('q','k','v')}; native=z['attn'][a.offset]
        q,k,v=prepare_qkv(raw,W,plan['theta'],plan['eps']); scores,p,c=reference(q,k,v); pp=approximate(scores,a.rounds,a.method); appr=float(np.max(np.abs(pp-p))); referr=accuracy(c.reshape(4,2048),native); r.update(public_max_score=float(np.max(np.abs(scores))),public_probability_approximation_max_abs=appr,public_context_reference=referr); require(appr<=.001 and referr['worst_token_relative_l2']<=1e-4,'PUBLIC_REFERENCE_GATE')
        bp=dict(plan,nodes=[dict(out=n) for n in names],polynomial_ranges=dict(plan['polynomial_ranges'])); B=Backend(bp,work,report,r,a.threads,a.reserve_gib,8.); B.main_vregs=a.main_vregs; B.bootstrap_vregs=a.bootstrap_vregs
        if a.kind=='profile': m=profile(B,scores,a.cycles)
        else:
            out,ctx=run_packed(B,q,k,v,a.rounds,e.Ref,a.method); require(r['completed_nodes']==len(names) and r['intermediate_decryptions']==0,'PARTIAL_NO_DECRYPT'); B.checkpoint('requester_decrypt_final'); t=time.perf_counter()
            z=decode(B,out); y=decode(B,ctx); prob=full_compare(z,pack_probs(p),relative=.01); context=full_compare(y,pack_heads(c),relative=.01); actual=unpack_heads(y.real).reshape(4,2048); m=accuracy(actual,native); m['probability_slot_checks']=prob; m['context_slot_checks']=context; m['max_masked_probability_abs']=float(np.max(np.abs(z[causal_slots()==0]))); m['accepted']=bool(m['worst_token_relative_l2']<=.01 and m['min_token_cosine']>=.999 and prob['accepted'] and context['accepted']); r['timing']['decrypt_seconds']=time.perf_counter()-t
        # A register profile is admitted only if both requested programs were actually compiled as requested.
        builds=r['compiled_register_profiles']; require(any(x['program']=='main_1gpus' for x in builds),'MAIN_PROFILE_NOT_EXERCISED'); require(any(x['program'].startswith('bootstrap') for x in builds) if a.kind=='profile' else True,'BOOTSTRAP_PROFILE_NOT_EXERCISED')
        r['accuracy']=m; r['status']='PASS_NODE' if m['accepted'] else 'FAIL_NODE_ACCURACY'; r['phase']='complete'
    except Exception as exc:
        r['status']='LIMIT_DISK' if 'DOCKER_DISK_RESERVE' in str(exc) else 'FRONTIER_NODE'; r['error']=repr(exc); traceback.print_exc()
    finally: r['trial_wall_seconds']=time.perf_counter()-start; finish_report(r,save,report)
    return 0 if r['status']=='PASS_NODE' else 1

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--kind',choices=('profile','packed'),required=True); p.add_argument('--case',required=True); p.add_argument('--offset',type=int,choices=(0,1),required=True); p.add_argument('--rounds',type=int,choices=(5,6),default=6); p.add_argument('--method',choices=('chebyshev','newton','early'),default='chebyshev'); p.add_argument('--cycles',type=int,default=3); p.add_argument('--main-vregs',type=int,required=True); p.add_argument('--bootstrap-vregs',type=int,required=True); p.add_argument('--threads',type=int,default=2); p.add_argument('--reserve-gib',type=int,default=12); raise SystemExit(run(p.parse_args()))
