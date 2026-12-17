"""SC29J5A: live origins question surface on the existing generated MCEL workbench.
Default: one human civilization and deterministic SC29I opponents.
Hotseat and focal/passive control remain explicit calibration modes.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
from threading import RLock
import time
import traceback
import webbrowser
from main_computer.mcel_question_surface import QuestionSurface, POLICIES, canon
from game_projects.space_captain.mcel_space_captain_standings import standings, campaign_audit
from game_projects.space_captain.mcel_space_captain_preparation import generate as prepare_arrival, generate_spatial_rescue, grade
from game_projects.space_captain.mcel_space_captain_holodeck import LocalHolodeckAgent, briefs, scene
from game_projects.space_captain.tools.mcel_space_captain_perf import Performance, span, timed

ROOT=Path(__file__).resolve().parents[3]
WAIT='wait:-1:-1::'
DEFAULT_MODE='focal-ai'
OPPONENT_POLICY='SC29I-math-deterministic'


def load_opponent_policy():
    # Lazy import preserves the existing isolated hotseat/protocol fixture path.
    # Missing SC29I dependencies must block focal-ai, never silently pass rivals.
    from game_projects.space_captain.tools.mcel_space_captain_origins_intelligence import captain_decision, institution_decision, HORIZON
    return captain_decision, institution_decision, HORIZON

# Provisional composition, based on SC29J2/J3 observed operation vocabulary.
# Unknown kinds remain visible, never silently discarded.
GROUPS={
 'travel':('Frontier','Where should we travel?'), 'survey':('Frontier','What can we learn here?'),
 'refuel':('Endurance','How do we keep the captain operational?'),
 'load-expedition':('Settlement','Should we prepare a colonial expedition?'), 'claim':('Settlement','Should we claim this system?'), 'colonize':('Settlement','Should we establish a colony?'),
 'ship':('Economy','Where are supplies needed?'), 'route':('Economy','Which supply connection should we establish?'), 'cancel-route':('Economy','Which supply connection should we discontinue?'),
 'expand':('Economy','Where should we expand production?'), 'relief':('Economy','Which population needs relief?'), 'repair':('Economy','Which system needs repairs?'),
 'reform':('Government','Should we reform the government?'), 'grant':('Government','Which institution needs resources?'), 'mandate':('Government','Which objective should an institution pursue?'), 'honor':('Government','Should we honor this mandate?'), 'refuse':('Government','Should we refuse this mandate?'),
 'research':('Development','Which capabilities should we develop?'),
 'recon':('Intelligence','What do we need to learn?'), 'decoy':('Intelligence','Should we conceal our intentions?'),
 'move':('Fleet','Where should we position the fleet?'), 'recruit':('Fleet','Should we strengthen the fleet?'), 'escort':('Fleet','Which system needs protection?'), 'attack':('Fleet','Should we attack?'), 'raid':('Fleet','Should we raid?'),
 'encounter-aid':('Diplomacy','Deliver food to the independent settlement?'), 'encounter-alliance':('Diplomacy','Propose a treaty to the independent authority?'), 'encounter-trade':('Diplomacy','Exchange food for fuel?'), 'encounter-refuel':('Diplomacy','Draw fuel under the alliance?'), 'encounter-wait':('Diplomacy','Observe the rival and allow time to pass?'),
 'offer':('Diplomacy','What agreement should we propose?'), 'accept':('Diplomacy','Should we accept an agreement?'), 'break':('Diplomacy','Should we end an agreement?'), 'trade':('Diplomacy','What exchange should we propose?'), 'accept-trade':('Diplomacy','Should we accept this exchange?'),
}

class Rejected(ValueError): pass

def require(ok, message):
    if not ok: raise Rejected(message)

def sha(data): return hashlib.sha256(canon(data).encode()).hexdigest()

def group_questions(actions, role, actor=None):
    groups={}
    for a in actions:
        k=a['kind']
        if k=='wait': continue
        w, title=GROUPS.get(k,('Other · '+k,'What should we do with '+k+'?'))
        q=groups.setdefault(k,dict(id=f'{role}:{actor if actor is not None else "captain"}:{k}',kind=k,role=role,actor=actor,workspace=w,question=title,alternatives=[]))
        q['alternatives'].append(a['value'])
    return list(groups.values())


def projection(state, views, previous, event, kind, step, changed):
    knowledge=[dict(polity=v['polity']['id'],systems=v['systems'],lanes=v['lanes'],contacts=v['contacts'],**({'astronomy':v['astronomy']} if 'astronomy' in v else {})) for v in views]
    discoveries=[]; completed=[]
    if previous:
        for old,new in zip(previous['knowledge'],knowledge):
            levels={n['id']:n['level'] for n in old['systems']}
            discoveries.extend(dict(polity=new['polity'],systemId=n['id'],level=n['level'],previous=levels.get(n['id'])) for n in new['systems'] if levels.get(n['id'])!=n['level'])
            contacts={n['id'] for n in old['contacts']}
            discoveries.extend(dict(polity=new['polity'],contact=n['id'],level='contact') for n in new['contacts'] if n['id'] not in contacts)
        for old,new in zip(previous['captains'],[v['captain'] for v in views]):
            if old['activity'] and not new['activity']:completed.append(dict(polity=new['polity'],kind=old['activity']['kind'],systemId=new['systemId']))
    return dict(step=step,kind=kind,event=event,state=state,captains=[v['captain'] for v in views],knowledge=knowledge,discoveries=discoveries,completedActivities=completed,changes=changed(previous['state'],state) if previous else [],captainEvents=[])


class Session:
    def __init__(self,native,folder,seed,mode,polity,clocks,project,changed,write,perf=None,captain_config=None):
        self.native=native;self.folder=folder;self.seed=seed;self.mode=mode;self.focal=polity;self.limit=clocks;self.changed=changed;self.perf=perf
        def measured_write(path,data):
            with span(self,'report.write.'+path.name):
                return write(path,data)
        self.write=measured_write
        self.opponent_policy=load_opponent_policy() if mode==DEFAULT_MODE else None
        self.commanders={}
        self.policy_name=OPPONENT_POLICY
        if captain_config is not None:
            from game_projects.space_captain.captain_command import Captain, POLICY
            require(mode==DEFAULT_MODE,'Captain command requires focal-ai mode')
            self.commanders={i:Captain(captain_config,i) for i in range(3) if i!=polity}
            self.policy_name=POLICY
            self.write(folder/'captain-profiles.json',captain_config)
        self.preparation=None
        self.holodeck_plan=None
        self.holodeck_generation=0
        self.rehearsals=[]
        self.browser_steps=[];self.records=[];self.frames=[];self.decisions=[];self.interactions=[];self.presentation_history=[];self.revision=0;self.arbiter=QuestionSurface();self.cursor=0;self.failed=False;self.finished=False;self.current=None;self.started=time.monotonic()
        self.initial=self.state=self.call('start',seed=seed,scenario='origins',originsVersion=2)
        require(self.state['origins']['phase']=='captains','Expected native origins start')
        self.h=self.call('captain-legal',state=self.state,polity=0)['stateHash'];self.map=project(self.state)
        self.capture('initial',{});self.prepare();self.checkpoint()

    def call(self,op,**args):
        with span(self,'native.'+op):
            return self.native.call(op,**args)

    def progress(self):
        if self.perf is not None:
            self.perf.update(clock=self.clock, clockLimit=self.limit, revision=self.revision, transitions=len(self.records), decisions=len(self.decisions))

    @property
    def clock(self):return self.state['origins']['clock']

    @timed('session.capture')
    def capture(self,kind,event):
        self.views=[self.call('captain-view',state=self.state,polity=p['id']) for p in self.state['polities']]
        with span(self,'capture.projection'):
            frame=projection(self.state,self.views,self.frames[-1] if self.frames else None,event,kind,len(self.frames),self.changed)
        with span(self,'capture.standings'):
            frame['standings']=standings(self.state,self.views,frame['step'],self.frames[0]['standings'] if self.frames else None)
        self.frames.append(frame);self.progress()
        if kind in ('captain-command','origins-clock','apply','tick'):
            view=self.views[self.focal]
            if (view['captain'].get('activity') or {}).get('kind')!='travel':
                self.preparation=None
            elif not self.preparation or self.preparation['clock']!=self.clock or kind in ('apply','tick'):
                with span(self,'preparation.generate'):
                    plan=prepare_arrival(view)
                if plan and plan!=self.preparation:
                    self.preparation=plan
                    directory=self.folder/'preparation'
                    directory.mkdir(exist_ok=True)
                    self.write(directory/f"{frame['step']:06d}-{plan['id'][:12]}.json",plan)

    @timed('session.commit')
    def commit(self,op,**args):
        event={}
        if op=='captain-command':event=dict(polity=args['polity'],action=args['action'],fromSystem=self.state['origins']['captains'][args['polity']]['systemId'])
        if op=='apply':
            v=self.call('legal',state=self.state,actor=args['actor']);require(v['keys']==args['keys'],'Native legal list changed')
            event=dict(actor=args['actor'],polity=self.state['actors'][args['actor']]['p'],key=args['key'],order=v['orders'][v['keys'].index(args['key'])])
        result=self.call(op,state=self.state,stateHash=self.h,**args);receipt=result['receipt']
        if receipt['before']!=self.h or receipt['after']!=result['stateHash']:raise RuntimeError('Native receipt mismatch')
        self.records.append(dict(op=op,args=args,receipt=receipt));self.state=result['state'];self.h=result['stateHash'];event['receipt']=receipt
        self.progress();self.capture('action' if op=='apply' else op,event)

    def slot(self):
        phase=self.state['origins']['phase']
        if phase=='captains':
            if self.cursor>=len(self.views):return None
            p=self.cursor;v=self.views[p];actions=[dict(kind=a['kind'],value=a,order=a) for a in v['legal']]
            return dict(polity=p,role='captain',actor=None,actions=actions,view=v)
        if phase=='institutions':
            if len(self.state['acted'])==len(self.state['actors']):return None
            actor=(self.state['t']+len(self.state['acted']))%len(self.state['actors']);a=self.state['actors'][actor];v=self.call('legal',state=self.state,actor=actor)
            require(len(v['keys'])==len(v['orders']) and WAIT in v['keys'],'Native institutional contract differs')
            actions=[dict(kind=k.split(':',1)[0],value=k,order=o) for k,o in zip(v['keys'],v['orders'])]
            return dict(polity=a['p'],role=a['role'],actor=actor,actions=actions,view=self.views[a['p']],keys=v['keys'],objective=a.get('objective'))
        raise RuntimeError('Unknown origins phase: '+str(phase))

    def perform(self,slot,value,authority,evidence=None):
        if value is not None:require(any(a['value']==value for a in slot['actions']),'Action is not offered')
        self.decisions.append(dict(frame=len(self.frames)-1,clock=self.clock,polity=slot['polity'],actor=slot['actor'],role=slot['role'],authority=authority,action=value,legal=[a['value'] for a in slot['actions']],stateHash=self.h))
        if evidence is not None:self.decisions[-1]['policyEvidence']=evidence
        if slot['role']=='captain':
            if value is not None:self.commit('captain-command',polity=slot['polity'],action=value)
            self.cursor+=1
        else:self.commit('apply',actor=slot['actor'],key=value if value is not None else WAIT,keys=slot['keys'])

    @timed('session.evaluate_math')
    def evaluate_math(self,slot):
        """Read-only SC29I evaluation of a currently offered decision."""
        captain_decision,institution_decision,horizon=self.opponent_policy
        if slot['role']=='captain':
            if slot['view'].get('arrivalEncounter'):
                priority=self.call('encounter-policy',state=self.state,polity=slot['polity'])
                if priority is not None:
                    require(any(a['value']==priority for a in slot['actions']),'Encounter policy returned an unoffered action')
                    return priority,dict(policy='SC29J7-contested-alliance',decision={'reason':'independent alliance objective','selected':priority})
            if not slot['actions']:
                value,evidence=None,{'reason':'busy-or-no-legal-order'}
            else:
                economy=self.call('origins-economy',state=self.state,polity=slot['polity'])
                with span(self,'policy.captain'):
                    value,evidence=captain_decision(slot['view'],economy)
        else:
            legal=self.call('legal',state=self.state,actor=slot['actor'])
            if legal['keys']!=slot['keys'] or legal['stateHash']!=self.h:
                raise RuntimeError('Opponent legal snapshot drift')
            forecast=self.call('origins-forecast',state=self.state,actor=slot['actor'],horizon=horizon)
            if forecast['stateHash']!=self.h:
                raise RuntimeError('Opponent forecast snapshot drift')
            with span(self,'policy.institution'):
                value,evidence=institution_decision(legal,forecast)
            if value is None:raise RuntimeError('Institution policy returned no native order')
        if value is not None and not any(a['value']==value for a in slot['actions']):
            raise RuntimeError('Opponent policy returned an unoffered action')
        return value,dict(policy=OPPONENT_POLICY,decision=evidence)

    def play_opponent(self,slot):
        value,evidence=self.evaluate_math(slot)
        commander=self.commanders.get(slot['polity'])
        if commander:
            value,evidence=commander.decide(slot,value,evidence)
        self.perform(slot,value,'math-deterministic',evidence)
        if commander:
            commander.remember(slot,value)

    @timed('session.prepare')
    def prepare(self):
        """Run rival slots; stop at actionable human slots or explicit time boundaries."""
        self.current=None
        while not self.finished:
            if self.state['origins']['phase']=='captains' and self.cursor==0 and self.clock>=self.limit:
                self.finished=True;break
            s=self.slot()
            if s is None:break # explicit clock/round advance; no invisible automatic time passage
            controlled=self.mode=='hotseat' or s['polity']==self.focal
            if not controlled and self.mode==DEFAULT_MODE:
                self.play_opponent(s);continue
            if not controlled or not any(a['kind']!='wait' for a in s['actions']):
                if controlled:self.arbiter.observe(s['polity'],self.clock,[],channel=(s['role'],s['actor']))
                self.perform(s,None,'passive-control' if not controlled else 'no-nonwait-opportunity');continue
            self.current=s;break
        if self.current:
            s=self.current; qs=group_questions(s['actions'],s['role'],s['actor']);p=s['polity'];rows=self.arbiter.observe(p,self.clock,qs,channel=(s['role'],s['actor']))
            recommendations={f'{policy}:{dwell}':self.arbiter.compete(p,self.clock,rows,policy,dwell) for policy in POLICIES for dwell in (0,1,2)}
            # UI data excludes the full observer state. Only current native actions, own observations.
            record=dict(revision=self.revision,frame=len(self.frames)-1,clock=self.clock,polity=p,role=s['role'],actor=s['actor'],objective=s.get('objective'),questions=rows,recommendations=recommendations,actions=s['actions'],ownView=s['view'],boundary=False,finished=False)
        else:
            record=dict(revision=self.revision,frame=len(self.frames)-1,clock=self.clock,polity=None,questions=[],recommendations={},actions=[],boundary=not self.finished,finished=self.finished,phase=self.state['origins']['phase'])
        if self.views[self.focal].get('arrivalEncounter'):
            record['arrivalEncounter']=self.views[self.focal]['arrivalEncounter']
        record['observedProblems']=[]
        for v in self.views:
            p=v['polity']['id']; c=v['captain']
            if self.mode!='hotseat' and p!=self.focal:continue
            if not c.get('activity') and not v['legal']:
                record['observedProblems'].append(dict(polity=p,question='What prevents this captain from acting?',status='no-native-captain-action',fuel=c.get('fuel')))
        if self.state['origins']['phase']=='institutions':
            record['pendingRoles']=[dict(actor=a,polity=self.state['actors'][a]['p'],role=self.state['actors'][a]['role']) for a in [(self.state['t']+i)%len(self.state['actors']) for i in range(len(self.state['acted']),len(self.state['actors']))] if self.mode=='hotseat' or self.state['actors'][a]['p']==self.focal]
        self.presentation=record;self.presentation_history.append(record)

    @timed('session.checkpoint')
    def checkpoint(self):
        for name,data in [('initial.json',self.initial),('final.json',self.state),('journal.json',self.records),('decisions.json',self.decisions),('presentation.json',self.presentation_history),('interactions.json',self.interactions)]:self.write(self.folder/name,data)
        self.write(self.folder/'report.json',dict(schema='sc29j5.game-surface.v1',status='FAILED' if self.failed else 'PLAY_COMPLETE' if self.finished else 'PLAYING',seed=self.seed,mode=self.mode,playerPolity=self.focal,opponentPolicy=self.policy_name if self.opponent_policy else None,mathOpponentDecisions=sum(d['authority']=='math-deterministic' for d in self.decisions),neuralCalls=0,clock=self.clock,revision=self.revision,transitions=len(self.records),decisions=len(self.decisions),presentationCheckpoints=len(self.presentation_history),interactions=len(self.interactions),productionAdmitted=False,earlyIntelligenceQualified=False,humanUsabilityQualified=False,learnedPriority=False,initialDigest=sha(self.initial),finalDigest=sha(self.state)))

    def snapshot(self):return dict(revision=self.revision,frames=self.frames,presentation=self.presentation,history=self.presentation_history,mode=self.mode,configuration=dict(seed=self.seed,clocks=self.limit,polity=self.focal,playerName=next(p['name'] for p in self.state['polities'] if p['id']==self.focal),opponentPolicy=self.policy_name if self.opponent_policy else None))

    @timed('session.command')
    def command(self,body):
        require(isinstance(body,dict) and type(body.get('revision')) is int and body['revision']==self.revision,'Stale decision; return to live')
        require(not self.failed and not self.finished,'Session not accepting commands')
        action=body.get('action'); require(action in ('choose','pass','advance'),'Unknown command')
        if action in ('choose','pass'):
            require(self.current is not None,'No current decision')
            current=self.slot();require(current==self.current,'Decision changed; refresh')
            if action=='choose':
                index=body.get('index');require(type(index) is int and 0<=index<len(current['actions']),'Invalid alternative')
                value=current['actions'][index]['value']
            else:value=None
            self.perform(current,value,'human')
        else:
            require(self.current is None,'Resolve or pass the current decision first')
            if self.state['origins']['phase']=='institutions':self.commit('tick');self.cursor=0
            else:self.commit('origins-clock');self.cursor=0
        self.revision+=1;self.progress();self.prepare();self.checkpoint();self.progress();return self.snapshot()

    def telemetry(self,body):
        require(type(body.get('revision')) is int and 0<=body['revision']<=self.revision,'Invalid telemetry revision')
        require(body.get('event') in ('workspace','policy','dwell','pacing','question','map-target','seek','live','application-view'),'Unknown interaction')
        val=body.get('value');require(isinstance(val,(str,int,bool)) and len(str(val))<=200,'Invalid interaction value')
        self.interactions.append(dict(revision=body['revision'],event=body['event'],value=val,elapsedMs=round((time.monotonic()-self.started)*1000)))
        self.write(self.folder/'interactions.json',self.interactions)
        return {'ok':True}

    @timed('session.verify')
    def verify(self):
        state=self.initial
        with span(self,'replay.native.captain-legal'):
            h=self.native.call('captain-legal',state=state,polity=0)['stateHash']
        for i,rec in enumerate(self.records):
            if rec['receipt']['before']!=h:raise RuntimeError('Replay hash drift')
            if self.perf is not None:self.perf.update(replayCompleted=i,replayTotal=len(self.records))
            with span(self,'replay.native.'+rec['op']):
                r=self.native.call(rec['op'],state=state,stateHash=h,**rec['args'])
            if r['receipt']!=rec['receipt'] or r['stateHash']!=rec['receipt']['after']:raise RuntimeError('Replay receipt drift')
            state,h=r['state'],r['stateHash']
        if state!=self.state or h!=self.h:raise RuntimeError('Replay final state drift')
        if self.perf is not None:self.perf.update(replayCompleted=len(self.records),replayTotal=len(self.records))
        return len(self.records)


class Host:
    """Local experimental session transport. Existing MCEL compile and map own presentation."""
    def __init__(self,session,generate,safe_json,holodeck_infer=None):
        self.session=session;self.lock=RLock();self.token=secrets.token_urlsafe(32)
        self.holodeck=LocalHolodeckAgent(ROOT,session.folder/'holodeck',infer=holodeck_infer)
        data=dict(schema='space-captain.observation.v1',origins=True,map=session.map,worlds={'origins':session.frames[:1]},status='PLAYING',sourceMode=('SC29I deterministic opponents · human focal control' if session.opponent_policy else 'manual calibration · '+session.mode),activeTechniques=[],replayVerified=0,earlyIntelligenceQualified=False)
        with span(session,'host.generate'):
            markup,compile_report,plan=generate(data)
        session.write(session.folder/'compile.json',compile_report);session.write(session.folder/'workspace-plan.json',plan)
        scripts=ROOT/'game_projects/webgl-demo/web/scripts'
        encounter_scripts=('scene-viewer.js','mcel-space-captain-encounter-3d.js')
        js='\n'.join((scripts/name).read_text(encoding='utf-8') for name in encounter_scripts+('mcel-space-captain-bridge.js','mcel-space-captain-question-surface.js','mcel-space-captain-holodeck.js'))
        js=(ROOT/'game_projects/webgl-demo/web/scripts/gameplay-pack-runtime.js').read_text(encoding='utf-8')+'\n'+js
        if '</script' in js.lower() or '</body>' not in markup:raise RuntimeError('MCEL host injection contract differs')
        self.html=markup.replace('</body>',f'<script>window.__scQuestionToken={safe_json(self.token)};\n{js}</script></body>',1).encode('utf-8')
        outer=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def send(self,status,value,kind='application/json'):
                with span(outer.session,'http.serialize'):
                    body=value if isinstance(value,bytes) else json.dumps(value,allow_nan=False).encode('utf-8')
                if outer.session.perf is not None:outer.session.perf.bytes('http.serialize',len(body))
                with span(outer.session,'http.send'):
                    self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(body)
            def local(self):return self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}'
            def authorized(self):return self.local() and secrets.compare_digest(self.headers.get('X-Space-Captain-Token',''),outer.token)
            def do_GET(self):
                if not self.local():return self.send(403,{'error':'Invalid host'})
                if self.path=='/':return self.send(200,outer.html,'text/html; charset=utf-8')
                if self.path=='/api/state' and self.authorized():
                    with outer.lock:return self.send(200,outer.session.snapshot())
                self.send(404,{'error':'Unknown endpoint'})
            def do_POST(self):
                if not self.authorized() or self.headers.get('Origin')!=f'http://127.0.0.1:{self.server.server_port}':return self.send(403,{'error':'Invalid origin or token'})
                if self.path not in ('/api/order','/api/interaction','/api/holodeck'):return self.send(404,{'error':'Unknown endpoint'})
                try:
                    n=int(self.headers.get('Content-Length','0'))
                    require(0<n<=8192 and self.headers.get('Content-Type')=='application/json','Invalid request body')
                    try:body=json.loads(self.rfile.read(n))
                    except (ValueError,UnicodeError):raise Rejected('Invalid JSON body')
                    require(isinstance(body,dict),'Expected JSON object')
                    if self.path=='/api/holodeck':
                        try:return self.send(200,outer.holodeck_request(body))
                        except Rejected as exc:return self.send(409,{'error':str(exc)})
                        except Exception as exc:return self.send(503,{'error':f'Holodeck inference unavailable: {type(exc).__name__}: {exc}'})
                    with outer.lock:
                        if self.path=='/api/order':
                            f0=len(outer.session.frames);p0=len(outer.session.presentation_history)
                            result=outer.session.command(body);result['frames']=result['frames'][f0:];result['history']=result['history'][p0:];result['append']=True
                        else:result=outer.session.telemetry(body)
                    self.send(200,result)
                except Rejected as exc:self.send(409,{'error':str(exc)})
                except Exception as exc:
                    if self.path=='/api/holodeck':return self.send(400,{'error':'Invalid Holodeck request'})
                    with outer.lock:
                        outer.session.failed=True
                        try:outer.session.checkpoint()
                        except Exception:pass
                    self.send(500,{'error':f'{type(exc).__name__}: {exc}'})
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        self.url=f'http://127.0.0.1:{self.server.server_port}/'


    def holodeck_request(self,body):
        if body.get('op') in ('prepare','generate','grade'):
            with self.lock:
                session=self.session
                plan=session.preparation
                if body['op']=='prepare':
                    return dict(plan=plan)
                if body['op']=='generate':
                    generation=session.holodeck_generation+1
                    with span(session,'holodeck.generate'):
                        fresh=None
                        if getattr(session,'compound_sample',False):
                            from game_projects.space_captain.mcel_space_captain_compound import generate_compound
                            fresh=generate_compound(session.views[session.focal],generation)
                        elif session.views[session.focal].get('arrivalEncounter'):
                            fresh=session.call('encounter-rehearse',state=session.state,stateHash=session.h,polity=session.focal,generation=generation)
                        if fresh is None:
                            family=getattr(session,'diversity_family',None)
                            if family is not None:
                                from game_projects.space_captain.mcel_space_captain_diversity import generate_composed
                                fresh=generate_composed(session.views[session.focal],generation,family)
                            else:
                                fresh=generate_spatial_rescue(session.views[session.focal],generation)
                    require(fresh is not None,'No observed destination available for a prospective 3D encounter')
                    directory=session.folder/'holodeck'
                    directory.mkdir(exist_ok=True)
                    session.write(directory/f"generation-{generation:06d}-{fresh['id'][:12]}.json",fresh)
                    session.holodeck_plan=fresh
                    session.holodeck_generation=generation
                    return dict(plan=fresh)
                manual=getattr(session,'holodeck_plan',None)
                if manual and body.get('plan')==manual['id']:
                    plan=manual
                require(plan and body.get('plan')==plan['id'],'Exercise expired. Generate a new scenario.')
                actions=body.get('actions')
                elapsed=body.get('elapsedMs')
                require(isinstance(actions,list) and len(actions)<=128 and type(elapsed) is int and elapsed>=0,'Invalid rehearsal')
                try:
                    receipt=grade(plan,body.get('id'),actions)
                except (ValueError,StopIteration):
                    raise Rejected('Invalid rehearsal path')
                scenario=next(s for s in plan['queue'] if s['id']==body.get('id'))
                if scenario['kind'] in ('contested-alliance','spatial-rescue','spatial-composed'):
                    node=scenario['nodes'][0]; trajectory=[]
                    field={'contested-alliance':'diplomacy','spatial-rescue':'rescue','spatial-composed':'encounter'}[scenario['kind']]
                    for index in actions:
                        choice=node['choices'][index]; node=scenario['nodes'][choice['next']]
                        trajectory.append(dict(action=choice['label'],message=node['message'],state=node[field],fuel=node['fuel']))
                    receipt.update(kind=scenario['kind'],trajectory=trajectory)
                    receipt[{'diplomacy':'finalDiplomacy','rescue':'finalRescue','encounter':'finalEncounter'}[field]]=node[field]
                    if field=='encounter':receipt['family']=scenario['family']
                receipt.update(clientElapsedMs=elapsed,revision=session.revision)
                if 'generation' in plan['facts']:
                    receipt.update(generation=plan['facts']['generation'],sourceObservation=plan['facts']['sourceObservation'],context=plan['facts']['context'])
                session.write(session.folder/'rehearsals.json',session.rehearsals+[receipt])
                session.rehearsals.append(receipt)
                return receipt
        op=body.get('op'); step=body.get('step'); perspective=body.get('perspective')
        require(op in ('list','refine') and type(step) is int,'Invalid Holodeck operation')
        require(perspective is None or (type(perspective) is int and perspective in (0,1,2)),'Invalid perspective')
        with self.lock:
            require(0<=step<len(self.session.frames),'Unknown native transition')
            if op=='list':
                items=[]
                for f in reversed(self.session.frames[max(0,step-95):step+1]):
                    items.extend(briefs(f,perspective))
                    if len(items)>=24:break
                return {'scenes':[scene(b) for b in items[:24]]}
            candidates=briefs(self.session.frames[step],perspective)
            found=next((b for b in candidates if b['id']==body.get('id')),None)
            require(found is not None,'Scene identity not available in this perspective')
        # Inference is outside the native lock; game authority is never delegated.
        return self.holodeck.refine(found)


def browser_plan(session):
    """Choose a native legal focal order without committing it or bypassing the UI."""
    p=session.presentation
    if p['finished']:return None
    if p['boundary']:return dict(action='advance',index=None,question=None,value=None,reason='explicit-time-boundary')
    require(session.mode==DEFAULT_MODE and p['polity']==session.focal,'Automated play requires focal-ai')
    require(session.current is not None,'No current player decision')
    value,evidence=session.evaluate_math(session.current)
    reason=evidence['decision'].get('reason',OPPONENT_POLICY)
    if value is None or value==WAIT:
        return dict(action='pass',index=None,question=None,value=value,reason=reason)
    matches=[i for i,a in enumerate(p['actions']) if a['value']==value]
    require(len(matches)==1,'Policy action is not uniquely bound to the presentation')
    q=[q['id'] for q in p['questions'] if value in q['alternatives']]
    require(len(q)==1,'Policy action is not uniquely bound to a question card')
    return dict(action='choose',index=matches[0],question=q[0],value=value,reason=reason)


def collect_browser_perf(page,session):
    if session.perf is None:return
    try:
        with span(session,'browser.perf_collection'):
            rows=page.evaluate('window.__scPerfDrain?.() || {}')
            session.perf.browser(rows)
    except Exception:
        # Diagnostics are not acceptance criteria and cannot reject a game order.
        print('SC29J5 PERF browser timing collection unavailable',flush=True)


def measured_audit(session):
    with span(session,'report.campaign_audit_compute'):
        return campaign_audit(session.frames,session.decisions,session.focal,session.browser_steps)


def verify_exercises(page, session):
    from collections import deque
    before=session.h,session.revision,len(session.records)
    with page.expect_response(lambda r:r.url.endswith('/api/holodeck') and r.request.post_data_json.get('op')=='generate') as response:
        page.get_by_role('button',name='Holodeck',exact=True).click()
    require(response.value.ok,'Holodeck generation rejected')
    plan=response.value.json()['plan']
    panel=page.get_by_role('dialog',name='Holodeck')
    require(plan==session.holodeck_plan,'Browser did not receive the generated plan')
    selected=next(s for s in plan['queue'] if s['id']==plan['selected'])
    panel.locator('[data-scenario-id]').first.wait_for()
    require(panel.locator('[data-scenario-id]').get_attribute('data-scenario-id')==selected['id'],'Click did not launch generated scenario')
    for scenario in [selected]+[s for s in plan['queue'] if s['id']!=selected['id']]:
        if scenario is not selected:
            panel.locator('[data-exercise="'+scenario['kind']+'"]').click()
        pending=deque([(0,[])])
        seen=set()
        while pending:
            i,path=pending.popleft()
            if i in seen:continue
            seen.add(i)
            node=scenario['nodes'][i]
            if node.get('end')=='complete':break
            pending.extend((a['next'],path+[j]) for j,a in enumerate(node['choices']))
        else:raise AssertionError('No successful exercise path')
        at=0
        for j in path:
            if scenario['kind'] in ('contested-alliance','spatial-rescue','spatial-composed'):
                from game_projects.space_captain.tools.mcel_space_captain_arrival_integration import walk_to_choice
                walk_to_choice(panel,scenario['nodes'][at],j)
            else:panel.locator(f'[data-move="{j}"]').click()
            at=scenario['nodes'][at]['choices'][j]['next']
        panel.locator('[data-grade="complete"]').wait_for(timeout=5000)
        require(session.rehearsals[-1]['scenario']==scenario['id'],'Wrong scenario receipt')
        if len(plan['queue'])>1:panel.get_by_role('button',name='All exercises').click()
    panel.get_by_role('button',name='Close',exact=True).click()
    require(before==(session.h,session.revision,len(session.records)),'Exercise mutated campaign')


def browser_campaign(page,session,folder,delay_ms=0,errors=None):
    """Play via real cards and buttons; prove each HTTP submission and native decision."""
    steps=[];start=session.revision;failure=None
    bound=(session.limit+1)*(len(session.state['actors'])+len(session.state['polities'])+3)
    def save(status):
        session.write(folder/'browser-playthrough.json',dict(schema='sc29j5.browser-playthrough.v1',status=status,
            policy=OPPONENT_POLICY,seed=session.seed,playerPolity=session.focal,startRevision=start,
            finalRevision=session.revision,clock=session.clock,clockLimit=session.limit,finished=session.finished,
            submitted=len(steps),steps=steps,error=failure))
    try:
        while not session.finished:
            require(len(steps)<bound,'Playthrough exceeded progress bound')
            require(not session.failed,'Native session failed')
            require(not errors,'Browser page error: '+str(errors))
            revision=session.revision;clock=session.clock;before=len(session.records);d0=len(session.decisions);h=session.h
            with span(session,'browser.wait_current_revision'):
                page.locator(f'[data-sc-revision="{revision}"]').wait_for(timeout=120000)
            with span(session,'browser.plan'):
                plan=browser_plan(session)
            require(session.revision==revision and session.h==h,'Policy evaluation mutated the game')
            with span(session,'browser.select_controls'):
                if plan['action']=='choose':
                    card=page.locator('[data-question-id='+json.dumps(plan['question'])+']')
                    require(card.count()==1,'Policy question is missing or duplicated in the UI')
                    options=card.locator('select')
                    if options.count():
                        options.select_option(str(plan['index']),timeout=120000)
                        require(options.input_value()==str(plan['index']),'UI selected a different alternative')
                    else:
                        q=next(q for q in session.presentation['questions'] if q['id']==plan['question'])
                        require(len(q['alternatives'])==1,'Multiple alternatives without a selector')
                    button=card.locator('[data-sc-question-action]')
                else:
                    button=page.get_by_role('button',name='Advance time' if plan['action']=='advance' else 'Pass decision',exact=True)
            if delay_ms:
                with span(session,'browser.viewing_delay'):
                    page.wait_for_timeout(delay_ms)
            print(f'SC29J5 PLAY revision={revision} clock={clock}/{session.limit} {plan["action"]} {plan["value"]!s} · {plan["reason"]}',flush=True)
            with span(session,'browser.submit_to_response_headers'):
                with page.expect_response(lambda r:r.url.endswith('/api/order') and r.request.method=='POST',timeout=120000) as submitted:
                    button.click(timeout=120000)
                response=submitted.value
            body=response.request.post_data_json
            require(body.get('revision')==revision and body.get('action')==plan['action'] and (plan['action']!='choose' or body.get('index')==plan['index']),'UI submitted a different command')
            require(response.ok,'Order rejected: '+response.text()[:1000])
            with span(session,'browser.response_body_decode'):
                result=response.json()
            require(result['revision']==revision+1 and session.revision==revision+1,'Command did not advance exactly one revision')
            require(result['presentation']==session.presentation,'Browser response differs from current native presentation')
            with span(session,'browser.wait_next_revision'):
                page.locator(f'[data-sc-revision="{revision+1}"]').wait_for(timeout=120000)
            collect_browser_perf(page,session)
            if getattr(session,'preparation',None) and not any(r.get('context')=='committed-arrival' for r in session.rehearsals):
                verify_exercises(page,session)
            if plan['action']=='advance':
                require(len(session.records)>before and session.records[before]['op'] in ('origins-clock','tick'),'Time boundary did not commit a native transition')
            else:
                human=[d for d in session.decisions[d0:] if d['authority']=='human']
                require(len(human)==1 and human[0]['polity']==session.focal and human[0]['stateHash']==h,'Missing or mismatched focal decision')
                require(human[0]['action']==(plan['value'] if plan['action']=='choose' else None),'Native decision differs from UI order')
                if plan['action']=='choose':require(len(session.records)>before,'Selected order committed no native receipt')
            steps.append(dict(revision=revision,clock=clock,**plan,afterRevision=session.revision,afterClock=session.clock,
                transitions=len(session.records)-before,beforeHash=h,afterHash=session.h))
            session.browser_steps.append(steps[-1])
            save('PLAYING')
        page.get_by_role('heading',name='Campaign complete',exact=True).wait_for(timeout=120000)
        require(session.clock>=session.limit,'Campaign ended before configured clock limit')
        require(not errors,'Browser page error: '+str(errors))
        require(session.revision==start+len(steps),'Browser command count differs from revision progression')
        session.write(folder/'campaign-audit.json',measured_audit(session))
        save('PLAY_COMPLETE')
        return dict(status='PASS',submitted=len(steps),clock=session.clock,startRevision=start,finalRevision=session.revision)
    except Exception as exc:
        failure=f'{type(exc).__name__}: {exc}';save('FAIL')
        session.write(folder/'campaign-audit.json',measured_audit(session))
        try:page.screenshot(path=str(folder/'playthrough-failure.png'),full_page=True,timeout=10000)
        except Exception:pass
        raise


def check_civopedia(page, session, screenshot=None):
    """Verify the actual modal against the same immutable native standings used in the audit."""
    with span(session,'browser.spaceopedia_checks'):
        return _check_civopedia(page,session,screenshot)


def _check_civopedia(page,session,screenshot=None):
    revision=session.revision; h=session.h; before=len(session.records)
    expected=session.frames[-1]['standings']; p=session.presentation
    focal=(p.get('polity') if session.mode=='hotseat' and p.get('polity') is not None else session.focal)
    own=next(r for r in expected['civilizations'] if r['id']==focal)
    page.get_by_role('button',name='Spaceopedia',exact=True).click()
    dialog=page.get_by_role('dialog',name='Spaceopedia');dialog.wait_for()
    require(dialog.locator('[data-sc-overall-rank]').get_attribute('data-sc-overall-rank')==str(own['overallRank'] if own['overallRank'] is not None else ''),'Spaceopedia overall rank differs from native projection')
    fog=page.get_by_label('Fog of war',exact=True).is_checked()
    visible=[own] if fog else expected['civilizations']
    require(dialog.locator('thead [data-polity]').count()==len(visible),'Spaceopedia fog scope mismatch')
    for row in visible:
        for key in ['overall',*expected['labels']]:
            cell=dialog.locator(f'tr[data-metric="{key}"] td[data-polity="{row["id"]}"]')
            value=row['coreRankSum'] if key=='overall' else row['values'][key]
            rank=row['overallRank'] if key=='overall' else row['ranks'][key]
            require(cell.count()==1 and cell.get_attribute('data-value')==('' if value is None else str(value)) and cell.get_attribute('data-rank')==('' if rank is None else str(rank)),f'Spaceopedia mismatch: {row["id"]}/{key}')
    # History must stop at the selected receipt and contain only permitted series.
    snapshots={f['standings']['clock']:f['standings'] for f in session.frames}
    for metric in ('energy','overallRank','reserve','eligibleDepots'):
        dialog.get_by_label('Spaceopedia history metric').select_option(metric)
        series=dialog.locator('[data-sc-history-polity]')
        require(series.count()==len(visible),'Spaceopedia history fog scope mismatch')
        for row in visible:
            points=[]
            for clock,snap in snapshots.items():
                r=next(x for x in snap['civilizations'] if x['id']==row['id'])
                value=r['overallRank'] if metric=='overallRank' else r['strategic']['eligibleDepots'] if metric=='eligibleDepots' else r['values'][metric]
                points.append([clock,value])
            item=dialog.locator(f'[data-sc-history-polity="{row["id"]}"]')
            require(json.loads(item.get_attribute('data-points'))==points,'Spaceopedia history differs from native observations')
    require(dialog.locator('[data-sc-economy]').count()==1 and dialog.locator('[data-sc-comparison]').count()==1,'Spaceopedia strategic sections missing')
    codes=dialog.locator('[data-sc-warnings] [data-warning]').evaluate_all('(els)=>els.map(e=>e.dataset.warning)')
    require(codes==[w['code'] for w in own['strategic']['warnings']],'Spaceopedia warning mismatch')
    dialog.get_by_label('Spaceopedia history metric').select_option('energy')
    if screenshot is not None:page.screenshot(path=str(screenshot))
    page.get_by_role('button',name='Close Spaceopedia',exact=True).click();dialog.wait_for(state='hidden')
    require(session.revision==revision and session.h==h and len(session.records)==before,'Spaceopedia mutated native state')
    collect_browser_perf(page,session)
    return True


def browser_acceptance(host,folder,chromium=None,*,play_only=False,headed=False,delay_ms=0):
    """Real generated MCEL + native acceptance on the user's installation."""
    from threading import Thread
    from playwright.sync_api import sync_playwright
    import shutil
    thread=Thread(target=host.server.serve_forever,daemon=True);thread.start(); checks={};errors=[]
    try:
        with sync_playwright() as p:
            exe=chromium or shutil.which('chromium');browser=p.chromium.launch(headless=not headed,**({'executable_path':str(exe)} if exe else {}))
            try:
                if not play_only:
                    from game_projects.space_captain.tools.mcel_space_captain_shuttle_smoke import acceptance
                    with span(host.session,"browser.shuttle"):
                        checks["shuttleRoundTrip"] = acceptance(browser, folder/"shuttle", host.session.seed)["status"] == "PASS"
                page=browser.new_page(viewport={'width':1600,'height':1000});page.set_default_timeout(20000);page.on('pageerror',lambda e:errors.append(str(e)))
                with span(host.session,'browser.initial_load'):
                    page.goto(host.url);page.evaluate('window.__scQuestionReady');page.locator('[data-sc-revision]').wait_for()
                checks['spaceopediaInitial']=check_civopedia(page,host.session)
                page.get_by_role('button',name='Layers & replay',exact=True).click()
                fog=page.get_by_label('Fog of war',exact=True);original_fog=fog.is_checked()
                fog.set_checked(not original_fog)
                checks['spaceopediaAlternateFog']=check_civopedia(page,host.session)
                fog.set_checked(original_fog)
                page.get_by_role('button',name='Layers & replay',exact=True).click()
                if play_only:
                    campaign=browser_campaign(page,host.session,folder,delay_ms,errors)
                    checks['spaceopediaFinal']=check_civopedia(page,host.session,folder/'spaceopedia-final.png')
                    checks['fullCampaign']=True
                    with span(host.session,'browser.final_screenshot'):
                        page.screenshot(path=str(folder/'campaign-complete.png'),full_page=True)
                    collect_browser_perf(page,host.session)
                    return dict(status='PASS' if all(checks.values()) and not errors else 'FAIL',checks=checks,pageErrors=errors,campaign=campaign)
                page.locator('[data-sc-question-action]').first.wait_for()
                checks['generatedMCEL']=page.locator('[data-mcel-region]').count()>=4
                checks['nativeMap']=page.locator('[data-system]').count()==len(host.session.state['systems'])
                def check_cards():
                    p=host.session.presentation;rec=p['recommendations'][page.get_by_label('Presentation policy').input_value()+':'+page.get_by_label('Retention clocks').input_value()]
                    cards=page.locator('[data-question-id]');ids=cards.evaluate_all('(els)=>els.map(e=>e.dataset.questionId)')
                    return ids==rec['cardOrder'] and len(ids)==len(p['questions']) and cards.first.get_attribute('data-recommended')=='true' and page.locator('[data-recommended=true]').count()==1
                checks['allCardsVisibleInRankOrder']=check_cards()
                rail=page.locator('[data-sc-question-rail]');work=page.locator('[data-sc-selected-workarea]')
                checks['railOwnedByWorkspace']=page.locator('[data-mcel-zone="workspace"] [data-sc-owned-split] > [data-sc-question-rail]').count()==1
                checks['activityOwnedByTools']=page.locator('[data-mcel-zone="tools"] [data-sc-information-panel="info:activity"]').is_visible()
                checks['mapOwnedByPrimary']=page.locator('[data-sc-primary-track] > [data-sc-map-primary] .sc-map-stage').is_visible()
                def geometry():
                    return page.evaluate('''()=>{
                        const rect=s=>document.querySelector(s).getBoundingClientRect();
                        const a=rect('[data-sc-question-rail]'),m=rect('[data-sc-map-primary]'),d=rect('[data-sc-selected-workarea]'),e=rect('[data-sc-activity-rail]'),p=rect('[data-sc-primary-track]'),w=rect('[data-sc-owned-layout]'),n=rect('[data-mcel-zone="navigator"]'),r=rect('[data-sc-bridge]');
                        const closed=document.querySelector('[data-sc-selected-workarea]').hidden;
                        const same=(x,y)=>Math.abs(x-y)<=3;
                        return a.width>0&&m.width>0&&m.height>0&&e.width>0&&e.height>0
                            && m.right<=a.left+2&&a.right<=e.left+2
                            && same(p.top,a.top)&&same(a.top,e.top)&&same(p.bottom,a.bottom)&&same(a.bottom,e.bottom)
                            && same(w.bottom,r.bottom)&&same(e.bottom,r.bottom)&&n.bottom<=p.top+2
                            && (closed?same(m.bottom,p.bottom):m.bottom<=d.top+2);
                    }''')
                checks['wideTrackGeometry']=geometry()
                checks['generatedAppNavigation']=page.locator('[data-mcel-zone="navigator"] [data-intent="intent:switch-application-view"][data-value]').count()==2
                checks['appNavAbove']=page.evaluate('''()=>document.querySelector('[data-mcel-zone="navigator"]').getBoundingClientRect().bottom<=document.querySelector('[data-sc-map-primary]').getBoundingClientRect().top+2''')
                checks['workInWorkspace']=page.locator('[data-mcel-zone="workspace"] [data-sc-selected-workarea]').count()==1
                checks['navigationReadouts']=rail.locator('[data-sc-information]').count()==3
                checks['noOldToolTabs']=page.locator('[data-mcel-tool-tabs]').count()==0
                checks['questionControlsLiveInCards']=rail.locator('[data-question-id] [data-sc-question-action]').count()==len(host.session.presentation['questions']) and work.locator('[data-sc-question-action]').count()==0
                checks['mapReclaimsUnusedTrack']=not work.is_visible()
                refuel=rail.locator('[data-question-id$=":refuel"]')
                checks['singletonDirectControl']=refuel.locator('select').count()==0 and refuel.get_by_role('button',name='Refuel',exact=True).is_enabled()
                travel=rail.locator('[data-question-id$=":travel"]')
                checks['alternativesInsideCard']=travel.locator('select').count()==1
                chart=page.locator('.sc-map-stage svg')
                start_box=chart.get_attribute('viewBox')
                checks['explicitDestination']=travel.locator('select').input_value()=='' and travel.locator('button').is_disabled() and chart.locator('[data-course]').count()==0
                first_target=next(a['order']['target'] for a in host.session.presentation['actions'] if a['kind']=='travel')
                other=next(a['order']['target'] for a in host.session.presentation['actions'] if a['kind']=='travel' and a['order']['target']!=first_target)
                star=page.locator(f'[data-system="{other}"]')
                star.click()
                selected=int(travel.locator('select').input_value())
                checks['mapPlotsLegalCourse']=host.session.presentation['actions'][selected]['order']['target']==other and chart.locator('[data-course]').get_attribute('data-course')==str(other)
                before=star.bounding_box()
                page.get_by_role('button',name='Rotate right').click()
                checks['mapRotates']=before!=star.bounding_box()
                page.get_by_role('button',name='Zoom in').click()
                zoomed=chart.get_attribute('viewBox')
                checks['mapZooms']=float(zoomed.split()[2])<float(start_box.split()[2])
                box=chart.bounding_box()
                page.mouse.move(box['x']+40,box['y']+40);page.mouse.down()
                page.mouse.move(box['x']+90,box['y']+70,steps=4);page.mouse.up()
                checks['mapPans']=chart.get_attribute('viewBox')!=zoomed
                page.get_by_role('button',name='Fit map').click()
                checks['fitPreservesCourse']=chart.get_attribute('viewBox')==start_box and int(travel.locator('select').input_value())==selected and host.session.revision==0
                travel.locator('select').select_option(index=1);chosen=travel.locator('select').input_value()
                page.get_by_role('button',name='Current Configuration',exact=True).click();page.locator('[data-sc-configuration]').wait_for();
                checks['configurationOwnsSettings']=page.locator('[data-sc-configuration] [aria-label="Presentation policy"]').is_visible() and not rail.is_visible() and page.locator('[data-sc-activity-rail]').is_visible()
                page.get_by_label('Presentation policy').select_option('agency')
                page.get_by_role('button',name='Current Game',exact=True).click();rail.wait_for()
                checks['viewSwitchPreservesSession']=host.session.revision==0 and geometry()
                checks['policyReordersCards']=check_cards()
                checks['policyPreservesCardAlternative']=travel.locator('select').input_value()==chosen and not work.is_visible()
                for key in ('inspection','civilizations','activity'):
                    rail.locator(f'[data-sc-information="info:{key}"]').click()
                    checks[f'{key}.ownedReadout']=(page.locator('[data-sc-activity-rail] [data-sc-information-panel="info:activity"]').is_visible() if key=='activity' else work.locator(f'[data-sc-information-panel="info:{key}"]').is_visible() and work.locator('[data-sc-information-panel]:visible').count()==1) and work.locator('[data-sc-question-action]').count()==0
                    checks[f'{key}.mapAndActivityPersist']=geometry() and page.locator('[data-sc-map-primary] .sc-map-stage').is_visible() and page.locator('[data-sc-activity-rail] [data-sc-information-panel="info:activity"]').is_visible()
                    checks[f'{key}.cardsPersist']=check_cards() and host.session.revision==0
                rail.locator('[data-sc-information="info:activity"]').click()
                checks['informationCanClose']=not work.is_visible() and geometry()
                refuel.get_by_role('button',name='Refuel',exact=True).click();page.locator('[data-sc-revision="1"]').wait_for()
                checks['nativeCommit']=len(host.session.records)>=1
                checks['receiptBound']=host.session.records[0]['receipt']['before']!=host.session.records[0]['receipt']['after']
                checks['noFlightAfterRefuel']=host.session.preparation is None
                verify_exercises(page,host.session)
                checks['holodeckGeneratesWithoutFlight']=host.session.holodeck_plan['facts']['context']!='committed-arrival' and bool(host.session.rehearsals)
                page.get_by_role('button',name='Layers & replay').click()
                page.get_by_role('button',name='Previous',exact=True).click()
                checks['historicalReadOnly']=page.locator('[data-sc-question-action]:enabled').count()==0 and page.get_by_role('button',name='Pass decision',exact=True).is_disabled()
                page.get_by_role('button',name='Return to live',exact=True).click();page.locator('[data-sc-revision="1"]').wait_for()
                next_button='Advance time' if host.session.presentation['boundary'] else 'Pass decision'
                checks['returnLive']=page.get_by_role('button',name=next_button,exact=True).is_enabled()
                page.get_by_role('button',name=next_button,exact=True).click();page.locator('[data-sc-revision="2"]').wait_for()
                checks['nextBoundaryOrPassWorks']=host.session.revision==2
                if host.session.mode==DEFAULT_MODE:
                    rival=[d for d in host.session.decisions if d['polity']!=host.session.focal]
                    checks['rivalsUseMath']=bool(rival) and all(d['authority']=='math-deterministic' for d in rival) and any(d['action'] is not None for d in rival)
                    checks['humanOwnsOnlyFocal']=all(d['polity']==host.session.focal for d in host.session.decisions if d['authority']=='human') and all(p['polity'] in (None,host.session.focal) for p in host.session.presentation_history)
                for w,h in [(1600,1000),(1265,580),(1250,476),(1024,768),(430,932)]:
                    page.set_viewport_size({'width':w,'height':h})
                    page.wait_for_function("document.querySelector('[data-mcel-layout-rung]').dataset.mcelLayoutRung === '"+('wide' if w>=1024 else 'narrow')+"'")
                    checks[f'{w}.ownedMapAndActivity']=page.locator('[data-sc-map-primary] .sc-map-stage').is_visible() and page.locator('[data-sc-activity-rail] [data-sc-information-panel="info:activity"]').is_visible()
                    if w>=1024:
                        checks[f'{w}.trackGeometry']=geometry()
                        checks[f'{w}.activityScrollIndependent']=page.evaluate('''()=>{
                            const rail=document.querySelector('[data-sc-activity-rail]');
                            const list=rail.querySelector('[data-collection]');
                            return ['auto','scroll'].includes(getComputedStyle(rail).overflowY)
                                && (!list||getComputedStyle(list).maxHeight==='none');
                        }''')
                    else:
                        checks[f'{w}.compactStack']=page.evaluate('''()=>{
                            const w=document.querySelector('[data-sc-owned-layout]').getBoundingClientRect(),e=document.querySelector('[data-sc-activity-rail]').getBoundingClientRect();
                            return w.bottom<=e.top+2&&e.height>0;
                        }''')
                    page.screenshot(path=str(folder/f'question-surface-{w}.png'),full_page=True)
                    checks[f'{w}.noOverflow']=page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
                campaign=None
                if host.session.mode==DEFAULT_MODE:
                    page.set_viewport_size({'width':1600,'height':1000})
                    campaign=browser_campaign(page,host.session,folder,delay_ms,errors)
                    checks['fullCampaign']=campaign['status']=='PASS'
                    if any((step.get('value') or {}).get('kind')=='travel' for step in host.session.browser_steps if isinstance(step.get('value'),dict)):
                        checks['generatedRehearsals']=len({r['scenario'] for r in host.session.rehearsals if r['result']=='complete' and r.get('context')=='committed-arrival'})>=3
                    page.screenshot(path=str(folder/'campaign-complete.png'),full_page=True)
                collect_browser_perf(page,host.session)
                page.close()
            finally:browser.close()
    finally:host.server.shutdown();thread.join();host.server.server_close()
    return dict(status='PASS' if all(checks.values()) and not errors else 'FAIL',checks=checks,pageErrors=errors,campaign=campaign)


