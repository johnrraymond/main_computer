"""BA04B: durable observation journal for bounded offline fixture campaigns.

Only the existing WEC synthetic evaluator is callable. No network inference,
command execution, settlement, or real participant control is supplied here.
"""
from __future__ import annotations
import contextlib
import hashlib
import json
import sqlite3
import threading
import uuid
from pathlib import Path
from tools import byzantine_agent_experiments as exp


def engine_digest():
    # Pin the deterministic fixture generator and evaluator as well as the adapter.
    from tools.stable_hub_lab import ring3_verification_cascade, ring3_trust_model
    return exp.digest({Path(m.__file__).name:hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest() for m in (exp,exp.wec,ring3_verification_cascade,ring3_trust_model)})


@contextlib.contextmanager
def journal(folder):
    db=sqlite3.connect(folder/'observations.sqlite3', timeout=10)
    try:
        db.execute('CREATE TABLE IF NOT EXISTS events (run TEXT, step INTEGER, payload TEXT NOT NULL, PRIMARY KEY(run,step))')
        db.commit()
        yield db
    finally:
        db.close()


@contextlib.contextmanager
def lease(folder):
    """OS-held exclusive campaign lease; released on normal exit or process death."""
    with (folder/'writer.lock').open('a+b') as f:
        f.seek(0,2)
        if not f.tell(): f.write(b'0'); f.flush()
        f.seek(0)
        if __import__('os').name=='nt':
            import msvcrt
            try: msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            except OSError as e: raise ValueError('Campaign already has a writer') from e
            try: yield
            finally: f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
        else:
            import fcntl
            try: fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except OSError as e: raise ValueError('Campaign already has a writer') from e
            try: yield
            finally: fcntl.flock(f,fcntl.LOCK_UN)


class Interrupted(Exception): pass


class Campaigns:
    def __init__(self,root):
        self.root=Path(root);self.lock=threading.RLock();self.thread=None;self.active=None;self.stop=threading.Event();self.stop_status='PAUSED'

    def start(self,config):
        p=exp.plan(config)
        if config['action']!='run' or p['blockers']:raise ValueError('; '.join(p['blockers']) or 'Explicit run required')
        with self.lock:
            self._idle()
            campaign='ba-'+uuid.uuid4().hex;folder=self.root/campaign;folder.mkdir(parents=True)
            m=dict(schema='ba.campaign.v1',campaign=campaign,plan=p,configurationDigest=exp.digest(config),status='QUEUED',results=[],evidenceClass='SYNTHETIC_WEC04B',engineDigest=engine_digest(),journal='sqlite-v1')
            with journal(folder):pass
            exp.write_json(folder/'manifest.json',m)
            self._launch(campaign)
            return m

    def _idle(self):
        if self.thread and self.thread.is_alive():raise ValueError('A local campaign is already running')

    def _launch(self,campaign):
        self.active=campaign;self.stop.clear();self.stop_status='PAUSED'
        self.thread=threading.Thread(target=self._run,args=(campaign,),name='ba-fixture-campaign',daemon=False)
        self.thread.start()

    def resume(self,campaign):
        with self.lock:
            self._idle();m=exp.load_campaign(self.root,campaign)
            if m.get('journal')!='sqlite-v1' or m['status'] not in ('QUEUED','RUNNING','PAUSED','INCOMPLETE'):
                raise ValueError('Campaign is not resumable')
            # Check for an existing writer. The worker also acquires its own lease.
            with lease(self.root/campaign):pass
            if m['engineDigest']!=engine_digest():raise ValueError('Fixture engine changed; resume requires original engine')
            self._launch(campaign)
            return m

    def control(self,campaign,operation):
        if operation=='resume':return self.resume(campaign)
        if operation not in ('pause','cancel'):raise ValueError('Unknown campaign control')
        with self.lock:
            if self.active!=campaign or not self.thread or not self.thread.is_alive():raise ValueError('Campaign is not running in this host')
            self.stop_status='CANCELLED' if operation=='cancel' else 'PAUSED';self.stop.set()
            return exp.load_campaign(self.root,campaign)

    def close(self):
        with self.lock:
            if self.thread and self.thread.is_alive():self.stop.set()
            thread=self.thread
        if thread:thread.join()

    def _run(self,campaign):
        folder=self.root/campaign
        try:
            with lease(folder):self._owned_run(campaign,folder)
        except ValueError:
            # A second host may win the lease; never write its manifest.
            return

    def _owned_run(self,campaign,folder):
        m=exp.load_campaign(self.root,campaign);config=m['plan']['config'];cells=list(exp.configurations(exp.plan(config)))
        if m['engineDigest']!=engine_digest() or m['status'] in ('COMPLETE','CANCELLED'):return
        m['status']='RUNNING';m.pop('error',None);exp.write_json(folder/'manifest.json',m)
        try:
            with journal(folder) as db:
                for index,cell in enumerate(cells):
                    if self.stop.is_set():raise Interrupted()
                    rid=f'r{index:05d}'
                    if index<len(m['results']):
                        exp.load_run(self.root,campaign,rid);continue
                    events=[]
                    def commit(event):
                        if self.stop.is_set():raise Interrupted()
                        step=len(events);payload=exp.encode(event)
                        previous=db.execute('SELECT payload FROM events WHERE run=? AND step=?',(rid,step)).fetchone()
                        if previous is not None:
                            if previous[0]!=payload:raise ValueError('Committed fixture prefix mismatch; resume refused')
                        else:
                            db.execute('INSERT INTO events VALUES(?,?,?)',(rid,step,payload));db.commit()
                        events.append(event)
                    result=exp.evaluate(config,cell,commit)
                    if db.execute('SELECT COUNT(*) FROM events WHERE run=?',(rid,)).fetchone()[0]!=len(events):raise ValueError('Unexpected journal suffix')
                    record=dict(schema='ba.fixture-observations.v1',run=rid,cell=cell,result=result,events=events)
                    exp.write_json(folder/(rid+'.json'),record)
                    m['results'].append(dict(run=rid,cell=cell,totals=result['totals'],checks=result['checks'],ok=result['ok'],recordDigest=exp.digest(record)))
                    exp.write_json(folder/'manifest.json',m)
            m['status']='COMPLETE'
        except Interrupted:m['status']=self.stop_status
        except Exception as e:m['status']='INCOMPLETE';m['error']=str(e)
        finally:exp.write_json(folder/'manifest.json',m)


