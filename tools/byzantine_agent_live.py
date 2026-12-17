"""BA04B: durable observation journal for bounded offline fixture campaigns.

Observations remain synthetic. An explicitly supplied disposable lab verifier
may perform bounded arithmetic work through real local Hubs; no general inference.
"""
from __future__ import annotations
import contextlib
import hashlib
import json
import secrets
import sqlite3
import threading
import uuid
from pathlib import Path
from tools import byzantine_agent_experiments as exp
from tools.stable_hub_lab import blackball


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


def lab_key(root, campaign, create=False):
    # Lab-side state, never part of the Agent observation journal or API.
    folder=Path(root)/'.lab-state';path=folder/(campaign+'.key')
    if create:
        folder.mkdir(parents=True,exist_ok=True)
        with path.open('xb') as stream:stream.write(secrets.token_bytes(32))
    key=path.read_bytes()
    if len(key)!=32:raise ValueError('Invalid lab alias key')
    return key


def lab_fault(root, campaign, *, create=None, rounds):
    # This is the operator's experimental configuration, not Agent policy.
    from tools.byzantine_agent_checkpoint import fault_response_number
    path=Path(root)/'.lab-state'/(campaign+'.fault.json')
    if create is not None:
        value=fault_response_number(create,rounds,True)
        with path.open('x',encoding='utf-8') as stream:
            stream.write(exp.encode({'response':value})+'\n')
    data=json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data,dict) or set(data)!={'response'}:raise ValueError('Invalid private lab fault configuration')
    return fault_response_number(data['response'],rounds,True)


def policies(db, config):
    from tools.byzantine_agent_checkpoint import ECONOMIC_DEFAULTS
    db.execute('CREATE TABLE IF NOT EXISTS checkpoint_policies(revision INTEGER PRIMARY KEY,payload TEXT NOT NULL)')
    initial={k:config.get(k,v) for k,v in ECONOMIC_DEFAULTS.items()}
    db.execute('INSERT OR IGNORE INTO checkpoint_policies VALUES(0,?)',(exp.encode(initial),));db.commit()
    rev,payload=db.execute('SELECT revision,payload FROM checkpoint_policies ORDER BY revision DESC LIMIT 1').fetchone()
    return rev,json.loads(payload)


def current_policy(root,campaign,manifest):
    path=Path(root)/campaign/'observations.sqlite3'
    with contextlib.closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=10)) as db:
        rev,payload=db.execute('SELECT revision,payload FROM checkpoint_policies ORDER BY revision DESC LIMIT 1').fetchone()
        return rev,json.loads(payload)


