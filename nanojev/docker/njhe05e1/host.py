"""Host-only isolated runner. Reuses NJHE05 discovery and safety contracts."""
import argparse, importlib.util, shutil, subprocess, sys, time, uuid, statistics
from datetime import datetime, timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent; E=HERE.parent/'njhe05e'; BASE=HERE.parent/'njhe05'; sys.path[:0]=[str(E),str(BASE)]
from bench_common import require, save, load, pct
from block_math import NODES, schedule, acceptable, prefix_gate
from telemetry import Tail
from reuse import load_prior, source_check
from source_manifest import EXPECTED
spec=importlib.util.spec_from_file_location('njhe05_host',BASE/'host.py'); h=importlib.util.module_from_spec(spec); spec.loader.exec_module(h)

class Run:
    def __init__(self,a):
        self.a=a; self.root=Path(a.root).resolve(); self.base=self.root/'runtime/reports/nanojev-he'; self.report=self.base/'NJHE05E1'/('resume-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+uuid.uuid4().hex[:6]); self.report.mkdir(parents=True); self.scratch=self.report/'_scratch'; self.scratch.mkdir()
        self.r=dict(schema='nanojev.he05e1.report_transport_recovery.v1',status='RUNNING',scope='continuous encrypted first Qwen block; four tokens, one request; not full backbone',production_modified=False,telemetry_transport='linux_local_atomic_json_and_stdout',security_audit='NOT_PERFORMED',trials=[],full_model_percentages=None,requested_scope=a.scope,prefix_repeats=a.repeats,block_repeats=a.block_repeats,chunk=a.chunk)
    def persist(self): save(self.report/'report.json',self.r)
    def comparison(self,data):
        if not acceptable(data) or data.get('plan_sha256')!=self.r['accepted_plan_sha256']: return None
        n=self.r['native']['rows'][data['offset']][data['scope_kind']]['wall_seconds']; t=data['timing']; w=t['worker_seconds']
        return dict(native_wall_seconds=n,encrypted_worker_seconds=w,worker_latency_percent=pct(w,n),worker_throughput_percent=pct(n,w),staged_load_latency_percent=pct(w+t['worker_load_seconds'],n),requester_worker_cycle_latency_percent=pct(w+t['worker_load_seconds']+t['encrypt_seconds']+t['decrypt_seconds'],n),host_cold_trial_latency_percent=pct(data['host_trial_seconds'],n),peak_artifacts_percent_of_checkpoint=pct(data['peak_stage_runtime_bytes'],self.r['native']['checkpoint_file_bytes']),gpu_device_used_percent=pct(data.get('peak_gpu_device_used_bytes'),self.r['native']['native_device_used_bytes']),note='Scope only; sampled GPU device-wide usage. Cold compilation, encoding, and load are separate. No full-model extrapolation.')
    def trial(self,scope,offset,rep):
        a=self.a; q=self.q; case=f'{scope}_{offset}_r{rep}'; dest=self.report/case; dest.mkdir(); name='nanojev-njhe05e1-'+uuid.uuid4().hex; volume=name+'-work'; reason=None; peak=None; data={}; proc=None; created=False; start=time.monotonic()
        print('NJHE05E1 CASE',case,'stages',len(schedule(scope,a.chunk)),flush=True)
        try:
            h.checked(['docker','volume','create','--label','nanojev.experiment=NJHE05E1',volume],dest/'volume-create.log'); created=True
            cmd=['docker','run','--rm','--init','--name',name,'--gpus','device=0','--network','none','--memory',a.memory,'--memory-swap',a.memory,'--mount',f'type=volume,source={q["source_volume"]},target=/cerium,readonly','--mount',f'type=volume,source={volume},target=/work','--mount',f'type=bind,source={E},target=/bench,readonly','--mount',f'type=bind,source={HERE},target=/repair,readonly','--mount',f'type=bind,source={BASE},target=/baseline,readonly','--mount',f'type=bind,source={self.root/"nanojev"},target=/repo,readonly','--mount',f'type=bind,source={self.scratch},target=/fixture,readonly','-w','/work','-e','PYTHONPATH=/cerium:/cerium/build/cerium/python','-e','LD_LIBRARY_PATH=/cerium/build/cerium/runtime',q['image'],'/cerium/venv_cerium/bin/python3','-u','/repair/block_probe.py','--case',case,'--scope',scope,'--offset',str(offset),'--threads',str(a.threads),'--reserve-gib',str(a.reserve_gib),'--chunk',str(a.chunk)]
            start=heartbeat=time.monotonic(); prev=None; tail=Tail()
            with (dest/'run.log').open('wb') as log:
                proc=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT)
                while proc.poll() is None:
                    now=time.monotonic()
                    tail.poll(dest/'run.log'); data=dict(tail.progress)
                    stamp=(data.get('current_node'),data.get('phase'),data.get('completed_nodes'))
                    if stamp!=prev: prev=stamp; heartbeat=now; print('NJHE05E1 FRONTIER',case,stamp,flush=True)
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
            data.update(container_exit=proc.returncode,peak_gpu_device_used_bytes=peak)
            if reason: data.update(status='LIMIT',reason=reason)
            elif proc.returncode!=0 and data.get('status') not in ('FAIL_NODE_ACCURACY','FRONTIER_NODE','LIMIT_DISK','FRONTIER_TELEMETRY'): data.update(status='FRONTIER_CONTAINER')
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
        data.update(case=case,scope_kind=scope,offset=offset,repeat=rep,host_trial_seconds=time.monotonic()-start)
        if data.get('status')=='PASS_NODE':
            wanted=list(NODES if scope=='block' else NODES[:4]); observed=data.get('accuracy',{}).get('nodes',{})
            if data.get('plan_sha256')!=self.r['accepted_plan_sha256'] or data.get('total_nodes')!=len(schedule(scope,a.chunk)) or data.get('requested_ir_nodes')!=wanted or list(observed)!=wanted or not all(v.get('accepted') is True for v in observed.values()): data['status']='FAIL_ADMISSION'
        data['comparison']=self.comparison(data); save(dest/'trial.json',data); self.r['trials'].append(data); self.persist(); print('NJHE05E1 RESULT',case,data['status'],data.get('completed_nodes'), '/',data.get('total_nodes'),flush=True); return data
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
            print('NJHE05E1 NATIVE FIXTURES AND PUBLIC DOMAIN PREFLIGHT',flush=True)
            h.checked([sys.executable,'-u',str(E/'prepare.py'),'--root',str(self.root),'--checkpoint',str(ck),'--plan',str(pp),'--scratch',str(self.scratch),'--report',str(self.report/'native.json')],self.report/'native.log',timeout=a.stage_seconds)
            self.r['native']=load(self.report/'native.json'); require(self.r['native']['status']=='PASS_NATIVE' and self.r['native']['plan_sha256']==digest,'NATIVE_PLAN_MISMATCH'); self.persist()
            domains=self.r['native']['public_fixture_domains']; require(all(d['prefix_accepted'] for d in domains),'PREFIX_PUBLIC_DOMAIN_FAILURE')
            def safe(): return shutil.disk_usage(self.root).free>=a.reserve_gib*1024**3
            def stop(r): return r.get('reason')=='HOST_DISK_RESERVE' or r.get('status')=='LIMIT_DISK' or bool(r.get('cleanup_warning'))
            stopped=False
            prior=Path(a.prior_report).resolve() if a.prior_report else max((self.base/'NJHE05E').glob('compose-*/report.json'),key=lambda p:p.stat().st_mtime)
            reused,self.r['prior_evidence']=load_prior(prior,self.r,list(NODES[:4]),len(schedule('qkv',a.chunk))); self.r['trials'].extend(reused); self.persist()
            for o in (0,1):
                for rep in range(1,a.repeats+1):
                    if any(r['offset']==o and r['repeat']==rep and r['scope_kind']=='qkv' and acceptable(r) for r in reused): continue
                    if not safe(): stopped=True; break
                    row=self.trial('qkv',o,rep)
                    if stop(row): stopped=True; break
                    if not acceptable(row): break # don't repeat a failed fixture blindly
                if stopped: break
            self.r['prefix_gate']=prefix_gate(self.r['trials'],digest,a.repeats); self.persist()
            if a.scope=='block' and self.r['prefix_gate'] and not stopped:
                if not all(d['block_accepted'] for d in domains): self.r['block_skip']='PUBLIC_BLOCK_DOMAIN_PREFLIGHT_FAILED'
                else:
                    for o in (0,1):
                        failed=False
                        for rep in range(1,a.block_repeats+1):
                            if not safe(): stopped=True; break
                            row=self.trial('block',o,rep)
                            if stop(row): stopped=True; break
                            if not acceptable(row): failed=True; break
                        if stopped or failed: break
            elif a.scope=='block': self.r['block_skip']='PREFIX_GATE_NOT_PASSED' if not stopped else 'RESOURCE_GUARD'
            self.r['resource_guard_stopped']=stopped
            self.r['timing_summary']={}
            for scope in ('qkv','block'):
                for o in (0,1):
                    values=[r['timing']['worker_seconds'] for r in self.r['trials'] if r['scope_kind']==scope and r['offset']==o and r.get('comparison') is not None];
                    if values: self.r['timing_summary'][f'{scope}_{o}']=dict(samples=values,median_worker_seconds=statistics.median(values),min_worker_seconds=min(values),max_worker_seconds=max(values),repeat_count=len(values),reused_evidence_count=sum(1 for r in self.r['trials'] if r['scope_kind']==scope and r['offset']==o and r.get('comparison') is not None and r.get('reused_evidence')),repeatability_established=False)
            block_pass=all({r['repeat'] for r in self.r['trials'] if acceptable(r) and r['scope_kind']=='block' and r['offset']==o and r.get('plan_sha256')==digest}>=set(range(1,a.block_repeats+1)) for o in (0,1))
            self.r['status']='RESOURCE_GUARD' if stopped else 'PASS_CONTINUOUS_FIRST_BLOCK' if block_pass and self.r['prefix_gate'] else 'PASS_CONTINUOUS_QKV' if self.r['prefix_gate'] and a.scope=='qkv' else 'FRONTIER_FIRST_BLOCK' if self.r['prefix_gate'] else 'FRONTIER_CONTINUOUS_QKV'
        except KeyboardInterrupt: self.r['status']='INTERRUPTED'
        except Exception as exc: self.r.update(status='BLOCKED',error=repr(exc)); print('NJHE05E1',repr(exc),flush=True)
        finally:
            try: shutil.rmtree(self.scratch)
            except OSError as exc: self.r['scratch_cleanup_warning']=repr(exc)
            self.persist(); print('NJHE05E1 REPORT',self.report/'report.json',self.r['status'],flush=True)
        return 0 if self.r['status'] in ('PASS_CONTINUOUS_FIRST_BLOCK','PASS_CONTINUOUS_QKV') else 1

def main():
    p=argparse.ArgumentParser(); p.add_argument('--root',required=True); p.add_argument('--prior-report'); p.add_argument('--qualification'); p.add_argument('--plan'); p.add_argument('--checkpoint'); p.add_argument('--scope',choices=('qkv','block'),default='block'); p.add_argument('--chunk',type=int,choices=(64,128,256),default=128); p.add_argument('--repeats',type=int,default=2); p.add_argument('--block-repeats',type=int,default=1); p.add_argument('--stage-seconds',type=int,default=1800); p.add_argument('--trial-seconds',type=int,default=21600); p.add_argument('--threads',type=int,default=2); p.add_argument('--reserve-gib',type=int,default=12); p.add_argument('--memory',default='18g'); a=p.parse_args(); require(a.trial_seconds>=a.stage_seconds>=30 and a.reserve_gib>=12 and 1<=a.threads<=8 and 2<=a.repeats<=5 and 1<=a.block_repeats<=3,'LIMITS'); return Run(a).execute()
if __name__=='__main__': raise SystemExit(main())
