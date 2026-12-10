"""Continuous encrypted prefix / first-block experiment. No intermediate decoding."""
import argparse, math, os, sys, time, traceback, subprocess
from pathlib import Path
sys.path[:0]=['/bench','/repo','/repo/docker/njhe05d','/repo/docker/njhe05c','/repo/docker/njhe05b','/repo/docker/njhe05a','/baseline']
import encrypted as e
from bench_common import require, save, load, accuracy, REVISION, CERIUM_COMMIT
from probe_scale import Lifted
from arithmetic_math import compare as full_compare
from tools import nanojev_he_qwen_compiler as ir
from block_math import *

from block_algebra import BlockAlgebra, execute
from telemetry import emit, progress, finish_report

class BlockBackend(BlockAlgebra,Lifted):
    def checkpoint(self,phase):
        # The original method retains all disk/memory checks and writes an
        # atomic report on the Linux work volume, never the Windows bind mount.
        result=super().checkpoint(phase)
        stamp=(self.r.get('current_node'),self.r.get('phase'),self.r.get('completed_nodes'))
        if stamp!=getattr(self,'_last_telemetry',None):
            emit('progress',progress(self.r)); self._last_telemetry=stamp
        return result

def terminal(B,refs,expected,scope):
    """All comparisons happen only after the requested graph has completed."""
    out={}
    for name,tiles in refs.items():
        zs=[]; checks=[]; ref=expected[name]
        for i,x in enumerate(tiles):
            require(isinstance(x,e.Ref) and x.ciphertext is not None,'FINAL_CIPHERTEXT_REQUIRED')
            z=np.asarray(B.encryptor.decrypt_and_decode(x.ciphertext,B.S)); zs.append(unpack_tile(z.real)); checks.append(full_compare(z,pack_tile(ref[:,i*TILE:(i+1)*TILE]),relative=.01))
        m=accuracy(np.concatenate(zs,axis=1),ref); m['slot_checks']=checks
        m['accepted']=bool(m['worst_token_relative_l2']<=.01 and m['min_token_cosine']>=.999 and all(c['accepted'] for c in checks)); out[name]=m
    needed=NODES if scope=='block' else NODES[:4]
    return dict(accepted=tuple(out)==needed and all(x['accepted'] for x in out.values()),nodes=out,first_bad_node=next((k for k,v in out.items() if not v['accepted']),None),worst_token_relative_l2=max(m['worst_token_relative_l2'] for m in out.values()))

def run(a):
    work=Path('/work'); report=work/'telemetry'/'trial.json'; report.parent.mkdir(); f=Path('/fixture'); os.environ['CERIUM_RUNTIME_NUM_ITERS']='1'; names=schedule(a.scope,a.chunk)
    r=e.new_trial(1,a.offset,8.,len(names)); r.update(case=a.case,scope_kind=a.scope,cache_refresh=True,public_polynomials={},packing=dict(slots=SLOTS,feature_period=TILE,physical_lanes=8,distinct_tokens=4,replicated_tokens=True,independent_requests=1),requested_ir_nodes=list(NODES if a.scope=='block' else NODES[:4]),terminal_checks_only=True)
    save(report,r); emit('progress',progress(r)); start=time.perf_counter()
    try:
        require(subprocess.check_output(['git','-C','/cerium','rev-parse','HEAD'],text=True).strip()==CERIUM_COMMIT,'CERIUM_COMMIT_DRIFT')
        plan=load(f/'plan.json'); require(plan['revision']==REVISION and len(plan['nodes'])==365,'PLAN_SCOPE'); r['plan_sha256']=ir.digest(plan)
        require([n['out'] for n in plan['nodes'][:13]]==['layers.0.'+n for n in NODES],'BLOCK_IR_SCOPE')
        weights=e.Weights(f/'weights',plan); W={key.split('.')[-1]:weights[key].astype(np.float64) for key in plan['weights'] if key.startswith('layers.0.')}
        with np.load(f/'fixtures.npz',allow_pickle=False) as z: raw=z['embedding'][a.offset]; expected={k:z[k][a.offset] for k in r['requested_ir_nodes']}
        bp=dict(plan,nodes=[dict(out=n) for n in names],polynomial_ranges=dict(plan['polynomial_ranges']))
        B=BlockBackend(bp,work,report,r,a.threads,a.reserve_gib,8.); refs=execute(B,a.scope,a.chunk,raw,W,plan,r,e.Ref)
        require(r['completed_nodes']==len(names) and r['intermediate_decryptions']==0,'PARTIAL_NO_DECRYPT')
        B.checkpoint('requester_decrypt_final'); t=time.perf_counter(); m=terminal(B,refs,expected,a.scope); r['timing']['decrypt_seconds']=time.perf_counter()-t
        r['accuracy']=m; r['status']='PASS_NODE' if m['accepted'] else 'FAIL_NODE_ACCURACY'; r['phase']='complete'
    except Exception as exc:
        r['status']='LIMIT_DISK' if 'DOCKER_DISK_RESERVE' in str(exc) else 'FRONTIER_NODE'; r['error']=repr(exc); traceback.print_exc()
    finally: r['trial_wall_seconds']=time.perf_counter()-start; finish_report(r,save,report)
    return 0 if r['status']=='PASS_NODE' else 1

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--scope',choices=('qkv','block'),required=True); p.add_argument('--case',required=True); p.add_argument('--offset',type=int,choices=(0,1),required=True); p.add_argument('--threads',type=int,default=2); p.add_argument('--reserve-gib',type=int,default=12); p.add_argument('--chunk',type=int,choices=(64,128,256),default=128); raise SystemExit(run(p.parse_args()))
