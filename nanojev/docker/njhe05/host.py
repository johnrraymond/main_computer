"""NJHE05 Windows-Docker comparative full-backbone benchmark orchestration."""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from bench_common import *

HERE=Path(__file__).resolve().parent

def select_qualification(base, explicit=None):
    paths=[Path(explicit)] if explicit else sorted((base/'NJHE04').glob('cerium-*/report.json'),reverse=True)
    for p in paths:
        try:
            r=load(p)
            if (r['status']=='PASS_GPU_QUALIFICATION_QWEN_IMPORTER_UNESTABLISHED' and r['source_commit']==CERIUM_COMMIT and r['gpu_bootstrap_pass'] is True and r['verified_gpu_examples']==4 and r['cuda_architecture']==86 and r['cuda_toolkit']=='13.0.3' and re.fullmatch(r'nanojev-njhe04-cerium:[0-9a-f]{12}-cuda13\.0\.3',r['image']) and re.fullmatch(r'nanojev-njhe04-cerium-[0-9a-f]{16}-cuda13-0-3',r['source_volume'])):
                return p,r
        except (KeyError,OSError,ValueError): pass
    raise RuntimeError('QUALIFIED_CERIUM_REPORT_NOT_FOUND')

def select_plan(base, explicit=None):
    paths=[Path(explicit)] if explicit else sorted((base/'NJHE03').glob('docker-*/compiled_backbone.json'),reverse=True)
    for p in paths:
        try:
            r=load(p.parent/'report.json'); plan=load(p)
            if (r.get('compiler_status')=='PASS_FULL_GRAPH_NATIVE_DIFFERENTIAL' and r.get('polynomial_oracle_pass') is True and plan.get('revision')==REVISION and plan.get('sequence_tokens')==TOKENS and plan.get('layers')==28 and len(plan['nodes'])==365 and r.get('plan_sha256')):
                return p,r['plan_sha256']
        except (KeyError,OSError,ValueError): pass
    raise RuntimeError('ACCEPTED_FULL_QWEN_POLYNOMIAL_PLAN_NOT_FOUND')

def sample_gpu():
    try:
        raw=subprocess.check_output(['nvidia-smi','--query-gpu=memory.used','--format=csv,noheader,nounits','-i','0'],text=True,timeout=5).strip()
        return int(raw.splitlines()[0])*1024**2
    except (OSError,ValueError,subprocess.SubprocessError,IndexError): return None

def checked(argv,log,timeout=300):
    with Path(log).open('wb') as f:
        result=subprocess.run(argv,stdout=f,stderr=subprocess.STDOUT,timeout=timeout,check=False)
    if result.returncode:
        print(Path(log).read_text(errors='replace')[-5000:],flush=True)
        raise RuntimeError(f'COMMAND_FAILED:{result.returncode}:{Path(log).name}')

def try_model_cache(scratch, report, image):
    from huggingface_hub import snapshot_download
    try:
        p=Path(snapshot_download(MODEL,revision=REVISION,local_files_only=True))
        if any(p.glob('*.safetensors')) and (p/'tokenizer.json').is_file(): return p
    except Exception as exc:
        print('NJHE05 local checkpoint cache miss:',str(exc)[:300],flush=True)
    # Reuse the previously populated NJHE03 Docker cache. No network or download.
    p=scratch/REVISION; p.mkdir()
    checked(['docker','volume','inspect','nanojev-njhe03-hf-cache'],report/'checkpoint-cache-inspect.log')
    script='''set -eu
src=/model-cache/hub/models--Qwen--Qwen3-0.6B/snapshots/$1
if [ ! -d "$src" ]; then src=/model-cache/models--Qwen--Qwen3-0.6B/snapshots/$1; fi
test -f "$src/config.json"; test -f "$src/tokenizer.json"
cp -L "$src"/*.safetensors "$src"/*.json /out/
'''
    checked(['docker','run','--rm','--network','none','--mount','type=volume,source=nanojev-njhe03-hf-cache,target=/model-cache,readonly','--mount',f'type=bind,source={p},target=/out',image,'bash','-euc',script,'bash',REVISION],report/'checkpoint-cache-copy.log',timeout=600)
    return p

