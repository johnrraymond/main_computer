"""Local interactive front end for the SC26A research campaign, not a game law."""
from __future__ import annotations
import argparse
from copy import deepcopy
from collections import deque
import json
import math
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit, parse_qs
from tools import nanojev_sc26a_execution_smoke as E
from tools import nanojev_sc26a_live_replay as Review
from tools import sc27_scheduler as Schedule

T, S, A, G = E.T, E.S, E.A, E.G
ROOT = E.ROOT.parent / 'SC26A-play'
MODES = ('math', *E.MODES)
CLOCK_MODES = ('rounds', 'realtime')
DEFAULT_RESPONSE_SECONDS = 15


def defaults():
    return dict(seed=A.SEED, scenario='directed', turns=6, mode='combined', pairsPerDecision=1,
                dials=dict(S.DEFAULT_DIALS), targetsPP=dict(beginning=33, middle=33, endgame=51),
                institutionArms={r:['plus','plus'] for r in E.ROLES}, manual=list(E.ROLES), assisted=[],
                clockMode='rounds', realtimeSeconds=DEFAULT_RESPONSE_SECONDS, fogOfWar=False, scheduler="sequential", gameSpeed=100)


def validate(c):
    if isinstance(c,dict):
        c=dict(c);c.setdefault('assisted',[]);c.setdefault('clockMode','rounds');c.setdefault('realtimeSeconds',DEFAULT_RESPONSE_SECONDS);c.setdefault('fogOfWar',False);c.setdefault('scheduler','sequential');c.setdefault('gameSpeed',100)
    if not isinstance(c,dict) or set(c)!=set(defaults()): raise ValueError('Invalid configuration fields')
    def integer(k,lo,hi):
        if type(c[k]) is not int or not lo<=c[k]<=hi: raise ValueError('Invalid '+k)
    integer('seed',0,2**32-1); integer('turns',3,30); integer('pairsPerDecision',0,4); integer('realtimeSeconds',0,300)
    integer('gameSpeed',10,100)
    if c['scheduler'] not in Schedule.LIVE:raise ValueError(Schedule.BLOCKED.get(c['scheduler'],'Invalid scheduler'))
    if type(c['fogOfWar']) is not bool:raise ValueError('Invalid fog of war setting')
    if c['clockMode'] not in CLOCK_MODES:raise ValueError('Invalid clock mode')
    if c['scenario'] not in G.SCENARIOS or c['mode'] not in MODES: raise ValueError('Invalid mode/scenario')
    for k,names,hi in [('dials',S.FACTORS[:5],8),('targetsPP',S.PHASES,100)]:
        v=c[k]
        if not isinstance(v,dict) or set(v)!=set(names) or any(type(x) not in (float,int) or not math.isfinite(x) or not 0<=x<=hi for x in v.values()): raise ValueError('Invalid '+k)
    arms=c['institutionArms']; manual=c['manual']
    if not isinstance(arms,dict) or set(arms)!=set(E.ROLES) or any(not isinstance(v,list) or len(v)!=2 or any(a not in E.ARMS for a in v) for v in arms.values()): raise ValueError('Invalid institutional arms')
    if not isinstance(manual,list) or any(r not in E.ROLES for r in manual) or len(manual)!=len(set(manual)): raise ValueError('Invalid manual roles')
    assisted=c['assisted']
    if not isinstance(assisted,list) or any(r not in manual for r in assisted) or len(assisted)!=len(set(assisted)):raise ValueError('Assistance requires a manually controlled institution')
    return json.loads(json.dumps(c,allow_nan=False))


def role_mode(c,role):
    if role in c['manual'] and role not in c.get('assisted',[]):return 'math'
    return c['mode']


def needs_neural(c):
    if not any(c['targetsPP'].values()) or not any(c['dials'].values()):return False
    for role,arms in c['institutionArms'].items():
        mode=role_mode(c,role)
        if (mode in ('strategic','combined') and arms[0]!='off') or (mode in ('execution','combined') and arms[1]!='off'):return True
    return False


