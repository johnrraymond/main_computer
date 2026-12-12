"""NJHE05E11C2: apply an admitted joint arithmetic and refresh schedule."""
import argparse, gc, os, sys, time, traceback, subprocess, hashlib
from pathlib import Path
sys.path[:0]=['/repair','/repo/docker/njhe05e11c1','/repo/docker/njhe05e11c','/repo/docker/njhe05e4','/repo/docker/njhe05e6','/bench','/repo/docker/njhe05e3','/repo/docker/njhe05e2','/repo/docker/njhe05e1','/repo','/repo/docker/njhe05d','/repo/docker/njhe05c','/repo/docker/njhe05b','/repo/docker/njhe05a','/baseline']
import encrypted as e
from bench_common import require, save, load, accuracy, REVISION, CERIUM_COMMIT
from probe_scale import Lifted
from arithmetic_math import compare as full_compare
from tools import nanojev_he_qwen_compiler as ir
from block_algebra import BlockAlgebra
from telemetry import emit, progress, finish_report
from speed_algebra import FastAttention, run_fast
from speed_math import METHODS, policy, approximate_speed
from attention_math import *

def gpu_snapshot():
    try:
        s=subprocess.check_output(['nvidia-smi','--id=0','--query-gpu=memory.used,memory.free','--format=csv,noheader,nounits'],text=True,timeout=5).strip().split(','); return {'used_bytes':int(s[0])*1024**2,'free_bytes':int(s[1])*1024**2}
    except (OSError,ValueError,IndexError,subprocess.SubprocessError): return None

from speed_probe import Backend as QualifiedBackend
from reduction_algebra import ReductionAlgebra, run_reduction
from reduction_math import METHODS, RAW_METHODS, raw_policy
from level_ledger import Ledger, reconcile
from source_guard import verify

from joint_algebra import JointAlgebra
from joint_math import joint_policy, approximate
from joint_run import run_joint
from joint_planner import schedule_id,STAGES,compare_trace,build
from joint_guard import identity

class Backend(Ledger,JointAlgebra,ReductionAlgebra,QualifiedBackend):
    def begin(self,name):
        super().begin(name)
        self.choice=self.scheduled.get(name,{}).get('choice',{})
    def finish(self,name,out):
        # The compiler is not invoked for a divergent stage. This guard uses
        # the real DSL's nominal metadata and the actual refresh-call counter.
        row=self.scheduled.get(name)
        if row is not None:
            levels=[self.sym(x).level() for x in out]
            require(levels==[row['output_level']] and self.bootstrap_calls==row['bootstraps'],'GLOBAL_PREDICTION_DIVERGENCE:'+name+':'+str((levels,self.bootstrap_calls)))
            self.r['schedule_checked_stages'].append(name)
        else:
            require(self.bootstrap_calls==0,'UNPLANNED_BOOTSTRAP:'+name)
        super().finish(name,out)

def decode(B,x):
    require(isinstance(x,e.Ref) and x.ciphertext is not None,'FINAL_CIPHERTEXT_REQUIRED'); return np.asarray(B.encryptor.decrypt_and_decode(x.ciphertext,B.S))

