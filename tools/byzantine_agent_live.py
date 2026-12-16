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
        self.root=Path(root);self.lock=threading.RLock();self.thread=None;self.active=None;self.stop=threading.Event();self.stop_status='PAUSED';self.closing=False;self.turn=threading.Condition(self.lock);self.waiting_count=None

    def start(self,config,mode='speed-run'):
        if mode not in ('interactive','speed-run'):raise ValueError('Invalid execution mode')
        p=exp.plan(config)
        if config['action']!='run' or p['blockers']:raise ValueError('; '.join(p['blockers']) or 'Explicit run required')
        with self.lock:
            self._idle()
            campaign='ba-'+uuid.uuid4().hex;folder=self.root/campaign;folder.mkdir(parents=True)
            m=dict(schema='ba.campaign.v1',campaign=campaign,plan=p,configurationDigest=exp.digest(config),status='QUEUED',results=[],trustPolicy=exp.TRUST_POLICY,evidenceClass='SYNTHETIC_WEC04B',engineDigest=engine_digest(),journal='sqlite-v1',executionMode=mode)
            with journal(folder):pass
            exp.write_json(folder/'manifest.json',m)
            self._launch(campaign)
            return m

    def start_checkpoint(self,config,mode='interactive'):
        from tools import byzantine_agent_checkpoint as cp
        if mode not in ('interactive','speed-run'):raise ValueError('Invalid execution mode')
        data=cp.load(config['checkpoint']);p=cp.plan(config,data)
        if config['action']!='run' or p['blockers']:raise ValueError('Run blocked: '+('; '.join(p['blockers']) or 'Explicit run required'))
        with self.lock:
            self._idle()
            raw=cp.cp.encoded(cp.project(data,limit=p['cases']))
            p['checkpointDigest']=cp.cp.digest(raw)
            campaign='ba-'+uuid.uuid4().hex;folder=self.root/campaign;folder.mkdir(parents=True)
            (folder/'checkpoint-observable.json').write_bytes(raw)
            m=dict(acceptancePolicy='explicit-v1',identityProjection=cp.PROJECTION,schema='ba.campaign.v1',campaign=campaign,plan=p,configurationDigest=exp.digest(p['config']),status='QUEUED',results=[],evidenceClass=cp.SCOPE,engineDigest=cp.engine_digest(),journal='sqlite-v1',executionMode=mode)
            with journal(folder):pass
            exp.write_json(folder/'manifest.json',m);self._launch(campaign);return m

    def review_checkpoint(self,campaign,expected,method="local"):
        """Review any committed checkpoint response, without advancing the turn."""
        from tools import byzantine_agent_checkpoint as cp
        with self.turn:
            if type(expected) is not int or expected<1 or self.closing:
                raise ValueError('Review requires a committed response index')
            m=exp.load_campaign(self.root,campaign)
            if m['evidenceClass']!=cp.SCOPE:raise ValueError('Only checkpoint arithmetic review is supported')
            cp.require_projected(m)
            folder=self.root/campaign
            owned=self.active==campaign and self.thread and self.thread.is_alive()
            with (contextlib.nullcontext() if owned else lease(folder)):
                with journal(folder) as db:
                    event=db.execute('SELECT payload FROM events WHERE run=? AND step=?',('r00000',expected-1)).fetchone()
                    if event is None:raise ValueError('Observation not committed')
                    db.execute('CREATE TABLE IF NOT EXISTS checkpoint_reviews(step INTEGER PRIMARY KEY,payload TEXT NOT NULL)')
                    receipt=verification_receipt(json.loads(event[0]),method);payload=exp.encode(receipt)
                    db.execute('INSERT OR IGNORE INTO checkpoint_reviews VALUES(?,?)',(expected-1,payload));db.commit()
                    if db.execute('SELECT payload FROM checkpoint_reviews WHERE step=?',(expected-1,)).fetchone()[0]!=payload:raise ValueError('Review receipt mismatch')
            return m

    def _idle(self):
        if self.closing:raise ValueError('Laboratory is shutting down')
        if self.thread and self.thread.is_alive():raise ValueError('A local campaign is already running')

    def _launch(self,campaign):
        self.active=campaign;self.waiting_count=None;self.stop.clear();self.stop_status='PAUSED'
        self.thread=threading.Thread(target=self._run,args=(campaign,),name='ba-fixture-campaign',daemon=False)
        self.thread.start()

    def resume(self,campaign):
        with self.lock:
            self._idle();m=exp.load_campaign(self.root,campaign)
            if m.get('journal')!='sqlite-v1' or m['status'] not in ('QUEUED','RUNNING','WAITING_INPUT','PAUSED','INCOMPLETE'):
                raise ValueError('Campaign is not resumable')
            # Check for an existing writer. The worker also acquires its own lease.
            with lease(self.root/campaign):pass
            if m['engineDigest']!=campaign_engine(m):raise ValueError('Fixture engine changed; resume requires original engine')
            self._launch(campaign)
            return m

    def control(self,campaign,operation):
        if operation=='resume':return self.resume(campaign)
        if operation not in ('pause','cancel'):raise ValueError('Unknown campaign control')
        with self.lock:
            if self.active!=campaign or not self.thread or not self.thread.is_alive():raise ValueError('Campaign is not running in this host')
            self.stop_status='CANCELLED' if operation=='cancel' else 'PAUSED';self.stop.set();self.turn.notify_all()
            return exp.load_campaign(self.root,campaign)

    def advance(self,campaign,expected,decision="next"):
        """Release exactly one boundary; stale/double submissions cannot queue permits."""
        with self.turn:
            if (type(expected) is not int or self.active!=campaign or self.stop.is_set()
                or self.closing or self.waiting_count is None or self.waiting_count!=expected):
                raise ValueError('Next requires the current waiting observation; refresh the live conversation')
            m=exp.load_campaign(self.root,campaign)
            if m.get('executionMode')!='interactive':raise ValueError('Not an interactive campaign')
            if m['evidenceClass']=='SYNTHETIC_CHECKPOINT_REVIEW':
                from tools import byzantine_agent_checkpoint as cp
                cp.require_projected(m)
                if decision not in ('provisional','manual'):raise ValueError('Choose Provisional or Manual acceptance')
                with journal(self.root/campaign) as db:
                    event=db.execute('SELECT payload FROM events WHERE run=? AND step=?',('r00000',expected-1)).fetchone()
                    if event is None:raise ValueError('Observation not committed')
                    db.execute('CREATE TABLE IF NOT EXISTS checkpoint_acceptances(step INTEGER PRIMARY KEY,payload TEXT NOT NULL)')
                    payload=exp.encode(acceptance_receipt(json.loads(event[0]),decision))
                    db.execute('INSERT OR IGNORE INTO checkpoint_acceptances VALUES(?,?)',(expected-1,payload));db.commit()
                    if db.execute('SELECT payload FROM checkpoint_acceptances WHERE step=?',(expected-1,)).fetchone()[0]!=payload:raise ValueError('Acceptance already recorded')
            elif decision!='next':raise ValueError('Legacy experiment requires Next')
            self.waiting_count=None
            self.turn.notify_all()
            return m

    def _wait_turn(self,m,folder,count):
        with self.turn:
            if self.stop.is_set():raise Interrupted()
            m['status']='WAITING_INPUT';exp.write_json(folder/'manifest.json',m)
            self.waiting_count=count
            while self.waiting_count is not None and not self.stop.is_set():
                self.turn.wait(.2)
            self.waiting_count=None
            if self.stop.is_set():raise Interrupted()
            m['status']='RUNNING';exp.write_json(folder/'manifest.json',m)

    def close(self):
        with self.lock:
            self.closing=True
            if self.thread and self.thread.is_alive():self.stop.set();self.turn.notify_all()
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
        m=exp.load_campaign(self.root,campaign);config=m['plan']['config']
        checkpoint=m['evidenceClass']=='SYNTHETIC_CHECKPOINT_REVIEW'
        if checkpoint:
            from tools import byzantine_agent_checkpoint as cp
            cells=[cp.cell()]
        else:cells=list(exp.configurations(exp.plan(config)))
        if m['engineDigest']!=campaign_engine(m) or m['status'] in ('COMPLETE','CANCELLED'):return
        m['status']='RUNNING';m.pop('error',None);exp.write_json(folder/'manifest.json',m)
        try:
            with journal(folder) as db:
                existing=db.execute('SELECT COUNT(*) FROM events').fetchone()[0]
                interactive=m.get('executionMode')=='interactive'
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
                        count=index*config['rounds']+step+1
                        # Stop inside the evaluator callback, before the next case is evaluated.
                        # Rebuilding an already committed prefix must not consume new Next permits.
                        if interactive and count>=existing and (checkpoint or count<m['plan']['cases']) and not (checkpoint and _has_acceptance(db,step)):
                            self._wait_turn(m,folder,count)
                    result=cp.evaluate(cp.read_copy(folder,m),config['rounds'],commit) if checkpoint else exp.evaluate(config,cell,commit)
                    if db.execute('SELECT COUNT(*) FROM events WHERE run=?',(rid,)).fetchone()[0]!=len(events):raise ValueError('Unexpected journal suffix')
                    record=dict(schema='ba.fixture-observations.v1',run=rid,cell=cell,result=result,events=events)
                    exp.write_json(folder/(rid+'.json'),record)
                    m['results'].append(dict(run=rid,cell=cell,totals=result['totals'],checks=result['checks'],ok=result['ok'],recordDigest=exp.digest(record)))
                    exp.write_json(folder/'manifest.json',m)
            m['status']='COMPLETE'
        except Interrupted:m['status']=self.stop_status
        except Exception as e:m['status']='INCOMPLETE';m['error']=str(e)
        finally:exp.write_json(folder/'manifest.json',m)


