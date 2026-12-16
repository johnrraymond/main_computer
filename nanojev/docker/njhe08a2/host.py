"""Recover only blocked HERA/Rubato candidates; actual SC26A fixture, bounded diagnostics."""
from __future__ import annotations
import argparse, json, re, subprocess, sys, time, uuid
from datetime import datetime, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
NANO = HERE.parents[1]
sys.path.insert(0, str(NANO))
from docker.njhe08a1 import host as H

KINDS = ('hera', 'rubato')
MEM_LIMIT = 12 * H.GIB
MEM_GUARD = int(11.5 * H.GIB)

class Monitor:
    def __init__(self, start, worker_limit, setup_limit):
        self.start = self.last = start
        self.phase = 'build'
        self.stage = 'docker_launch'
        self.elapsed = {}
        self.events = []
        self.peak = 0
        self.current = None
        self.params = None
        self.oom_events = 0
        self.worker_limit = worker_limit
        self.setup_limit = setup_limit
    def charge(self, now):
        self.elapsed[self.phase] = self.elapsed.get(self.phase, 0) + max(0, now-self.last)
        self.last = now
    def line(self, line, now):
        self.charge(now)
        if line.startswith('NJHE_STAGE '):
            _, phase, stage, *extra = line.split()
            self.phase, self.stage = phase, stage
            self.events.append(dict(phase=phase,stage=stage,wall_seconds=now-self.start,details=' '.join(extra),last_cgroup_bytes=self.current))
            return True
        if line.startswith('NJHE_MEMORY '):
            _, current, peak = line.split()
            self.current = int(current)
            self.peak = max(self.peak, int(peak), self.current)
        if re.fullmatch(r'oom_kill \d+', line):
            self.oom_events = max(self.oom_events, int(line.split()[1]))
        if line.startswith('NJHE_PARAMS '):
            self.params = json.loads(line.removeprefix('NJHE_PARAMS '))
            return True
        return line.startswith(('NJHE_ROTATIONS ', 'NJHE_RESULT '))
    def cutoff(self, now):
        self.charge(now)
        if self.peak >= MEM_GUARD: return 'MEMORY_GUARD'
        if self.elapsed.get('worker',0) >= self.worker_limit: return 'WORKER_LATENCY_CUTOFF'
        if self.elapsed.get('setup',0) >= self.setup_limit: return 'SETUP_LATENCY_CUTOFF'
        return None


def prior_fixture(path):
    prior = H.A.load(path)
    H.W.need(prior.get('schema') == 'nanojev.he08a1.game_smoke_transciphering.v1', 'PRIOR_SCHEMA')
    meta = prior['fixture']
    payload, actual = H.fixture(Path(meta['wire_report']))
    for key in ('wire_report_sha256','source_report_sha256','predictions_sha256','payload_sha256','input_sha256','prompt_sha256','budget_bytes'):
        H.W.need(meta[key] == actual[key], 'PRIOR_FIXTURE_DRIFT:'+key)
    candidates = {x['kind']: x for x in prior['candidates']}
    H.W.need(candidates['aes']['status']=='PASS_PAYLOAD_RECOVERY_ONLY','PRIOR_AES_RECEIPT')
    for kind in KINDS:
        x = candidates[kind]
        H.W.need(x['status'].startswith('BLOCKED_'), 'CANDIDATE_NOT_BLOCKED:'+kind)
        H.W.need(bool(re.fullmatch('[0-9a-f]{40}', x.get('upstream_commit') or '')), 'MISSING_ORIGINAL_UPSTREAM_COMMIT:'+kind)
    return payload, actual, candidates


def inspect(name):
    try:
        p = subprocess.run(['docker','inspect','--format','{{json .State}}',name],capture_output=True,text=True,timeout=15)
        return json.loads(p.stdout) if p.returncode==0 else None
    except (OSError, ValueError, subprocess.TimeoutExpired): return None


def docker_runner(worker_limit, setup_limit):
    def run(kind, stage, log, timeout, revision, budget):
        if kind not in KINDS: raise ValueError('AES_REEXECUTION_FORBIDDEN')
        name = 'njhe08a2-'+kind+'-'+uuid.uuid4().hex[:12]
        image='golang:1.23-bookworm'
        cmd=['docker','run','--name',name,'--memory','12g','--cpus','4','--mount',f'type=bind,source={stage},target=/out','--mount',f'type=bind,source={HERE},target=/adapter,readonly','-e',f'NJHE_KIND={kind}','-e',f'NJHE_BUDGET={budget}','-e',f'NJHE_TEST_TIMEOUT={timeout}','-e',f'NJHE_REVISION={revision}',image,'bash','/adapter/rtf_run.sh']
        t=time.monotonic(); mon=Monitor(t,worker_limit,setup_limit); reason=None; state=None; rc=None; heartbeat=t
        print('NJHE08A2',kind,'log',log,flush=True)
        with log.open('wb') as output:
            proc=subprocess.Popen(cmd,stdout=output,stderr=subprocess.STDOUT)
            try:
                with log.open('rb') as incoming:
                    def drain():
                        while True:
                            offset=incoming.tell(); raw=incoming.readline()
                            if not raw or not raw.endswith(b'\n'):
                                incoming.seek(offset); break
                            line=raw.decode('utf-8',errors='replace').strip()
                            if mon.line(line,time.monotonic()): print(kind,line,flush=True)
                    while proc.poll() is None:
                        drain(); now=time.monotonic(); reason=mon.cutoff(now)
                        if now-t >= timeout: reason=reason or 'TOTAL_WALL_CUTOFF'
                        if reason:
                            print('NJHE08A2',kind,reason,mon.stage,flush=True)
                            subprocess.run(['docker','kill',name],capture_output=True,timeout=15,check=False)
                            if proc.poll() is None: proc.terminate()
                            break
                        if now-heartbeat>=5:
                            print('NJHE08A2',kind,mon.phase,mon.stage,'wall',round(now-t,1),'cgroup MiB',None if mon.current is None else round(mon.current/2**20,1),flush=True);heartbeat=now
                        time.sleep(.5)
                    rc=proc.wait(timeout=20);drain();mon.charge(time.monotonic())
                state=inspect(name)
            finally:
                if proc.poll() is None: proc.kill();proc.wait(timeout=10)
                if state is None: state=inspect(name)
                subprocess.run(['docker','rm','-f',name],capture_output=True,timeout=20,check=False)
        oom=bool((state and state.get('OOMKilled')) or mon.oom_events)
        return dict(container_status='EXITED',exit_code=rc,total_wall_seconds=time.monotonic()-t,image=image,command=cmd,cutoff=reason,docker_state=state,oom_killed=oom,cgroup_oom_kill_events=mon.oom_events,stage_events=mon.events,last_stage=mon.stage,phase_wall_seconds=mon.elapsed,observed_cgroup_peak_bytes=mon.peak or None,parameter_inventory=mon.params)
    return run


