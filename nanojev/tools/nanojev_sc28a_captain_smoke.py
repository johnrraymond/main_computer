"""SC28A: captain authority stub + live/read-only Astrometric smoke HUD."""
from __future__ import annotations
import argparse, json, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tools import nanojev_sc27m_matched_games as M
from tools.sc28a_captain_surface import Surface, Fixture, Abstain, project
J,N,K,H,S,A=M.J,M.N,M.K,M.H,M.S,M.A
ROOT=M.ROOT.parent/'SC28A-captain-surface'
TEMPLATE=Path(__file__).with_name('sc28a_smoke_hud.html')


def payload(data):
    return json.dumps(data,allow_nan=False,separators=(',',':')).replace('<','\\u003c')


def render(data):
    return TEMPLATE.read_text(encoding='utf-8').replace('/*SC28_DATA*/null',payload(data),1)


class HUD:
    def __init__(self,enabled):
        self.lock=threading.Lock();self.data=dict(schema='sc28a.hud.v1',status='RUNNING',map=None,worlds={});self.server=None;self.thread=None
        if enabled:
            outer=self
            class Handler(BaseHTTPRequestHandler):
                def do_GET(self):
                    if self.headers.get('Host')!=f'127.0.0.1:{self.server.server_port}':self.send_error(403);return
                    if self.path=='/':body=render(None).encode();kind='text/html; charset=utf-8'
                    elif self.path=='/state':
                        with outer.lock:body=payload(outer.data).encode()
                        kind='application/json'
                    else:self.send_error(404);return
                    self.send_response(200);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(body)
                def log_message(self,*args):pass
            self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler);self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
            url=f'http://127.0.0.1:{self.server.server_port}/';print('SC28A HUD',url,flush=True)
            try:webbrowser.open(url)
            except Exception:pass
    def frame(self,name,frame):
        with self.lock:self.data['worlds'].setdefault(name,[]).append(frame)
    def close(self):
        if self.server:self.server.shutdown();self.server.server_close();self.thread.join()


def run(args,root):
    root.mkdir(parents=True,exist_ok=False);path=root/'report.json';hud=HUD(args.hud)
    report=dict(schema='nanojev.sc28a.captain-smoke.v1',status='RUNNING',productionAdmitted=False,seed=args.seed,scenario=args.scenario,turns=args.turns,engine=args.engine,worlds=[],trainingSteps=0,calibrationCalls=0,realTimeCaptainAI=False,sourceHashes={p.name:S.C.sha(p) for p in [Path(__file__),Path(J.__file__),Path(M.__file__),Path(__file__).with_name('sc28a_captain_surface.py'),Path(__file__).with_name('sc28a_astrometric_adapter.js'),TEMPLATE]})
    H.save(path,report);print('SC28A REPORT',path,flush=True)
    try:
        g=J.Resident()
        try:initial=g.call('start',seed=args.seed,scenario=args.scenario)
        finally:g.close()
        H.save(root/'initial.json',initial);map_data=project(initial);H.save(root/'astrometric.json',map_data)
        with hud.lock:hud.data['map']=map_data
        report.update(nativeLaw=S.B.S.law_hashes(),mathematicalSources=J.X.P.source_hashes()|J.X.source_hashes(),astrometricStatus=map_data['coordinateStatus'],astrometricSources={name:S.C.sha(Path(__file__).resolve().parents[2]/'game_projects'/'webgl-demo'/'web'/'scripts'/name) for name in ('space-universe-runtime.js','space-astrometrics-runtime.js')})
        reader=row=targets=None;lock=threading.Lock();profile=spec=width=None
        if args.engine=='fast-3':
            ref=(args.reference or K.latest_reference()).resolve();reference,_,_,row,donor=K.load_evidence(ref);A.need(args.seed!=reference['plan']['seed'],'SC28A_CALIBRATION_SEED_REUSE')
            report.update(reference=str(ref),referenceSHA256=S.C.sha(ref));targets=reference['plan']['targetsPP'];reader=N.load(args,reference,donor,'fp32');profile,spec,width=M.configurations('fp16')[2]
        results=[]
        for name,employ,provider in [('control',False,Abstain()),('captain-fixture',True,Fixture())]:
            folder=root/name;surface=Surface(folder,map_data,provider=provider,employ=employ,publish=lambda f,n=name:hud.frame(n,f));before=reader.calls if reader else 0
            print('SC28A WORLD',name,args.engine,flush=True)
            options={} if reader is None else dict(profile=(spec.precision,profile.mode,profile.scales),sampler_factory=lambda *a:N.Sampler(*a,profile,width,spec),selector=M.select)
            result=J.run_world(folder,'fast-3' if reader else 'script',args,initial,reader,lock,row,targets,surface=surface,**options)
            if reader:A.need(reader.calls-before==result[0]['modelCalls'],'SC28A_MODEL_ACCOUNTING');reader.assert_frozen()
            A.need(len(surface.frames)==len(result[1])+1,'SC28A_SURFACE_COVERAGE')
            A.need(all(f['state']==s for f,s in zip(surface.frames[1:],result[2])),'SC28A_SURFACE_STATE_DRIFT')
            A.need(result[0]['captainSurface']['vetoes']>0 if employ else not surface.vetoes,'SC28A_VETO_COVERAGE')
            report['worlds'].append(dict(arm=name,**result[0]));results.append(result);H.save(path,report)
        c=J.compare_worlds(*results,initial);H.save(root/'comparison.json',c);report['comparison']={k:v for k,v in c.items() if k!='rows'}
        report['status']='SMOKE_COMPLETE' if not reader or all(r[0]['modelCalls']>0 for r in results) else 'INCOMPLETE_NO_NEURAL_COVERAGE'
    except KeyboardInterrupt:report['status']='INTERRUPTED'
    except Exception as ex:report.update(status='BLOCKED',error=f'{type(ex).__name__}: {ex}')
    finally:
        with hud.lock:
            hud.data['status']=report['status'];hud.data['report']=report
            if args.hud:(root/'hud.html').write_text(render(hud.data),encoding='utf-8')
        hud.close();H.save(path,report)
    print('SC28A RESULT',report['status'],path,report.get('error',''),flush=True)
    if args.hud:
        print('SC28A REPLAY HUD',root/'hud.html',flush=True)
        try:webbrowser.open((root/'hud.html').resolve().as_uri())
        except Exception:pass
    return int(report['status']!='SMOKE_COMPLETE')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',action='store_true');p.add_argument('--hud',action='store_true');p.add_argument('--engine',choices=('script','fast-3'),default='script');p.add_argument('--reference',type=Path);p.add_argument('--seed',type=int,default=62028417);p.add_argument('--turns',type=int,default=3);p.add_argument('--scenario',choices=J.G.SCENARIOS,default='directed');p.add_argument('--pairs',type=int,default=4);p.add_argument('--threads',type=int,default=4);p.add_argument('--device',choices=('cuda',),default='cuda');a=p.parse_args(argv)
    if not 1<=a.turns<=30 or not 1<=a.pairs<=4 or a.threads<1:p.error('invalid bounds')
    if not a.run:print(json.dumps(dict(engine=a.engine,seed=a.seed,turns=a.turns,arms=['control','captain-fixture'],hud=a.hud),indent=2));return 0
    return run(a,ROOT/f'run-{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{time.time_ns()%1000000000:09}')

if __name__=='__main__':raise SystemExit(main())