class Run:
    def __init__(self,args):
        self.a=args; self.root=Path(args.root).resolve(); self.base=self.root/'runtime/reports/nanojev-he'
        self.report=self.base/'NJHE05'/('compare-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+uuid.uuid4().hex[:6]); self.report.mkdir(parents=True)
        self.scratch=self.report/'_scratch'; self.scratch.mkdir()
        self.r=dict(schema='nanojev.he05.comparison.v1',status='RUNNING',production_modified=False,scope='Pinned Qwen3-0.6B, all 28 decoder blocks + final norm, four tokens, no vocabulary head, embeddings requester-side',native=None,trials=[],full_model_percentages=None,maximum_confirmed_batch=0,security_audit='NOT_PERFORMED')
        self.active_container=None; self.active_volume=None
    def persist(self): save(self.report/'report.json',self.r)
    def cleanup_trial(self):
        # Only names generated exclusively by this run, never the NJHE04 volume.
        for kind,name in [('container',self.active_container),('volume',self.active_volume)]:
            if not name: continue
            try:
                q=subprocess.run(['docker','rm','-f',name] if kind=='container' else ['docker','volume','rm',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45,check=False)
                if q.returncode and kind=='volume': self.r.setdefault('cleanup_warnings',[]).append(name)
            except (OSError,subprocess.TimeoutExpired): self.r.setdefault('cleanup_warnings',[]).append(name)
        self.active_container=self.active_volume=None
    def trial(self,batch,phase,offset):
        index=len(self.r['trials'])+1; dest=self.report/f'trial-{index:03d}'; dest.mkdir()
        stem='nanojev-njhe05-'+uuid.uuid4().hex; name=stem; volume=stem+'-work'
        self.active_container=name
        checked(['docker','volume','create','--label','nanojev.experiment=NJHE05',volume],dest/'volume-create.log')
        self.active_volume=volume
        q=self.q; self.r['current_trial']=dict(batch=batch,phase=phase,report=str(dest)); self.persist()
        print('NJHE05 TRIAL',index,'batch',batch,phase,flush=True)
        cmd=['docker','run','--rm','--init','--name',name,'--gpus','device=0','--network','none','--memory',self.a.memory,'--memory-swap',self.a.memory,
             '--mount',f'type=volume,source={q["source_volume"]},target=/cerium,readonly',
             '--mount',f'type=volume,source={volume},target=/work',
             '--mount',f'type=bind,source={HERE},target=/bench,readonly',
             '--mount',f'type=bind,source={self.root/"nanojev"},target=/repo,readonly',
             '--mount',f'type=bind,source={self.scratch},target=/fixture,readonly',
             '--mount',f'type=bind,source={dest},target=/reports',
             '-w','/work','-e','PYTHONPATH=/cerium:/cerium/build/cerium/python','-e','LD_LIBRARY_PATH=/cerium/build/cerium/runtime',q['image'],
             '/cerium/venv_cerium/bin/python3','-u','/bench/encrypted.py','--batch',str(batch),'--offset',str(offset),'--threads',str(self.a.threads),'--reserve-gib',str(self.a.reserve_gib),'--refresh-divisor',str(self.a.refresh_divisor)]
        reason=None; peak=None; prev=None; stamp=time.monotonic(); started=stamp; last_heartbeat=stamp; data={}
        try:
            with (dest/'run.log').open('wb') as log:
                proc=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT)
                try:
                    while proc.poll() is None:
                        now=time.monotonic()
                        try: data=load(dest/'trial.json')
                        except (OSError,ValueError): pass
                        current=(data.get('current_node'),data.get('phase'),data.get('completed_nodes'))
                        if data.get('phase')=='ciphertext_handoff_preflight':
                            try:
                                h=load(dest/'handoff.json'); current=('handoff',h.get('current_node'),h.get('phase'))
                            except (OSError,ValueError): pass
                        if current!=prev:
                            prev=current; last_heartbeat=now
                            print('NJHE05 FRONTIER',current,flush=True)
                        reading=sample_gpu()
                        if reading is not None: peak=max(peak or 0,reading)
                        if shutil.disk_usage(self.root).free<self.a.reserve_gib*1024**3: reason='HOST_DISK_RESERVE'
                        elif now-started>=self.a.trial_seconds: reason='TRIAL_TIME_BUDGET'
                        elif now-last_heartbeat>=self.a.stage_seconds: reason='STAGE_TIME_BUDGET'
                        if reason:
                            print('NJHE05 LIMIT',reason,flush=True); self.cleanup_trial(); break
                        time.sleep(1)
                finally:
                    if proc.poll() is None:
                        self.cleanup_trial()
                        try: proc.wait(timeout=30)
                        except subprocess.TimeoutExpired: proc.kill(); proc.wait()
                code=proc.returncode
            try: data=load(dest/'trial.json')
            except (OSError,ValueError): data={}
            data.update(batch=batch,phase_name=phase,offset=offset,container_exit=code,peak_gpu_device_used_bytes=peak,host_trial_seconds=time.monotonic()-started)
            if reason: data.update(status='LIMIT',reason=reason)
            elif code!=0 or data.get('status')!='PASS_FULL':
                if data.get('status') in (None,'RUNNING','PASS_FULL'): data.update(status='FRONTIER_CONTAINER',reason='CONTAINER_EXIT_OR_MISSING_FULL_REPORT')
            elif data.get('plan_sha256')!=self.r['native']['plan_sha256'] or data.get('completed_nodes')!=365 or not data.get('accuracy',{}).get('accepted') or data.get('intermediate_decryptions')!=0:
                data.update(status='FAIL_ADMISSION',reason='FULL_SCOPE_OR_ACCURACY_NOT_PROVEN')
            data['partial_node_comparisons']=partial_node_comparisons(self.r['native'],data)
            data['comparison']=compare(self.r['native'],data)
            if data['comparison'] is None and data.get('status')=='PASS_FULL': data.update(status='FAIL_ADMISSION',reason='NO_MATCHING_NATIVE_BASELINE')
            save(dest/'trial.json',data); self.r['trials'].append(data); self.persist()
            print('NJHE05 TRIAL RESULT',batch,data['status'],data.get('completed_nodes',0),'/',365,flush=True)
            return data
        finally: self.cleanup_trial(); self.persist()
    def execute(self):
        self.persist()
        try:
            self.r['stage']='preflight'; self.persist()
            require(shutil.disk_usage(self.root).free >= (self.a.reserve_gib+6)*1024**3,'HOST_DISK_RESERVE_FOR_FIXTURE')
            qp,self.q=select_qualification(self.base,self.a.qualification)
            pp,digest=select_plan(self.base,self.a.plan)
            self.r.update(qualification_report=str(qp),accepted_plan=str(pp),accepted_plan_sha256=digest,cerium_source_commit=self.q['source_commit'],cerium_image=self.q['image'],cuda_toolkit=self.q['cuda_toolkit']); self.persist()
            checked(['docker','image','inspect',self.q['image']],self.report/'image-inspect.log')
            checked(['docker','volume','inspect',self.q['source_volume']],self.report/'source-volume-inspect.log')
            self.r['stage']='native_baseline'; self.persist()
            checkpoint=Path(self.a.checkpoint).resolve() if self.a.checkpoint else try_model_cache(self.scratch,self.report,self.q['image'])
            print('NJHE05 NATIVE FULL BACKBONE',flush=True)
            checked([sys.executable,'-u',str(HERE/'native.py'),'--root',str(self.root),'--report',str(self.report/'native.json'),'--scratch',str(self.scratch),'--plan',str(pp),'--checkpoint',str(checkpoint),'--batch-max',str(self.a.batch_max),'--native-max',str(self.a.native_max)],self.report/'native.log',timeout=self.a.stage_seconds)
            self.r['native']=load(self.report/'native.json'); n=self.r['native']; require(n['status']=='PASS_NATIVE_FULL' and n['plan_sha256']==digest,'NATIVE_OR_PLAN_NOT_ACCEPTED'); self.persist()
            self.r['stage']='encrypted_full_backbone'; self.persist()
            last=0; failure=None
            # Increment until the first failure or the explicit eight-lane packing ceiling.
            for b in range(1,self.a.batch_max+1):
                if b>n['max_native_batch_observed']: break
                t=self.trial(b,'sweep',0)
                if t['status']!='PASS_FULL': failure=t; break
                last=b
            self.r['maximum_successful_batch']=last
            self.r['first_failed_batch']=failure['batch'] if failure else None
            self.r['batch_boundary']='PACKING_CEILING_NOT_HARDWARE_SATURATION' if failure is None and last==LANES else 'CONFIGURED_OR_NATIVE_CEILING' if failure is None else failure.get('reason',failure['status'])
            confirmations=[]
            if last:
                for i in range(self.a.confirmations):
                    t=self.trial(last,'confirmation',(i+1)%2)
                    if t['status']!='PASS_FULL': confirmations=[]; break
                    confirmations.append(t['comparison'])
            if confirmations:
                import statistics
                self.r['maximum_confirmed_batch']=last
                self.r['full_model_percentages']={k:(statistics.median([c[k] for c in confirmations]) if all(isinstance(c[k],(float,int)) for c in confirmations) else None) for k in confirmations[0] if k not in ('note','batch')}
                self.r['full_model_percentages']['batch']=last
                self.r['status']='PASS_FULL_COMPARISON'
            else: self.r['status']='FRONTIER_FULL_COMPARISON_UNESTABLISHED'
            self.r['stage']='complete'
        except KeyboardInterrupt: self.r['status']='INTERRUPTED'
        except Exception as exc:
            self.r['status']='BLOCKED_OR_FRONTIER'; self.r['error']=repr(exc); print('NJHE05',repr(exc),flush=True)
        finally:
            self.cleanup_trial()
            # Public weights and any cache copy belong only to this run; never
            # retain a multi-GiB copy per experiment. Small evidence is retained.
            try: shutil.rmtree(self.scratch)
            except OSError as exc: self.r['scratch_cleanup_warning']=repr(exc)
            self.persist(); print('NJHE05 REPORT',self.report/'report.json',self.r['status'],flush=True)
        return 0 if self.r['status']=='PASS_FULL_COMPARISON' else 1

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--root',required=True); p.add_argument('--qualification'); p.add_argument('--plan'); p.add_argument('--checkpoint'); p.add_argument('--batch-max',type=int,default=8); p.add_argument('--native-max',type=int,default=32); p.add_argument('--confirmations',type=int,default=2); p.add_argument('--trial-seconds',type=int,default=7200); p.add_argument('--stage-seconds',type=int,default=1800); p.add_argument('--threads',type=int,default=2); p.add_argument('--reserve-gib',type=int,default=12); p.add_argument('--memory',default='18g'); p.add_argument('--refresh-divisor',type=float,default=64.)
    a=p.parse_args(); require(1<=a.batch_max<=LANES and a.native_max>=a.batch_max and a.confirmations>=2 and a.reserve_gib>=8 and a.trial_seconds>=a.stage_seconds>=30 and 1<=a.threads<=8 and math.isfinite(a.refresh_divisor) and a.refresh_divisor>=1,'INVALID_BENCHMARK_LIMITS')
    return Run(a).execute()
if __name__=='__main__': raise SystemExit(main())
