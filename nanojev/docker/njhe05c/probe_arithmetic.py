"""Independent terminal encrypted arithmetic probes; no Qwen weights required."""
import argparse, os, sys, time, traceback, subprocess, shutil, re
from pathlib import Path
sys.path[:0]=['/baseline','/repo/docker/njhe05a']
import encrypted as e
from bench_common import require, save, CERIUM_COMMIT
from probe import Optimized
from arithmetic_math import CASES, reference, compare, diagonals
import numpy as np

class Arithmetic(Optimized):
    def compile_one(self,fn,root,name,vregs):
        dest=super().compile_one(fn,root,name,vregs)
        # Public compiler metadata only; no ciphertexts, keys or plaintext files.
        p=dest/'program_inputs'
        if p.is_file(): shutil.copyfile(p,self.report_path.parent/f'{self.active}-{name}-program_inputs.txt')
        elif p.is_dir():
            self.r.setdefault('program_input_manifest',{})[name]=[str(f.relative_to(p)) for f in sorted(p.rglob('*')) if f.is_file()]
        return dest

def upstream_rotation(work,report,r):
    """Re-run the already compiled upstream tutorial without writing to /cerium.
    Its original parameters are a control, not a same-parameter comparison.
    """
    src=Path('/cerium/examples'); dst=work/'upstream-examples'; dst.mkdir()
    # Capture tracked public source only (not generated keys or ciphertexts).
    paths=subprocess.check_output(['git','-C','/cerium','ls-files','examples'],text=True).splitlines()
    selected=[p for p in paths if '/rotation/' in p and p.endswith('.py')]
    for p in selected:
        dest=report.parent/('upstream-'+p.replace('/','_')); shutil.copyfile(Path('/cerium')/p,dest)
    r['upstream_source_files']=selected
    r['phase']='upstream_control_copy'; save(report,r)
    require((src/'rotation'/'outputs'/'rotation'/'compiled').is_dir(),'UPSTREAM_COMPILED_ROTATION_NOT_FOUND')
    shutil.copytree(src/'rotation',dst/'rotation')
    r['phase']='upstream_control_run'; save(report,r)
    t=time.perf_counter()
    with (report.parent/'upstream-rotation.log').open('wb') as log:
        proc=subprocess.run([sys.executable,'-m','examples.rotation.runner','--gpus','1'],cwd=dst,stdout=log,stderr=subprocess.STDOUT,check=False)
    log=(report.parent/'upstream-rotation.log').read_text(errors='replace')
    errors=[float(x) for x in re.findall(r'maximum absolute error:\s*([0-9.eE+-]+)',log,re.I)]
    r['upstream_exit']=proc.returncode; r['upstream_max_abs_errors']=errors
    r['upstream_parameters']='original tutorial; not matched to adapter'
    r['timing']['worker_seconds']=time.perf_counter()-t
    passed=proc.returncode==0 and bool(errors) and all(np.isfinite(x) and x<=.001 for x in errors)
    r['completed_nodes']=1 if proc.returncode==0 else 0; r['accuracy']={'accepted':passed}; r['status']='PASS_NODE' if passed else 'FAIL_NODE_ACCURACY' if proc.returncode==0 else 'FRONTIER_NODE'; r['phase']='complete'
    return 0 if passed else 1

