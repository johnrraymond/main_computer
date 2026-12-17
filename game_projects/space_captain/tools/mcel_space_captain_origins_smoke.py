"""SC29A native movement acceptance. No early-game intelligence admission."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from game_projects.space_captain.mcel_space_captain_play import Native, atomic_json
from nanojev.tools.sc29a_taguchi import design

ROOT=Path(__file__).resolve().parents[3]

def digest(s):
    # JS owns stateHash; Python uses structural equality for replay.
    return hashlib.sha256(json.dumps(s,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

class World:
    def __init__(self, seed, legacy=False, *, shuttle_polity=None):
        self.native=Native();self.records=[]
        try:self.initial=self.native.call('start',seed=seed,scenario='origins',originsVersion=1 if legacy else 2, **({} if shuttle_polity is None else {"shuttlePolity":shuttle_polity}));self.state=self.initial;self.hash=self.native.call('captain-legal',state=self.state,polity=0)['stateHash']
        except BaseException:self.native.close();raise
    def view(self,p):return self.native.call('captain-view',state=self.state,polity=p)
    def commit(self,op,**kw):
        r=self.native.call(op,state=self.state,stateHash=self.hash,**kw)
        assert r['receipt']['before']==self.hash and r['receipt']['after']==r['stateHash']
        self.records.append(dict(op=op,args=kw,receipt=r['receipt']))
        self.state=r['state'];self.hash=r['stateHash'];return r
    def clock(self):
        self.commit('origins-clock')
        if any(c.get("ship", {}).get("hull") == 0 for c in self.state["origins"]["captains"]):return
        if self.state['origins']['phase']=='institutions':
            # Mechanics-only control, explicitly NOT qualified early-game advice.
            for _ in range(18):
                actor=(self.state['t']+len(self.state['acted']))%18
                v=self.native.call('legal',state=self.state,actor=actor)
                self.commit('apply',actor=actor,key=v['keys'][0],keys=v['keys'])
            self.commit('tick')
    def replay(self):
        s=self.initial;h=self.native.call('captain-legal',state=s,polity=0)['stateHash']
        for x in self.records:
            r=self.native.call(x['op'],state=s,stateHash=h,**x['args'])
            assert r['receipt']==x['receipt'];s=r['state'];h=r['stateHash']
        assert s==self.state and h==self.hash
        return len(self.records)
    def close(self):self.native.close()

def fixture(view):
    # Choose one unknown local signal, survey it, then stop. No scoring claims.
    if any(n['level']=='surveyed' and n.get('owner')==-1 for n in view['systems']):return None
    levels={n['id']:n['level'] for n in view['systems']}
    return next((a for a in view['legal'] if a['kind']=='survey'),None) or next((a for a in view['legal'] if a['kind']=='travel' and levels.get(a['target'],'unknown') in ('signal','unknown')),None)

def manual(view):
    print(f"Clock {view['clock']} · {view['polity']['name']} · system {view['captain']['systemId']} · fuel {view['captain']['fuel']} · {view['captain']['activity'] or 'idle'}")
    for i,a in enumerate(view['legal'],1):print(i,a)
    choice=input('Number to order; Enter to advance time; q to finish: ').strip()
    if choice.lower()=='q':raise EOFError
    if choice:
        if not choice.isdigit() or not 1<=int(choice)<=len(view['legal']):raise ValueError('Invalid selection')
        return view['legal'][int(choice)-1]
    return None

def run(folder,seed,clocks,play=False,polity=0,legacy=False):
    folder.mkdir(parents=True,exist_ok=False);atomic_json(folder/'taguchi-design.json',design());w=World(seed,legacy=legacy)
    atomic_json(folder/'initial.json',w.initial)
    status='FAILED';error=None
    try:
        for _ in range(clocks):
            if play:
                try:a=manual(w.view(polity))
                except EOFError:break
                if a:w.commit('captain-command',polity=polity,action=a)
            for p in range(3):
                if play and p==polity:continue
                a=fixture(w.view(p))
                if a:w.commit('captain-command',polity=p,action=a)
            w.clock()
            print('SC29A CLOCK',w.state['origins']['clock'],'round',w.state['t'],flush=True)
        views=[w.view(p) for p in range(3)];surveyed=[sum(n['level']=='surveyed' and n.get('owner')==-1 for n in v['systems']) for v in views]
        if not play:assert all(n>=1 for n in surveyed),'FIXTURE_SURVEY_NOT_COMPLETED'
        verified=w.replay();status='MECHANICS_PASS' if not play else 'PLAY_REPLAY_VERIFIED'
        report=dict(schema='sc29a.origins.smoke.v1',status=status,mode='manual' if play else 'mechanics-fixture',seed=seed,clock=w.state['origins']['clock'],round=w.state['t'],surveyedUnclaimed=surveyed,transitions=len(w.records),replayVerified=verified,initialDigest=digest(w.initial),finalDigest=digest(w.state),neuralCalls=0,earlyIntelligenceQualified=False,productionAdmitted=False)
        atomic_json(folder/'observations.json',views);return report
    except BaseException as e:
        error=f'{type(e).__name__}: {e}';raise
    finally:
        try:
            atomic_json(folder/'journal.json',w.records);atomic_json(folder/'final.json',w.state)
            atomic_json(folder/'report.json',report if status!='FAILED' else dict(status=status,error=error,transitions=len(w.records),productionAdmitted=False))
        finally:w.close()

def main():
    import sys
    if '--selftest' in sys.argv[1:]:
        from game_projects.space_captain.tools.mcel_space_captain_inference_selftest import main as inference_selftest
        args=list(sys.argv[1:]);args.remove('--selftest')
        raise SystemExit(inference_selftest(args))
    p=argparse.ArgumentParser(epilog='Use --selftest [--seeds SEED SEED ...] [--clocks N] for headless inference integrity smoke.');g=p.add_mutually_exclusive_group(required=True);g.add_argument('--run',action='store_true');g.add_argument('--play',action='store_true');g.add_argument('--design',action='store_true');p.add_argument('--seed',type=int,default=62028417);p.add_argument('--clocks',type=int,default=8);p.add_argument('--polity',type=int,choices=range(3),default=0);args=p.parse_args()
    if args.clocks<1:p.error('--clocks must be positive')
    folder=ROOT/'runtime/reports/space-captain/SC29A-origins'/datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S-%fZ')
    if args.design:folder.mkdir(parents=True);atomic_json(folder/'taguchi-design.json',design());print('SC29A DESIGN',folder/'taguchi-design.json');return
    print('SC29A REPORT',folder/'report.json',flush=True);print(json.dumps(run(folder,args.seed,args.clocks,args.play,args.polity),indent=2))
if __name__=='__main__':main()
