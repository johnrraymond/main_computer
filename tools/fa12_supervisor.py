"""Durable, independently polled journal for the final browser campaign only.

Never persist child stdout/stderr, URLs, credentials, DOM, or environment.
A child exit is not a verified terminal observation. An unresolved live attempt
is quarantined across process restarts; no automatic replay of financial work.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import tempfile
import time
import uuid

SCHEMA = 'mcel.fa12.supervision.v1'
MAX_LINE = 65536
MAX_JOURNAL = 64 * 1024 * 1024
KINDS = {'stage','risk','lifecycle','terminal','target','http','fault','snapshot','heartbeat','action','provider','checkpoint','ledger'}
SHUTDOWN_STAGES = frozenset('shutdown-'+x for x in ('observer','browser','http-server','profile'))
TOKEN = re.compile(r'[A-Za-z0-9_.-]{1,100}\Z')
SAFE_KEYS = set('id surface category endpoint method status count unavailable targets worker wallet metamask cdp ready visible controls workerMounted walletMounted dialogs passwordFields phraseFields consent enabled checked unchecked view network connected ring activeJobs accepting seller remoteEnabled ask busyOnly mode daily rate maxTokens rows matching balances available held spent earned request session matched chain verified required before after credit receipt accepted reason operation checkpoint active observed connection registration phase route elapsed startupError currentWorker currentWallet currentMetamask anchors'.split())
SAFE_KEYS.update('decline-analytics basic-usage product-updates continue agree import-wallet recovery-phrase unlock later confirm finish worker-connect msk work-now save other'.split())

def valid_data(value, depth=0):
    if depth > 6: return False
    if value is None or type(value) is bool: return True
    if type(value) is int: return 0 <= value < 2**53
    if isinstance(value,str): return bool(TOKEN.fullmatch(value))
    if isinstance(value,list): return len(value)<=64 and all(valid_data(x,depth+1) for x in value)
    if isinstance(value,dict): return len(value)<=64 and all(k in SAFE_KEYS and valid_data(v,depth+1) for k,v in value.items())
    return False

class Journal:
    def __init__(self, path):
        self.path=Path(path);self.offset=0;self.pending=b'';self.seq=0;self.last_ms=-1
        self.last_heartbeat=None;self.last_stage='not-started';self.last_event=None
        self.shutdown_stage=None;self.shutdown_started=None;self.shutdown_failure=None;self.terminal_at=None;self.fixture_failure=None
        self.last_diagnostic=None;self.selected_extension_observed=False;self.selected_extension_snapshot=None;self.current_coverage=set();self.risk=False;self.terminal=None;self.coverage=set();self.cdp=False;self.fault=None;self.counts={};self.valid_bytes=0
    def poll(self):
        if not self.path.exists(): return
        if self.path.is_symlink() or self.path.stat().st_size>MAX_JOURNAL: raise ValueError('journal-size-or-link')
        with self.path.open('rb') as f:
            f.seek(self.offset);chunk=f.read();self.offset=f.tell()
        self.pending+=chunk
        lines=self.pending.split(b'\n');self.pending=lines.pop()
        if len(self.pending)>MAX_LINE:raise ValueError('journal-line-too-large')
        for line in lines:
            if len(line)>MAX_LINE:raise ValueError('journal-line-too-large')
            r=json.loads(line)
            if not isinstance(r,dict) or set(r)!={'v','seq','ms','kind','surface','code','data'} or r['v']!=1 or type(r['seq']) is not int or r['seq']!=self.seq+1 or type(r['ms']) is not int or r['ms']<self.last_ms or r['kind'] not in KINDS or not isinstance(r['surface'],str) or not TOKEN.fullmatch(r['surface']) or not isinstance(r['code'],str) or not TOKEN.fullmatch(r['code']) or not isinstance(r['data'],dict) or not valid_data(r['data']):
                raise ValueError('journal-schema-or-sequence')
            if self.terminal is not None:raise ValueError('journal-after-terminal')
            self.seq=r['seq'];self.last_ms=r['ms'];self.last_event=(r['kind'],r['surface'],r['code']);self.counts[r['kind']]=self.counts.get(r['kind'],0)+1
            if r['kind']=='heartbeat':
                self.last_heartbeat=time.monotonic()
                self.coverage.update(k for k in ('worker','wallet','metamask') if r['data'].get(k) is True)
                self.cdp=self.cdp or r['data'].get('cdp') is True
                self.current_coverage={k for k in ('worker','wallet','metamask') if r['data'].get('current'+k.capitalize(),r['data'].get(k)) is True}
            if r['kind']=='stage':
                self.last_stage=r['code'];print('FA12 STAGE',self.last_stage,flush=True)
                if self.last_stage in SHUTDOWN_STAGES and self.last_stage!=self.shutdown_stage:
                    self.shutdown_stage=self.last_stage;self.shutdown_started=time.monotonic()
            if r['kind']=='snapshot' and r['surface'].startswith('metamask-') and r['code']=='selected-renderer':
                d=r['data']
                if type(d.get('id')) is int and d['id']>0 and d.get('category') in ('cdp-isolated','playwright-main') and d.get('ready') in ('interactive','complete'):
                    self.selected_extension_snapshot=(r['seq'],d['id'],d.get('route'),d.get('category'))
            if r['kind']=='checkpoint' and r['surface']=='observer' and r['code']=='selected-extension-observed':
                d=r['data']
                self.selected_extension_observed=(self.selected_extension_snapshot==(r['seq']-1,d.get('id'),d.get('route'),d.get('category')) and 'metamask' in self.current_coverage)
            if r['kind']=='checkpoint' and r['surface']=='observer':
                print('FA12 OBSERVATION',r['code'],r['data'].get('surface','unknown'),'elapsed_ms='+str(r['data'].get('elapsed',0)),flush=True)
            if r['kind']=='fault':self.last_diagnostic={'surface':r['surface'],'code':r['code'],'data':r['data']}
            if r['kind']=='fault' and r['code'] in ('snapshot-unavailable','snapshot-transport-failed','target-enumeration-unavailable','onboarding-incomplete','onboarding-step-failed','action-hook-unavailable'):
                print('FA12 DIAGNOSTIC',r['surface'],r['code'],r['data'].get('reason',r['data'].get('status','unknown')),r['data'].get('route',''),r['data'].get('category',''),r['data'].get('operation',''),flush=True)
            if r['kind']=='risk': self.risk=True;print('FA12 EFFECT',r['code'],flush=True)
            if r['kind']=='fault' and r['code'] in ('coverage-lost','sampling-failed','required-surface-missing','page-crash'):
                self.fault=r['code']
            if r['kind']=='lifecycle' and r['surface']=='observer' and r['code']=='stopped' and self.shutdown_stage is None:
                # Older journal writers stopped observation before the context-close await.
                self.shutdown_stage='shutdown-browser';self.shutdown_started=time.monotonic()
            if r['kind']=='fault' and r['surface']=='harness' and r['code']=='shutdown-step-failed':
                operation=r['data'].get('operation');why=r['data'].get('reason')
                if 'shutdown-'+str(operation) in SHUTDOWN_STAGES and why in ('timeout','operation-failed'):
                    self.shutdown_failure=self.shutdown_failure or 'shutdown-'+operation+'-'+why
            if r['kind']=='fault' and r['surface']=='harness' and r['code']=='fixture-step-failed':
                operation=r['data'].get('operation');why=r['data'].get('reason')
                if operation in ('fixture-launch','fixture-observer-start','fixture-navigation','fixture-initial-observation','fixture-initial-exercise','fixture-remount','fixture-remount-exercise','fixture-isolated-renderer') and why in ('browser-policy-blocked','navigation-context-replaced','frame-detached','target-closed','probe-timeout','binding-unavailable','access-refused','unclassified-probe-error','renderer-type-error','renderer-reference-error','renderer-syntax-error','renderer-evaluation-refused','isolated-world-unavailable','isolated-frame-unavailable','isolated-result-unavailable','isolated-evaluation-exception'):
                    self.fixture_failure=operation+'-'+why
            if r['kind']=='terminal': self.terminal=r['code'];self.terminal_at=time.monotonic()
            self.valid_bytes+=len(line)+1
    def summary(self):
        return {'events':self.seq,'counts':self.counts,'stage':self.last_stage,'last_event':self.last_event,'risk':self.risk,'terminal':self.terminal,'coverage':sorted(self.coverage),'current_coverage':sorted(self.current_coverage),'last_diagnostic':self.last_diagnostic,'cdp':self.cdp,'fault':self.fault,'partial_line':bool(self.pending),'validated_bytes':self.valid_bytes,'shutdown_stage':self.shutdown_stage,'shutdown_failure':self.shutdown_failure,'fixture_failure':self.fixture_failure,'selected_extension_observed':self.selected_extension_observed}

def save(path,row):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    with tmp.open('x',encoding='utf-8') as f:
        json.dump(row,f,sort_keys=True,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
    os.replace(tmp,path)

def kill_tree(child):
    try:
        if os.name=='nt':
            subprocess.run(['taskkill','/PID',str(child.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=12,check=False)
        else:os.killpg(child.pid,signal.SIGKILL)
    except (OSError,subprocess.TimeoutExpired):pass
    try:child.wait(timeout=8)
    except subprocess.TimeoutExpired:
        child.kill();child.wait(timeout=8)

def supervised(command, *, cwd, env, folder, phase, timeout, required=(), classify=None, heartbeat=True, startup=75, stall=30, shutdown_timeout=20):
    """Run and tail a uniquely named journal; stdout/stderr never reach disk logs.

    stderr is anonymous temporary storage for the existing bounded classifier.
    Independent parent detects a dead/stalled Node event loop and kills the tree.
    """
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    path=folder/(phase+'.jsonl');summary_path=folder/(phase+'-supervisor.json')
    j=Journal(path);start=time.monotonic();last_print=start;child=None;code=None;reason='not-started'
    save(summary_path,{'schema':SCHEMA,'phase':phase,'status':'RUNNING','journal':path.name})
    with tempfile.TemporaryFile(mode='w+b') as err:
        try:
            child=subprocess.Popen(command,cwd=cwd,env={**env,'MC_FA12_JOURNAL':str(path.resolve())},stdout=subprocess.DEVNULL,stderr=err,creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name=='nt' else 0,start_new_session=os.name!='nt')
            while True:
                j.poll();now=time.monotonic();code=child.poll()
                if code is not None:
                    j.poll();break
                if j.fault:reason='observer-'+j.fault;break
                if now-start>timeout:reason='deadline-exceeded';break
                # A deliberate shutdown ends renderer heartbeats. It does not
                # excuse a stalled close or a process which never exits.
                if j.terminal_at is not None:
                    if now-j.terminal_at>shutdown_timeout:reason=j.shutdown_failure or 'child-exit-after-terminal-timeout';break
                elif j.shutdown_started is not None:
                    if now-j.shutdown_started>shutdown_timeout:reason=j.shutdown_failure or j.shutdown_stage+'-timeout';break
                elif heartbeat:
                    if j.last_heartbeat is None and now-start>startup:reason='observer-startup-timeout';break
                    if j.last_heartbeat is not None and now-j.last_heartbeat>stall:reason='observer-heartbeat-lost';break
                if now-last_print>=5:
                    print('FA12 LIVE',phase,'stage='+j.last_stage,'events='+str(j.seq),'coverage='+','.join(sorted(j.coverage)),flush=True);last_print=now
                    save(summary_path,{'schema':SCHEMA,'phase':phase,'status':'RUNNING',**j.summary()})
                time.sleep(.2)
            if code is None:
                # Never let a killed browser imply that an effect did not occur.
                kill_tree(child);j.poll()
            elif j.shutdown_failure:
                reason=j.shutdown_failure
                if code==0:code=None
            elif j.fixture_failure:
                reason=j.fixture_failure
                if code==0:code=None
            elif code!=0 and j.fault:
                reason='observer-'+j.fault
            elif code!=0:
                err.seek(0,os.SEEK_END);err.seek(max(0,err.tell()-65536));text=err.read(65536).decode('utf-8','replace')
                reason=classify(text) if classify else 'child-failed'
            elif phase=='onboarding' and not j.selected_extension_observed:
                code=None;reason='selected-extension-observation-unverified'
            elif j.pending or j.terminal!='completed' or j.fault or (heartbeat and j.last_heartbeat is None) or not set(required).issubset(j.coverage) or (heartbeat and not j.cdp):
                code=None;reason='observer-terminal-or-coverage-unverified'
            else:reason='exited-0'
        except (OSError,ValueError,TypeError,KeyError,UnicodeError):
            reason='observer-journal-or-launch-failed';code=None
            if child is not None and child.poll() is None:kill_tree(child)
        except BaseException:
            reason='supervisor-interrupted';code=None
            if child is not None and child.poll() is None:kill_tree(child)
            raise
        finally:
            summary={'schema':SCHEMA,'phase':phase,'status':'PASS' if code==0 and reason=='exited-0' else 'UNVERIFIED','reason':reason,**j.summary()}
            if path.is_file() and not path.is_symlink() and path.stat().st_size<=MAX_JOURNAL:summary['journal_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
            save(summary_path,summary)
            print('FA12 JOURNAL',str(folder),'phase='+phase,'status='+summary['status'],'stage='+j.last_stage,'reason='+reason,flush=True)
    return code,reason,summary

class Attempt:
    """One unique attempt; shared lock is intentionally retained on uncertainty."""
    def __init__(self, root, gate):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True)
        self.lock=self.root/'active';self.id=uuid.uuid4().hex;self.folder=self.root/self.id
        self.gate=gate
        self.lock.mkdir() # atomic; no stale-PID guessing or implicit unlock
        self.folder.mkdir()
        save(self.lock/'attempt.json',{'schema':SCHEMA,'run_id':self.id,'gate':gate,'pid':os.getpid()})
        self.armed=False
    def arm(self):
        save(self.folder/'effect-intent.json',{'schema':SCHEMA,'run_id':self.id,'gate':self.gate,'status':'LIVE_EFFECTS_POSSIBLE'})
        self.armed=True
    def finish(self, *, safe, reason):
        save(self.folder/'attempt-result.json',{'schema':SCHEMA,'run_id':self.id,'gate':self.gate,'status':'SAFE_TO_RERUN' if safe else 'RECONCILIATION_REQUIRED','reason':reason})
        if safe:
            (self.lock/'attempt.json').unlink();self.lock.rmdir()