def run(a):
    work=Path('/work'); report=work/'telemetry'/'trial.json'; report.parent.mkdir(); f=Path('/fixture'); os.environ['CERIUM_RUNTIME_NUM_ITERS']='1'; names=schedule(a.kind,a.rounds,a.cycles)
    r=e.new_trial(1,a.offset,8.,len(names)); r.update(case=a.case,kind=a.kind,rounds=a.rounds,method=a.method,main_vregs=a.main_vregs,bootstrap_vregs=a.bootstrap_vregs,cache_refresh=True,terminal_checks_only=True,public_polynomials=joint_policy(),raw_policy=None,level_ledger=[],scope='encrypted post-head-normalization/RoPE Q,K and V to attention context',gpu_lifecycle=[],compiled_register_profiles=[])
    r['packing']=dict(slots=SLOTS,feature_width=WIDTH,physical_lanes=LANES,distinct_tokens=4,replicated_tokens=True,independent_requests=1,attention_heads=HEADS,key_positions=4); save(report,r); emit('progress',progress(r)); start=time.perf_counter()
    try:
        r['source_identity']=verify('/repo/docker'); r['schedule_source_identity']=identity('/repo/docker'); selected=load(f/'schedules.json')['candidates'][a.method]; require(selected==build()['candidates'][a.method] and selected['sha256']==schedule_id(selected['stages']) and selected['predicted_bootstraps']<10,'GLOBAL_PLAN_IDENTITY'); r['global_schedule']=selected; r['schedule_checked_stages']=[]; require(subprocess.check_output(['git','-C','/cerium','rev-parse','HEAD'],text=True).strip()==CERIUM_COMMIT,'CERIUM_COMMIT_DRIFT'); plan=load(f/'plan.json'); require(plan['revision']==REVISION and len(plan['nodes'])==365,'PLAN_SCOPE'); r['plan_sha256']=ir.digest(plan)
        W=e.Weights(f/'weights',plan); W={k:W['layers.0.'+k].astype(np.float64) for k in ('q_norm','k_norm')}
        with np.load(f/'fixtures.npz',allow_pickle=False) as z: raw={k:z[k][a.offset] for k in ('q','k','v')}; native=z['attn'][a.offset]
        r['input_sha256']=hashlib.sha256(b''.join(np.ascontiguousarray(raw[name]).tobytes() for name in ('q','k','v'))).hexdigest(); q,k,v=prepare_qkv(raw,W,plan['theta'],plan['eps']); scores,p,c=reference(q,k,v); pp,domains=approximate(scores); r['public_normalization_domains']=domains; appr=float(np.max(np.abs(pp-p))); referr=accuracy(c.reshape(4,2048),native); r.update(public_max_score=float(np.max(np.abs(scores))),public_probability_approximation_max_abs=appr,public_context_reference=referr); require(appr<=.001 and referr['worst_token_relative_l2']<=1e-4,'PUBLIC_REFERENCE_GATE')
        bp=dict(plan,nodes=[dict(out=n) for n in names],polynomial_ranges=dict(plan['polynomial_ranges'])); B=Backend(bp,work,report,r,a.threads,a.reserve_gib,8.); B.main_vregs=a.main_vregs; B.bootstrap_vregs=a.bootstrap_vregs; B.scheduled={x['node']:x for x in selected['stages']}
        out,ctx,carried_v=run_joint(B,q,k,v,e.Ref,is_ciphertext=lambda x:isinstance(x,e.Ref) and x.ciphertext is not None,record=r); require(r['completed_nodes']==len(names) and r['intermediate_decryptions']==0,'PARTIAL_NO_DECRYPT'); B.checkpoint('requester_decrypt_final'); t=time.perf_counter()
        z=decode(B,out); y=decode(B,ctx); vc=full_compare(decode(B,carried_v),pack_heads(v),relative=.01); prob=full_compare(z,pack_probs(p),relative=.01); context=full_compare(y,pack_heads(c),relative=.01); actual=unpack_heads(y.real).reshape(4,2048); m=accuracy(actual,native); m['v_identity_slot_checks']=vc; m['probability_slot_checks']=prob; m['context_slot_checks']=context; m['max_masked_probability_abs']=float(np.max(np.abs(z[causal_slots()==0]))); m['accepted']=bool(m['worst_token_relative_l2']<=.01 and m['min_token_cosine']>=.999 and prob['accepted'] and context['accepted'] and vc['accepted']); r['timing']['decrypt_seconds']=time.perf_counter()-t
        # A register profile is admitted only if both requested programs were actually compiled as requested.
        builds=r['compiled_register_profiles']; require(any(x['program']=='main_1gpus' for x in builds),'MAIN_PROFILE_NOT_EXERCISED'); require(r['bootstrap_calls']==0 or any(x['program'].startswith('bootstrap') for x in builds),'BOOTSTRAP_PROFILE_NOT_EXERCISED'); require(all(x['vregs']==(a.bootstrap_vregs if x['program'].startswith('bootstrap') else a.main_vregs) for x in builds),'REGISTER_PROFILE_MISMATCH')
        require(compare_trace(selected['stages'],r),'FINAL_GLOBAL_PREDICTION_DIVERGENCE'); r['ledger_summary']=reconcile(r); r['accuracy']=m; r['status']='PASS_NODE' if m['accepted'] else 'FAIL_NODE_ACCURACY'; r['phase']='complete'
    except Exception as exc:
        r['status']='LIMIT_DISK' if 'DOCKER_DISK_RESERVE' in str(exc) else 'FRONTIER_NODE'; r['error']=repr(exc); traceback.print_exc()
    finally: r['trial_wall_seconds']=time.perf_counter()-start; finish_report(r,save,report)
    return 0 if r['status']=='PASS_NODE' else 1

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--kind',choices=('packed',),required=True); p.add_argument('--case',required=True); p.add_argument('--offset',type=int,choices=(0,1),required=True); p.add_argument('--rounds',type=int,choices=(6,),default=6); p.add_argument('--method',required=True); p.add_argument('--cycles',type=int,default=3); p.add_argument('--main-vregs',type=int,required=True); p.add_argument('--bootstrap-vregs',type=int,required=True); p.add_argument('--threads',type=int,default=2); p.add_argument('--reserve-gib',type=int,default=12); raise SystemExit(run(p.parse_args()))
