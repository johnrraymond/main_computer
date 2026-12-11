"""NJHE05E5: isolated live GPU attention experiments, terminal decryption only."""
import argparse, gc, os, sys, time, traceback, subprocess, hashlib
from pathlib import Path
sys.path[:0]=['/repair','/bench','/repo/docker/njhe05e4','/repo/docker/njhe05e3','/repo/docker/njhe05e2','/repo/docker/njhe05e1','/repo','/repo/docker/njhe05d','/repo/docker/njhe05c','/repo/docker/njhe05b','/repo/docker/njhe05a','/baseline']
import encrypted as e
from bench_common import require, save, load, accuracy, REVISION, CERIUM_COMMIT
from probe_scale import Lifted
from arithmetic_math import compare as full_compare
from tools import nanojev_he_qwen_compiler as ir
from block_algebra import BlockAlgebra
from telemetry import emit, progress, finish_report
from depth_algebra import DepthAttention, run_depth
from depth_math import METHODS, policy, approximate_depth, rounds_for
from attention_math import *

def gpu_snapshot():
    try:
        s=subprocess.check_output(['nvidia-smi','--id=0','--query-gpu=memory.used,memory.free','--format=csv,noheader,nounits'],text=True,timeout=5).strip().split(','); return {'used_bytes':int(s[0])*1024**2,'free_bytes':int(s[1])*1024**2}
    except (OSError,ValueError,IndexError,subprocess.SubprocessError): return None

class Backend(DepthAttention,BlockAlgebra,Lifted):
    def compile_one(self,fn,root,name,vregs):
        if name.startswith('bootstrap'): vregs=self.bootstrap_vregs
        self.r.setdefault('compiled_register_profiles',[]).append(dict(node=self.r.get('current_node'),program=name,vregs=self.main_vregs if name=='main_1gpus' else vregs))
        return super().compile_one(fn,root,name,vregs)
    def checkpoint(self,phase):
        result=super().checkpoint(phase); stamp=(self.r.get('current_node'),self.r.get('phase'),self.r.get('completed_nodes'))
        if stamp!=getattr(self,'_last_telemetry',None):
            if phase in ('worker_load','worker_evaluate','stage_complete'):
                sample=dict(node=stamp[0],phase=phase,gpu=gpu_snapshot()); self.r.setdefault('gpu_lifecycle',[]).append(sample); print('NJHE05E5_GPU',sample,flush=True)
            emit('progress',progress(self.r)); self._last_telemetry=stamp
        return result
    def finish(self,name,out):
        super().finish(name,out)
        before=gpu_snapshot(); gc.collect(); after=gpu_snapshot()
        sample=dict(node=name,phase='after_finish_gc',before=before,after=after); self.r.setdefault('gpu_lifecycle',[]).append(sample); print('NJHE05E5_GPU',sample,flush=True)

def decode(B,x):
    require(isinstance(x,e.Ref) and x.ciphertext is not None,'FINAL_CIPHERTEXT_REQUIRED'); return np.asarray(B.encryptor.decrypt_and_decode(x.ciphertext,B.S))

