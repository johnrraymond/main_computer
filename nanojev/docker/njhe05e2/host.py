"""Host-only isolated runner. Reuses NJHE05 discovery and safety contracts."""
import argparse, importlib.util, shutil, subprocess, sys, time, uuid, statistics
from datetime import datetime, timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent; E=HERE.parent/'njhe05e'; E1=HERE.parent/'njhe05e1'; BASE=HERE.parent/'njhe05'; sys.path[:0]=[str(HERE),str(E),str(E1),str(BASE)]
from bench_common import require, save, load, pct
from attention_math import schedule, admitted as acceptable, select_profile, PROFILES
from evidence import recover
from telemetry import Tail
from reuse import source_check
from source_manifest import EXPECTED
spec=importlib.util.spec_from_file_location('njhe05_host',BASE/'host.py'); h=importlib.util.module_from_spec(spec); spec.loader.exec_module(h)

class Run:
    def __init__(self,a):
        self.a=a; self.root=Path(a.root).resolve(); self.base=self.root/'runtime/reports/nanojev-he'; self.report=self.base/'NJHE05E2'/('resume-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+uuid.uuid4().hex[:6]); self.report.mkdir(parents=True); self.scratch=self.report/'_scratch'; self.scratch.mkdir()
        self.r=dict(schema='nanojev.he05e2.attention_bakeoff.v1',status='RUNNING',scope='isolated encrypted attention kernel and GPU allocation bakeoff; not full block or backbone',production_modified=False,telemetry_transport='linux_local_atomic_json_and_stdout',security_audit='NOT_PERFORMED',trials=[],full_model_percentages=None,prefix_repeats=2,chunk=128)
    def persist(self): save(self.report/'report.json',self.r)
    def trial(self,kind,offset,rep,main,boot,rounds=6,method="chebyshev"):
        a=self.a; q=self.q; case=f'{kind}_{main}_{boot}_{rounds}_{method}_{offset}_r{rep}'; dest=self.report/case; dest.mkdir(); name='nanojev-njhe05e2-'+uuid.uuid4().hex; volume=name+'-work'; reason=None; peak=None; data={}; proc=None; created=False; start=time.monotonic()
        print('NJHE05E2 CASE',case,'stages',len(schedule(kind,rounds,a.cycles)),flush=True)
        try:
            h.checked(['docker','volume','create','--label','nanojev.experiment=NJHE05E2',volume],dest/'volume-create.log'); created=True
            cmd=['docker','run','--rm','--init','--name',name,'--gpus','device=0','--network','none','--memory',a.memory,'--memory-swap',a.memory,'--mount',f'type=volume,source={q["source_volume"]},target=/cerium,readonly','--mount',f'type=volume,source={volume},target=/work','--mount',f'type=bind,source={E},target=/bench,readonly','--mount',f'type=bind,source={HERE},target=/repair,readonly','--mount',f'type=bind,source={BASE},target=/baseline,readonly','--mount',f'type=bind,source={self.root/"nanojev"},target=/repo,readonly','--mount',f'type=bind,source={self.scratch},target=/fixture,readonly','-w','/work','-e','PYTHONPATH=/cerium:/cerium/build/cerium/python','-e','LD_LIBRARY_PATH=/cerium/build/cerium/runtime',q['image'],'/cerium/venv_cerium/bin/python3','-u','/repair/attention_probe.py','--case',case,'--kind',kind,'--offset',str(offset),'--threads',str(a.threads),'--reserve-gib',str(a.reserve_gib),'--main-vregs',str(main),'--bootstrap-vregs',str(boot),'--rounds',str(rounds),'--method',method,'--cycles',str(a.cycles)]
            start=heartbeat=time.monotonic(); prev=None; tail=Tail()
            with (dest/'run.log').open('wb') as log:
                proc=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT)
                while proc.poll() is None:
                    now=time.monotonic()
                    tail.poll(dest/'run.log'); data=dict(tail.progress)
                    stamp=(data.get('current_node'),data.get('phase'),data.get('completed_nodes'))
                    if stamp!=prev: prev=stamp; heartbeat=now; print('NJHE05E2 FRONTIER',case,stamp,flush=True)
                    used=h.sample_gpu()
                    if used is not None: peak=max(peak or 0,used)
                    if shutil.disk_usage(self.root).free<a.reserve_gib*1024**3: reason='HOST_DISK_RESERVE'
                    elif now-start>=a.trial_seconds: reason='TRIAL_TIME_BUDGET'
                    elif now-heartbeat>=a.stage_seconds: reason='STAGE_TIME_BUDGET'
                    if reason: break
                    time.sleep(1)
                if reason: subprocess.run(['docker','rm','-f',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45,check=False)
                try: proc.wait(timeout=30)
                except subprocess.TimeoutExpired: proc.kill(); proc.wait()
            tail.poll(dest/'run.log'); data=tail.final if tail.final is not None else dict(tail.progress)
            if tail.final is None and not reason: data.update(status='FRONTIER_TELEMETRY',error='FINAL_REPORT_MISSING')
            with (dest/'run.log').open('rb') as f:
                f.seek(max(0,(dest/'run.log').stat().st_size-65536)); tail_text=f.read().decode(errors='replace')
            if 'CUDA Runtime Error' in tail_text and 'out of memory' in tail_text: data.update(status='LIMIT_GPU',reason='CUDA_OUT_OF_MEMORY')
            data.update(container_exit=proc.returncode,peak_gpu_device_used_bytes=peak)
            if reason: data.update(status='LIMIT',reason=reason)
            elif proc.returncode!=0 and data.get('status') not in ('FAIL_NODE_ACCURACY','FRONTIER_NODE','LIMIT_DISK','FRONTIER_TELEMETRY','LIMIT_GPU'): data.update(status='FRONTIER_CONTAINER')
            elif proc.returncode==0 and not acceptable(data): data.update(status='FAIL_ADMISSION')
        except Exception as exc: data.update(status='FRONTIER_HOST',error=repr(exc))
        finally:
            if proc is not None and proc.poll() is None:
                try: subprocess.run(['docker','rm','-f',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45,check=False)
                except (OSError,subprocess.SubprocessError): pass
                try: proc.wait(timeout=30)
                except subprocess.TimeoutExpired: proc.kill(); proc.wait()
            if created:
                try:
                    if subprocess.run(['docker','volume','rm',volume],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=45,check=False).returncode: data['cleanup_warning']=volume
                except (OSError,subprocess.SubprocessError): data['cleanup_warning']=volume
        data.update(case=case,kind=kind,offset=offset,repeat=rep,main_vregs=main,bootstrap_vregs=boot,rounds=rounds,method=method,host_trial_seconds=time.monotonic()-start)
        if data.get('status')=='PASS_NODE':
            if data.get('plan_sha256')!=self.r['accepted_plan_sha256'] or data.get('total_nodes')!=len(schedule(kind,rounds,a.cycles)) or not acceptable(data): data['status']='FAIL_ADMISSION'
        save(dest/'trial.json',data); self.r['trials'].append(data); self.persist(); print('NJHE05E2 RESULT',case,data['status'],data.get('completed_nodes'), '/',data.get('total_nodes'),flush=True); return data
    def execute(self):
        self.persist(); a=self.a
        try:
            source_check(E,EXPECTED)
            require(shutil.disk_usage(self.root).free>=(a.reserve_gib+3)*1024**3,'HOST_DISK_RESERVE_FOR_FIXTURE')
            for sub,fn in [('njhe05','encrypted.py'),('njhe05a','probe.py'),('njhe05b','diagnostic_math.py'),('njhe05c','probe_arithmetic.py'),('njhe05d','probe_scale.py')]: require((HERE.parent/sub/fn).is_file(),'PREREQUISITE_MISSING:'+sub+'/'+fn)
            qp,self.q=h.select_qualification(self.base,a.qualification); pp,digest=h.select_plan(self.base,a.plan)
            self.r.update(qualification=str(qp),plan=str(pp),accepted_plan_sha256=digest,cerium_commit=self.q['source_commit'],image=self.q['image']); self.persist()
            h.checked(['docker','image','inspect',self.q['image']],self.report/'image-inspect.log'); h.checked(['docker','volume','inspect',self.q['source_volume']],self.report/'source-volume-inspect.log')
            ck=Path(a.checkpoint).resolve() if a.checkpoint else h.try_model_cache(self.scratch,self.report,self.q['image'])
            print('NJHE05E2 NATIVE FIXTURES AND PUBLIC DOMAIN PREFLIGHT',flush=True)
            h.checked([sys.executable,'-u',str(E/'prepare.py'),'--root',str(self.root),'--checkpoint',str(ck),'--plan',str(pp),'--scratch',str(self.scratch),'--report',str(self.report/'native.json')],self.report/'native.log',timeout=a.stage_seconds)
            self.r['native']=load(self.report/'native.json'); require(self.r['native']['status']=='PASS_NATIVE' and self.r['native']['plan_sha256']==digest,'NATIVE_PLAN_MISMATCH'); self.persist()
            prior=Path(a.prior_report).resolve() if a.prior_report else max((self.base/'NJHE05E1').glob('resume-*/report.json'),key=lambda p:p.stat().st_mtime)
            self.r['prior_qkv_evidence']=recover(prior,self.r,self.r['native']); self.persist()
            require(all(x['block_accepted'] for x in self.r['native']['public_fixture_domains']),'PUBLIC_BLOCK_DOMAIN_FAILURE')
            def safe(): return shutil.disk_usage(self.root).free>=a.reserve_gib*1024**3
            def launch(*args):
                require(safe(),'HOST_DISK_RESERVE'); row=self.trial(*args)
                require(not row.get('cleanup_warning') and row.get('reason')!='HOST_DISK_RESERVE' and row.get('status')!='LIMIT_DISK','RESOURCE_GUARD_OR_CLEANUP'); return row
            for main,boot in PROFILES:
                launch('profile',0,1,main,boot,6,'chebyshev')
            selected=select_profile(self.r['trials']); self.r['selected_profile']=None if selected is None else dict(main_vregs=selected['main_vregs'],bootstrap_vregs=selected['bootstrap_vregs'],evidence=selected['case']); self.persist()
            if selected is None: self.r['status']='FRONTIER_GPU_PROFILE'; return 1
            main=selected['main_vregs']; boot=selected['bootstrap_vregs']; candidates=[]
            for rounds,method in ((6,'chebyshev'),(5,'chebyshev'),(6,'newton'),(6,'early')):
                rows=[launch('packed',0,1,main,boot,rounds,method)]
                if acceptable(rows[0]): rows.append(launch('packed',1,1,main,boot,rounds,method))
                if len(rows)==2 and all(acceptable(x) and x.get('peak_gpu_device_used_bytes') is not None for x in rows): candidates.append(dict(rounds=rounds,method=method,max_bootstraps=max(x['bootstrap_calls'] for x in rows),median_worker_seconds=statistics.median(x['timing']['worker_seconds'] for x in rows),peak_gpu_device_used_bytes=max((x.get('peak_gpu_device_used_bytes') or 0) for x in rows),cases=[x['case'] for x in rows]))
            self.r['accepted_candidates']=candidates; self.persist()
            if not candidates: self.r['status']='FRONTIER_PACKED_ATTENTION'; return 1
            # Bootstrap count first; use actual measured runtime and VRAM as tie-breakers. No unaccepted candidate wins.
            winner=min(candidates,key=lambda x:(x['max_bootstraps'],x['median_worker_seconds'],x['peak_gpu_device_used_bytes'])); self.r['selected_candidate']=winner; self.persist()
            confirmed=[launch('packed',o,2,main,boot,winner['rounds'],winner['method']) for o in (0,1)]
            self.r['confirmation_cases']=[x['case'] for x in confirmed]; self.r['status']='PASS_ISOLATED_PACKED_ATTENTION' if all(acceptable(x) and x.get('peak_gpu_device_used_bytes') is not None for x in confirmed) else 'FRONTIER_ATTENTION_CONFIRMATION'
        except KeyboardInterrupt: self.r['status']='INTERRUPTED'
        except Exception as exc: self.r.update(status='BLOCKED',error=repr(exc)); print('NJHE05E2',repr(exc),flush=True)
        finally:
            try: shutil.rmtree(self.scratch)
            except OSError as exc: self.r['scratch_cleanup_warning']=repr(exc)
            self.persist(); print('NJHE05E2 REPORT',self.report/'report.json',self.r['status'],flush=True)
        return 0 if self.r['status']=='PASS_ISOLATED_PACKED_ATTENTION' else 1

def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',required=True); p.add_argument('--prior-report'); p.add_argument('--qualification'); p.add_argument('--plan'); p.add_argument('--checkpoint'); p.add_argument('--cycles',type=int,default=3); p.add_argument('--stage-seconds',type=int,default=1800); p.add_argument('--trial-seconds',type=int,default=2700); p.add_argument('--threads',type=int,default=2); p.add_argument('--reserve-gib',type=int,default=12); p.add_argument('--memory',default='18g'); a=p.parse_args(); require(a.trial_seconds>=a.stage_seconds>=30 and a.reserve_gib>=12 and 1<=a.threads<=8 and 3<=a.cycles<=8,'LIMITS'); return Run(a).execute()
if __name__=='__main__': raise SystemExit(main())