def campaign_engine(m):
    if m['evidenceClass']=='SYNTHETIC_CHECKPOINT_REVIEW':
        from tools import byzantine_agent_checkpoint as cp
        return cp.engine_digest()
    return engine_digest()


def verification_receipt(event,method):
    """Synthetic independent reference routes; never consult evaluator labels."""
    from tools import byzantine_agent_checkpoint as cp
    if method=='local':return cp.check(event)
    if method!='ring0':raise ValueError('Unsupported verification method')
    q=cp._query(event['checkpoint']['query']);item=event['completion']
    if not cp.PARTICIPANT.fullmatch(item['account']):raise ValueError('Invalid participant')
    # Ring 0 fixture reproduces the result independently of the local check.
    total=q['operands'][0]
    for _ in range(q['operands'][1]):total+=1
    expected=str(total);observed=item['answer']
    return dict(schema='wec05be.review.v1',case=item['case_id'],participant=item['account'],expected=expected,observed=observed,verdict='match' if expected.encode()==observed.encode() else 'mismatch',cost=1,scope='simulated Ring 0 arithmetic reference; no live Hub request',method='ring0')


def acceptance_receipt(event,decision):
    if decision not in ('manual','provisional'):raise ValueError('Invalid acceptance method')
    return dict(schema='wec05bf4.acceptance.v1',case=event['completion']['case_id'],decision=decision,observationDigest=exp.digest(event),scope='synthetic laboratory use only')