def main(argv=None):
    # Headless inference smoke: no browser, no scenario export, no neural calls.
    import sys
    argv=list(sys.argv[1:] if argv is None else argv)
    if '--selftest' in argv:
        from game_projects.space_captain.tools.mcel_space_captain_inference_selftest import main as inference_selftest
        argv.remove('--selftest')
        return inference_selftest(argv)
    p=argparse.ArgumentParser(description=__doc__,epilog='Use --selftest [--seeds SEED SEED ...] [--clocks N] for headless inference integrity smoke.');p.add_argument('--seed',type=int,default=62028417);p.add_argument('--clocks',type=int,default=64);p.add_argument('--mode',choices=(DEFAULT_MODE,'hotseat','focal-control'),default=DEFAULT_MODE);p.add_argument('--polity',type=int,choices=(0,1,2),default=0);p.add_argument('--open',action='store_true');p.add_argument('--browser-test',action='store_true');p.add_argument('--chromium',type=Path);p.add_argument('--play-test',action='store_true',help='Play a fresh campaign entirely through browser controls');p.add_argument('--headed',action='store_true',help='Show the automated browser');p.add_argument('--step-delay-ms',type=int,default=0,help='Optional viewing delay before each automated order');p.add_argument('--arrival-encounter',action='store_true',help='Opt-in SC29J7 contested-alliance native law (Union focal-ai)')
    from game_projects.space_captain.captain_command import profiles, DEFAULT
    p.add_argument('--captain-ai',nargs='?',type=Path,const=DEFAULT,help='Enable shared ship and civilization policies, optionally from JSON')
    args=p.parse_args(argv)
    if args.captain_ai and args.mode!=DEFAULT_MODE:p.error('--captain-ai requires focal-ai')
    config=profiles(args.captain_ai) if args.captain_ai else None
    if args.arrival_encounter and (args.mode!=DEFAULT_MODE or args.polity!=0 or args.browser_test or args.play_test):p.error('--arrival-encounter requires Union focal-ai and interactive mode; use dedicated qualification test')
    if args.clocks<1:p.error('--clocks must be positive')
    if args.browser_test and args.play_test:p.error('Choose --browser-test or --play-test')
    if args.play_test and args.mode!=DEFAULT_MODE:p.error('--play-test requires focal-ai')
    if args.step_delay_ms<0:p.error('--step-delay-ms must be nonnegative')
    if args.browser_test and args.polity!=0:p.error('Browser acceptance requires Union (polity 0)')
    from game_projects.space_captain.mcel_space_captain_play import Native, load_surface, atomic_json
    from game_projects.space_captain.mcel_space_captain_host import generate, safe_json
    folder=ROOT/'runtime/reports/space-captain/SC29J5-game-surface'/datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S-%fZ');folder.mkdir(parents=True)
    print('SC29J5 REPORT',folder/'report.json',flush=True)
    perf=Performance();perf.update(stage='startup',clockLimit=args.clocks);perf.start()
    native=None;session=None;host=None;verified=0;failure=None;browser=None
    phase='startup.native';failure_detail=None;cleanup_errors=[];stop_reason=None;http_closed=False
    def record_failure(exc,stage):
        detail=dict(phase=stage,error=f'{type(exc).__name__}: {exc}',
                    exceptionType=type(exc).__name__,errno=getattr(exc,'errno',None),
                    winerror=getattr(exc,'winerror',None),traceback=traceback.format_exc(),
                    nativeReturnCode=native.proc.poll() if native is not None else None)
        print('SC29J5 ERROR',stage,detail['error'],flush=True)
        print(detail['traceback'],flush=True)
        return detail
    try:
        with perf.span('startup.native'):native=Native(ROOT/'game_projects/space_captain/native/sc29j7_resident.js') if args.arrival_encounter else Native()
        phase='startup.session'
        with perf.span('startup.session'):
            surface=load_surface();session=Session(native,folder,args.seed,args.mode,args.polity,args.clocks,surface.project,surface.changed,atomic_json,perf=perf,captain_config=config)
        phase='startup.host';perf.update(stage='campaign')
        host=Host(session,generate,safe_json,holodeck_infer=(lambda prompt: ('{"camera":"detail","focus":"meaning"}','fixture-only')) if args.browser_test else None);print('SC29J5 GAME',host.url,'·',args.mode,flush=True)
        if args.browser_test or args.play_test:
            phase='browser.acceptance'
            with perf.span('browser.acceptance'):
                browser=browser_acceptance(host,folder,args.chromium,play_only=args.play_test,headed=args.headed or args.open,delay_ms=args.step_delay_ms)
            session.write(folder/'browser-acceptance.json',browser)
        else:
            phase='browser.open'
            if args.open:webbrowser.open(host.url)
            print('Ctrl+C to close and verify the native journal.',flush=True)
            phase='http.serve';perf.update(stage=phase)
            try:host.server.serve_forever(poll_interval=.25)
            except KeyboardInterrupt:
                stop_reason='keyboard-interrupt'
                print('SC29J5 STOP Ctrl+C received; verifying native journal.',flush=True)
            else:stop_reason='server-returned'
            phase='shutdown.http'
            with perf.span(phase):host.server.server_close()
            http_closed=True
        phase='native-replay';perf.update(stage=phase)
        verified=session.verify()
        phase='final-audit';perf.update(stage=phase,nativeReplayVerified=verified)
        session.write(folder/'campaign-audit.json',measured_audit(session))
        if session.failed:raise RuntimeError('Session previously failed; inspect retained journal')
    except Exception as exc:
        failure_detail=record_failure(exc,phase);failure=failure_detail['error']
    finally:
        if host and not http_closed:
            try:
                with perf.span('shutdown.http'):host.server.server_close()
            except Exception as exc:cleanup_errors.append(record_failure(exc,'shutdown.http'))
        if native is not None:
            try:
                with perf.span('shutdown.native'):native.close()
            except Exception as exc:cleanup_errors.append(record_failure(exc,'shutdown.native'))
        if cleanup_errors and failure_detail is None:
            failure_detail=cleanup_errors[0];failure=failure_detail['error']
        perf.update(stage='final-report')
        report_path=folder/'report.json';report=json.loads(report_path.read_text(encoding='utf-8')) if report_path.exists() else dict(schema='sc29j5.game-surface.v1',productionAdmitted=False,earlyIntelligenceQualified=False,humanUsabilityQualified=False)
        report['sourceSHA256']={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in ('game_projects/space_captain/mcel_space_captain_preparation.py','nanojev/tools/sc29_shuttle.js','game_projects/space_captain/tools/mcel_space_captain_shuttle_smoke.py','game_projects/space_captain/tools/mcel_space_captain_origins_smoke.py','game_projects/webgl-demo/web/scripts/gameplay-pack-runtime.js','game_projects/webgl-demo/gameplay_packs/opening_shuttle_elite_boarders/pack.js','nanojev/tools/sc29a_origins.js','nanojev/tools/sc27j_resident_game.js','nanojev/tools/sc29i_economy.js','nanojev/tools/sc29b_mathematics.py','game_projects/space_captain/tools/mcel_space_captain_origins_intelligence.py','game_projects/space_captain/mcel_space_captain_host.py','game_projects/space_captain/mcel_space_captain_play.py','main_computer/mcel_question_surface.py','game_projects/space_captain/mcel_space_captain_standings.py','game_projects/space_captain/mcel_space_captain_holodeck.py','game_projects/webgl-demo/web/scripts/mcel-space-captain-holodeck.js','game_projects/webgl-demo/web/scripts/scene-viewer.js','game_projects/webgl-demo/web/scripts/mcel-space-captain-encounter-3d.js','game_projects/space_captain/native/sc29j7_encounter.js','game_projects/space_captain/tools/mcel_space_captain_game_surface.py','game_projects/space_captain/tools/mcel_space_captain_perf.py','game_projects/webgl-demo/web/scripts/mcel-space-captain-question-surface.js','game_projects/webgl-demo/web/scripts/mcel-space-captain-bridge.js','game_projects/webgl-demo/web/scripts/mcel-space-captain-visualization.js','main_computer/web/applications/scripts/mcel-semantic-instruments-shim.js') if (ROOT/name).is_file()}
        if args.arrival_encounter:
            report['arrivalEncounter']=session.state['origins'].get('arrivalEncounter') if session else None
            for name in ('game_projects/space_captain/native/sc29j7_encounter.js','game_projects/space_captain/native/sc29j7_resident.js'):
                report['sourceSHA256'][name]=hashlib.sha256((ROOT/name).read_bytes()).hexdigest()
        report.update(status='BLOCKED' if failure else 'BROWSER_ACCEPTANCE_FAILED' if browser and browser['status']!='PASS' else 'NATIVE_PLAY_REPLAY_VERIFIED',nativeReplayVerified=verified,browser=browser,error=failure,failure=failure_detail,cleanupErrors=cleanup_errors,stopReason=stop_reason)
        try:
            with perf.span('report.write.final-report.json'):atomic_json(report_path,report)
        finally:
            perf.update(stage='finished',status=report['status'])
            try:
                evidence=perf.finish()
                atomic_json(folder/'performance.json',evidence)
            except Exception as exc:
                print('SC29J5 PERF evidence unavailable:',exc,flush=True)
        print('SC29J5',report['status'],report_path,flush=True)
    return int(bool(failure or (browser and browser['status']!='PASS')))

if __name__=='__main__':raise SystemExit(main())