class Campaigns:
    def __init__(self,root,ring0_verifier=None,*,monitor_verifier=None,bastion=None):
        self.bastion=bastion
        self.bastion_states={}

        self.ring0_verifier=ring0_verifier
        # Only a host-provided, enrolled monitor adapter may use this path.
        self.monitor_verifier=monitor_verifier
        self.review_inflight={} # Host-local reservations, shared by both initiators.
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
        config=dict(config);fault=config.pop('maliciousResponse',0)
        data=cp.load(config['checkpoint']);p=cp.plan(config,data)
        fault=cp.fault_response_number(fault,p['cases'],p['config'].get('unfold',False))
        if config['action']!='run' or p['blockers']:raise ValueError('Run blocked: '+('; '.join(p['blockers']) or 'Explicit run required'))
        with self.lock:
            self._idle()
            campaign='ba-'+uuid.uuid4().hex;folder=self.root/campaign;folder.mkdir(parents=True)
            if p['config'].get('unfold'):
                lab_key(self.root,campaign,create=True)
                lab_fault(self.root,campaign,create=fault,rounds=p['cases'])
                with journal(folder) as db:policies(db,p['config'])
            else:
                raw=cp.cp.encoded(cp.project(data,limit=p['cases'],config=p['config']))
                p['checkpointDigest']=cp.cp.digest(raw)
                (folder/'checkpoint-observable.json').write_bytes(raw)
            m=dict(acceptancePolicy='explicit-v1',identityProjection=cp.PROJECTION,schema='ba.campaign.v1',campaign=campaign,plan=p,configurationDigest=exp.digest(p['config']),status='QUEUED',results=[],evidenceClass=cp.SCOPE,engineDigest=cp.engine_digest(),journal='sqlite-v1',executionMode=mode)
            if p['config'].get('unfold'):m['blackballPolicy']='lab-evidence-v1'
            with journal(folder):pass
            exp.write_json(folder/'manifest.json',m)
            if self.bastion is not None:self.sync_bastion(campaign,required=True)
            self._launch(campaign);return m

    def sync_bastion(self,campaign,*,required=False):
        """Materialize accepted work from durable operational receipts only.

        All accepted history and findings stay in the journal. A failed workspace
        operation blocks further acceptance, never reverses a verification or ban.
        Call under the campaign lock so a stale projection cannot overwrite work.
        """
        if self.bastion is None:return None
        with self.turn:
            previous=self.bastion_states.get(campaign,{})
            try:
                with journal(self.root/campaign) as db:
                    records,pending,assurance=bastion_projection(db)
                result=self.bastion.sync(campaign,records)
                if result.get('restore') is None and previous.get('lastRecovery'):
                    result['lastRecovery']=previous['lastRecovery']
                elif result.get('restore') is not None:
                    result['lastRecovery']=result['restore']
                result.update(campaign=campaign,state=('Reassessment required' if pending else 'Verified work' if assurance and all(a['status'] in ('Verified','Replaced by Ring 0 result') for a in assurance) else 'Working'),
                              pending=pending,assurance=assurance,backend='docker-btrfs',error='')
                exp.write_json(self.root/campaign/'bastion-status.json',result)
                self.bastion_states[campaign]=result
            except Exception as exc:
                result=dict(previous,campaign=campaign,state='Blocked',error=str(exc))
                self.bastion_states[campaign]=result
                try:exp.write_json(self.root/campaign/'bastion-status.json',result)
                except OSError:pass
                if required:raise ValueError('Bastion workspace blocked: '+str(exc)) from exc
            return result

    def bastion_status(self):
        with self.turn:
            if self.bastion is None:return {'state':'Disabled','error':''}
            if not self.active:return {'state':'Ready','backend':'docker-btrfs','error':''}
            return self.bastion_states.get(self.active,{'state':'Ready','backend':'docker-btrfs','error':''})

    def update_policy(self,campaign,minimum,maximum,revision):
        from main_computer.credit_units import exact_selection_credit_wei
        exact_selection_credit_wei(minimum,field_name='minWorkerBridgeCredits')
        exact_selection_credit_wei(maximum,field_name='maxRing3Price')
        with self.turn:
            m=exp.load_campaign(self.root,campaign)
            if not m['plan']['config'].get('unfold') or self.active!=campaign or not self.thread or not self.thread.is_alive() or self.stop.is_set():raise ValueError('No active unfolding campaign')
            with journal(self.root/campaign) as db:
                current,policy=policies(db,m['plan']['config'])
                if type(revision) is not int or current!=revision:raise ValueError('Policy changed; refresh and retry')
                updated=dict(policy,minWorkerBridgeCredits=minimum,maxRing3Price=maximum)
                if updated!=policy:
                    db.execute('INSERT INTO checkpoint_policies VALUES(?,?)',(current+1,exp.encode(updated)));db.commit()
            self.turn.notify_all()
            return m

    def _unfold(self,db,m,folder,rid,commit,events):
        from tools import byzantine_agent_checkpoint as cp
        config=m['plan']['config'];data=cp.load(config['checkpoint'])
        if cp.cp.digest(cp.cp.encoded(data))!=m['plan']['checkpointDigest']:raise ValueError('Lab source changed; resume refused')
        key=lab_key(self.root,m['campaign']);consumed=set()
        fault=lab_fault(self.root,m['campaign'],rounds=config['rounds'])
        # Replay only the committed prefix. A new selection is never made until
        # the current acceptance boundary has been released.
        prefix=db.execute('SELECT payload FROM events WHERE run=? ORDER BY step',(rid,)).fetchall()
        for (payload,) in prefix:
            event=json.loads(payload);consumed.add(event['completion']['case_id']);commit(event)
        while len(events)<config['rounds']:
            with self.turn:
                if self.stop.is_set():raise Interrupted()
                revision,policy=policies(db,config)
                event=cp.select_next(data,policy,consumed,key,inject_fault=(len(events)+1==fault),excluded=blackball.excluded(db))
                if event is None:
                    m['status']='WAITING_POLICY';exp.write_json(folder/'manifest.json',m)
                    self.turn.wait(.5);continue
                m['status']='RUNNING';exp.write_json(folder/'manifest.json',m)
                event['checkpoint']['selection']=dict(revision=revision,policy=policy)
                consumed.add(event['completion']['case_id']);commit(event)
        return dict(totals=dict(cost=0,reviewed_history=len(events)),checks={},ok=True)

    def review_checkpoint(self,campaign,expected,method="local"):
        """Review any committed checkpoint response, without advancing the turn."""
        return self._review_checkpoint(campaign,expected,method,self.ring0_verifier)

    def monitor_review_checkpoint(self,campaign,expected,*,verifier=None):
        """Host-internal entry point; only host-owned Monitor adapters are supplied."""
        verifier=verifier if verifier is not None else self.monitor_verifier
        if verifier is None:raise ValueError('Ring 0 Monitor unavailable')
        return self._review_checkpoint(campaign,expected,'ring0',verifier,initiator='monitor')

    def report_suspicion(self,campaign,expected,scope):
        """Free, idempotent lab report on a committed response or its participant.

        The authenticated smoke host is one Requester; it resolves the alias
        from the observation rather than accepting arbitrary identities.
        """
        if type(expected) is not int or expected<1 or scope not in ('response','worker','both'):
            raise ValueError('Invalid suspicion report')
        with self.turn:
            m=exp.load_campaign(self.root,campaign)
            if self.closing or m.get('blackballPolicy')!='lab-evidence-v1':
                raise ValueError('Suspicion reporting requires an unfolding lab campaign')
            with contextlib.ExitStack() as held:
                if not (self.active==campaign and self.thread and self.thread.is_alive()):
                    held.enter_context(lease(self.root/campaign))
                with journal(self.root/campaign) as db:
                    event=db.execute('SELECT payload FROM events WHERE run=? AND step=?',('r00000',expected-1)).fetchone()
                    if event is None:raise ValueError('Observation not committed')
                    participant=json.loads(event[0])['completion']['account']
                    if participant in blackball.excluded(db):raise ValueError('Participant already blackballed')
                    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='checkpoint_reviews'").fetchone():
                        reviewed=db.execute('SELECT payload FROM checkpoint_reviews WHERE step=?',(expected-1,)).fetchone()
                        if reviewed and json.loads(reviewed[0]).get('method')=='ring0-live':raise ValueError('Response already verified by Ring 0')
                    db.execute('CREATE TABLE IF NOT EXISTS checkpoint_suspicions(scope TEXT NOT NULL,target TEXT NOT NULL,source_step INTEGER NOT NULL,PRIMARY KEY(scope,target))')
                    if scope in ('response','both'):
                        db.execute('INSERT OR IGNORE INTO checkpoint_suspicions VALUES(?,?,?)',('response',str(expected),expected-1))
                    if scope in ('worker','both'):
                        db.execute('INSERT OR IGNORE INTO checkpoint_suspicions VALUES(?,?,?)',('worker',participant,expected-1))
                    db.commit()
            self.turn.notify_all()
            return m

    def monitor_queue(self,*,detailed=False):
        """Only committed observations and operational review evidence; no evaluator access."""
        with self.turn:
            campaign=self.active
            if not campaign or self.closing:return campaign,[]
            m=exp.load_campaign(self.root,campaign)
            if m.get('blackballPolicy')!='lab-evidence-v1' or m['status'] in ('CANCELLED','INCOMPLETE'):return campaign,[]
            with journal(self.root/campaign) as db:
                events=db.execute('SELECT step,payload FROM events WHERE run=? ORDER BY step',('r00000',)).fetchall()
                reviews={}
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='checkpoint_reviews'").fetchone():
                    reviews={step:json.loads(payload) for step,payload in db.execute('SELECT step,payload FROM checkpoint_reviews')}
                excluded=blackball.excluded(db)
                reported,workers=suspicion_targets(db)
                # Reporters see only transactions; aggregate wallet linkage internally.
                workers.update(json.loads(payload)['completion']['account'] for step,payload in events if step+1 in reported)
            queue=[]
            for step,payload in events:
                participant=json.loads(payload)['completion']['account']
                if (campaign,step+1) in self.review_inflight or (participant in excluded and self.bastion is None) or reviews.get(step,{}).get('method')=='ring0-live':continue
                reason='Reported response' if step+1 in reported else 'Reported Worker' if participant in workers or participant in excluded else 'Routine'
                queue.append(dict(response=step+1,reason=reason))
            queue.sort(key=lambda x:({'Reported response':0,'Reported Worker':1,'Routine':2}[x['reason']],x['response']))
            return campaign,queue if detailed else [x['response'] for x in queue]

    def _review_checkpoint(self,campaign,expected,method,verifier,*,initiator='requester'):
        from tools import byzantine_agent_checkpoint as cp
        key=(campaign,expected)
        with contextlib.ExitStack() as held:
            with self.turn:
                if type(expected) is not int or expected<1 or self.closing:
                    raise ValueError('Review requires a committed response index')
                if key in self.review_inflight:raise ValueError('Verification already in progress for this response')
                m=exp.load_campaign(self.root,campaign)
                if m['evidenceClass']!=cp.SCOPE:raise ValueError('Only checkpoint arithmetic review is supported')
                cp.require_projected(m)
                folder=self.root/campaign
                owned=self.active==campaign and self.thread and self.thread.is_alive()
                if not owned:held.enter_context(lease(folder))
                with journal(folder) as db:
                    event=db.execute('SELECT payload FROM events WHERE run=? AND step=?',('r00000',expected-1)).fetchone()
                    if event is None:raise ValueError('Observation not committed')
                    db.execute('CREATE TABLE IF NOT EXISTS checkpoint_reviews(step INTEGER PRIMARY KEY,payload TEXT NOT NULL)')
                    existing=db.execute('SELECT payload FROM checkpoint_reviews WHERE step=?',(expected-1,)).fetchone()
                    if existing:
                        prior=json.loads(existing[0]).get('method','local')
                        if prior==method or (method=='ring0' and prior=='ring0-live'):
                            self.sync_bastion(campaign)
                            return m
                        if not (prior=='local' and method=='ring0' and m.get('blackballPolicy')=='lab-evidence-v1'):
                            raise ValueError('Response already reviewed by another method')
                    observation=json.loads(event[0]);db.commit()
                self.review_inflight[key]=initiator
            try:
                # Never hold the campaign lock during network work. Independent
                # responses can be checked in separate banks while the Agent advances.
                if method=='ring0':
                    if verifier is None:raise ValueError('Live Ring 0 Worker unavailable; start with --ring0-worker')
                    proof=verifier.verify(cp._query(observation['checkpoint']['query']))
                    receipt=live_ring0_receipt(observation,proof)
                else:receipt=verification_receipt(observation,method)
                with self.turn:
                    if owned and not (self.active==campaign and self.thread and self.thread.is_alive()):
                        held.enter_context(lease(folder))
                    with journal(folder) as db:
                        current=db.execute('SELECT payload FROM checkpoint_reviews WHERE step=?',(expected-1,)).fetchone()
                        if current!=existing:raise ValueError('Review changed during verification; refresh')
                        payload=exp.encode(receipt)
                        if existing:
                            db.execute('CREATE TABLE IF NOT EXISTS checkpoint_local_reviews(step INTEGER PRIMARY KEY,payload TEXT NOT NULL)')
                            db.execute('INSERT INTO checkpoint_local_reviews VALUES(?,?)',(expected-1,existing[0]))
                            db.execute('UPDATE checkpoint_reviews SET payload=? WHERE step=?',(payload,expected-1))
                        else:
                            db.execute('INSERT INTO checkpoint_reviews VALUES(?,?)',(expected-1,payload))
                        if m.get('blackballPolicy')=='lab-evidence-v1':
                            blackball.apply(db,observation,receipt,expected-1)
                        db.execute('CREATE TABLE IF NOT EXISTS checkpoint_review_origins(step INTEGER PRIMARY KEY,initiator TEXT NOT NULL)')
                        db.execute('INSERT OR REPLACE INTO checkpoint_review_origins VALUES(?,?)',(expected-1,initiator))
                        db.commit()
                    self.sync_bastion(campaign)
                    self.turn.notify_all()
                return m
            finally:
                with self.turn:
                    self.review_inflight.pop(key,None);self.turn.notify_all()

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
            if m.get('journal')!='sqlite-v1' or m['status'] not in ('QUEUED','RUNNING','WAITING_INPUT','WAITING_POLICY','PAUSED','INCOMPLETE'):
                raise ValueError('Campaign is not resumable')
            # Check for an existing writer. The worker also acquires its own lease.
            with lease(self.root/campaign):pass
            if m['engineDigest']!=campaign_engine(m):raise ValueError('Fixture engine changed; resume requires original engine')
            if self.bastion is not None and m['evidenceClass']=='SYNTHETIC_CHECKPOINT_REVIEW':self.sync_bastion(campaign,required=True)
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
                self.sync_bastion(campaign,required=True)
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
                    if checkpoint and config.get('unfold'):result=self._unfold(db,m,folder,rid,commit,events)
                    else:result=cp.evaluate(cp.read_copy(folder,m),config['rounds'],commit) if checkpoint else exp.evaluate(config,cell,commit)
                    if db.execute('SELECT COUNT(*) FROM events WHERE run=?',(rid,)).fetchone()[0]!=len(events):raise ValueError('Unexpected journal suffix')
                    record=dict(schema='ba.fixture-observations.v1',run=rid,cell=cell,result=result,events=events)
                    exp.write_json(folder/(rid+'.json'),record)
                    m['results'].append(dict(run=rid,cell=cell,totals=result['totals'],checks=result['checks'],ok=result['ok'],recordDigest=exp.digest(record)))
                    exp.write_json(folder/'manifest.json',m)
            m['status']='COMPLETE'
        except Interrupted:m['status']=self.stop_status
        except Exception as e:m['status']='INCOMPLETE';m['error']=str(e)
        finally:exp.write_json(folder/'manifest.json',m)