def run(a):
    case=a.case; report=Path('/reports/trial.json'); work=Path('/work'); os.environ['CERIUM_RUNTIME_NUM_ITERS']='1'
    stages=2 if case=='handoff' else 1; divisor=8. if case.startswith('bootstrap') else 64.
    r=e.new_trial(1,0,divisor,stages); r.update(case=case,scope='public synthetic elementary arithmetic; not model inference',cache_refresh=False,first_bad_output=None,outputs=[],input_level=5 if case=='rotate_low_level' else 12)
    save(report,r); started=time.perf_counter()
    try:
        require(subprocess.check_output(['git','-C','/cerium','rev-parse','HEAD'],text=True).strip()==CERIUM_COMMIT,'CERIUM_COMMIT_DRIFT')
        if case=='upstream_rotation': return upstream_rotation(work,report,r)
        names=[f'part{i}' for i in range(stages)]; B=Arithmetic(dict(nodes=[dict(out=n) for n in names]),work,report,r,a.threads,a.reserve_gib,divisor)
        # Encoding-scale experiment is deliberately confined to a no-bootstrap
        # rotation. Never silently change the bootstrap circuit's scale contract.
        if case=='rotate_high_scale': B.S*=32.
        r.update(numeric_scale=B.S,nominal_scale_bits=56,prime_prefix=[int(p) for p in B.primes[:12]],input_amplification=32. if case=='rotate_amplified' else 1.)
        raw,want=reference(case); factor=r['input_amplification']; x=e.Ref(r['input_level'],initial=raw*factor)
        B.begin(names[0]); s=B.sym(x)
        if case=='scalar': y=B.scale(s,.5)
        elif case=='add': y=B.add(s,s)
        elif case=='rotate_1': y=s << 1
        elif case in ('rotate_8','rotate_low_level','rotate_high_scale','rotate_amplified'): y=B.rot(s,1)
        elif case=='rotate_negative': y=B.rot(s,-1)
        elif case=='rotate_128': y=B.rot(s,16)
        elif case=='inverse': y=B.rot(B.rot(s,1),-1)
        elif case=='reduce_16':
            y=s
            for i in range(4): y=B.add(y,B.rot(y,1<<i))
        elif case=='product_then_rotate': y=B.rot(B.scale(s,.375),1)
        elif case=='rotate_then_product': y=B.scale(B.rot(s,1),.375)
        elif case=='rotate_unrescaled_product':
            l=s.level(); y=B.rot(s*B.pt(.375,28,l,B.primes[l-1]),1).rescale()
        elif case.startswith('diagonal_'):
            weights=diagonals(); l=s.level(); groups={}
            if case=='diagonal_direct':
                y=None
                for k,w in weights.items():
                    z=B.scale(B.rot(s,k),w); y=z if y is None else B.add(y,z)
            else:
                for k,w in weights.items():
                    g=k-k%16; b=k%16
                    p=B.rot(s,b)*B.pt(np.roll(w,g),28,l,B.primes[l-1]); groups[g]=p if g not in groups else groups[g]+p
                y=None
                for g,z in groups.items():
                    if case=='diagonal_rescaled': z=z.rescale()
                    z=B.rot(z,g); y=z if y is None else y+z
                if case=='diagonal_bsgs': y=y.rescale()
        elif case=='square': y=B.mul(s,s)
        elif case.startswith('variance'):
            if case=='variance_amplified':
                # Amplify the *represented* input before squaring, and retain
                # scaled variance until terminal decoding. No secret branching.
                # 32^2 * variance is of order unity, not 1e-3.
                s=B.scale(s,32.); factor=1024.
            y=B.shift(B.scale(B.dot(s,s,1024),1/1024),factor*1e-6)
        elif case=='handoff': y=B.scale(s,.5)
        elif case=='bootstrap_8': y=B.refresh(s)
        elif case=='bootstrap_normalized':
            # Public lane-specific magnitude normalization of this diagnostic
            # fixture only. Not a policy for secret model activations.
            scales=np.tile(np.array([1024.,512.,64.,4.,1.,1.,512.,1.]),4096)
            # Direct vector plaintext with independent lane gains; Backend.pt
            # repeats feature scalars, so explicitly encode a full slot vector.
            def gain(v,values):
                l=v.level(); name=f'p{len(B.constants)}'; B.constants[name]=(values,float(B.primes[l-1])); pt=B.d.PlaintextInput(name,28,l,scalar=False); return (v*pt).rescale()
            y=gain(B.refresh(gain(s,scales)),1/scales)
        else: raise ValueError(case)
        out=[y]; B.finish(names[0],out)
        if case=='handoff':
            B.begin(names[1]); out=[B.scale(B.rot(out[0],1),2.)]; B.finish(names[1],out)
        require(r['completed_nodes']==stages and r['intermediate_decryptions']==0,'STAGE_SCOPE')
        B.checkpoint('requester_decrypt_final'); t=time.perf_counter()
        decoded=np.asarray(B.encryptor.decrypt_and_decode(out[0].ciphertext,B.S))/factor
        m=compare(decoded,want); m['output']=case; r['outputs']=[m]; r['accuracy']={'accepted':m['accepted']}; r['first_bad_output']=None if m['accepted'] else case
        r['timing']['decrypt_seconds']=time.perf_counter()-t; r['status']='PASS_NODE' if m['accepted'] else 'FAIL_NODE_ACCURACY'; r['phase']='complete'
    except Exception as exc:
        r['status']='LIMIT_DISK' if 'DOCKER_DISK_RESERVE' in str(exc) else 'FRONTIER_NODE'; r['error']=repr(exc); traceback.print_exc()
    finally: r['trial_wall_seconds']=time.perf_counter()-started; save(report,r)
    return 0 if r['status']=='PASS_NODE' else 1

def main():
    p=argparse.ArgumentParser(); p.add_argument('--case',choices=CASES,required=True); p.add_argument('--threads',type=int,default=2); p.add_argument('--reserve-gib',type=int,default=12); return run(p.parse_args())
if __name__=='__main__': raise SystemExit(main())