def snapshot(root,campaign,run='',step=-1,*,global_step=None):
    """Read committed observations only; supports legacy completed records."""
    m=exp.load_campaign(root,campaign);folder=root/campaign
    if m.get('journal')!='sqlite-v1':
        if not m['results']:return m,None,0,0,0
        if global_step is not None:
            total=len(m['results'])*m['plan']['config']['rounds'];g=min(global_step,total-1);idx,step=divmod(g,m['plan']['config']['rounds']);run=f'r{idx:05d}'
        rid=run or m['results'][-1]['run'];_,record=exp.load_run(root,campaign,rid);events=record['events'];n=len(events);i=n-1 if step==-1 else step
        if not 0<=i<n:raise ValueError('Event index outside recorded trajectory')
        return m,dict(run=rid,step=i,event=events[i]),n,sum(x['cost'] for x in events[:i+1]),sum(x['totals'].get('advisory',0)+x['totals'].get('verified',0)+x['totals'].get('rejected',0)+x['totals'].get('deferred',0) for x in m['results'])
    if run and not __import__('re').fullmatch(r'r[0-9]{5}',run):raise ValueError('Invalid run id')
    if type(step) is not int or step< -1:raise ValueError('Invalid event index')
    with contextlib.closing(sqlite3.connect(f'{(folder/"observations.sqlite3").resolve().as_uri()}?mode=ro',uri=True,timeout=10)) as db:
        db.execute('BEGIN')
        total=db.execute('SELECT COUNT(*) FROM events').fetchone()[0]
        if global_step is not None and total:
            g=min(global_step,total-1);idx,step=divmod(g,m['plan']['config']['rounds']);run=f'r{idx:05d}'
        rid=run or db.execute('SELECT MAX(run) FROM events').fetchone()[0]
        n=db.execute('SELECT COUNT(*) FROM events WHERE run=?',(rid,)).fetchone()[0]
        if not n:
            if run:raise ValueError('Run has no committed events')
            return m,None,0,0,total
        i=n-1 if step==-1 else step
        if not 0<=i<n:raise ValueError('Event index outside recorded trajectory')
        payload=db.execute('SELECT payload FROM events WHERE run=? AND step=?',(rid,i)).fetchone()[0]
        # Cost is an observed quantity, not evaluator ground truth.
        cost=sum(json.loads(x[0])['cost'] for x in db.execute('SELECT payload FROM events WHERE run=? AND step<=?',(rid,i)))
        return m,dict(run=rid,step=i,event=json.loads(payload)),n,cost,total


def verify_record(root,campaign,run):
    m,record=exp.load_run(root,campaign,run)
    if m.get('journal')=='sqlite-v1':
        folder=root/campaign
        with contextlib.closing(sqlite3.connect(f'{(folder/"observations.sqlite3").resolve().as_uri()}?mode=ro',uri=True)) as db:
            rows=db.execute('SELECT step,payload FROM events WHERE run=? ORDER BY step',(run,)).fetchall()
        if rows!=[(i,exp.encode(event)) for i,event in enumerate(record['events'])]:return False
    return exp.verify_record(root,campaign,run)
