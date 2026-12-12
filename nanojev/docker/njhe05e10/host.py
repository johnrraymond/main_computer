"""Host-only isolated runner. Reuses NJHE05 discovery and safety contracts."""
import argparse, importlib.util, shutil, subprocess, sys, time, uuid, json
from datetime import datetime, timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent; E=HERE.parent/'njhe05e'; E1=HERE.parent/'njhe05e1'; E2=HERE.parent/'njhe05e2'; E3=HERE.parent/'njhe05e3'; E4=HERE.parent/'njhe05e4'; E5=HERE.parent/'njhe05e5'; E6=HERE.parent/'njhe05e6'; E7=HERE.parent/'njhe05e7'; E8=HERE.parent/'njhe05e8'; E9=HERE.parent/'njhe05e9'; BASE=HERE.parent/'njhe05'; sys.path[:0]=[str(HERE),str(E),str(E1),str(E2),str(E3),str(E4),str(E5),str(E6),str(E7),str(E8),str(E9),str(BASE)]
from bench_common import require, save, load, pct
from depth_evidence import validate_prior
from resident_evidence import validate_e6
from fusion_evidence import validate_e8, verify_e8
from throughput_evidence import verify_e9, session_rows, batch_result, profile_comparison, PROFILES
from gpu_samples import sample_gpu, summarize
from canonical_contract import verify_e7
from resident_contract import verify_e6
from telemetry import Tail
from source_guard import verify
from reuse import source_check
from source_manifest import EXPECTED
spec=importlib.util.spec_from_file_location('njhe05_host',BASE/'host.py'); h=importlib.util.module_from_spec(spec); spec.loader.exec_module(h)

E2_EXPECTED={'evidence.py': '5c8d82e0a977789cba8e812031f8460427af4e2be3ab420ae1b40301d0398b64', 'host.py': '081a4f2c956e13e601e3c8990b7e550eefaf1a12c6b0f23d38669e4a0de0756d', 'attention_probe.py': '417cd0722cf75975bb95aab1222849787daf1b9fc135808f29b9bb393d52df6f', 'attention_math.py': '8040a2c6632a46e7e5e3bd77869203779adf16e407870547c10b0130c3195ae9', 'attention_algebra.py': '1ba5a6368b89804932913b3bb54fb5b010ce277d06910f18f7adee8e5dc28dfa'}

E3_EXPECTED={'recovery.py': '3161418cb136e02bcedae71d67ff39ed350946e1ec77580767fc732057c47bcb', 'attention_probe.py': '6b5087cacb94dfd32123844a09d1bde6e99fbb561b99851079618ee52b50e284', 'ingress_algebra.py': '360515fdf28cb5d6804c484f0f2dd73699b85fd1e48656ddd940dea3b81b00f9', 'host.py': '554110a2ee4363afa29ad4c76065387ec4df28936c62f4a641516e7564354c96'}

E4_EXPECTED={'speed_probe.py': '4fb0f81add1118e667e5b4d3e24b5ae59cad4939b3c79c80c0771cd2bd75ad3b', 'speed_algebra.py': '14d5f87fa49424ebd1304b81bcd91a0e07bb3b3d2237978ed6073ce9c071796f', 'speed_evidence.py': 'a8d9699cbc2bbcc5299fe7fc49cf07e990d70fa3a7f2267e15f8e8977278b14f', 'native_attention.py': '2dd76c2c5565c36bed3e3c67f0c7e85dfffc87507e077c284fa78b8e1080cd37', 'host.py': 'c98d9e7ceec260062ff853a6d8ac9659e5e0195c7dd771b7ec773521bf0065d7', 'speed_math.py': '9353efda6626a5a7fb93d69ef7bfebf3cbc00b67b3dc9f7c2beab42d364e028e'}

