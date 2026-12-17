"""Local experimental playable Space Captain host; native law remains authoritative."""
from __future__ import annotations
import argparse
import importlib.util
import json
import queue
import secrets
import sys
import math
import os
import tempfile
import subprocess
import threading
import time
import traceback
import webbrowser
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from game_projects.space_captain.mcel_space_captain_host import ROOT, generate, safe_json

NATIVE_AUTHORITY = ROOT / 'nanojev/tools/sc27j_resident_game.js'
CAPTAIN_SURFACE = ROOT / 'nanojev/tools/sc28a_captain_surface.py'
ADVISER_ROOT = ROOT / 'nanojev'
REPORT_ROOT = ROOT / 'runtime/reports/space-captain/SC28E-play'
PLAY_JS = ROOT / 'game_projects/webgl-demo/web/scripts/mcel-space-captain-play.js'

def load_surface():
    spec = importlib.util.spec_from_file_location('sc28e_surface', CAPTAIN_SURFACE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

class Native:
    def __init__(self, authority=None):
        # The Python host owns Ctrl+C and must be able to replay the journal
        # before closing Node. On Windows a new process group disables console
        # Ctrl+C delivery to the child; on POSIX a new session isolates SIGINT.
        isolation = ({'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP}
                     if sys.platform == 'win32' else {'start_new_session': True})
        self.proc = subprocess.Popen(['node', str(authority or NATIVE_AUTHORITY)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding='utf-8', bufsize=1, **isolation)
        self.lines = queue.Queue()
        def read():
            for line in self.proc.stdout:
                self.lines.put(line)
            self.lines.put(None)
        threading.Thread(target=read, daemon=True).start()
    def call(self, op, **args):
        self.proc.stdin.write(json.dumps(dict(op=op, **args), allow_nan=False)+'\n'); self.proc.stdin.flush()
        try: line = self.lines.get(timeout=20)
        except queue.Empty:
            self.close(); raise RuntimeError('Native request timed out')
        if line is None: raise RuntimeError('Native process ended')
        result = json.loads(line)
        if not result['ok']: raise RuntimeError(result['error'])
        return result['result']
    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try: self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired: self.proc.kill(); self.proc.wait()
        if not self.proc.stdin.closed:self.proc.stdin.close()
        if not self.proc.stdout.closed:self.proc.stdout.close()

class AdviserWorker:
    """Separate NanoJev environment, resident planner; no silent policy fallback."""
    def __init__(self, config, python=None, timeout=300):
        self.timeout=timeout; self.lines=queue.Queue()
        self.proc=subprocess.Popen([str(python or sys.executable),'-u','-m','tools.sc28g_live_advisers'],cwd=ADVISER_ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding='utf-8',bufsize=1)
        def read():
            for line in self.proc.stdout:self.lines.put(line)
            self.lines.put(None)
        threading.Thread(target=read,daemon=True).start()
        try:self.identity=self.call('start',config=config)
        except BaseException:self.close();raise
    def call(self,op,**args):
        self.proc.stdin.write(json.dumps(dict(op=op,**args),allow_nan=False)+'\n');self.proc.stdin.flush()
        try:line=self.lines.get(timeout=self.timeout)
        except queue.Empty:
            self.close();raise RuntimeError('Adviser computation timed out; no scripted substitution')
        if line is None:raise RuntimeError('Adviser process ended')
        result=json.loads(line)
        if not result['ok']:raise RuntimeError(result['error'])
        return result['result']
    def close(self):
        if not self.proc.stdin.closed:self.proc.stdin.close()
        try:self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait()
        if not self.proc.stdout.closed:self.proc.stdout.close()

def key(order):
    return ':'.join(str(order.get(k,default)) for k,default in [('k',''),('i',-1),('j',-1),('g',''),('role','')])

class Rejected(ValueError): pass

# Windows readers/scanners can briefly deny rename/delete sharing. Never
# truncate the published file or retry unrelated I/O errors.
_REPLACE_DELAYS = (0.025, 0.05, 0.1, 0.2, 0.4, 0.4)

def atomic_json(path, value):
    payload=json.dumps(value,indent=2,allow_nan=False)+'\n'
    temp=None
    try:
        # A unique sibling avoids collisions; close before Windows rename.
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,
                                         prefix=path.name+'.',suffix='.tmp',delete=False) as stream:
            temp=Path(stream.name)
            stream.write(payload)
        for attempt in range(len(_REPLACE_DELAYS)+1):
            try:
                os.replace(temp,path)
                break
            except OSError as exc:
                if getattr(exc,'winerror',None) not in (5,32,33) or attempt==len(_REPLACE_DELAYS):raise
                time.sleep(_REPLACE_DELAYS[attempt])
    finally:
        if temp is not None:
            try:temp.unlink(missing_ok=True)
            except OSError:pass # Do not mask the publication error with cleanup.


# Immediate native counterfactuals, not long-horizon predictions or model advice.
def immediate_effects(before, after):
    changes=[]
    def add(entity,field,a,b):
        if a != b: changes.append(dict(entity=entity,field=field,before=a,after=b))
    for n,m in zip(before['systems'],after['systems']):
        for field in ('owner','fleet','population','capacity','damage','project','blockadedUntil'):
            add(n['name'],field,n.get(field),m.get(field))
        for good in n['stock']:add(n['name'],good,n['stock'][good],m['stock'][good])
    for n,m in zip(before['polities'],after['polities']):
        for field in ('legitimacy','unrest','technology','leader','autonomy','doctrine','decoyUntil'):
            add(n['name'],field,n.get(field),m.get(field))
    for n,m in zip(before['actors'],after['actors']):
        entity=before['polities'][n['p']]['name']+' / '+n['role']
        for field in ('credits','loyalty'):add(entity,field,n.get(field),m.get(field))
    for field in ('pacts','offers','tradeOffers','routes','reports','orders'):
        a,b=before.get(field),after.get(field)
        if a!=b:
            # Expose the changed native records, not merely a difference in record counts.
            if isinstance(a,dict) and isinstance(b,dict):
                for k in sorted(set(a)|set(b)):add('World',field+' / '+k,a.get(k),b.get(k))
            elif isinstance(a,list) and isinstance(b,list):
                removed=[x for x in a if x not in b];added=[x for x in b if x not in a]
                add('World',field,removed,added)
            else:add('World',field,a,b)
    return changes

class Session:
    def __init__(self, folder, seed=62028417, polity=0, turns=30, *, adviser_mode="script", adviser_python=None, reference=None, adviser_timeout=300):
        self.folder=folder; folder.mkdir(parents=True, exist_ok=False)
        self.seed=seed; self.polity=polity; self.turns=turns; self.native=Native(); self.failed=False; self.closed=False; self.records=[]; self.pending=None; self.adviser=None; self.adviser_mode=adviser_mode; self.current_advice=None; self.advice_count=0; self.model_calls=0; self.advice_by_polity={}; self.calls_by_polity={}; self.captain_reviews=[]; self.failure=None; self.progress=None; self.telemetry_errors=0; self.last_telemetry_error=None
        try:
            self.initial=self.native.call('start',seed=seed,scenario='directed'); self.state=deepcopy(self.initial)
            surface=load_surface(); self.map=surface.project(self.initial)
            self.surface=surface.Surface(folder,self.map,employ=True,provider=surface.Abstain())
            self.write('initial.json', self.initial); self.write('astrometric.json',self.map)
            if adviser_mode not in ('script','math','fast-3'):raise ValueError('Unknown adviser mode')
            if adviser_mode!='script':
                print('MCEL ADVISER START',adviser_mode,flush=True)
                config=dict(mode=adviser_mode,polity=polity,turns=turns,seed=seed,initial=self.initial,folder=str((folder/'advisers').resolve()),reference=str(reference.resolve()) if reference else None)
                self.adviser=AdviserWorker(config,adviser_python,adviser_timeout)
                self.write('captain-profiles.json',self.adviser.identity['npcProfiles'])
            metadata={self.polity:dict(controller='player')}
            if self.adviser:
                for p,profile in self.adviser.identity['npcProfiles'].items():
                    metadata[int(p)]=dict(controller='independent preference AI',preferenceId=profile['biasId'],preferences=profile['biasShard']['weights'])
            self.surface.start(self.state,captain_metadata=metadata)
            self.advance_to_decision(); self.checkpoint()
        except BaseException as exc:
            self.capture_failure(exc)
            self.write('report.json',dict(schema='mcel.space-captain.play.v1',status='BLOCKED',engine=adviser_mode,seed=seed,playerPolity=polity,transitions=len(self.records),error=self.failure['error'],failure=self.failure,productionAdmitted=False,telemetryErrors=self.telemetry_errors,lastTelemetryError=self.last_telemetry_error))
            if self.adviser:self.adviser.close()
            self.native.close(); raise
    def write(self,name,value):
        atomic_json(self.folder/name,value)
    def diagnostic_write(self,name,value):
        # Diagnostics cannot alter the outcome of a native command. Required
        # game journals and report.json still use strict writes.
        try:self.write(name,value)
        except OSError as exc:
            self.telemetry_errors+=1
            self.last_telemetry_error=dict(file=name,error=f'{type(exc).__name__}: {exc}')
            print('MCEL PLAY TELEMETRY WARNING',json.dumps(self.last_telemetry_error,ensure_ascii=True),flush=True)
    def mark_progress(self, stage, actor=None, state_hash=None):
        progress=dict(stage=stage,revision=len(self.records),turn=self.state['t'],actor=actor,stateHash=state_hash)
        if actor is not None:
            a=self.state['actors'][actor];progress.update(polity=a['p'],polityName=self.state['polities'][a['p']]['name'],role=a['role'])
        self.progress=progress # Publish the completed snapshot once; never mutate it.
        self.diagnostic_write('progress.json',progress)
    def capture_failure(self,exc):
        self.failed=True; self.pending=None
        self.failure=dict(error=f'{type(exc).__name__}: {exc}',traceback=traceback.format_exc(),progress=self.progress,revision=len(self.records))
        print('MCEL PLAY FAILED',json.dumps(self.failure,ensure_ascii=True),flush=True)
        self.diagnostic_write('failure.json',self.failure)
    def actor(self):
        return (len(self.state['acted'])+self.state['t'])%len(self.state['actors'])
    def proposal(self,actor):
        self.mark_progress('legal',actor)
        view=self.native.call('legal',state=self.state,actor=actor)
        p=self.state['actors'][actor]['p']; self.current_advice=None
        if self.adviser:
            print('MCEL ADVISER PLAN',self.state['t']+1,self.state['polities'][p]['name'],self.state['actors'][actor]['role'],self.adviser_mode,flush=True)
            self.mark_progress('adviser',actor,view['stateHash'])
            d=self.adviser.call('advise',state=self.state,actor=actor,expected={'keys':view['keys'],'stateHash':view['stateHash']})
            self.mark_progress('adviser-validation',actor,view['stateHash'])
            if d['keys']!=view['keys'] or d['stateHash']!=view['stateHash'] or d['proposed'] not in d['eligible'] or d['proposed'] not in view['keys'] or len(d['scores'])!=len(view['keys']) or not all(math.isfinite(x) for x in d['scores']):raise RuntimeError('Adviser result authority drift')
            if d['securityEligible'] is not None and d['proposed'] not in d['securityEligible']:raise RuntimeError('Adviser security authority drift')
            self.current_advice=d;self.advice_count+=1;self.model_calls+=d['modelCalls']
            self.advice_by_polity[p]=self.advice_by_polity.get(p,0)+1;self.calls_by_polity[p]=self.calls_by_polity.get(p,0)+d['modelCalls']
            print('MCEL ADVISER READY',d['proposed'],'planning',round(d['planningSeconds'],2),'neural',round(d['reasoningSeconds'],2),'calls',d['modelCalls'],flush=True)
            return view,d['proposed']
        mode='expansion' if p==1 else 'defense'
        proposed=key(self.native.call('opponent',state=self.state,actor=actor,mode=mode,target=0 if mode=='expansion' else None))
        if proposed not in view['keys']: raise RuntimeError('Native policy returned illegal order')
        return view,proposed
    def commit(self,actor,view,proposed,chosen):
        self.mark_progress('commit',actor,view['stateHash'])
        advice=self.current_advice
        if advice:
            if advice['stateHash']!=view['stateHash'] or advice['proposed']!=proposed:raise RuntimeError('Stale adviser at commit')
            scores=list(advice['scores']);i=view['keys'].index(chosen)
            if max(range(len(scores)),key=scores.__getitem__)!=i:scores[i]=max(scores)+1.
        else:scores=[float(k==chosen) for k in view['keys']]
        res=self.native.call('apply',state=self.state,actor=actor,key=chosen,keys=view['keys'],scores=scores,stateHash=view['stateHash'])
        record=dict(kind='action',actor=actor,key=chosen,receipt=res['receipt'],keys=view['keys'],scores=scores,adviserSource=advice['source'] if advice else 'scripted native institution',mathWinner=advice['mathWinner'] if advice else None,modelCalls=advice['modelCalls'] if advice else 0,captainReview=advice.get('captainReview') if advice else None)
        self.state=res['state']; self.surface.committed(record,self.state,view=view,proposed=proposed); self.record(record)
    def record(self,record):
        item=dict(record,state=deepcopy(self.state)); self.records.append(item)
        with (self.folder/'trajectory.jsonl').open('a',encoding='utf-8') as stream: stream.write(json.dumps(item,separators=(',',':'),allow_nan=False)+'\n')
    def advance_to_decision(self,skip_turn=None):
        self.pending=None
        while self.state['t']<self.turns:
            if len(self.state['acted'])==len(self.state['actors']):
                self.mark_progress('tick')
                result=self.native.call('tick',state=self.state)
                if result['summary'].get('invariants') is not True: raise RuntimeError('Tick invariants failed')
                self.state=result['state']; record=dict(kind='tick',summary=result['summary']); self.surface.committed(record,self.state); self.record(record); continue
            actor=self.actor(); p=self.state['actors'][actor]['p']; c=self.surface.captains[p]; view,proposed=self.proposal(actor)
            if p==self.polity and c['lastVetoTurn']!=self.state['t'] and skip_turn!=self.state['t']:
                self.pending=dict(actor=actor,role=self.state['actors'][actor]['role'],proposed=proposed,view=view,advice=None,planning=self.current_advice); return
            chosen=proposed
            review=self.current_advice.get('captainReview') if self.current_advice else None
            if review is not None:
                self.mark_progress('captain-review',actor,view['stateHash'])
                if p==self.polity or review['polity']!=p or review['actor']!=actor or review['turn']!=self.state['t'] or review['stateHash']!=view['stateHash'] or review['proposedKey']!=proposed or c['lastVetoTurn']==self.state['t']:
                    raise RuntimeError('NPC captain review authority drift')
                chosen=review['chosenKey'];d=self.current_advice
                if chosen not in view['keys'] or chosen not in d['eligible'] or (d['securityEligible'] is not None and chosen not in d['securityEligible']):raise RuntimeError('NPC captain substitution outside frontier')
                if chosen!=proposed:
                    self.surface.pending=dict(kind='captain-veto',captainId=c['id'],polity=p,turn=self.state['t'],actor=actor,proposedKey=proposed,substituteKey=chosen,source=review['source'],preferenceId=review['preferenceId'])
                self.captain_reviews.append(review)
            self.commit(actor,view,proposed,chosen)
    def snapshot(self,after=-1):
        p=None if self.failed else self.pending; c=self.surface.captains[self.polity]
        if p and p['advice'] is None:
            view=p['view']; previews=[]
            for k,o in zip(view['keys'],view['orders']):
                # Same native authority and legal set as commit, but do not retain the resulting state.
                trial=self.native.call('apply',state=self.state,actor=p['actor'],key=k,keys=view['keys'],scores=[float(x==k) for x in view['keys']],stateHash=view['stateHash'])
                if not trial['receipt'].get('invariants'):raise RuntimeError('Adviser preview failed native invariants')
                previews.append(dict(key=k,order=o,effects=immediate_effects(self.state,trial['state']),afterHash=trial['receipt']['after']))
            p['advice']=previews
        planning=p.get('planning') if p else None
        decision=None if not p else dict(actor=p['actor'],role=p['role'],objective=self.state['actors'][p['actor']]['objective'],proposed=p['proposed'],orders=p['advice'],adviceSource=planning['source'] if planning else 'scripted native institution',planning=planning,previewScope='immediate order only; no round tick or rival response')
        agenda=[dict(id=a['id'],role=a['role'],objective=a['objective'],acted=a['id'] in self.state['acted']) for a in self.state['actors'] if a['p']==self.polity]
        return dict(revision=len(self.records),frames=self.surface.frames[after+1:],round=self.state['t'],polity=self.polity,polityName=self.state['polities'][self.polity]['name'],captain=c,decision=decision,agenda=agenda,adviserMode=self.adviser_mode,rivalMode=self.adviser_mode,npcCaptainMode='individual-preference' if self.adviser else 'abstain',complete=self.state['t']>=self.turns,failed=self.failed,failure=self.failure)
    def command(self,body):
        if self.failed or self.closed: raise Rejected('Session unavailable')
        if type(body.get('revision')) is not int or body['revision']!=len(self.records): raise Rejected('Stale game revision; refresh')
        if self.pending is None: raise Rejected('No pending decision')
        p=self.pending; actor=p['actor']; view=p['view']; proposed=p['proposed']; action=body.get('action'); turn=self.state['t']; c=self.surface.captains[self.polity]
        if action not in ('delegate','replace','advance'): raise Rejected('Unknown command')
        chosen=body.get('key') if action=='replace' else proposed
        if action=='replace' and (not isinstance(chosen,str) or chosen==proposed or chosen not in view['keys'] or c['lastVetoTurn']==turn): raise Rejected('Replacement not authorized')
        before=len(self.records)
        try:
            if action=='replace':
                self.surface.pending=dict(kind='captain-veto',captainId=c['id'],polity=self.polity,turn=turn,actor=actor,proposedKey=proposed,substituteKey=chosen)
            self.commit(actor,view,proposed,chosen)
            self.advance_to_decision(skip_turn=turn if action=='advance' else None); self.checkpoint()
            return self.snapshot(before)
        except BaseException as exc:
            self.capture_failure(exc)
            self.checkpoint(); raise
    def verify(self):
        g=Native(); state=deepcopy(self.initial); captain_used=set(); npc_events=[]
        try:
            for r in self.records:
                if r['kind']=='action':
                    v=g.call('legal',state=state,actor=r['actor'])
                    if v['keys']!=r['keys']: raise RuntimeError('Replay legal set drift')
                    review=r.get('captainReview')
                    if review is not None:
                        p=state['actors'][r['actor']]['p']; turn=state['t']; binding=(p,turn)
                        if p==self.polity or binding in captain_used or review['polity']!=p or review['turn']!=turn or review['actor']!=r['actor'] or review['stateHash']!=v['stateHash'] or review['chosenKey']!=r['key'] or review['preferenceId']!=self.adviser.identity['npcProfiles'][str(p)]['biasId']:
                            raise RuntimeError('NPC captain replay binding drift')
                        if review['chosenKey']!=review['proposedKey']:
                            captain_used.add(binding);npc_events.append((p,turn,r['actor'],review['proposedKey'],review['chosenKey']))
                    result=g.call('apply',state=state,actor=r['actor'],key=r['key'],keys=r['keys'],scores=r['scores'],stateHash=v['stateHash'])
                    if result['receipt']!=r['receipt']: raise RuntimeError('Replay receipt drift')
                else:
                    result=g.call('tick',state=state)
                    if result['summary']!=r['summary']: raise RuntimeError('Replay tick drift')
                state=result['state']
                if state!=r['state']: raise RuntimeError('Replay state drift')
            if state!=self.state: raise RuntimeError('Final state drift')
            if npc_events!=[(v['polity'],v['turn'],v['actor'],v['proposedKey'],v['substituteKey']) for v in self.surface.vetoes if v['polity']!=self.polity]:raise RuntimeError('NPC veto journal drift')
            return len(self.records)
        finally:g.close()
    def checkpoint(self,verified=None):
        self.surface.finish()
        self.write('report.json',dict(schema='mcel.space-captain.play.v1',status='FAILED' if self.failed else 'CLOSED' if self.closed else 'PLAYING',seed=self.seed,playerPolity=self.polity,turn=self.state['t'],transitions=len(self.records),vetoes=len(self.surface.vetoes),replayVerifiedTransitions=verified,engine=self.adviser_mode,adviserDecisions=self.advice_count,modelCalls=self.model_calls,adviserIdentity=self.adviser.identity if self.adviser else None,rivalPolicies=self.adviser_mode,adviserDecisionsByPolity=self.advice_by_polity,modelCallsByPolity=self.calls_by_polity,npcCaptainMode='individual-preference' if self.adviser else 'abstain',npcCaptainReviews=len(self.captain_reviews),npcCaptainVetoes=sum(v['polity']!=self.polity for v in self.surface.vetoes),realTimeCaptainAI=False,productionAdmitted=False,omniscient=True,failure=self.failure,turnLimit=self.turns,telemetryErrors=self.telemetry_errors,lastTelemetryError=self.last_telemetry_error))
    def close(self):
        if self.closed:return
        self.closed=True
        try:self.checkpoint(self.verify())
        finally:
            try:
                if self.adviser:self.adviser.close()
            finally:self.native.close()

class Host:
    def __init__(self,session):
        self.session=session; self.lock=threading.Lock(); self.token=secrets.token_urlsafe(32)
        data=dict(schema='space-captain.observation.v1',map=session.map,worlds={'play':session.surface.frames[:1]},status='PLAYING',playerPolity=session.polity)
        markup,compile_report,plan=generate(data)
        session.write('compile.json',compile_report); session.write('workspace-plan.json',plan)
        js=PLAY_JS.read_text(encoding='utf-8'); assert '</script' not in js.lower()
        self.html=markup.replace('</body>',f'<script>window.__scPlayToken={safe_json(self.token)};\n{js}</script></body>',1).encode('utf-8')
        outer=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def send(self,status,value,kind='application/json'):
                body=value if isinstance(value,bytes) else json.dumps(value,allow_nan=False).encode('utf-8')
                self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(body)
            def local(self):return self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}'
            def authorized(self):return self.local() and self.headers.get('X-Space-Captain-Token')==outer.token
            def do_GET(self):
                if not self.local():return self.send(403,{'error':'Invalid host'})
                if self.path=='/':return self.send(200,outer.html,'text/html; charset=utf-8')
                if self.path=='/api/state' and self.authorized():
                    with outer.lock:return self.send(200,outer.session.snapshot())
                return self.send(404,{'error':'Unknown endpoint'})
            def do_POST(self):
                if not self.authorized() or self.headers.get('Origin')!=f'http://127.0.0.1:{self.server.server_port}':return self.send(403,{'error':'Invalid request origin or token'})
                if self.path!='/api/order':return self.send(404,{'error':'Unknown endpoint'})
                try:
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0<length<=8192 or self.headers.get('Content-Type')!='application/json':raise Rejected('Invalid request body')
                    body=json.loads(self.rfile.read(length));
                    if not isinstance(body,dict):raise Rejected('Invalid request body')
                    with outer.lock: result=outer.session.command(body)
                    self.send(200,result)
                except Rejected as e:self.send(409,{'error':str(e)})
                except (ValueError,TypeError) as e:
                    if outer.session.failed:self.send(500,{'error':str(e),'failure':outer.session.failure})
                    else:self.send(409,{'error':str(e)})
                except Exception as e:self.send(500,{'error':str(e),'failure':outer.session.failure})
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler);self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start();self.url=f'http://127.0.0.1:{self.server.server_port}/'
    def close(self):
        self.server.shutdown();self.server.server_close();self.thread.join();
        with self.lock:self.session.close()