def bastion_projection(db):
    """Identity-free accepted arithmetic transactions, no evaluator access."""
    def payloads(table):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():return {}
        # table is a fixed internal name, never an API parameter.
        return {step:json.loads(raw) for step,raw in db.execute('SELECT step,payload FROM '+table)}
    accepted=payloads('checkpoint_acceptances');reviews=payloads('checkpoint_reviews')
    excluded=blackball.excluded(db);records=[];pending=[];assurance=[]
    for step,raw in db.execute("SELECT step,payload FROM events WHERE run='r00000' ORDER BY step"):
        if step not in accepted:continue
        event=json.loads(raw);item=event['completion'];digest=exp.digest(event)
        if accepted[step]['observationDigest']!=digest:raise ValueError('Acceptance evidence changed')
        receipt=reviews.get(step,{})
        qualified=receipt.get('method')=='ring0-live'
        if qualified and receipt!=live_ring0_receipt(event,receipt['hub']):raise ValueError('Ring 0 evidence changed')
        status=accepted[step]['decision'];value=item['answer']
        if qualified:
            value=receipt['expected'];status='Verified' if receipt['verdict']=='match' else 'Replaced by Ring 0 result'
        elif item['account'] in excluded or receipt.get('verdict')=='mismatch':
            pending.append(step+1);status='Reassessment required'
        records.append(dict(response=step+1,transaction=digest,value=int(value)))
        assurance.append(dict(response=step+1,status=status))
    return records,pending,assurance