def run(a):
    work=Path('/work'); report=work/'telemetry'/'trial.json'; report.parent.mkdir(); f=Path('/fixture'); os.environ['CERIUM_RUNTIME_NUM_ITERS']='1'; require(a.rounds==rounds_for(a.method),'METHOD_ROUNDS'); names=schedule(a.kind,a.rounds,a.cycles)
    r=e.new_trial(1,a.offset,8.,len(names)); r.update(case=a.case,kind=a.kind,rounds=a.rounds,method=a.method,main_vregs=a.main_vregs,bootstrap_vregs=a.bootstrap_vregs,cache_refresh=True,terminal_checks_only=True,public_polynomials=policy(a.method),scope='encrypted post-head-normalization/RoPE Q,K and V to attention context',gpu_lifecycle=[],compiled_register_profiles=[])
    r['packing']=dict(slots=SLOTS,feature_width=WIDTH,physical_lanes=LANES,distinct_tokens=4,replicated_tokens=True,independent_requests=1,attention_heads=HEADS,key_positions=4); save(report,r); emit('progress',progress(r)); start=time.perf_counter()
    try:
        require(subprocess.check_output(['git','-C','/cerium','rev-parse','HEAD'],text=True).strip()==CERIUM_COMMIT,'CERIUM_COMMIT_DRIFT'); plan=load(f/'plan.json'); require(plan['revision']==REVISION and len(plan['nodes'])==365,'PLAN_SCOPE'); r['plan_sha256']=ir.digest(plan)
        W=e.Weights(f/'weights',plan); W={k:W['layers.0.'+k].astype(np.float64) for k in ('q_norm','k_norm')}
        with np.load(f/'fixtures.npz',allow_pickle=False) as z: raw={k:z[k][a.offset] for k in ('q','k','v')}; native=z['attn'][a.offset]
        r['input_sha256']=hashlib.sha256(b''.join(np.ascontiguousarray(raw[name]).tobytes() for name in ('q','k','v'))).hexdigest(); q,k,v=prepare_qkv(raw,W,plan['theta'],plan['eps']); scores,p,c=reference(q,k,v); pp,domains=approximate_depth(scores,a.method); r['public_normalization_domains']=domains; appr=float(np.max(np.abs(pp-p))); referr=accuracy(c.reshape(4,2048),native); r.update(public_max_score=float(np.max(np.abs(scores))),public_probability_approximation_max_abs=appr,public_context_reference=referr); require(appr<=.001 and referr['worst_token_relative_l2']<=1e-4,'PUBLIC_REFERENCE_GATE')
        bp=dict(plan,nodes=[dict(out=n) for n in names],polynomial_ranges=dict(plan['polynomial_ranges'])); B=Backend(bp,work,report,r,a.threads,a.reserve_gib,8.); B.main_vregs=a.main_vregs; B.bootstrap_vregs=a.bootstrap_vregs
        out,ctx,carried_v=run_depth(B,q,k,v,a.method,e.Ref,is_ciphertext=lambda x:isinstance(x,e.Ref) and x.ciphertext is not None,record=r); require(r['completed_nodes']==len(names) and r['intermediate_decryptions']==0,'PARTIAL_NO_DECRYPT'); B.checkpoint('requester_decrypt_final'); t=time.perf_counter()
        z=decode(B,out); y=decode(B,ctx); vc=full_compare(decode(B,carried_v),pack_heads(v),relative=.01); prob=full_compare(z,pack_probs(p),relative=.01); context=full_compare(y,pack_heads(c),relative=.01); actual=unpack_heads(y.real).reshape(4,2048); m=accuracy(actual,native); m['v_identity_slot_checks']=vc; m['probability_slot_checks']=prob; m['context_slot_checks']=context; m['max_masked_probability_abs']=float(np.max(np.abs(z[causal_slots()==0]))); m['accepted']=bool(m['worst_token_relative_l2']<=.01 and m['min_token_cosine']>=.999 and prob['accepted'] and context['accepted'] and vc['accepted']); r['timing']['decrypt_seconds']=time.perf_counter()-t
        # A register profile is admitted only if both requested programs were actually compiled as requested.
        builds=r['compiled_register_profiles']; require(any(x['program']=='main_1gpus' for x in builds),'MAIN_PROFILE_NOT_EXERCISED'); require(r['bootstrap_calls']==0 or any(x['program'].startswith('bootstrap') for x in builds),'BOOTSTRAP_PROFILE_NOT_EXERCISED'); require(all(x['vregs']==(a.bootstrap_vregs if x['program'].startswith('bootstrap') else a.main_vregs) for x in builds),'REGISTER_PROFILE_MISMATCH')
        r['accuracy']=m; r['status']='PASS_NODE' if m['accepted'] else 'FAIL_NODE_ACCURACY'; r['phase']='complete'
    except Exception as exc:
        r['status']='LIMIT_DISK' if 'DOCKER_DISK_RESERVE' in str(exc) else 'FRONTIER_NODE'; r['error']=repr(exc); traceback.print_exc()
    finally: r['trial_wall_seconds']=time.perf_counter()-start; finish_report(r,save,report)
    return 0 if r['status']=='PASS_NODE' else 1

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--kind',choices=('packed',),required=True); p.add_argument('--case',required=True); p.add_argument('--offset',type=int,choices=(0,1),required=True); p.add_argument('--rounds',type=int,choices=(5,6),default=6); p.add_argument('--method',choices=METHODS,default='early6'); p.add_argument('--cycles',type=int,default=3); p.add_argument('--main-vregs',type=int,required=True); p.add_argument('--bootstrap-vregs',type=int,required=True); p.add_argument('--threads',type=int,default=2); p.add_argument('--reserve-gib',type=int,default=12); raise SystemExit(run(p.parse_args()))