def run_play(args):
    folder=REPORT_ROOT/f'run-{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{time.time_ns()%1000000000:09}'
    folder.mkdir(parents=True,exist_ok=False)
    mode=args.advisers or ('fast-3' if args.engine=='fast-3' else 'math')
    if args.play_test:
        from game_projects.space_captain.tools.mcel_space_captain_play_test import functional
        result=functional(folder/'functional',args.chromium,transport=args.play_test_transport)
        print('MCEL PLAY FUNCTIONAL',result['status'],folder/'functional'/'functional.json',flush=True)
        if result['status']=='PASS' and mode!='script':
            from game_projects.space_captain.tools.mcel_space_captain_play_test import functional_advisers
            result=functional_advisers(folder/'intelligent-functional',args.chromium,mode=mode,python=args.nanojev_python,reference=args.adviser_reference,timeout=args.adviser_timeout,transport=args.play_test_transport)
            print('MCEL INTELLIGENT PLAY FUNCTIONAL',result['status'],folder/'intelligent-functional'/'functional.json',flush=True)
        if result['status']!='PASS':return 1
    if not args.play:return 0
    session=Session(folder/'player',args.seed,args.polity,args.play_turns,adviser_mode=mode,adviser_python=args.nanojev_python,reference=args.adviser_reference,adviser_timeout=args.adviser_timeout)
    try:host=Host(session)
    except BaseException:session.close();raise
    print('MCEL SPACE CAPTAIN PLAY',host.url,flush=True);print('PLAY REPORT',session.folder/'report.json',flush=True);print('Ctrl+C to stop and verify replay.',flush=True)
    try:
        if args.open:webbrowser.open(host.url)
        while True:time.sleep(.5)
    except KeyboardInterrupt:pass
    finally:host.close()
    print('MCEL PLAY CLOSED',session.folder/'report.json',flush=True);return int(session.failed)