def campaign_engine(m):
    if m['evidenceClass']=='SYNTHETIC_CHECKPOINT_REVIEW':
        from tools import byzantine_agent_checkpoint as cp
        return cp.engine_digest()
    return engine_digest()


def verification_receipt(event,method):
    """Local comparison and legacy simulated receipt replay; no new simulated Ring 0 reviews."""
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



def live_ring0_receipt(event,proof):
    """Bind returned Hub evidence to the observation without recomputing its answer."""
    from tools import byzantine_agent_checkpoint as cp
    import re
    from main_computer.stable_hub_ring0 import parse_ring0_price_wei
    from main_computer.credit_units import credit_wei_to_decimal_text
    required={'expected','request_id','session_id','cluster_id','model','charged_credits'}
    if not isinstance(proof,dict) or set(proof)!=required:raise ValueError('Invalid Ring 0 evidence')
    if not all(isinstance(v,str) for v in proof.values()):raise ValueError('Invalid Ring 0 evidence')
    if (not re.fullmatch(r'[0-9]{1,3}',proof['expected']) or int(proof['expected'])>198
            or not re.fullmatch(r'req_[0-9a-f]{32}',proof['request_id'])
            or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',proof['session_id'])
            or not re.fullmatch(r'ring0-smoke-[0-9a-f]{24}',proof['cluster_id'])
            or proof['model']!='lab-bounded-addition-v1'
            or credit_wei_to_decimal_text(parse_ring0_price_wei(proof['charged_credits']))!=proof['charged_credits']):
        raise ValueError('Invalid live Ring 0 reference receipt')
    item=event['completion'];cp._query(event['checkpoint']['query'])
    if not cp.PARTICIPANT.fullmatch(item['account']):raise ValueError('Invalid participant')
    observed=item['answer'];expected=proof['expected']
    return dict(schema='wec05be.review.v1',case=item['case_id'],participant=item['account'],expected=expected,
        observed=observed,verdict='match' if expected.encode()==observed.encode() else 'mismatch',cost=1,
        scope='live disposable Hub Ring 0 arithmetic Worker; enrollment not independent execution attestation',
        method='ring0-live',observationDigest=exp.digest(event),hub=proof)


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


