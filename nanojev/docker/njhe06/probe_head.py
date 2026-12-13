"""Isolated Cerium projection of the two real vocabulary rows per lane."""
import argparse,os,sys,time,traceback,subprocess
from pathlib import Path
sys.path[:0]=['/head','/repo/docker/njhe05e','/repo/docker/njhe05e1','/repo/docker/njhe05d','/repo/docker/njhe05c','/repo/docker/njhe05b','/repo/docker/njhe05a','/baseline','/repo']
import numpy as np
import encrypted as e
from probe_scale import Lifted
from block_algebra import BlockAlgebra
from bench_common import require,save,load,CERIUM_COMMIT,MODEL,REVISION
from telemetry import emit,progress,finish_report
from head_math import pack,terminal,digest_file,LANES,LEVEL

class Backend(BlockAlgebra,Lifted):
    main_vregs=2048
    def checkpoint(self,phase):
        super().checkpoint(phase);emit('progress',progress(self.r))
    def refresh(self,x):raise RuntimeError('UNEXPECTED_HEAD_BOOTSTRAP')


def run(a):
    work=Path('/work'); report=work/'telemetry'/'trial.json';report.parent.mkdir();f=Path('/fixture');os.environ['CERIUM_RUNTIME_NUM_ITERS']='1'
    r=e.new_trial(6,a.offset,8.,1);r.update(case=a.case,cache_refresh=False,scope='SC26A isolated two-logit projection',packing=dict(slots=32768,feature_period=1024,physical_lanes=8,distinct_readouts=6,duplicate_lanes=2,independent_requests_claimed=False),terminal_checks_only=True,full_vocabulary_mass_encrypted=False)
    start=time.perf_counter();emit('progress',progress(r))
    try:
        require(subprocess.check_output(['git','-C','/cerium','rev-parse','HEAD'],text=True).strip()==CERIUM_COMMIT,'CERIUM_COMMIT_DRIFT')
        m=load(f/'manifest.json');r['manifest_sha256']=digest_file(f/'manifest.json');row=m['rows'][a.offset];p=f/row['fixture'];r['fixture_sha256']=digest_file(p)
        require(m['identity']['model']==MODEL and m['identity']['revision']==REVISION and r['fixture_sha256']==row['sha256'],'HEAD_FIXTURE_IDENTITY')
        with np.load(p,allow_pickle=False) as z:x=z['hidden'];w=z['weight'];ref=z['logits']
        B=Backend(dict(nodes=[dict(out='head')]),work,report,r,a.threads,a.reserve_gib,8.)
        B.begin('head');s=B.sym(e.Ref(LEVEL,initial=pack(x)));out=[]
        for j in range(2):
            # Rotate the high-scale product, not the low-scale input. The
            # existing qualified lift/unlift contract uses exactly one level.
            p=B.lane_product(s,pack(w[:,j]))
            for i in range(10):p=p+B.raw_rotate(p,LANES*(1<<i))
            out.append(B.unlift(p))
        require(B.bootstrap_calls==0 and all(v.level()==LEVEL-1 for v in out),'HEAD_LEVEL_CONTRACT')
        B.finish('head',out);require(r['completed_nodes']==1 and r['intermediate_decryptions']==0 and r['bootstrap_calls']==0,'HEAD_INCOMPLETE_NO_DECRYPT')
        B.checkpoint('requester_decrypt_final');t=time.perf_counter();decoded=np.stack([np.asarray(B.encryptor.decrypt_and_decode(v.ciphertext,B.S)) for v in out]);r['timing']['decrypt_seconds']=time.perf_counter()-t
        r['accuracy']=terminal(decoded,ref);r['status']='PASS_NODE' if r['accuracy']['accepted'] else 'FAIL_NODE_ACCURACY';r['phase']='complete'
    except Exception as exc:r.update(status='FRONTIER_NODE',error=repr(exc));traceback.print_exc()
    finally:r['trial_wall_seconds']=time.perf_counter()-start;finish_report(r,save,report)
    return int(r['status']!='PASS_NODE')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--case',required=True);p.add_argument('--offset',type=int,choices=(0,1),required=True);p.add_argument('--threads',type=int,default=2);p.add_argument('--reserve-gib',type=int,default=12);raise SystemExit(run(p.parse_args()))