class Run:
    def __init__(self,a):
        self.a=a; self.root=Path(a.root).resolve(); self.base=self.root/'runtime/reports/nanojev-he'; self.report=self.base/'NJHE05E10'/('resume-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+uuid.uuid4().hex[:6]); self.report.mkdir(parents=True); self.scratch=self.report/'_scratch'; self.scratch.mkdir()
        self.r=dict(schema='nanojev.he05e10.throughput_bakeoff.v1',status='RUNNING',scope='bootstrap register profile and same-key two-request packing, isolated Coarse3 attention; not full block or backbone',production_modified=False,telemetry_transport='linux_local_atomic_json_and_stdout',security_audit='NOT_PERFORMED',trials=[],full_model_percentages=None,prefix_repeats=2,chunk=128)
    def persist(self): save(self.report/'report.json',self.r)
    def trial(self,variant,batch_mode=False,profile=2048):
        a=self.a; q=self.q; offset=0; case='session_'+variant+'_'+str(profile)+('_batch' if batch_mode else '_single'); dest=self.report/case; dest.mkdir(); name='nanojev-njhe05e10-'+uuid.uuid4().hex; volume=name+'-work'; reason=None; peak=None; data={}; proc=None; created=False; start=time.monotonic()
        print('NJHE05E10 CASE',case,'five requests in one context', 'batch_mode',batch_mode,flush=True)
        try:
            h.checked(['docker','volume','create','--label','nanojev.experiment=NJHE05E10',volume],dest/'volume-create.log'); created=True
            cmd=['docker','run','--rm','--init','--name',name,'--gpus','device=0','--network','none','--memory',a.memory,'--memory-swap',a.memory,'--mount',f'type=volume,source={q["source_volume"]},target=/cerium,readonly','--mount',f'type=volume,source={volume},target=/work','--mount',f'type=bind,source={E},target=/bench,readonly','--mount',f'type=bind,source={HERE},target=/repair,readonly','--mount',f'type=bind,source={BASE},target=/baseline,readonly','--mount',f'type=bind,source={self.root/"nanojev"},target=/repo,readonly','--mount',f'type=bind,source={self.scratch},target=/fixture,readonly','-w','/work','-e','PYTHONPATH=/cerium:/cerium/build/cerium/python','-e','LD_LIBRARY_PATH=/cerium/build/cerium/runtime',q['image'],'/cerium/venv_cerium/bin/python3','-u','/repair/throughput_probe.py','--bootstrap-vregs',str(profile),'--variant',variant,'--case',case,'--offset',str(offset),'--threads',str(a.threads),'--reserve-gib',str(a.reserve_gib)]
            if batch_mode: cmd.append('--batch-mode')
            start=heartbeat=time.monotonic(); prev=None; tail=Tail()
            with (dest/'run.log').open('wb') as log:
                proc=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT)
                while proc.poll() is None:
                    now=time.monotonic()
                    tail.poll(dest/'run.log'); data=dict(tail.progress)
                    stamp=(data.get('case'),data.get('current_node'),data.get('phase'),data.get('completed_nodes'))
                    if stamp!=prev: prev=stamp; heartbeat=now; print('NJHE05E10 FRONTIER',case,stamp,flush=True)
                    sample=sample_gpu(); used=sample.get('used_bytes')
                    with (dest/'gpu-samples.jsonl').open('a',encoding='utf-8') as sf: sf.write(json.dumps(dict(elapsed_seconds=now-start,case=stamp[0],node=stamp[1],phase=stamp[2],**sample))+'\n')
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
            elif proc.returncode!=0 and data.get('status') not in ('FRONTIER_WARM_SESSION','FRONTIER_TELEMETRY','LIMIT_GPU'): data.update(status='FRONTIER_CONTAINER')
            elif proc.returncode==0 and data.get('status')!='PASS_WARM_SESSION': data.update(status='FAIL_ADMISSION')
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
        data.update(case=case,offset=offset,host_session_seconds=time.monotonic()-start)
        data['gpu_sample_summary']=summarize(dest/'gpu-samples.jsonl'); save(dest/'session.json',data); self.r['trials'].append(data); self.persist(); print('NJHE05E10 RESULT',case,data['status'],flush=True); return data
    def execute(self):
        self.persist(); a=self.a
        try:
            verify_e6(E6); verify_e7(E7); verify_e8(E8); verify_e9(E9); source_check(E,EXPECTED); source_check(E2,E2_EXPECTED); source_check(E3,E3_EXPECTED); source_check(E4,E4_EXPECTED); self.r['source_identity']=verify(HERE.parent)
            require(shutil.disk_usage(self.root).free>=(a.reserve_gib+3)*1024**3,'HOST_DISK_RESERVE_FOR_FIXTURE')
            for sub,fn in [('njhe05','encrypted.py'),('njhe05a','probe.py'),('njhe05b','diagnostic_math.py'),('njhe05c','probe_arithmetic.py'),('njhe05d','probe_scale.py')]: require((HERE.parent/sub/fn).is_file(),'PREREQUISITE_MISSING:'+sub+'/'+fn)
            qp,self.q=h.select_qualification(self.base,a.qualification); pp,digest=h.select_plan(self.base,a.plan)
            self.r.update(qualification=str(qp),plan=str(pp),accepted_plan_sha256=digest,cerium_commit=self.q['source_commit'],image=self.q['image']); self.persist()
            h.checked(['docker','image','inspect',self.q['image']],self.report/'image-inspect.log'); h.checked(['docker','volume','inspect',self.q['source_volume']],self.report/'source-volume-inspect.log')
            ck=Path(a.checkpoint).resolve() if a.checkpoint else h.try_model_cache(self.scratch,self.report,self.q['image'])
            print('NJHE05E10 NATIVE FIXTURES AND PUBLIC DOMAIN PREFLIGHT',flush=True)
            h.checked([sys.executable,'-u',str(E/'prepare.py'),'--root',str(self.root),'--checkpoint',str(ck),'--plan',str(pp),'--scratch',str(self.scratch),'--report',str(self.report/'native.json')],self.report/'native.log',timeout=a.stage_seconds)
            self.r['native']=load(self.report/'native.json'); require(self.r['native']['status']=='PASS_NATIVE' and self.r['native']['plan_sha256']==digest,'NATIVE_PLAN_MISMATCH'); self.persist()
            prior=Path(a.prior_report).resolve() if a.prior_report else max((self.base/'NJHE05E4').glob('resume-*/report.json'),key=lambda p:p.stat().st_mtime)
            self.r['prior_evidence']=validate_prior(prior,self.r,self.r['native']); self.r['prior_qkv_evidence']=self.r['prior_evidence']['prior_qkv_evidence']; self.persist()
            h.checked([sys.executable,'-u',str(E4/'native_attention.py'),'--fixture',str(self.scratch),'--report',str(self.report/'native-attention.json')],self.report/'native-attention.log',timeout=a.stage_seconds)
            self.r['native_attention']=load(self.report/'native-attention.json'); require(self.r['native_attention']['status']=='PASS_NATIVE_ATTENTION','NATIVE_ATTENTION_TIMING'); require(all(x['input_sha256']==next(y['input_sha256'] for y in self.r['prior_evidence']['control'] if y['offset']==x['offset']) for x in self.r['native_attention']['rows']),'CONTROL_INPUT_DRIFT'); self.persist()
            prior_e6=Path(a.prior_e6).resolve() if a.prior_e6 else max((self.base/'NJHE05E6').glob('resume-*/report.json'),key=lambda p:p.stat().st_mtime)
            self.r['prior_warm_evidence']=validate_e6(prior_e6,self.r); self.persist()
            prior_e8=Path(a.prior_e8).resolve() if a.prior_e8 else max((self.base/'NJHE05E8').glob('resume-*/report.json'),key=lambda p:p.stat().st_mtime)
            self.r['prior_e8_evidence']=validate_e8(prior_e8,self.r); self.persist()
            args=(self.r['native_attention'],self.r['accepted_plan_sha256'],self.r['source_identity'])
            h.checked([sys.executable,'-u',str(HERE/'native_batch.py'),'--fixture',str(self.scratch),'--report',str(self.report/'native-batch.json')],self.report/'native-batch.log',timeout=a.stage_seconds)
            nb=load(self.report/'native-batch.json'); require(nb['status']=='PASS_NATIVE_BATCH_ATTENTION' and nb['gpu']==self.r['native_attention']['gpu'] and nb['precision']==self.r['native_attention']['precision'] and [x['offsets'] for x in nb['rows']]==[[0,1],[1,0]] and all(x['input_sha256s']==[next(y['input_sha256'] for y in self.r['native_attention']['rows'] if y['offset']==o) for o in x['offsets']] for x in nb['rows']),'NATIVE_BATCH_IDENTITY'); self.r['native_batch']=nb
            self.r['comparisons']=[]; self.r['maximum_confirmed_batch']=1; self.persist()
            batch_mode=True
            session=self.trial('control',True,2048)
            try:
                control=session_rows(session,*args,'control',True,2048)
                self.r['batch_comparison']=batch_result(control,nb); self.r['maximum_confirmed_batch']=2
            except Exception as exc:
                self.r['batch_comparison']=dict(status='FRONTIER_BATCH_EXECUTION',error=repr(exc),maximum_confirmed_batch=1)
                self.persist()
                if a.batch_only or session.get('reason')=='HOST_DISK_RESERVE' or session.get('cleanup_warning'):
                    self.r['status']='FRONTIER_BATCH_THROUGHPUT'; self.r['bootstrap_profile_status']='NOT_RUN'; return 1
                batch_mode=False; session=self.trial('control',False,2048); control=session_rows(session,*args,'control',False,2048)
            self.r['control_rows']=control; self.persist()
            if not a.batch_only:
                for profile in a.profiles:
                    session=self.trial('control',batch_mode,profile)
                    try:
                        rows=session_rows(session,*args,'control',batch_mode,profile)
                        result=profile_comparison(control,rows); result['rows']=rows
                        if batch_mode: result['batch_comparison']=batch_result(rows,nb)
                    except Exception as exc: result=dict(status='FRONTIER_PROFILE_EXECUTION',error=repr(exc))
                    result['bootstrap_vregs']=profile; self.r['comparisons'].append(result); self.persist()
                    if session.get('reason')=='HOST_DISK_RESERVE' or session.get('cleanup_warning'): break
            winners=[x for x in self.r['comparisons'] if x['status']=='PASS_BOOTSTRAP_PROFILE_SPEED']
            self.r['selected_bootstrap_vregs']=min(winners,key=lambda x:x['candidate_median_wall_seconds'])['bootstrap_vregs'] if winners else 2048
            self.r['bootstrap_profile_status']='PASS_BOOTSTRAP_PROFILE_SPEED' if winners else ('NOT_RUN' if a.batch_only else 'FRONTIER_BOOTSTRAP_PROFILE_SPEED')
            self.r['status']='PASS_BATCH_THROUGHPUT' if self.r['batch_comparison']['status']=='PASS_TWO_REQUEST_PACKING' else 'FRONTIER_BATCH_THROUGHPUT'
        except KeyboardInterrupt: self.r['status']='INTERRUPTED'
        except Exception as exc: self.r.update(status='BLOCKED',error=repr(exc)); print('NJHE05E10',repr(exc),flush=True)
        finally:
            try: shutil.rmtree(self.scratch)
            except OSError as exc: self.r['scratch_cleanup_warning']=repr(exc)
            self.persist(); print('NJHE05E10 REPORT',self.report/'report.json',self.r['status'],flush=True)
        return 0 if self.r['status']=='PASS_BATCH_THROUGHPUT' else 1

def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',required=True); p.add_argument('--prior-report'); p.add_argument('--prior-e6'); p.add_argument('--prior-e8'); p.add_argument('--batch-only',action='store_true'); p.add_argument('--profiles',type=int,nargs='+',choices=PROFILES[1:],default=[1536,3072]); p.add_argument('--qualification'); p.add_argument('--plan'); p.add_argument('--checkpoint'); p.add_argument('--stage-seconds',type=int,default=1800); p.add_argument('--trial-seconds',type=int,default=3600); p.add_argument('--threads',type=int,default=2); p.add_argument('--reserve-gib',type=int,default=12); p.add_argument('--memory',default='18g'); a=p.parse_args(); require(len(set(a.profiles))==len(a.profiles),'DUPLICATE_PROFILES'); require(a.trial_seconds>=a.stage_seconds>=30 and a.reserve_gib>=12 and 1<=a.threads<=8,'LIMITS'); return Run(a).execute()
if __name__=='__main__': raise SystemExit(main())