def suspicion_targets(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='checkpoint_suspicions'").fetchone():return set(),set()
    rows=db.execute('SELECT scope,target FROM checkpoint_suspicions').fetchall()
    return {int(target) for scope,target in rows if scope=='response'},{target for scope,target in rows if scope=='worker'}


def monitor_intelligence(root,campaign):
    """Read-only owner-side view of operational lab facts, never evaluator labels.

    The lab has one Requester. Scores are provisional H/F * D, not settlement
    entitlements. Legacy reports are counted by their recorded source transaction.
    """
    from fractions import Fraction
    from main_computer.credit_units import credit_wei_to_decimal_text
    from tools import byzantine_agent_checkpoint as cp
    m=exp.load_campaign(root,campaign)
    if m.get('blackballPolicy')!='lab-evidence-v1':
        return dict(campaign=campaign,reporter=None,transactions=[],workers=[])
    source=cp.load(m['plan']['config']['checkpoint'])
    if cp.cp.digest(cp.cp.encoded(source))!=m['plan']['checkpointDigest']:
        raise ValueError('Lab source changed')
    key=lab_key(root,campaign)
    cases={x['id']:x for x in cp.cp.initial_eligible_population(source)[1]}
    facts={x['facts']['wallet']:x['facts'] for x in source['workers']}
    with journal(Path(root)/campaign) as db:
        events=[(step,json.loads(payload)) for step,payload in db.execute("SELECT step,payload FROM events WHERE run='r00000' ORDER BY step")]
        def exists(table):return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone()
        reports={step for (step,) in db.execute('SELECT DISTINCT source_step FROM checkpoint_suspicions')} if exists('checkpoint_suspicions') else set()
        reviews={step:json.loads(payload) for step,payload in db.execute('SELECT step,payload FROM checkpoint_reviews')} if exists('checkpoint_reviews') else {}
        origins=dict(db.execute('SELECT step,initiator FROM checkpoint_review_origins')) if exists('checkpoint_review_origins') else {}
        banned=blackball.excluded(db)
    transactions=[];workers={};hits=matches=0
    for step,event in events:
        item=event['completion'];wallet=cases[item['case_id']]['wallet'];alias=item['account']
        if cp.participant_alias(key,wallet)!=alias:raise ValueError('Invalid lab transaction identity binding')
        receipt=reviews.get(step,{})
        verdict=receipt.get('verdict') if receipt.get('method')=='ring0-live' else None
        flagged=step in reports
        hits+=int(flagged and verdict=='mismatch');matches+=int(flagged and verdict=='match')
        w=workers.setdefault(wallet,dict(wallet=wallet,participant=alias,availableCreditWei=None if facts[wallet]['available_credit_wei'] is None else str(facts[wallet]['available_credit_wei']),blackballed=alias in banned,transactions=0,flags=0,confirmedDefects=0))
        w['transactions']+=1;w['flags']+=int(flagged);w['confirmedDefects']+=int(flagged and verdict=='mismatch')
        transactions.append(dict(response=step+1,transaction=item['case_id'],wallet=wallet,flagged=flagged,verdict=verdict or 'unresolved',initiator=origins.get(step) if verdict else None))
    total=len(reports)
    effectiveness=Fraction(hits,total) if total else Fraction(0)
    for w in workers.values():
        w['valueAdded']=str(effectiveness*w['confirmedDefects'])
        w['availableCredits']=credit_wei_to_decimal_text(w['availableCreditWei']) if w['availableCreditWei'] is not None else None
    return dict(campaign=campaign,reporter=dict(identity='Local lab Requester',flags=total,confirmedDefects=hits,verifiedMatches=matches,unresolved=total-hits-matches,effectiveness=str(effectiveness)),transactions=transactions,workers=list(workers.values()))


def checkpoint_suspicions(root,campaign):
    with contextlib.closing(sqlite3.connect((Path(root)/campaign/'observations.sqlite3').resolve().as_uri()+'?mode=ro',uri=True)) as db:
        return suspicion_targets(db)


def checkpoint_blackballs(root,campaign):
    with contextlib.closing(sqlite3.connect((Path(root)/campaign/'observations.sqlite3').resolve().as_uri()+'?mode=ro',uri=True)) as db:
        return blackball.entries(db)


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
        events=[]
        if m['plan']['config'].get('unfold'):
            data=cp.load(m['plan']['config']['checkpoint'])
            if cp.cp.digest(cp.cp.encoded(data))!=m['plan']['checkpointDigest']:return False
            key=lab_key(root,campaign);consumed=set();last=-1
            fault=lab_fault(root,campaign,rounds=m['plan']['cases'])
            with journal(root/campaign) as db:
                policy_history={rev:json.loads(p) for rev,p in db.execute('SELECT revision,payload FROM checkpoint_policies')}
                bans=blackball.entries(db)
            for observed in record['events']:
                selection=observed['checkpoint']['selection'];rev=selection['revision']
                if rev<last or policy_history.get(rev)!=selection['policy']:return False
                event=cp.select_next(data,selection['policy'],consumed,key,inject_fault=(len(events)+1==fault),
                                     excluded={b['participant'] for b in bans if b['effectiveCount']<=len(events)})
                if event is None:return False
                event['checkpoint']['selection']=selection;events.append(event);consumed.add(event['completion']['case_id']);last=rev
            result=dict(totals=dict(cost=0,reviewed_history=len(events)),checks={},ok=True)
        else:result=cp.evaluate(cp.read_copy(root/campaign,m),m['plan']['config']['rounds'],events.append)
        if exp.digest(dict(record,result=result,events=events))!=exp.digest(record):return False
        # The user checks are a separate append-only record, not original observations.
        # Validate only actually recorded receipts; never check unchecked responses.
        with contextlib.closing(sqlite3.connect((root/campaign/'observations.sqlite3').resolve().as_uri()+'?mode=ro',uri=True)) as db:
            reviews={}
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='checkpoint_reviews'").fetchone():
                for step,payload in db.execute('SELECT step,payload FROM checkpoint_reviews'):
                    if not 0<=step<len(events):return False
                    try:
                        receipt=json.loads(payload)
                        if receipt.get('method')=='ring0-live':
                            # Structural and observation-binding validation only; do not replay a paid Hub request.
                            expected=live_ring0_receipt(events[step],receipt['hub'])
                        else:expected=verification_receipt(events[step],receipt.get('method','local'))
                    except (ValueError,KeyError,TypeError):return False
                    if payload!=exp.encode(expected):return False
                    reviews[step]=receipt
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='checkpoint_suspicions'").fetchone():
                for scope,target,source_step in db.execute('SELECT scope,target,source_step FROM checkpoint_suspicions'):
                    if not 0<=source_step<len(events):return False
                    if scope=='response' and target==str(source_step+1):continue
                    if scope=='worker' and target==events[source_step]['completion']['account']:continue
                    return False
            if m.get('blackballPolicy')=='lab-evidence-v1':
                try:
                    if not blackball.validate(bans,events,reviews):return False
                except (ValueError,KeyError,TypeError,IndexError):return False
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='checkpoint_local_reviews'").fetchone():
                for step,payload in db.execute('SELECT step,payload FROM checkpoint_local_reviews'):
                    if not 0<=step<len(events) or reviews.get(step,{}).get('method')!='ring0-live':return False
                    if payload!=exp.encode(verification_receipt(events[step],'local')):return False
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
