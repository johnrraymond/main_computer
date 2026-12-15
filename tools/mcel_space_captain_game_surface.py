"""SC29J5A: live origins question surface on the existing generated MCEL workbench.
Manual calibration (hotseat or focal/passive control), not SC29I opponent admission.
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
import webbrowser
from main_computer.mcel_question_surface import QuestionSurface, POLICIES, canon

ROOT=Path(__file__).resolve().parents[1]
WAIT='wait:-1:-1::'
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
    def __init__(self,native,folder,seed,mode,polity,clocks,project,changed,write):
        self.native=native;self.folder=folder;self.seed=seed;self.mode=mode;self.focal=polity;self.limit=clocks;self.changed=changed;self.write=write
        self.records=[];self.frames=[];self.decisions=[];self.interactions=[];self.presentation_history=[];self.revision=0;self.arbiter=QuestionSurface();self.cursor=0;self.failed=False;self.finished=False;self.current=None;self.started=time.monotonic()
        self.initial=self.state=native.call('start',seed=seed,scenario='origins',originsVersion=2)
        require(self.state['origins']['phase']=='captains','Expected native origins start')
        self.h=native.call('captain-legal',state=self.state,polity=0)['stateHash'];self.map=project(self.state)
        self.capture('initial',{});self.prepare();self.checkpoint()

    @property
    def clock(self):return self.state['origins']['clock']

    def capture(self,kind,event):
        self.views=[self.native.call('captain-view',state=self.state,polity=p['id']) for p in self.state['polities']]
        self.frames.append(projection(self.state,self.views,self.frames[-1] if self.frames else None,event,kind,len(self.frames),self.changed))

    def commit(self,op,**args):
        event={}
        if op=='captain-command':event=dict(polity=args['polity'],action=args['action'],fromSystem=self.state['origins']['captains'][args['polity']]['systemId'])
        if op=='apply':
            v=self.native.call('legal',state=self.state,actor=args['actor']);require(v['keys']==args['keys'],'Native legal list changed')
            event=dict(actor=args['actor'],polity=self.state['actors'][args['actor']]['p'],key=args['key'],order=v['orders'][v['keys'].index(args['key'])])
        result=self.native.call(op,state=self.state,stateHash=self.h,**args);receipt=result['receipt']
        if receipt['before']!=self.h or receipt['after']!=result['stateHash']:raise RuntimeError('Native receipt mismatch')
        self.records.append(dict(op=op,args=args,receipt=receipt));self.state=result['state'];self.h=result['stateHash'];event['receipt']=receipt
        self.capture('action' if op=='apply' else op,event)

    def slot(self):
        phase=self.state['origins']['phase']
        if phase=='captains':
            if self.cursor>=len(self.views):return None
            p=self.cursor;v=self.views[p];actions=[dict(kind=a['kind'],value=a,order=a) for a in v['legal']]
            return dict(polity=p,role='captain',actor=None,actions=actions,view=v)
        if phase=='institutions':
            if len(self.state['acted'])==len(self.state['actors']):return None
            actor=(self.state['t']+len(self.state['acted']))%len(self.state['actors']);a=self.state['actors'][actor];v=self.native.call('legal',state=self.state,actor=actor)
            require(len(v['keys'])==len(v['orders']) and WAIT in v['keys'],'Native institutional contract differs')
            actions=[dict(kind=k.split(':',1)[0],value=k,order=o) for k,o in zip(v['keys'],v['orders'])]
            return dict(polity=a['p'],role=a['role'],actor=actor,actions=actions,view=self.views[a['p']],keys=v['keys'],objective=a.get('objective'))
        raise RuntimeError('Unknown origins phase: '+str(phase))

    def perform(self,slot,value,authority):
        if value is not None:require(any(a['value']==value for a in slot['actions']),'Action is not offered')
        self.decisions.append(dict(frame=len(self.frames)-1,clock=self.clock,polity=slot['polity'],actor=slot['actor'],role=slot['role'],authority=authority,action=value,legal=[a['value'] for a in slot['actions']],stateHash=self.h))
        if slot['role']=='captain':
            if value is not None:self.commit('captain-command',polity=slot['polity'],action=value)
            self.cursor+=1
        else:self.commit('apply',actor=slot['actor'],key=value if value is not None else WAIT,keys=slot['keys'])

    def prepare(self):
        """Skip only passive/empty slots. Stop at every actionable human slot or clock boundary."""
        self.current=None
        while not self.finished:
            if self.state['origins']['phase']=='captains' and self.cursor==0 and self.clock>=self.limit:
                self.finished=True;break
            s=self.slot()
            if s is None:break # explicit clock/round advance; no invisible automatic time passage
            controlled=self.mode=='hotseat' or s['polity']==self.focal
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
        record['observedProblems']=[]
        for v in self.views:
            p=v['polity']['id']; c=v['captain']
            if self.mode!='hotseat' and p!=self.focal:continue
            if not c.get('activity') and not v['legal']:
                record['observedProblems'].append(dict(polity=p,question='What prevents this captain from acting?',status='no-native-captain-action',fuel=c.get('fuel')))
        if self.state['origins']['phase']=='institutions':
            record['pendingRoles']=[dict(actor=a,polity=self.state['actors'][a]['p'],role=self.state['actors'][a]['role']) for a in [(self.state['t']+i)%len(self.state['actors']) for i in range(len(self.state['acted']),len(self.state['actors']))] if self.mode=='hotseat' or self.state['actors'][a]['p']==self.focal]
        self.presentation=record;self.presentation_history.append(record)

    def checkpoint(self):
        for name,data in [('initial.json',self.initial),('final.json',self.state),('journal.json',self.records),('decisions.json',self.decisions),('presentation.json',self.presentation_history),('interactions.json',self.interactions)]:self.write(self.folder/name,data)
        self.write(self.folder/'report.json',dict(schema='sc29j5.game-surface.v1',status='FAILED' if self.failed else 'PLAY_COMPLETE' if self.finished else 'PLAYING',seed=self.seed,mode=self.mode,playerPolity=self.focal,clock=self.clock,revision=self.revision,transitions=len(self.records),decisions=len(self.decisions),presentationCheckpoints=len(self.presentation_history),interactions=len(self.interactions),productionAdmitted=False,earlyIntelligenceQualified=False,humanUsabilityQualified=False,learnedPriority=False,initialDigest=sha(self.initial),finalDigest=sha(self.state)))

    def snapshot(self):return dict(revision=self.revision,frames=self.frames,presentation=self.presentation,history=self.presentation_history,mode=self.mode)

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
        self.revision+=1;self.prepare();self.checkpoint();return self.snapshot()

    def telemetry(self,body):
        require(type(body.get('revision')) is int and 0<=body['revision']<=self.revision,'Invalid telemetry revision')
        require(body.get('event') in ('workspace','policy','dwell','pacing','question','map-target','seek','live'),'Unknown interaction')
        val=body.get('value');require(isinstance(val,(str,int,bool)) and len(str(val))<=200,'Invalid interaction value')
        self.interactions.append(dict(revision=body['revision'],event=body['event'],value=val,elapsedMs=round((time.monotonic()-self.started)*1000)))
        self.write(self.folder/'interactions.json',self.interactions)
        return {'ok':True}

    def verify(self):
        state=self.initial;h=self.native.call('captain-legal',state=state,polity=0)['stateHash']
        for rec in self.records:
            if rec['receipt']['before']!=h:raise RuntimeError('Replay hash drift')
            r=self.native.call(rec['op'],state=state,stateHash=h,**rec['args'])
            if r['receipt']!=rec['receipt'] or r['stateHash']!=rec['receipt']['after']:raise RuntimeError('Replay receipt drift')
            state,h=r['state'],r['stateHash']
        if state!=self.state or h!=self.h:raise RuntimeError('Replay final state drift')
        return len(self.records)


class Host:
    """Local experimental session transport. Existing MCEL compile and map own presentation."""
    def __init__(self,session,generate,safe_json):
        self.session=session;self.lock=RLock();self.token=secrets.token_urlsafe(32)
        data=dict(schema='space-captain.observation.v1',origins=True,map=session.map,worlds={'origins':session.frames[:1]},status='PLAYING',sourceMode='manual calibration · '+session.mode,activeTechniques=[],replayVerified=0,earlyIntelligenceQualified=False)
        markup,compile_report,plan=generate(data)
        session.write(session.folder/'compile.json',compile_report);session.write(session.folder/'workspace-plan.json',plan)
        js=(ROOT/'main_computer/web/applications/scripts/mcel-space-captain-question-surface.js').read_text(encoding='utf-8')
        if '</script' in js.lower() or '</body>' not in markup:raise RuntimeError('MCEL host injection contract differs')
        self.html=markup.replace('</body>',f'<script>window.__scQuestionToken={safe_json(self.token)};\n{js}</script></body>',1).encode('utf-8')
        outer=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def send(self,status,value,kind='application/json'):
                body=value if isinstance(value,bytes) else json.dumps(value,allow_nan=False).encode('utf-8')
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
                if self.path not in ('/api/order','/api/interaction'):return self.send(404,{'error':'Unknown endpoint'})
                try:
                    n=int(self.headers.get('Content-Length','0'))
                    require(0<n<=8192 and self.headers.get('Content-Type')=='application/json','Invalid request body')
                    try:body=json.loads(self.rfile.read(n))
                    except (ValueError,UnicodeError):raise Rejected('Invalid JSON body')
                    require(isinstance(body,dict),'Expected JSON object')
                    with outer.lock:
                        if self.path=='/api/order':
                            f0=len(outer.session.frames);p0=len(outer.session.presentation_history)
                            result=outer.session.command(body);result['frames']=result['frames'][f0:];result['history']=result['history'][p0:];result['append']=True
                        else:result=outer.session.telemetry(body)
                    self.send(200,result)
                except Rejected as exc:self.send(409,{'error':str(exc)})
                except Exception as exc:
                    with outer.lock:
                        outer.session.failed=True
                        try:outer.session.checkpoint()
                        except Exception:pass
                    self.send(500,{'error':f'{type(exc).__name__}: {exc}'})
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        self.url=f'http://127.0.0.1:{self.server.server_port}/'


def browser_acceptance(host,folder,chromium=None):
    """Real generated MCEL + native acceptance on the user's installation."""
    from threading import Thread
    from playwright.sync_api import sync_playwright
    import shutil
    thread=Thread(target=host.server.serve_forever,daemon=True);thread.start(); checks={};errors=[]
    try:
        with sync_playwright() as p:
            exe=chromium or shutil.which('chromium');browser=p.chromium.launch(**({'executable_path':str(exe)} if exe else {}))
            try:
                page=browser.new_page(viewport={'width':1600,'height':1000});page.set_default_timeout(20000);page.on('pageerror',lambda e:errors.append(str(e)))
                page.goto(host.url);page.evaluate('window.__scQuestionReady');page.locator('[data-sc-question-action]').first.wait_for()
                checks['generatedMCEL']=page.locator('[data-mcel-region]').count()>=4
                checks['nativeMap']=page.locator('[data-system]').count()==len(host.session.state['systems'])
                checks['questionNavigation']=page.locator('[data-sc-question-nav] button').count()>1
                page.get_by_text('Calibration controls',exact=True).click();page.get_by_label('Presentation policy').select_option('agency')
                page.get_by_role('button',name='All questions',exact=True).click()
                page.get_by_role('button',name='Commit refuel',exact=True).click();page.locator('[data-sc-revision="1"]').wait_for()
                checks['nativeCommit']=len(host.session.records)>=1
                checks['receiptBound']=host.session.records[0]['receipt']['before']!=host.session.records[0]['receipt']['after']
                page.get_by_role('button',name='Previous',exact=True).click()
                checks['historicalReadOnly']=page.locator('[data-sc-question-action]:enabled').count()==0 and page.get_by_role('button',name='Pass decision',exact=True).is_disabled()
                page.get_by_role('button',name='Return to live',exact=True).click();page.locator('[data-sc-revision="1"]').wait_for()
                checks['returnLive']=page.get_by_role('button',name='Pass decision',exact=True).is_enabled()
                page.get_by_role('button',name='Pass decision',exact=True).click();page.locator('[data-sc-revision="2"]').wait_for()
                checks['passWorks']=host.session.revision==2
                for w,h in [(1600,1000),(1024,768),(430,932)]:
                    page.set_viewport_size({'width':w,'height':h});page.screenshot(path=str(folder/f'question-surface-{w}.png'),full_page=True)
                    checks[f'{w}.noOverflow']=page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
                page.close()
            finally:browser.close()
    finally:host.server.shutdown();thread.join();host.server.server_close()
    return dict(status='PASS' if all(checks.values()) and not errors else 'FAIL',checks=checks,pageErrors=errors)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--seed',type=int,default=62028417);p.add_argument('--clocks',type=int,default=64);p.add_argument('--mode',choices=('hotseat','focal-control'),default='hotseat');p.add_argument('--polity',type=int,choices=(0,1,2),default=0);p.add_argument('--open',action='store_true');p.add_argument('--browser-test',action='store_true');p.add_argument('--chromium',type=Path);args=p.parse_args(argv)
    if args.clocks<1:p.error('--clocks must be positive')
    if args.browser_test and args.mode!='hotseat':p.error('Browser acceptance requires hotseat')
    from main_computer.mcel_space_captain_play import Native, load_surface, atomic_json
    from main_computer.mcel_space_captain_host import generate, safe_json
    folder=ROOT/'runtime/reports/space-captain/SC29J5-game-surface'/datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S-%fZ');folder.mkdir(parents=True)
    print('SC29J5 REPORT',folder/'report.json',flush=True)
    native=Native();session=None;host=None;verified=0;failure=None;browser=None
    try:
        surface=load_surface();session=Session(native,folder,args.seed,args.mode,args.polity,args.clocks,surface.project,surface.changed,atomic_json)
        host=Host(session,generate,safe_json);print('SC29J5 GAME',host.url,'·',args.mode,flush=True)
        if args.browser_test:
            browser=browser_acceptance(host,folder,args.chromium);atomic_json(folder/'browser-acceptance.json',browser)
        else:
            if args.open:webbrowser.open(host.url)
            print('Ctrl+C to close and verify the native journal.',flush=True)
            try:host.server.serve_forever(poll_interval=.25)
            except KeyboardInterrupt:pass
            finally:host.server.server_close()
        verified=session.verify()
        if session.failed:raise RuntimeError('Session previously failed; inspect retained journal')
    except Exception as exc:
        failure=f'{type(exc).__name__}: {exc}';print('SC29J5 ERROR',failure,flush=True)
    finally:
        if host:host.server.server_close()
        native.close()
        report_path=folder/'report.json';report=json.loads(report_path.read_text(encoding='utf-8')) if report_path.exists() else dict(schema='sc29j5.game-surface.v1',productionAdmitted=False,earlyIntelligenceQualified=False,humanUsabilityQualified=False)
        report['sourceSHA256']={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in ('nanojev/tools/sc29a_origins.js','nanojev/tools/sc27j_resident_game.js','nanojev/tools/sc29i_economy.js','tools/mcel_space_captain_origins_intelligence.py','main_computer/mcel_space_captain_host.py','main_computer/mcel_question_surface.py','tools/mcel_space_captain_game_surface.py') if (ROOT/name).is_file()}
        report.update(status='BLOCKED' if failure else 'BROWSER_ACCEPTANCE_FAILED' if browser and browser['status']!='PASS' else 'NATIVE_PLAY_REPLAY_VERIFIED',nativeReplayVerified=verified,browser=browser,error=failure)
        atomic_json(report_path,report);print('SC29J5',report['status'],report_path,flush=True)
    return int(bool(failure or (browser and browser['status']!='PASS')))

if __name__=='__main__':raise SystemExit(main())