def full_map_observation(observation, state):
    """Player-only projection of actual native system values at this observation.

    Never return raw state, change reconnaissance, or modify the observation
    used by the planner. Preserve native public topology and actor context.
    """
    if not isinstance(state,dict) or not isinstance(state.get('systems'),list) or 't' not in state:
        return None
    actual={n['id']:n for n in state['systems']}
    observed=observation.get('systems',[])
    if not observed or len(actual)!=len(observed) or set(actual)!={n['id'] for n in observed} or observation.get('t')!=state['t']:
        return None
    result=deepcopy(observation)
    for n in result['systems']:
        source=actual[n['id']]
        for key in ('owner','capacity','stock','fleet','population','damage','project'):
            # Missing values are never fabricated.
            n[key]=deepcopy(source.get(key))
        n.update(verified=True,observedAt=state['t'])
    result['visibilityMode']='full-map'
    return result


MAP_METRICS=('fleet','capacity','energy','food','ore','parts','equipment')


def map_changes(before,after):
    """Only compare known, verified endpoints; no inferred or stale deltas."""
    old={n['id']:n for n in (before or {}).get('systems',[])}
    changes=[]
    for n in (after or {}).get('systems',[]):
        prev=old.get(n['id'])
        if not prev or prev.get('verified') is not True or n.get('verified') is not True:continue
        for k in MAP_METRICS:
            def value(node):return node.get(k) if k in ('fleet','capacity') else (node.get('stock') or {}).get(k)
            a,b=value(prev),value(n)
            if type(a) in (int,float) and type(b) in (int,float) and math.isfinite(a) and math.isfinite(b) and a!=b:
                changes.append(dict(system=n['id'],resource=k,before=a,after=b))
    return changes


