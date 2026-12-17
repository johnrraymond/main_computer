"""SC29J4: replay semantic question competition, pacing and repository reconciliation.
Read-only experiment: no change to native law, decision authority or MCEL surface.
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
from game_projects.space_captain.tools import mcel_space_captain_semantic_mine as M

ROOT = Path(__file__).resolve().parents[3]
WAIT = M.WAIT
POLICIES = ('stable', 'novelty', 'agency', 'persistence', 'observed-change', 'forecast-survival', 'rank-fusion')
# These are experimental controls, not learned preferences or production rules.
DWELLS = (0, 1, 2)
FORECAST_METRICS = ('survival', 'food', 'energy', 'fleet', 'capacity', 'security')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def key(q):
    return (q['role'], q.get('actor'), q['kind'])


def sorted_alternatives(q):
    return sorted({M.canon(a) for a in q['alternatives']})


def candidates(frame, inst):
    out = [dict(kind=q['kind'], family=q['family'], question=q['question'], role='captain', alternatives=q['alternatives']) for q in frame['questions']]
    if inst:
        out.extend(dict(kind=q['kind'], family=q['family'], question=q['question'], role=inst['role'], actor=inst['actor'], alternatives=q['alternatives']) for q in inst['questions'])
    M.require(len({key(q) for q in out})==len(out), 'Duplicate question identity')
    M.require(all(q['alternatives'] for q in out), 'Empty actionable question')
    return out


def forecast(q, inst):
    """Recorded own-economy conditional differences, not expected utility or causal attribution."""
    if q['role']=='captain' or not inst:
        return None
    d=inst['recordedDecision']; outcomes=d['conditionalOutcomes']; base=outcomes.get(WAIT)
    if not isinstance(base,dict): return None
    rows={r['key']:r for r in inst['candidates']}
    values=[]
    for a in q['alternatives']:
        v=outcomes.get(a)
        if not isinstance(v,dict): continue
        delta={k:v[k]-base[k] for k in FORECAST_METRICS if isinstance(v.get(k),(int,float)) and isinstance(base.get(k),(int,float))}
        if delta: values.append(dict(alternative=a,delta=delta,rankFeasible=rows.get(a,{}).get('rankFeasible')))
    if not values: return None
    return dict(assumption=d.get('forecastAssumption'),horizon=d.get('forecastHorizon'),recordedAlternatives=values,
                rankedFeasibleSurvivalGain=max((x['delta']['survival'] for x in values if x['rankFeasible'] is True and 'survival' in x['delta']),default=None))


def features(frame, inst, qs, history):
    """Only current and prior participant observations; no future episode duration, selected action or observer truth."""
    clock=frame['clock']; f=frame['frame']; p=frame['polity']; previous=history['active'][p]; current={}; rows=[]
    labels=M.event_labels(frame.get('delta'))
    # Count prior openings per polity/role/kind, not repeated frames. Smoothed empirical
    # novelty is a descriptive proxy, not information gain about hidden world state.
    counts=history['openings'][p]; n=sum(counts.values()); support=len(counts)+1
    for q in qs:
        k=key(q); old=previous.get(k); alts=sorted_alternatives(q); new=old is None
        start=clock if new else old['startClock']; first=f if new else old['startFrame']
        changed=new or alts!=old['alts']; observed_count=counts[k]
        novelty=-math.log2((observed_count+1)/(n+support)) if n else 0.0
        # Observed event labels are context, not proven dependencies. Match action-kind
        # deltas exactly; do not attribute all knowledge discoveries to every question.
        relevant=[l for l in labels if l in ('gained:'+q['kind'],'lost:'+q['kind'],'changedOperands:'+q['kind'])]
        fc=forecast(q,inst)
        rows.append(dict(**q,identity=list(k),startFrame=first,startClock=start,new=new,alternativesChanged=changed,
                         features=dict(noveltyBits=novelty,priorOpeningCount=observed_count,priorOpeningTotal=n,
                                       agencyLogAlternatives=math.log2(len(alts)+1),persistenceClocks=clock-start,
                                       observedChange=len(relevant),forecastSurvivalGain=fc['rankedFeasibleSurvivalGain'] if fc else None),
                         observedActionDeltas=relevant,forecast=fc))
        current[k]=dict(startClock=start,startFrame=first,alts=alts)
    for q in rows:
        if q['new']: counts[tuple(q['identity'])]+=1
    history['active'][p]=current
    return rows


def score_questions(rows, policy):
    fields={'novelty':'noveltyBits','agency':'agencyLogAlternatives','persistence':'persistenceClocks','observed-change':'observedChange','forecast-survival':'forecastSurvivalGain'}
    if policy=='stable': return [0.0]*len(rows)
    if policy in fields:
        # Missing forecasts remain unknown; they do not receive a fake zero forecast.
        return [r['features'][fields[policy]] for r in rows]
    # Equal-rank fusion is a comparison arm, not a calibrated utility function.
    # Only common, available non-forecast features are fused; retain raw axes.
    values=[]
    for field in ('noveltyBits','agencyLogAlternatives','persistenceClocks','observedChange'):
        x=[r['features'][field] for r in rows]
        unique=sorted(set(x)); values.append([unique.index(v)/max(1,len(unique)-1) for v in x])
    return [sum(v[i] for v in values)/len(values) for i in range(len(rows))]


def choose(rows, policy, dwell, clock, previous):
    """Family workspace competition. Max pooling avoids rewarding duplicated questions."""
    scores=score_questions(rows,policy); grouped=defaultdict(list)
    for q,s in zip(rows,scores): grouped[q['family']].append((q,s))
    strength={k:max((s for _,s in v if s is not None),default=None) for k,v in grouped.items()}
    old=previous.get('family'); known=[v for v in strength.values() if v is not None]
    if not grouped: winner=None; reason='no_actionable_workspace'
    elif not known:
        winner=old if old in grouped else sorted(grouped)[0]; reason='unknown_scores_stable_fallback'
    else:
        best=max(known); tied=sorted(k for k,v in strength.items() if v==best)
        winner=old if old in tied else tied[0]; reason='maximum_candidate_strength'
        if old in grouped and winner!=old and clock-previous['since']<dwell:
            winner=old; reason='dwell_retention'
    chosen=grouped.get(winner,[])
    # Stable tie order; candidate family may serve multiple questions simultaneously.
    focus=sorted(chosen,key=lambda x:(x[1] is None,-(x[1] or 0),M.canon(x[0]['identity'])))[0][0]['identity'] if chosen else None
    return dict(family=winner,focus=focus,strength=strength,questionScores=[dict(identity=q['identity'],score=s) for q,s in zip(rows,scores)],reason=reason,
                since=previous['since'] if winner==old else clock)


def summarize(trace):
    """Evaluation labels are applied after selection, never passed to scoring."""
    c=Counter(); gaps=[]; last_event={}; last={}; exposures=Counter(); durations=[]; runs={}; episodes={}; open_episodes={}; pacing={mode:dict(stops=0,selectedAtStop=0,newQuestionsAtStop=0,intervals=[],last={}) for mode in ('every-receipt','semantic-change','workspace-focus')}
    for r in trace:
        p=r['polity']; clock=r['clock']; selected=r['selected']; prev=last.get(p); fam=r['family']; qs=r['questions']
        c['frames']+=1; c['actionableFrames']+=bool(qs); c['noActionFrames']+=not qs
        c['newQuestions']+=sum(q['new'] for q in qs); c['newQuestionsCovered']+=sum(q['new'] and q['family']==fam for q in qs)
        c['availableQuestionExposures']+=len(qs); c['coveredQuestionExposures']+=sum(q['family']==fam for q in qs)
        current_ids={tuple(q['identity']) for q in qs}
        for k in list(open_episodes):
            if k[0]==p and k[1] not in current_ids:
                ep=open_episodes.pop(k); ep['endClock']=clock; ep['rightCensored']=False; episodes[(k,ep['startFrame'])]=ep
        for q in qs:
            k=(p,tuple(q['identity'])); ep=open_episodes.setdefault(k,dict(startFrame=r['frame'],startClock=clock,firstCoveredClock=None))
            if q['family']==fam and ep['firstCoveredClock'] is None: ep['firstCoveredClock']=clock
        if selected and selected['kind']!='wait':
            c['recordedNonWaitDecisions']+=1
            exact=[q for q in qs if q['identity']==selected['identity'] and M.canon(selected['action']) in sorted_alternatives(q)]
            c['recordedNonWaitRepresentable']+=bool(exact)
            c['recordedNonWaitWorkspaceCovered']+=any(q['family']==fam for q in exact)
            c['recordedNonWaitQuestionFocused']+=bool(exact and r['focus']==selected['identity'])
        if fam is not None: exposures[fam]+=1
        if r['reason']=='dwell_retention': c['dwellRetentions']+=1
        if r['reason']=='unknown_scores_stable_fallback': c['unknownScoreFallbacks']+=1
        switched=prev is not None and prev['family']!=fam
        if switched:
            c['workspaceTransitions']+=1
            if prev['family'] is not None and fam is not None:
                c['workspaceSwitches']+=1; c['sameClockSwitches']+=prev['clock']==clock
                if prev['family'] in r['strength']: c['switchesWhilePriorStillAvailable']+=1
        if p not in runs: runs[p]=(fam,clock)
        elif switched:
            old,start=runs[p]
            if old is not None: durations.append(clock-start)
            runs[p]=(fam,clock)
        # Candidate presentation stop: opening/change or workspace transition; no real-time pacing inferred.
        stop=prev is None or switched or any(q['new'] or q['alternativesChanged'] for q in qs) or r['notable']
        focus_stop=prev is None or switched or prev['focus']!=r['focus'] or any(q['family']==fam and (q['new'] or q['alternativesChanged']) for q in qs)
        for mode, take in [('every-receipt',True),('semantic-change',stop),('workspace-focus',focus_stop)]:
            if not take: continue
            pc=pacing[mode]; pc['stops']+=1; pc['selectedAtStop']+=bool(selected and selected['kind']!='wait'); pc['newQuestionsAtStop']+=sum(q['new'] for q in qs)
            if p in pc['last']: pc['intervals'].append(clock-pc['last'][p])
            pc['last'][p]=clock
        if stop:
            c['candidateStops']+=1
            if p in last_event: gaps.append(clock-last_event[p])
            last_event[p]=clock
        for q in qs:
            if q['family']!=fam: c['uncoveredQuestionExposures']+=1
        last[p]=r
    for field in ('frames','actionableFrames','noActionFrames','newQuestions','newQuestionsCovered','availableQuestionExposures','coveredQuestionExposures','recordedNonWaitDecisions','recordedNonWaitRepresentable','recordedNonWaitWorkspaceCovered','recordedNonWaitQuestionFocused','workspaceTransitions','workspaceSwitches','sameClockSwitches','switchesWhilePriorStillAvailable','dwellRetentions','unknownScoreFallbacks','candidateStops','uncoveredQuestionExposures'):
        c.setdefault(field,0)
    for k,ep in open_episodes.items():
        ep['endClock']=last[k[0]]['clock']; ep['rightCensored']=True; episodes[(k,ep['startFrame'])]=ep
    es=list(episodes.values()); closed=[ep for ep in es if not ep['rightCensored']]
    question_service=dict(episodes=len(es),closed=len(closed),closedNeverCovered=sum(ep['firstCoveredClock'] is None for ep in closed),censoredNeverCovered=sum(ep['firstCoveredClock'] is None and ep['rightCensored'] for ep in es),firstCoverageDelay=M.summary([ep['firstCoveredClock']-ep['startClock'] for ep in es if ep['firstCoveredClock'] is not None]),closedAvailabilityDuration=M.summary([ep['endClock']-ep['startClock'] for ep in closed]))
    return dict(counts=dict(c),questionService=question_service,pacing={k:dict(stops=v['stops'],selectedAtStop=v['selectedAtStop'],newQuestionsAtStop=v['newQuestionsAtStop'],intervals=M.summary(v['intervals'])) for k,v in pacing.items()},workspaceFrameExposures=dict(exposures),candidateStopIntervals=M.summary(gaps),closedWorkspaceDurations=M.summary(durations),
                rightCensoredWorkspaces=[dict(polity=p,family=f,observedClocks=last[p]['clock']-start) for p,(f,start) in sorted(runs.items()) if f is not None])


def run_campaign(folder, meta, mined, policies, dwells, output):
    frames,inst,idle,unresolved,moments,windows,by=M.load_campaign(folder,meta)
    M.require(mined['seed']==meta['seed'],'Mined campaign seed mismatch')
    ir={(r['frame'],r['polity']):r for r in inst}; history=dict(active=defaultdict(dict),openings=defaultdict(Counter)); raw=[]; prior={}; reconstructed=[]
    for r in sorted(frames,key=lambda x:(x['frame'],x['polity'])):
        i=ir.get((r['frame'],r['polity'])); qs=candidates(r,i); p=r['polity']; sig=M.canon(qs)
        if prior.get(p)!=sig: reconstructed.append((r['frame'],p,sig)); prior[p]=sig
        qrows=features(r,i,qs,history)
        # labels only, downstream of feature construction. Captains and institutions are different authority scopes.
        selected=None
        if i:
            d=i['recordedDecision']; a=d['selected']; kind=a.split(':',1)[0]; selected=dict(kind=kind,identity=[i['role'],i['actor'],kind],action=a)
        elif r.get('decision'):
            a=r['decision']['selected']; selected=dict(kind=a['kind'],identity=['captain',None,a['kind']],action=a)
        raw.append(dict(frame=r['frame'],clock=r['clock'],polity=p,stateHash=r['stateHash'],questions=qrows,selected=selected,notable=bool(r.get('notable')),
                        observedFeatures=r['features'],eventLabels=M.event_labels(r.get('delta'))))
    old=[(r['frame'],r['polity'],M.canon(r['candidates'])) for r in mined['presentationChanges']]
    M.require(old==reconstructed,'SC29J3 presentation trajectory differs from SC29J2 capture')
    output.mkdir(); M.save(output/'question-evidence.json',raw)
    M.save(output/'unresolved-evidence.json',dict(records=unresolved,series=mined['unresolvedSeries'],note='Historical diagnostics only. Clock-only abstentions cannot be assigned an exact predecision frame; do not score them as live actionable commands.'))
    results=[]
    for policy in policies:
        for dwell in dwells:
            trace=[]; states=defaultdict(lambda:dict(family=None,since=0))
            for r in raw:
                p=r['polity']; pick=choose(r['questions'],policy,dwell,r['clock'],states[p]); states[p]=pick
                trace.append(dict(frame=r['frame'],clock=r['clock'],polity=p,**pick,questions=[dict(identity=q['identity'],family=q['family'],new=q['new'],alternativesChanged=q['alternativesChanged'],alternatives=q['alternatives']) for q in r['questions']],selected=r['selected'],notable=r['notable']))
            name=f'{policy}-dwell-{dwell}.json'; M.save(output/name,trace)
            results.append(dict(policy=policy,dwellClocks=dwell,trace=name,**summarize(trace)))
    M.save(output/'policy-comparison.json',results)
    return dict(seed=meta['seed'],journalDigest=meta['journalDigest'],frames=len(raw),nativeFrames=meta['frames'],unresolvedRecords=len(unresolved),policies=results)


def reconcile(requirements, root, graph):
    """Bounded inspection of actual known anchors. Text evidence is not executable qualification."""
    anchors={}
    for snapshot in requirements['repositoryAnchors']:
        for name,info in snapshot['anchors'].items():
            if name in anchors: M.require(anchors[name]['path']==info['path'],'Conflicting repository anchor path')
            a=anchors.setdefault(name,dict(path=info['path'],captureHashes=[])); a['captureHashes'].append(info.get('sha256'))
    sources={}; inventory={}
    for name,a in sorted(anchors.items()):
        p=(root/a['path']).resolve(); M.require(p.is_relative_to(root.resolve()),'Anchor outside repository')
        h=sha(p) if p.is_file() else None
        inventory[name]=dict(**a,currentSHA256=h,status='ABSENT_ANCHOR' if h is None else 'CAPTURE_HASH_MATCH' if all(v==h for v in a['captureHashes']) else 'PRESENT_CAPTURE_DRIFT')
        if h: sources[name]=p.read_text(encoding='utf-8-sig',errors='replace').splitlines()
    nodes={n['id']:n for n in graph['nodes']}; rows=[]
    for req in requirements['requirements']:
        terms=set()
        if req['type']=='capability': terms.add(req['name'].split('/',1)[-1])
        elif req['type']=='workspace-candidate':
            # Derive operation search terms from graph relations, not assumed UI modules.
            qids={e['source'] for e in graph['edges'] if e['target']==req['id'] and e['relation']=='candidate_workspace'}
            terms.update(nodes[q]['name'] for q in qids if q in nodes)
            terms.add(req['name'])
        else: terms.add(req['name'])
        hits=[]
        for name,lines in sources.items():
            for term in sorted(terms):
                pat=re.compile(r'(?<![\w-])'+re.escape(term)+r'(?![\w-])',re.I)
                matches=[(n,line) for n,line in enumerate(lines,1) if pat.search(line)]
                if matches:
                    hits.append(dict(anchor=name,path=inventory[name]['path'],term=term,matchLines=len(matches),examples=[dict(line=n,excerpt=line.strip()[:280]) for n,line in matches[:3]]))
        # Inspect actual surface declarations independently from lexical matches.
        # Never assert "missing system" from an absent search token.
        rows.append(dict(id=req['id'],type=req['type'],name=req['name'],seeds=req['seeds'],evidenceEdges=req['evidenceEdges'],searchTerms=sorted(terms),
                         anchorCandidates=req['anchorCandidates'],matches=hits,status='SOURCE_CANDIDATE_EVIDENCE' if hits else 'NO_MATCH_IN_INSPECTED_ANCHORS',
                         qualification='UNQUALIFIED',nextAction='inspect semantic binding, authority, and executable behavior; test against observed question episodes'))
    surface=[]
    for a in ('surface','application-contract','instruments','visualization'):
        if a not in sources: continue
        for n,line in enumerate(sources[a],1):
            if re.search(r'dsl\.(surface|capability|intent)\.|"(field|schema|missingBridges|currentMode|targetMode)"|\bRULES\s*=',line):
                surface.append(dict(anchor=a,line=n,excerpt=line.strip()[:600]))
    contracts={}
    for name in ('application-contract','instruments'):
        if name in sources:
            try:
                raw=json.loads('\n'.join(sources[name])); contracts[name]=raw
            except ValueError as e:
                contracts[name]=dict(parseError=str(e))
    if 'surface' in sources:
        text='\n'.join(sources['surface'])
        contracts['surfaceLiteralDeclarations']={method:sorted(set(re.findall(r'dsl\.'+method+r'\(\s*[\"\']([^\"\']+)[\"\']',text))) for method in ('surface.collection','surface.bindHtml','surface.text','surface.relate','capability.external','state.derived')}
    return dict(anchors=inventory,requirements=rows,surfaceDeclarations=surface,surfaceContracts=contracts,note='Bounded lexical source anchors and declarations; no binding proof, no exhaustive repository absence claim, no runtime qualification.')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--source',type=Path,required=True,help='Completed SC29J3 mining directory'); p.add_argument('--output',type=Path); p.add_argument('--policies',choices=POLICIES,nargs='+',default=list(POLICIES)); p.add_argument('--dwells',type=int,nargs='+',default=list(DWELLS)); a=p.parse_args(argv)
    if any(d<0 for d in a.dwells): p.error('Dwell must be nonnegative')
    dest=a.output or ROOT/'runtime/reports/space-captain/SC29J4-question-calibration'/datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S-%fZ'); dest.mkdir(parents=True,exist_ok=False)
    report=dict(schema='sc29j4.question-calibration.v1',status='RUNNING',productionAdmitted=False,earlyIntelligenceQualified=False,fullL27Admitted=False,learnedPriority=False,humanUsabilityQualified=False,liveSurfaceModified=False,campaigns=[])
    try:
        src=a.source.resolve(); r=M.read(src/'report.json'); M.require(r['schema']=='sc29j3.semantic-mining.v1' and r['status']=='SEMANTIC_MINING_COMPLETE','Completed SC29J3 mining required')
        graph=M.read(src/'semantic-graph.json'); req=M.read(src/'surface-requirements.json'); M.require(len(req['requirements'])==r['requirements'],'Requirement count mismatch')
        M.require(len(graph['nodes'])==r['nodes'] and len(graph['edges'])==r['edges'],'Graph count mismatch')
        policies=list(dict.fromkeys(a.policies)); dwells=sorted(set(a.dwells)); seen=set(); experiments=[]
        rec=reconcile(req,ROOT,graph); M.save(dest/'repository-reconciliation.json',rec)
        report['sourceSHA256']={n:sha(src/n) for n in ('report.json','semantic-graph.json','surface-requirements.json')}; report['reconciliation']=dict(requirements=len(rec['requirements']),statuses=dict(Counter(x['status'] for x in rec['requirements'])),anchors=dict(Counter(x['status'] for x in rec['anchors'].values())))
        for j,c in enumerate(r['campaigns']):
            M.require(c['journalDigest'] not in seen,'Duplicate trajectory'); seen.add(c['journalDigest']); folder=Path(c['source']).resolve(); capture=M.read(folder.parent/'report.json'); M.require(capture['schema']=='sc29j2.semantic-calibration.v1' and capture['status']=='CALIBRATION_CAPTURE_COMPLETE','Missing completed SC29J2 source capture')
            meta=next(x for x in capture['runs'] if x['folder']==folder.name); M.require(meta['journalDigest']==c['journalDigest'] and meta['seed']==c['seed'],'Capture identity mismatch')
            cp=(src/c['file']).resolve(); M.require(cp.is_relative_to(src),'Invalid campaign file'); mined=M.read(cp)
            out=dest/f'campaign-{j:02d}-seed-{c["seed"]}'; result=run_campaign(folder,meta,mined,policies,dwells,out); result['folder']=out.name; result['minedSHA256']=sha(cp); result['captureSHA256']={n:sha(folder/n) for n in ('participant-frames.jsonl','institution-opportunities.jsonl','unresolved-questions.json')}; experiments.append(result)
            # Retain exact native/forecast/ranked coverage by role and kind as a distinct evidence axis.
            M.save(out/'operation-coverage.json',dict(seed=c['seed'],opportunityCoverage=mined['opportunityCoverage'],candidateCoverage=mined['candidateCoverage']))
            report['campaigns'].append(dict(seed=c['seed'],folder=out.name,journalDigest=c['journalDigest'],participantFrames=result['frames'],arms=len(result['policies']),unresolvedRecords=result['unresolvedRecords']))
            print('SC29J4 CAMPAIGN',c['seed'],result['frames'],'participant frames',len(result['policies']),'arms',flush=True)
        M.require(experiments,'No campaigns'); M.save(dest/'comparison.json',experiments)
        # Aggregate no scores across seeds; keep per-trajectory comparisons and expose evidence coverage.
        for row in rec['requirements']:
            if row['type']!='capability': continue
            role,kind=row['name'].split('/',1)
            row['observedCoverageByCampaign']=[]
            for e in experiments:
                cov=M.read(dest/e['folder']/'operation-coverage.json')
                row['observedCoverageByCampaign'].append(dict(seed=e['seed'],journalDigest=e['journalDigest'],opportunities=[x for x in cov['opportunityCoverage'] if x['role']==role and x['kind']==kind],candidates=[x for x in cov['candidateCoverage'] if x['role']==role and x['kind']==kind]))
        M.save(dest/'repository-reconciliation.json',rec)
        report.update(status='QUESTION_COMPETITION_EXPERIMENT_COMPLETE',distinctSeeds=sorted({x['seed'] for x in experiments}),arms=sum(len(x['policies']) for x in experiments),scope='offline candidate priorities and pacing; no human preference, causal utility, or production admission')
        lines=['# SC29J4 question competition','', 'One row per campaign and experimental arm. Recorded-decision coverage is a diagnostic, not human-interest accuracy. Same-clock transitions are not elapsed simulation time.','', '| Seed | Policy | Dwell | New questions covered / total | Recorded non-wait workspace coverage / representable | Switches | Same-clock switches | Candidate stops |','|---|---|---:|---:|---:|---:|---:|---:|']
        for e in experiments:
            for x in e['policies']:
                c=x['counts']; lines.append(f"| {e['seed']} | {x['policy']} | {x['dwellClocks']} | {c['newQuestionsCovered']}/{c['newQuestions']} | {c['recordedNonWaitWorkspaceCovered']}/{c['recordedNonWaitRepresentable']} | {c['workspaceSwitches']} | {c['sameClockSwitches']} | {c['candidateStops']} |")
        lines+=['','## Repository reconciliation','',f"{len(rec['requirements'])} evidence-backed candidate requirements inspected against {len(rec['anchors'])} source anchors. Read repository-reconciliation.json; matches are inspection targets, not proof of implementation.",'','No arm selected for production. Compare multiple seeds and obtain human-play observations before learning presentation priorities.']
        (dest/'summary.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    except BaseException as e: report.update(status='FAILED',error=f'{type(e).__name__}: {e}'); raise
    finally: M.save(dest/'report.json',report); print('SC29J4 REPORT',dest/'report.json',report['status'],flush=True)

if __name__=='__main__': main()