def _has_acceptance(db,step):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='checkpoint_acceptances'").fetchone() and db.execute('SELECT 1 FROM checkpoint_acceptances WHERE step=?',(step,)).fetchone())


def checkpoint_decisions(root,campaign,through):
    """Read separate immutable acceptance/review receipts for displayed responses."""
    from tools import byzantine_agent_checkpoint as cp
    cp.require_projected(exp.load_campaign(root,campaign))
    with contextlib.closing(sqlite3.connect((root/campaign/'observations.sqlite3').resolve().as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        def read(table):
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():return {}
            return {step:json.loads(payload) for step,payload in db.execute('SELECT step,payload FROM '+table+' WHERE step<=?',(through,))}
        return read('checkpoint_acceptances'),read('checkpoint_reviews')


def checkpoint_review(root,campaign,step):
    from tools import byzantine_agent_checkpoint as cp
    cp.require_projected(exp.load_campaign(root,campaign))
    # Read-only lookup; never create a table during playback.
    path=root/campaign/'observations.sqlite3'
    with contextlib.closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='checkpoint_reviews'").fetchone():return None
        row=db.execute('SELECT payload FROM checkpoint_reviews WHERE step=?',(step,)).fetchone()
        return json.loads(row[0]) if row else None


def snapshot(root,campaign,run='',step=-1,*,global_step=None,history_limit=0):
    """Read committed observations only; supports legacy completed records."""
    m=exp.load_campaign(root,campaign);folder=root/campaign
    if m.get('evidenceClass')=='SYNTHETIC_CHECKPOINT_REVIEW':
        from tools import byzantine_agent_checkpoint as cp
        cp.require_projected(m)
        if history_limit:history_limit=10000
    if m.get('journal')!='sqlite-v1':
        if not m['results']:return m,None,0,0,0
        if global_step is not None:
            total=len(m['results'])*m['plan']['config']['rounds'];g=min(global_step,total-1);idx,step=divmod(g,m['plan']['config']['rounds']);run=f'r{idx:05d}'
        rid=run or m['results'][-1]['run'];_,record=exp.load_run(root,campaign,rid);events=record['events'];n=len(events);i=n-1 if step==-1 else step
        if not 0<=i<n:raise ValueError('Event index outside recorded trajectory')
        return m,dict(run=rid,step=i,event=events[i],history=[dict(step=j,event=events[j]) for j in range(max(0,i-history_limit),i)]),n,sum(x['cost'] for x in events[:i+1]),sum(x['totals'].get('advisory',0)+x['totals'].get('verified',0)+x['totals'].get('rejected',0)+x['totals'].get('deferred',0) for x in m['results'])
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
        history=[dict(step=j,event=json.loads(p)) for j,p in db.execute('SELECT step,payload FROM events WHERE run=? AND step>=? AND step<? ORDER BY step',(rid,max(0,i-history_limit),i))] if history_limit else []
        return m,dict(run=rid,step=i,event=json.loads(payload),history=history),n,cost,total


def verify_record(root,campaign,run):
    m,record=exp.load_run(root,campaign,run)
    if m.get('journal')=='sqlite-v1':
        folder=root/campaign
        with contextlib.closing(sqlite3.connect(f'{(folder/"observations.sqlite3").resolve().as_uri()}?mode=ro',uri=True)) as db:
            rows=db.execute('SELECT step,payload FROM events WHERE run=? ORDER BY step',(run,)).fetchall()
        if rows!=[(i,exp.encode(event)) for i,event in enumerate(record['events'])]:return False
    if m['evidenceClass']=='SYNTHETIC_CHECKPOINT_REVIEW':
        from tools import byzantine_agent_checkpoint as cp
        events=[];result=cp.evaluate(cp.read_copy(root/campaign,m),m['plan']['config']['rounds'],events.append)
        if exp.digest(dict(record,result=result,events=events))!=exp.digest(record):return False
        # The user checks are a separate append-only record, not original observations.
        # Validate only actually recorded receipts; never check unchecked responses.
        with contextlib.closing(sqlite3.connect((root/campaign/'observations.sqlite3').resolve().as_uri()+'?mode=ro',uri=True)) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='checkpoint_reviews'").fetchone():
                for step,payload in db.execute('SELECT step,payload FROM checkpoint_reviews'):
                    if not 0<=step<len(events):return False
                    try: expected=verification_receipt(events[step],json.loads(payload).get('method','local'))
                    except (ValueError,KeyError,TypeError):return False
                    if payload!=exp.encode(expected):return False
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='checkpoint_acceptances'").fetchone():
                receipts=db.execute('SELECT step,payload FROM checkpoint_acceptances ORDER BY step').fetchall()
                for step,payload in receipts:
                    if not 0<=step<len(events):return False
                    try:expected=acceptance_receipt(events[step],json.loads(payload)['decision'])
                    except (ValueError,KeyError,TypeError):return False
                    if payload!=exp.encode(expected):return False
            else:receipts=[]
            if m.get('acceptancePolicy')=='explicit-v1' and m.get('executionMode')=='interactive' and len(receipts)!=len(events):return False
        return True
    return exp.verify_record(root,campaign,run)