class Session:
    def __init__(self, root=ROOT, device='cuda', threads=4):
        self.root=Path(root); self.device=device; self.threads=threads
        self.cv=threading.Condition(); self.pending=None; self.answer=None; self.serial=0
        self.folder=None; self.worker=None; self.status='READY'; self.error=None
        self.config=None; self.last=None; self.observation=None; self.auto=False; self.stop=False
        self.fog_of_war=None; self.full_observation=None; self.map_events=deque(maxlen=128); self.activity_events=[]; self.fog_revision=0; self.clock_mode=None; self.deadline=None; self.clock_events=[]; self.answer_clock=None
        self.schedule_profile=Schedule.read_profile(); self.schedule=Schedule.Runtime(admitted=(self.schedule_profile or {}).get("admitted")); self.manual_wait_ns=0
    def start(self,c):
        c=validate(c)
        with self.cv:
            if self.worker is not None: raise ValueError('One campaign per launch; restart for a fresh game')
            self.schedule.request(c["scheduler"],c["gameSpeed"])
            self.config=c; self.fog_of_war=c['fogOfWar']; self.clock_mode=c['clockMode']; self.folder=self.root/('run-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+secrets.token_hex(4)); self.folder.mkdir(parents=True)
            self.status='INITIALIZING'; self.worker=threading.Thread(target=self.run,daemon=True); self.worker.start()
    def close(self):
        with self.cv: self.stop=True; self.cv.notify_all()
    def set_schedule(self,policy=None,speed=None):
        with self.cv:
            if self.config is None or self.stop or self.status in ('READY','COMPLETE','BLOCKED','FINALIZING','COMPARING'):
                raise ValueError('Scheduling is not available')
            self.schedule.request(policy,speed);self.cv.notify_all()
    def before_action(self,actor,round_index):
        with self.cv:
            if self.stop:raise RuntimeError('PLAYER_STOPPED')
            self.manual_wait_ns=0;self.schedule.begin(actor,round_index)
    def action_timing(self,event):
        if event['kind']!='action':return
        with self.cv:
            duration=self.schedule.timing(event,self.manual_wait_ns)
            # Speed is a fraction of measured active computation. Time spent
            # waiting for manual input is not charged a second time.
            start=time.monotonic()
            while not self.stop:
                remaining=duration*(100/self.schedule.speed-1)-(time.monotonic()-start)
                if remaining<=0:break
                self.cv.wait(remaining)
            if self.stop:raise RuntimeError('PLAYER_STOPPED')
    def current_fog(self):
        return self.fog_of_war if self.fog_of_war is not None else (self.config or {}).get('fogOfWar',False)
    def set_fog(self,enabled):
        if type(enabled) is not bool:raise ValueError('Invalid fog of war setting')
        with self.cv:
            if self.config is None or self.stop:raise ValueError('Fog of war is not available')
            if self.current_fog()!=enabled:self.fog_revision+=1
            self.fog_of_war=enabled
    def current_clock(self):
        return self.clock_mode or (self.config or {}).get('clockMode','rounds')
    def response_seconds(self):
        return (self.config or {}).get('realtimeSeconds',DEFAULT_RESPONSE_SECONDS)
    def expire_locked(self):
        # All deadline decisions are made under the same lock as user orders.
        # The browser countdown is informational; reconnecting never resets it.
        if not self.stop and self.pending is not None and self.answer is None and self.deadline is not None and time.monotonic()>=self.deadline:
            self.answer=(self.pending['recommended'],'timeout');self.answer_clock='realtime';self.cv.notify_all()
    def set_clock(self,mode):
        if mode not in CLOCK_MODES:raise ValueError('Invalid clock mode')
        with self.cv:
            if self.config is None or self.stop or self.status in ('READY','COMPLETE','BLOCKED','FINALIZING','COMPARING'):
                raise ValueError('Clock mode is not available')
            self.expire_locked()
            old=self.current_clock()
            if mode==old:return
            self.clock_mode=mode
            self.clock_events.append(dict(afterDecision=self.serial,previous=old,mode=mode,pendingDecision=self.pending['id'] if self.pending is not None and self.answer is None else None))
            # A switch to Rounds pauses the clock, not an in-flight order.
            # Manual auto-advance must be explicitly re-enabled afterwards.
            self.auto=False
            self.deadline=time.monotonic()+self.response_seconds() if mode=='realtime' and self.pending is not None and self.answer is None else None
            self.expire_locked();self.cv.notify_all()
    def set_auto(self,value):
        if type(value) is not bool: raise ValueError('Invalid auto setting')
        with self.cv:
            self.expire_locked()
            self.auto=value
            if value and self.pending and self.answer is None:
                self.answer=(self.pending['recommended'],'auto'); self.answer_clock=self.current_clock(); self.cv.notify_all()
    def choose(self,serial,index):
        with self.cv:
            self.expire_locked()
            p=self.pending
            if not p or self.answer is not None or type(serial) is not int or serial!=p['id']: raise ValueError('Stale or already answered decision')
            if type(index) is not int or index not in {x['index'] for x in p['choices']}: raise ValueError('Order outside eligible frontier')
            self.answer=(index,'player'); self.answer_clock=self.current_clock(); self.cv.notify_all()
    def progress(self,status):
        with self.cv:
            if self.stop:raise RuntimeError('PLAYER_STOPPED')
            self.status=status
            self.cv.notify_all()
    def observe(self,observation,status,state=None):
        with self.cv:
            if self.stop:raise RuntimeError('PLAYER_STOPPED')
            self.observation=observation;self.full_observation=full_map_observation(observation,state);self.status=status
            self.cv.notify_all()
    def committed(self,observation,state,receipt,step):
        # Called after native validation and the flushed execution receipt.
        # Keep display data separate from the planner and pending order.
        full=full_map_observation(observation,state)
        with self.cv:
            if self.stop:raise RuntimeError('PLAYER_STOPPED')
            actor=receipt.get('actor');kind=receipt['kind']
            event=dict(step=step,kind=kind,polity=actor//6 if kind=='action' else None,
                       role=E.ROLES[actor%6] if kind=='action' else None)
            full_changes=map_changes(self.full_observation,full)
            observed_changes=map_changes(self.observation,observation)
            self.map_events.append((event,full_changes,observed_changes))
            # Retain the entire bounded campaign (at most 30 * 19 commits).
            # Order identity is kept server-side until the visibility projection.
            extra=(receipt.get('detail') or {}).get('experimental') or {}
            self.activity_events.append((event,receipt.get('key'),extra.get('orderSource'),full_changes,observed_changes))
            self.observation=observation;self.full_observation=full
            self.cv.notify_all()

    def initialize_world(self):
        game=G.Game()
        try:
            initial=game.call('start',seed=self.config['seed'],scenario=self.config['scenario'])
            obs=game.call('view',state=initial,actor=0)
            A.need(obs['actor']['id']==0,'INITIAL_OBSERVATION_ACTOR_DRIFT')
            self.observe(obs,'WORLD_READY',initial)
            return initial
        finally:game.close()
    def decide(self,d,inc,phase,turn,sampler,row,limit):
        c=self.config; role=d['sc25Observation']['actor']['role']; v=d['sc25View']
        with self.cv:
            if self.stop: raise RuntimeError('PLAYER_STOPPED')
            self.status='EVALUATING'
            if self.observation!=d['sc25Observation']:self.full_observation=None
            self.observation=d['sc25Observation']
        mode=role_mode(c,role) if needs_neural(c) else 'math'
        winner,pairs,u,t,extra=E.select(d,inc,phase,turn,sampler,row,limit,mode=mode,settings=c['institutionArms'],targets=c['targetsPP'])
        A.need(mode!='math' or (winner==inc and not pairs),'MANUAL_MATH_BYPASS_DRIFT')
        indices=d['eligibleFinalists']; safe=d.get('securityEligible')
        A.need(winner in indices and (safe is None or winner in safe),'PLAY_FRONTIER_DRIFT')
        choices=[dict(index=i,key=v['keys'][i],order=v['orders'][i],score=d['scores'][i]) for i in sorted(indices,key=lambda i:(-d['scores'][i],i)) if safe is None or i in safe]
        p=dict(round=turn+1,phase=phase,role=role,assistanceMode=mode,observation=d['sc25Observation'],math=inc,recommended=winner,choices=choices,stages=extra['stages'],targetPP=c['targetsPP'][phase],gain=row['phaseGains'][phase],comparisons=[dict(stage=x['expressionStage'],x=x['x'],y=x['y'],separationPP=x['aggregate']['separationPP']) for x in pairs])
        with self.cv:
            if self.stop: raise RuntimeError('PLAYER_STOPPED')
            self.serial+=1; p['id']=self.serial
            clock_at_open=self.current_clock()
            self.deadline=None
            if role in c['manual'] and not self.auto:
                wait_started=time.perf_counter_ns()
                self.pending=p; self.answer=None; self.answer_clock=None; self.status='AWAITING_ORDER'
                if self.current_clock()=='realtime':self.deadline=time.monotonic()+self.response_seconds()
                self.cv.notify_all()
                while self.answer is None and not self.stop:
                    self.expire_locked()
                    if self.answer is not None:break
                    self.cv.wait(None if self.deadline is None else max(0,self.deadline-time.monotonic()))
                if self.stop: raise RuntimeError('PLAYER_STOPPED')
                self.manual_wait_ns+=time.perf_counter_ns()-wait_started
                selected,source=self.answer; clock_at_selection=self.answer_clock or self.current_clock(); self.pending=None; self.answer=None; self.answer_clock=None
            else: selected,source=winner,'auto'; clock_at_selection=self.current_clock()
            self.deadline=None
            self.last=dict(id=p['id'],round=p['round'],role=role,mathKey=v['keys'][inc],recommendedKey=v['keys'][winner],selectedKey=v['keys'][selected],source=source,clockMode=clock_at_selection)
            self.status='ADVANCING'
        A.need(selected in indices and (safe is None or selected in safe),'PLAY_ORDER_OUTSIDE_AUTHORITY')
        extra.update(clockModeAtOpen=clock_at_open,clockModeAtSelection=clock_at_selection,realtimeSeconds=self.response_seconds(),assistanceMode=mode,neuralRecommendedKey=v['keys'][winner],neuralRecommendedIndex=winner,orderSource=source,playerOverride=selected!=winner,
                     executedActivity=E.activity(v,selected),playerSelectedIndex=selected)
        return selected,pairs,u,t,extra
    def run(self):
        c=self.config; root=self.folder
        args=SimpleNamespace(scenario=c['scenario'],seed=c['seed'],turns=c['turns'],arms=['play'],pairs_per_decision=c['pairsPerDecision'],calibration_tolerance_pp=T.Q.TOLERANCE,device=self.device,threads=self.threads)
        plan=dict(schema='nanojev.sc26a.play.v1',seed=c['seed'],scenario=c['scenario'],turns=c['turns'],width=4,arms=['play'],pairsPerDecision=c['pairsPerDecision'],dials=c['dials'],targetsPP=c['targetsPP'],precheckGain=20,calibrationTolerancePP=T.Q.TOLERANCE,phaseRouting='explicit research thirds; NOT native phase authority',phaseByRound=[T.phase_at(i,c['turns']) for i in range(c['turns'])],horizonRouting='SC25B checkpoint 1 / 1..4 prompt channels; not native horizon dispatch',W=list(S.D.W),institutionArms=c['institutionArms'],manualRoles=c['manual'],assistedRoles=c.get('assisted',[]),neuralRequired=needs_neural(c),baselineTiming='after-play',clockMode=c['clockMode'],realtimeSeconds=c['realtimeSeconds'],fogOfWar=c['fogOfWar'],expressionMode=c['mode'],method='SC26A exact selector; player accepts or overrides inside original mathematical/security frontier',trainingSteps=0,qualification=False,productionAdmitted=False)
        def campaign(reader,folder,initial,seed,scenario,turns,row,arm,limit):
            if self.schedule_profile and needs_neural(c):
                profile=self.schedule_profile
                valid=(profile['runtimeIdentity']==T.PC.runtime_identity(reader,args) and profile['nativeLaw']==S.B.S.law_hashes()
                       and profile['mathematicalSources']==T.X.P.source_hashes()|T.X.source_hashes())
                if not valid:
                    with self.cv:
                        self.schedule.admitted={'sequential':1}
                        if self.schedule.requested!='sequential':raise ValueError('SC27 scheduler profile does not match this model, hardware or native law; run the headless bakeoff')
            return T.run_arm(reader,folder,initial,seed,scenario,turns,row,arm,limit,decision_policy=self.decide,observe=self.observe,math_only=not needs_neural(c),on_commit=self.committed,on_timing=self.action_timing,before_action=self.before_action,sampler_factory=lambda r,p:Schedule.Sampler(r,p,self.schedule))
        def check(report):
            checks=E.final_check(report); ds=report['runs'][0]['decisions']
            A.need(all(d['playerSelectedIndex']==d['appliedWinner'] and d['playerOverride']==(d['appliedWinner']!=d['neuralRecommendedIndex']) for d in ds),'PLAYER_RECEIPT_DRIFT')
            A.need(all(not d['playerOverride'] or d['orderSource']=='player' for d in ds),'PLAYER_SOURCE_DRIFT')
            A.need(all(not d['strategicChanged'] for d in ds) if c['mode'] in ('math','execution') else True,'AI_STRATEGIC_DRIFT')
            A.need(all(not d['executionChanged'] for d in ds) if c['mode'] in ('math','strategic') else True,'AI_EXECUTION_DRIFT')
            A.need(all(d['assistanceMode']!='math' or (not d['sampled'] and not d['strategicChanged'] and not d['executionChanged']) for d in ds),'MANUAL_INFERENCE_DRIFT')
            checks['play']['playerReceipts']='PASS'
            A.need(all(d['orderSource']!='timeout' or d['appliedWinner']==d['neuralRecommendedIndex'] for d in ds),'CLOCK_RECOMMENDATION_DRIFT')
            checks['play']['clockReceipts']='PASS'
            report['clockEvents']=list(self.clock_events)
            report['scheduling']=dict(state=self.schedule.snapshot(),transitions=self.schedule.events,actionTimings=self.schedule.timings,batchForwards=self.schedule.batches)
            return checks
        def summary(r,base,targets):
            x=E.summarize(r,base,targets); x['player']=dict(orders=sum(d['orderSource']=='player' for d in r['decisions']),overrides=sum(d['playerOverride'] for d in r['decisions']),timeouts=sum(d['orderSource']=='timeout' for d in r['decisions']));return x
        try:
            import sys
            initial=self.initialize_world()
            rc=T.execute(args,root,plan,campaign_runner=campaign,summary_fn=summary,final_check=check,source_modules=(E,Schedule,sys.modules[__name__]),interactive_initial=initial,neural_required=needs_neural(c),progress=self.progress)
            with self.cv:self.status='COMPLETE' if rc==0 else 'BLOCKED'
        except Exception as ex:
            with self.cv:self.status='BLOCKED';self.error=f'{type(ex).__name__}: {ex}'
    def snapshot(self):
        with self.cv:
            self.expire_locked()
            remaining=max(0,math.ceil(self.deadline-time.monotonic())) if self.deadline is not None and self.pending is not None and self.answer is None else None
            out=dict(clockMode=self.current_clock(),realtimeSeconds=self.response_seconds(),remainingSeconds=remaining,status=self.status,error=self.error,pending=self.pending if self.answer is None else None,last=self.last,observation=self.observation,auto=self.auto,config=self.config,root=str(self.folder) if self.folder else None,precheck=None,calibration=None,rounds=[],committedOrders=[],replay=False,precheckCompletedPairs=0,precheckCache=None)
            out['scheduling']=self.schedule.snapshot()
            out['fogOfWar']=self.current_fog()
            out['fullMapAvailable']=self.full_observation is not None
            out['mapEventStep']=self.map_events[-1][0]['step'] if self.map_events else 0
            out['fogRevision']=self.fog_revision
            out['mapEvents']=[]
            for event,full_changes,observed_changes in self.map_events:
                if out['fogOfWar']:
                    # Don't expose rival identity or hidden deltas in fog mode.
                    public=event if event['polity']==0 or event['kind']=='tick' else dict(step=event['step'],kind='observed-change',polity=None,role=None)
                    if observed_changes or public['kind']!='observed-change':out['mapEvents'].append(dict(public,changes=observed_changes))
                else:out['mapEvents'].append(dict(event,changes=full_changes))
            out['activityLog']=[]
            for event,key,source,full_changes,observed_changes in self.activity_events:
                fog=out['fogOfWar']
                changes=observed_changes if fog else full_changes
                hidden_rival=fog and event['kind']=='action' and event['polity']!=0
                if hidden_rival:
                    if not changes:continue
                    # Report observable consequences, not a guessed actor/order.
                    public=dict(step=event['step'],kind='observed-change',polity=None,role=None)
                else:
                    public=dict(event)
                    if event['kind']=='action':
                        public['key']=key
                        if event['polity']==0:public['source']=source
                out['activityLog'].append(dict(public,round=(event['step']-1)//19+1,changes=changes))
            if not out['fogOfWar'] and self.full_observation is not None:
                out['observation']=self.full_observation
                if out['pending'] is not None and out['pending']['observation']==self.observation:
                    out['pending']=dict(out['pending'],observation=self.full_observation)
            folder=self.folder
        if folder:
            try:
                r=json.loads((folder/'report.json').read_text(encoding='utf-8'))
                out.update(precheck=r.get('precheck',{}).get('status'),calibration=r.get('calibration',{}).get('status'),precheckCache=r.get('precheck',{}).get('cache'),error=r.get('error') or r.get('replayError') or out['error'])
            except (OSError,ValueError):pass
            try:
                # Only complete native receipt lines count as executed. The
                # player HUD exposes subject orders, not hidden rival actions.
                round_no=1
                for step,r in enumerate(Review.records(folder/'play/game/records.jsonl'),1):
                    if r['kind']=='tick':
                        out['rounds'].append(r['summary']);round_no+=1
                    elif r['kind']=='action' and 0<=r['actor']<len(E.ROLES):
                        extra=(r.get('detail') or {}).get('experimental') or {}
                        out['committedOrders'].append(dict(step=step,round=round_no,role=E.ROLES[r['actor']],key=r['key'],source=extra.get('orderSource')))
            except (OSError,ValueError,KeyError,TypeError):pass
            out['precheckCompletedPairs']=sum(1 for _ in (folder/'precheck-20x/contexts').glob('*.json'))
            out['replay']=(folder/'replay.html').is_file() and out['status'] in ('COMPLETE','BLOCKED')
        return out


def server_for(session,port=0):
    token=secrets.token_urlsafe(32)
    class Handler(BaseHTTPRequestHandler):
        def send(self,code,data,kind='application/json'):
            if not isinstance(data,bytes):data=json.dumps(data,allow_nan=False).encode()
            self.send_response(code);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(data)
        def local(self):return self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}'
        def do_GET(self):
            if not self.local():self.send(403,{'error':'Local host only'});return
            if self.path=='/':
                html=Path(__file__).with_name('sc26a_play.html').read_text(encoding='utf-8').replace('__BOOT__',json.dumps(dict(token=token,defaults=defaults(),scenarios=G.SCENARIOS,arms=E.ARMS,modes=MODES,scheduling=session.schedule.snapshot())).replace('<','\\u003c'))
                self.send(200,html.encode(),'text/html; charset=utf-8');return
            if self.path=='/api/state':self.send(200,session.snapshot());return
            url=urlsplit(self.path)
            if url.path=='/api/review':
                try:
                    q=parse_qs(url.query);step=int(q['step'][0]) if 'step' in q else None
                    if step is not None and not 1<=step<=570:raise ValueError('Invalid review step')
                    self.send(200,Review.review(session.folder,step))
                except (ValueError, OSError, KeyError, TypeError) as ex:self.send(400,{'error':str(ex)})
                return
            files={'/replay.html':'text/html; charset=utf-8','/report.json':'application/json','/math/records.jsonl':'application/x-ndjson','/play/game/records.jsonl':'application/x-ndjson'}
            if self.path in files and session.folder:
                f=session.folder/self.path.lstrip('/')
                if f.is_file():self.send(200,f.read_bytes(),files[self.path]);return
            self.send(404,{'error':'Not found'})
        def do_POST(self):
            if not self.local() or self.headers.get('X-SC26-Token')!=token: self.send(403,{'error':'Invalid local session'});return
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=32768:raise ValueError('Invalid body length')
                data=json.loads(self.rfile.read(n))
                if self.path=='/api/start':session.start(data)
                elif self.path=='/api/choose':session.choose(data['id'],data['index'])
                elif self.path=='/api/auto':session.set_auto(data['enabled'])
                elif self.path=='/api/clock':session.set_clock(data['mode'])
                elif self.path=='/api/schedule':session.set_schedule(data.get('policy'),data.get('speed'))
                elif self.path=='/api/fog':session.set_fog(data['enabled'])
                else:self.send(404,{'error':'Not found'});return
                self.send(200,{'ok':True})
            except (ValueError,TypeError,KeyError) as ex:self.send(400,{'error':str(ex)})
        def log_message(self,*args):pass
    return ThreadingHTTPServer(('127.0.0.1',port),Handler)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--smoke-routing',action='store_true');p.add_argument('--port',type=int,default=0);p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=4);p.add_argument('--no-browser',action='store_true');a=p.parse_args(argv)
    if not a.smoke_routing or a.threads<1 or not 0<=a.port<=65535:p.error('Explicit --smoke-routing and valid port/threads required')
    session=Session(device=a.device,threads=a.threads);server=server_for(session,a.port);url=f'http://127.0.0.1:{server.server_port}/';print('SC26A PLAY',url,flush=True)
    if not a.no_browser:webbrowser.open(url)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:session.close();server.server_close()
    return 0

if __name__=='__main__':raise SystemExit(main())
