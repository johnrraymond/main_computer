"""SC28G: resident adapter to SC27J mathematics and the SC27M Fast-3 selector.
JSON lines on stdout; diagnostics on stderr. No independent game authority.
"""
from __future__ import annotations
import contextlib
import json
import math
import sys
import threading
import time
import traceback
from pathlib import Path
from types import SimpleNamespace


class Adviser:
    def __init__(self, config):
        from tools import nanojev_sc27m_matched_games as M
        self.M, self.J = M, M.J
        self.mode = config['mode']; self.polity = config['polity']; self.turns = config['turns']
        self.seed = config['seed']; self.root = Path(config['folder']); self.root.mkdir(parents=True)
        self.spec = self.J.G.spec_for(self.seed, self.turns, 4)
        self.initial = config['initial']
        self.caps = {p['id']:[n['id'] for n in self.initial['systems'] if n['owner']==p['id'] and n['kind']=='capital'] for p in self.initial['polities']}
        if not all(self.caps.values()): raise ValueError('No initial capitals')
        from tools import sc28h_captain_preferences as C
        self.C=C
        self.people={p:C.S.individual(self.seed, 100+p) for p in self.caps if p!=self.polity}
        self.captain_used=set()
        # Only the diagnostic probe supplies already committed veto bindings.
        for p,turn in config.get('probeCaptainUsed',[]):
            if p not in self.people or type(turn) is not int or not 0<=turn<self.turns:
                raise ValueError('Invalid probe captain veto binding')
            self.captain_used.add((p,turn))
        self.reader = self.sampler = self.row = self.targets = None
        self.identity = dict(mode=self.mode, planner='SC27J / SC20 relative', width=4, polity=self.polity,
                             mathematicalSources=self.J.X.P.source_hashes() | self.J.X.source_hashes(),
                             nativeLaw=M.S.B.S.law_hashes(), capitalIDs=self.caps, npcProfiles=self.people,
                             scope='all civilizations; experimental outside SC27M polity-0 qualification')
        if self.mode == 'fast-3':
            ref = Path(config['reference']).resolve() if config.get('reference') else M.K.latest_reference().resolve()
            reference, _, _, self.row, donor = M.K.load_evidence(ref)
            if self.seed == reference['plan']['seed']: raise ValueError('Calibration seed reuse')
            self.targets = reference['plan']['targetsPP']
            args = SimpleNamespace(device='cuda', threads=4)
            self.reader = M.N.load(args,reference,donor,'fp32')
            profile, spec, width = M.configurations('fp16')[-1]
            self.sampler = M.N.Sampler(self.reader,self.root,spec.precision,profile.scales,threading.Lock(),profile,width,spec)
            self.identity.update(reference=str(ref),referenceSHA256=M.S.C.sha(ref),model=self.reader.identity,
                                 profile=M.N.asdict(profile),executor=M.N.asdict(spec),batchWidth=width,pairLimit=4)
        self.g = self.J.Resident()
        try:
            if self.g.call('start',seed=self.seed,scenario='directed') != self.initial: raise ValueError('Initial state drift')
        except BaseException:
            self.g.close(); raise
        self.serial=0
        (self.root/'identity.json').write_text(json.dumps(self.identity,indent=2,allow_nan=False)+'\n',encoding='utf-8')

    def advise(self, state, actor, expected):
        polity=state['actors'][actor]['p']; caps=self.caps[polity]
        self.stage='legal'; start=time.perf_counter();view=self.g.call('legal',state=state,actor=actor)
        if view['keys'] != expected['keys'] or view['stateHash'] != expected['stateHash']: raise ValueError('Live legal state drift')
        self.stage='mathematical-plan'; keys=view['keys'];d=self.J.plan(self.g,state,actor,caps,self.spec,view)
        planning=time.perf_counter()-start;scores=[float(v) for v in d['scores']];inc=max(range(len(keys)),key=scores.__getitem__);win=inc
        calls=0;reasoning=0.;phase=self.M.S.PHASES[min(2,3*state['t']//self.turns)]
        if self.sampler is not None and len(d['eligibleFinalists'])>1:
            self.stage='neural-selection'; start=time.perf_counter();before=self.reader.calls; sampled=self.sampler.calls
            obs=self.g.call('view',state=state,actor=actor)
            win=self.M.select(dict(d,sc25View=view,sc25Observation=obs),inc,phase,state['t'],self.sampler,self.row,4,'combined',self.targets)
            calls=self.reader.calls-before;reasoning=time.perf_counter()-start
            if calls!=self.sampler.calls-sampled:raise ValueError('Fast-3 accounting drift')
            self.reader.assert_frozen()
        self.stage='authority-validation'; eligible=d['eligibleFinalists'];safe=d.get('securityEligible')
        if win not in eligible or (safe is not None and win not in safe) or len(scores)!=len(keys) or not all(math.isfinite(v) for v in scores):raise ValueError('Planner authority drift')
        self.stage='forecast-projection'; ranked=sorted(eligible,key=lambda i:(-scores[i],i));by={f['index']:f for f in d.get('finalists',[])}
        metrics=('territory','population','food','energy','capacity','fleet','capitalHeld','capitalFood','capitalEnergy','capitalPopulation','capitalFleet','minCapitalHeld','minTerritory')
        def item(i):
            paths=[]
            for h in by.get(i,{}).get('paths',[]):
                trace=h.get('trace',[]);rows=[{k:float(t[k]) for k in metrics if k in t and type(t[k]) in (int,float) and math.isfinite(t[k])} for t in trace]
                paths.append(dict(hypothesis=h['responseHypothesis'],checkpoints=rows))
            return dict(key=keys[i],mathScore=scores[i],mathRank=ranked.index(i)+1,forecast=paths)
        result=dict(stateHash=view['stateHash'],keys=keys,proposed=keys[win],mathWinner=keys[inc],scores=scores,
                    eligible=[keys[i] for i in ranked],securityEligible=None if safe is None else [keys[i] for i in safe],
                    candidates=[item(i) for i in ranked],phase=phase,modelCalls=calls,planningSeconds=planning,reasoningSeconds=reasoning,
                    source='SC27M Fast-3 + mathematics' if self.mode=='fast-3' else 'SC27J mathematical planner',neuralOverride=win!=inc)
        # Independent captain review uses the same observation-based forecast,
        # not the omniscient state, and cannot cross the security frontier.
        if polity in self.people and (polity,state['t']) not in self.captain_used:
            self.stage='captain-preference'; review=self.C.review(d,caps,self.people[polity],win)
            review.update(polity=polity,turn=state['t'],actor=actor,stateHash=view['stateHash'],proposedKey=keys[win],chosenKey=keys[review['chosenIndex']])
            result['captainReview']=review
            if review['chosenKey']!=review['proposedKey']: self.captain_used.add((polity,state['t']))
        self.stage='advice-journal'; self.serial+=1
        with (self.root/'advice.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(dict(serial=self.serial,actor=actor,polity=polity,turn=state['t'],**result),allow_nan=False,separators=(',',':'))+'\n')
        return result

    def close(self):
        self.g.close()


def main():
    adviser=None;protocol=sys.stdout
    try:
        for line in sys.stdin:
            r={}
            try:
                r=json.loads(line);op=r['op']
                with contextlib.redirect_stdout(sys.stderr):
                    if op=='start':
                        if adviser is not None:raise ValueError('Already initialized')
                        adviser=Adviser(r['config']);result=adviser.identity
                    elif op=='advise' and adviser is not None:result=adviser.advise(r['state'],r['actor'],r['expected'])
                    else:raise ValueError('Unsupported adviser request')
                response=dict(ok=True,result=result)
            except Exception as e:
                detail=dict(error=f'{type(e).__name__}: {e}',stage=getattr(adviser,'stage','startup'),actor=r.get('actor'),turn=r.get('state',{}).get('t'),traceback=traceback.format_exc())
                print('MCEL ADVISER FAILED',json.dumps(detail,ensure_ascii=True),file=sys.stderr,flush=True)
                if adviser is not None:
                    try:
                        (adviser.root/'failure.json').write_text(json.dumps(detail,indent=2)+'\n',encoding='utf-8')
                    except OSError as journal_error:print('MCEL ADVISER FAILURE JOURNAL',journal_error,file=sys.stderr,flush=True)
                response=dict(ok=False,error=f"{detail['stage']}: {detail['error']}")
            print(json.dumps(response,allow_nan=False,separators=(',',':')),file=protocol,flush=True)
    finally:
        if adviser is not None:adviser.close()

if __name__=='__main__':main()