def adjudicate(x, worker_limit):
    if (x.get('peak_ram_bytes') or 0)<=0 and x.get('observed_cgroup_peak_bytes'):
        x['peak_ram_bytes']=x['observed_cgroup_peak_bytes']; x['peak_ram_scope']='sampled container cgroup peak'
    if x.get('oom_killed'): x['status']='BLOCKED_CONFIRMED_OOM'
    elif x.get('cutoff'): x['status']='REJECT_SCREEN_'+x['cutoff']
    elif x.get('status')=='PASS_PAYLOAD_RECOVERY_ONLY' and x.get('worker_seconds',0)>worker_limit: x['status']='REJECT_SCREEN_WORKER_LATENCY'
    if x.get('adapter_result'):
        for key in ('conversion_wall_seconds_including_deferred_setup','deferred_setup_seconds','halfbootstrap_seconds','pre_halfboot_seconds','keystream_seconds'):
            x[key]=x['adapter_result'].get(key)
    return x


def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--prior-report',required=True);ap.add_argument('--technique',choices=('both',*KINDS),default='both');ap.add_argument('--worker-seconds',type=int,default=60);ap.add_argument('--setup-seconds',type=int,default=180);ap.add_argument('--total-seconds',type=int,default=600);ap.add_argument('--plan-only',action='store_true');args=ap.parse_args(argv)
    if min(args.worker_seconds,args.setup_seconds,args.total_seconds)<=0:ap.error('positive budgets required')
    root=H.A.HE/'NJHE08A2'/('run-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+uuid.uuid4().hex[:6]);root.mkdir(parents=True)
    r=dict(schema='nanojev.he08a2.rtf_recovery.v1',status='RUNNING',production_modified=False,security_audit='NOT_PERFORMED',private_ingress_qualified=[],model_calls=0,he_gpu_calls=0,new_game_campaigns=0,prior_report=str(Path(args.prior_report).resolve()),limits=dict(memory_bytes=MEM_LIMIT,early_memory_bytes=MEM_GUARD,worker_seconds=args.worker_seconds,setup_seconds=args.setup_seconds,total_seconds=args.total_seconds),candidates=[],parameter_policy='original upstream 128-labeled profiles; no ring/prime/security reductions; minimum payload slots are not minimum secure parameters',sources={p.name:H.A.sha(p) for p in HERE.iterdir() if p.is_file()})
    try:
        prior=Path(args.prior_report).resolve(); r['prior_report_sha256']=H.A.sha(prior)
        payload,meta,old=prior_fixture(prior);r['fixture']=meta;r['retained_aes']={k:old['aes'].get(k) for k in ('status','worker_seconds','request_bytes','upstream_commit')};r['aes_disposition']='RETAIN_NEGATIVE_LATENCY_EVIDENCE_NO_RERUN';H.save(root/'report.json',r)
        if args.plan_only:r['status']='PASS_EXACT_RECOVERY_PLAN_ONLY'
        else:
            for kind in KINDS if args.technique=='both' else (args.technique,):
                x=H.trial(kind,payload,meta,root,args.total_seconds,old[kind]['upstream_commit'],runner=docker_runner(args.worker_seconds,args.setup_seconds));r['candidates'].append(adjudicate(x,args.worker_seconds));H.save(root/'report.json',r)
                print('NJHE08A2',kind,x['status'],'stage',x.get('last_stage'),'worker seconds',x.get('worker_seconds'),'peak',x.get('observed_cgroup_peak_bytes'),flush=True)
            r['status']='FRONTIER_EMBEDDING_AND_HANDOFF' if any(x['status']=='PASS_PAYLOAD_RECOVERY_ONLY' for x in r['candidates']) else 'FRONTIER_RTF_RESOURCE_OR_EXECUTION'
    except Exception as exc:r.update(status='BLOCKED_RECOVERY',error=f'{type(exc).__name__}: {exc}')
    H.save(root/'report.json',r);print('NJHE08A2',r['status'],'REPORT',root/'report.json',flush=True);return int(r['status'].startswith('BLOCKED') or r['status']=='FRONTIER_RTF_RESOURCE_OR_EXECUTION')

if __name__=='__main__':raise SystemExit(main())
