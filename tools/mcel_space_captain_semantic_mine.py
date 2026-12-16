"""SC29J3: mine SC29J2 observations into evidence-backed semantic graphs.
Offline analysis only; no game rules, player authority, or navigation scores changed.
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import statistics

ROOT = Path(__file__).resolve().parents[1]
WAIT = 'wait:-1:-1::'


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def jsonl(path):
    with path.open(encoding='utf-8-sig') as f:
        return [json.loads(line) for line in f if line.strip()]


def save(path, value):
    tmp = path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False)+'\n', encoding='utf-8')
    tmp.replace(path)


def require(ok, reason):
    if not ok: raise ValueError(reason)


def canon(x):
    return json.dumps(x, sort_keys=True, separators=(',', ':'), allow_nan=False)


def summary(values):
    return dict(n=len(values), minimum=min(values) if values else None, median=statistics.median(values) if values else None, maximum=max(values) if values else None)


def entropy(counts):
    n=sum(counts.values())
    return -sum((v/n)*math.log2(v/n) for v in counts.values() if v) if n else None


def association(pairs):
    """Plug-in MI with support; never a causal, learned, or independent-sample estimate."""
    n=len(pairs); a=Counter(x for x,y in pairs); b=Counter(y for x,y in pairs); ab=Counter(pairs)
    return dict(n=n, xCounts=dict(a), yCounts=dict(b), joint=[dict(x=x,y=y,n=v) for (x,y),v in sorted(ab.items())],
                mutualInformationBits=max(0,entropy(a)+entropy(b)-entropy(ab)) if n else None,
                singletonCells=sum(v==1 for v in ab.values()), degenerate=len(a)<2 or len(b)<2)


class Graph:
    def __init__(self): self.nodes={}; self.edges={}
    def node(self, kind, name, **attrs):
        key=f'{kind}:{name}'; self.nodes.setdefault(key,dict(id=key,type=kind,name=name,**attrs)); return key
    def edge(self, a, relation, b, ref, evidenceClass='observed_association'):
        key=(a,relation,b,evidenceClass)
        e=self.edges.setdefault(key,dict(source=a,relation=relation,target=b,evidenceClass=evidenceClass, count=0,seeds=set(),examples=[]))
        e['count']+=1; e['seeds'].add(ref['seed'])
        if len(e['examples'])<8: e['examples'].append(ref)
    def output(self):
        return dict(nodes=[self.nodes[k] for k in sorted(self.nodes)],edges=[dict(self.edges[k],seeds=sorted(self.edges[k]['seeds'])) for k in sorted(self.edges)])


def event_labels(delta):
    if delta is None: return ['initial']
    labels=[]
    for k in ('gained','lost','changedOperands'):
        labels += [k+':'+str(x).split(':',1)[0] for x in delta.get(k,[])]
    for x in delta.get('knowledgeChanges',[]): labels.append('knowledge:'+x['field'])
    for k in ('contactsGained','contactsLost','activityChanged','expeditionChanged'):
        if delta.get(k): labels.append(k)
    for x in delta.get('thresholds',[]): labels.append('threshold:'+x['field']+(':zero' if x['after']==0 else ':recovered'))
    return sorted(set(labels))


def load_campaign(folder, meta):
    frames=jsonl(folder/'participant-frames.jsonl'); inst=jsonl(folder/'institution-opportunities.jsonl')
    idle=read(folder/'captain-decision-episodes.json'); unresolved=read(folder/'unresolved-questions.json'); moments=read(folder/'notable-moments.json'); windows=read(folder/'capability-windows.json')
    for rows,key in [(frames,'participantFrames'),(inst,'institutionOpportunities'),(moments,'notableMoments'),(windows,'capabilityWindows'),(unresolved,'unresolvedQuestionRecords')]: require(len(rows)==meta[key],f'{folder.name}: {key} count mismatch')
    by={ (r['frame'],r['polity']):r for r in frames }; require(len(by)==len(frames),'Duplicate participant frame')
    require({r['frame'] for r in frames}==set(range(meta['frames'])),'Frame coverage mismatch')
    polities=sorted({r['polity'] for r in frames}); require(len(frames)==meta['frames']*len(polities),'Missing participant perspective')
    for f in range(meta['frames']):
        require(len({(by[f,p]['clock'],by[f,p]['stateHash']) for p in polities})==1,'Inconsistent participant state identity')
        if f: require(by[f,polities[0]]['clock']>=by[f-1,polities[0]]['clock'],'Clock reversed')
    require(len({r['frame'] for r in inst})==len(inst),'Duplicate institutional opportunity')
    for r in inst:
        v=by[r['frame'],r['polity']]; require((r['stateHash'],r['clock'])==(v['stateHash'],v['clock']),'Institution frame identity drift')
        require(r['recordedDecision']['selected'] in r['nativeLegal']['keys'],'Selected operation absent from native legal set')
    require(sum(bool(r.get('decision')) for r in frames)==meta['committedCaptainEpisodes'],'Captain decision count mismatch')
    require(len(idle)==meta['committedCaptainEpisodes']+meta['idleCaptainEpisodes'],'Captain episode ledger mismatch')
    return frames,inst,idle,unresolved,moments,windows,by


def mine(folder, meta, graph):
    seed=meta['seed']; frames,inst,idle,unresolved,moments,windows,by=load_campaign(folder,meta)
    ref=lambda r:dict(seed=seed,campaign=folder.name,frame=r.get('frame'),clock=r['clock'],polity=r['polity'],**({'actor':r['actor']} if r.get('actor') is not None else {}))
    episodes=[]; active={}; changes=[]; decisions=[]; gaps=Counter(); vocab=defaultdict(Counter); observations=defaultdict(list); facts=[]; coverage=Counter(); presentation=[]
    def question(q,r,role):
        k=q['kind']; op=graph.node('operation',k); ques=graph.node('question',k,text=q['question'],family=q['family']); cap=graph.node('capability',role+'/'+k); workspace=graph.node('workspace-candidate',q['family'],status='hypothesis')
        graph.edge(ques,'investigated_by',op,ref(r),'provisional_question_mapping'); graph.edge(cap,'permits',op,ref(r),'native_legal_observation'); graph.edge(ques,'candidate_workspace',workspace,ref(r),'design_hypothesis')
        return ques,cap,op
    def conclude(key,r,censored):
        e=active.pop(key); e.update(endFrame=r['frame'],endClock=r['clock'],elapsedClocks=r['clock']-e['startClock'],rightCensored=censored,
                                    closingMeaning='capture ended' if censored else 'operation no longer observed legal; not proof of question resolution')
        episodes.append(e)
    for r in sorted(frames,key=lambda x:(x['frame'],x['polity'])):
        p=r['polity']; qs={q['kind']:q for q in r['questions']}; labels=event_labels(r.get('delta'))
        for key in list(active):
            if key[0]==p and key[1] not in qs: conclude(key,r,False)
        for k,q in qs.items():
            key=(p,k); operands=sorted(canon(a) for a in q['alternatives']); ques,cap,op=question(q,r,'captain') if key not in active else (graph.node('question',k),graph.node('capability','captain/'+k),graph.node('operation',k))
            if key not in active:
                active[key]=dict(seed=seed,polity=p,role='captain',kind=k,family=q['family'],question=q['question'],startFrame=r['frame'],startClock=r['clock'],exposures=0,selectedFrames=[],operandChanges=[],initialAlternatives=q['alternatives'],lastAlternatives=q['alternatives'])
                for label in labels: graph.edge(graph.node('circumstance',label),'coincides_with_opening',ques,ref(r))
                # Availability of observed information, not proof that it is a prerequisite.
                for field,value in r['features'].items():
                    if value is not None: graph.edge(ques,'observed_with_information',graph.node('information-field',field),ref(r),'observed_context')
            e=active[key]; e['exposures']+=1
            if operands!=sorted(canon(a) for a in e['lastAlternatives']): e['operandChanges'].append(dict(frame=r['frame'],clock=r['clock'],alternatives=q['alternatives'])); e['lastAlternatives']=q['alternatives']
            if r.get('decision') and r['decision']['selected']['kind']==k: e['selectedFrames'].append(r['frame'])
        if labels: changes.append(dict(**ref(r),labels=labels))
        if r.get('decision'):
            d=r['decision']; k=d['selected']['kind']; vocab['captain'][k]+=1
            decisions.append(dict(**ref(r),role='captain',selected=k,action=d['selected'],alternativeKinds=sorted(qs),context=r['features'],exactViewMatch=r.get('selectedExactViewMatch')))
            observations['captain'].append((','.join(sorted(qs)),k))
    for key in list(active): conclude(key,by[meta['frames']-1,key[0]],True)
    # Institutional opportunities are discrete decision boundaries, not continuous windows.
    for r in inst:
        role=r['role']; d=r['recordedDecision']; selected=d['selected']; kind=selected.split(':',1)[0]; vocab[role][kind]+=1
        qs={q['kind']:q for q in r['questions']}; observations[role].append((','.join(sorted(qs)),kind))
        for q in qs.values():
            ques,_,_=question(q,r,role)
            for field,value in by[r['frame'],r['polity']]['features'].items():
                if value is not None: graph.edge(ques,'observed_with_information',graph.node('information-field',field),ref(r),'observed_context')
        for k in qs:
            cs=[x for x in r['candidates'] if x['key'].split(':',1)[0]==k]
            coverage[(role,k,'native_opportunity')]+=1
            if any(x['rankFeasible'] is True for x in cs): coverage[(role,k,'ranked_feasible_opportunity')]+=1
            if any(x['forecastPresent'] for x in cs): coverage[(role,k,'forecast_present_opportunity')]+=1
            if kind==k: coverage[(role,k,'selected')]+=1
        for cand in r['candidates']:
            k=cand['key'].split(':',1)[0]; status=('ranked_feasible' if cand['rankFeasible'] is True else 'ranked_infeasible' if cand['ranked'] else 'not_ranked')
            gaps[(role,k,status,bool(cand['forecastPresent']))]+=1
        decisions.append(dict(**ref(r),role=role,selected=kind,action=selected,alternativeKinds=sorted(qs),flags=r['flags'],rankingSelected=d['ranking']['selected'],forecastPresent=selected in d['conditionalOutcomes']))
    # Candidate presentation surface: compete for attention only within the same polity/frame.
    # Institutional candidates are turn-scoped and not claimed to be continuously actionable.
    inst_by={(r['frame'],r['polity']):r for r in inst}; prior_surface={}
    for r in sorted(frames,key=lambda x:(x['frame'],x['polity'])):
        candidates=[dict(kind=q['kind'],family=q['family'],question=q['question'],role='captain',alternatives=q['alternatives']) for q in r['questions']]
        ir=inst_by.get((r['frame'],r['polity']))
        if ir: candidates.extend(dict(kind=q['kind'],family=q['family'],question=q['question'],role=ir['role'],actor=ir['actor'],alternatives=q['alternatives']) for q in ir['questions'])
        signature=canon(candidates); p=r['polity']
        if prior_surface.get(p)!=signature:
            presentation.append(dict(**ref(r),candidates=candidates,priority=None,automaticSwitch=None))
            prior_surface[p]=signature
    # Consequences: one next receipt's visible deltas, not an attribution of long-run causality.
    for d in decisions:
        if d['selected']=='wait': continue
        nxt=by.get((d['frame']+1,d['polity'])); labels=event_labels(nxt.get('delta')) if nxt else []
        d['nextVisibleChanges']=labels
        for label in labels: graph.edge(graph.node('operation',d['selected']),'followed_by_visible_change',graph.node('consequence-observation',label),ref(d))
    # Unresolved records remain distinct from actionable questions. No guessed resolution.
    unresolved_groups=defaultdict(list)
    for r in unresolved:
        key=(r['polity'],r.get('actor'),r['kind'],tuple(sorted(r.get('flags',[])))); unresolved_groups[key].append(r)
        q=graph.node('unresolved-question',r['kind'],text=r['question']); graph.edge(graph.node('circumstance',r['kind']),'raises_unresolved',q,ref(r),'recorded_gap')
    unresolved_series=[dict(polity=k[0],actor=k[1],kind=k[2],flags=list(k[3]),records=len(v),firstClock=min(r['clock'] for r in v),lastClock=max(r['clock'] for r in v),evidence=v,resolution='unobserved') for k,v in unresolved_groups.items()]
    # Lag features use previous distinct clock only, preventing same-clock leakage.
    lag=defaultdict(list)
    clock_first={}
    for r in sorted(frames,key=lambda x:x['frame']): clock_first.setdefault((r['polity'],r['clock']),r)
    for d in decisions:
        prev=clock_first.get((d['polity'],d['clock']-1))
        if prev:
            f=prev['features'];
            for key in ('homeFood','homeEnergy','fuel','contacts','ownedColonies'):
                v=f.get(key)
                if isinstance(v,(int,float)): lag[(d['role'],key)].append(('zero' if v==0 else 'positive' if v>0 else 'negative',d['selected']))
    timing={}
    for k in sorted({e['kind'] for e in episodes}):
        es=[e for e in episodes if e['kind']==k]; timing[k]=dict(episodes=len(es),rightCensored=sum(e['rightCensored'] for e in es),closedDuration=summary([e['elapsedClocks'] for e in es if not e['rightCensored']]),censoredObservedDuration=summary([e['elapsedClocks'] for e in es if e['rightCensored']]),episodesWithSelection=sum(bool(e['selectedFrames']) for e in es),firstSelectionDelay=summary([by[e['selectedFrames'][0],e['polity']]['clock']-e['startClock'] for e in es if e['selectedFrames']]))
    return dict(seed=seed,campaign=folder.name,questionEpisodes=episodes,institutionDecisionEpisodes=[d for d in decisions if d['role']!='captain'],committedCaptainDecisions=[d for d in decisions if d['role']=='captain'],unresolvedSeries=unresolved_series,visibleChanges=changes,
                timing=timing,notableIntervals=summary([r['elapsedClocks'] for r in moments if r['elapsedClocks'] is not None]),
                informationByRole={k:association(v) for k,v in observations.items()},laggedInformation=[dict(role=k[0],feature=k[1],**association(v)) for k,v in sorted(lag.items())],
                presentationChanges=presentation,opportunityCoverage=[dict(role=k[0],kind=k[1],status=k[2],count=v) for k,v in sorted(coverage.items())],candidateCoverage=[dict(role=k[0],kind=k[1],ranking=k[2],forecast=k[3],count=v) for k,v in sorted(gaps.items())],selectionCounts={k:dict(v) for k,v in vocab.items()},idleClockRecords=[r for r in idle if not r.get('selected')])


def requirements(graph, campaigns, anchors):
    output=[]
    for n in graph['nodes']:
        if n['type'] not in ('workspace-candidate','unresolved-question','capability'): continue
        edges=[e for e in graph['edges'] if n['id'] in (e['source'],e['target'])]; seeds=sorted({s for e in edges for s in e['seeds']})
        output.append(dict(id=n['id'],type=n['type'],name=n['name'],seeds=seeds,evidenceEdges=[dict(source=e['source'],relation=e['relation'],target=e['target'],count=e['count'],evidenceClass=e['evidenceClass']) for e in edges],
                           status='NATIVE_LEGAL_OBSERVED_NOT_SURFACE_QUALIFIED' if n['type']=='capability' else 'REQUIRES_SEMANTIC_RECONCILIATION',anchorCandidates=['surface','instruments','application-contract'] if n['type']=='workspace-candidate' else ['native-authority','intelligence','mathematics'],qualification=None))
    return dict(requirements=output,repositoryAnchors=anchors,note='Anchor candidates are inspection targets, not evidence of implementation. No missing code is asserted solely from observation or path presence.')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--source',type=Path,nargs='+',required=True,help='Completed SC29J2 run directories'); p.add_argument('--output',type=Path); a=p.parse_args(argv)
    dest=a.output or ROOT/'runtime/reports/space-captain/SC29J3-semantic-mining'/datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S-%fZ'); dest.mkdir(parents=True,exist_ok=False)
    report=dict(schema='sc29j3.semantic-mining.v1',status='RUNNING',productionAdmitted=False,earlyIntelligenceQualified=False,fullL27Admitted=False,learnedPriority=False,humanUsabilityQualified=False,campaigns=[])
    graph=Graph(); campaigns=[]; anchors=[]; seen=set()
    try:
        for source in a.source:
            r=read(source/'report.json'); require(r['schema']=='sc29j2.semantic-calibration.v1' and r['status']=='CALIBRATION_CAPTURE_COMPLETE','Completed SC29J2 capture required')
            anchors.append(dict(source=str(source),anchors=read(source/'repository-anchors.json')))
            for meta in r['runs']:
                require(meta['journalDigest'] not in seen,'Duplicate journal trajectory'); seen.add(meta['journalDigest'])
                folder=(source/meta['folder']).resolve(); require(folder.is_relative_to(source.resolve()),'Invalid campaign path')
                c=mine(folder,meta,graph); campaigns.append(c); name=f"campaign-{len(campaigns)-1:02d}-seed-{c['seed']}.json"; save(dest/name,c)
                report['campaigns'].append(dict(seed=c['seed'],journalDigest=meta['journalDigest'],source=str(folder),file=name,questionEpisodes=len(c['questionEpisodes']),institutionEpisodes=len(c['institutionDecisionEpisodes']),unresolvedSeries=len(c['unresolvedSeries']),notableIntervals=c['notableIntervals'],candidateCoverage=c['candidateCoverage'],presentationChanges=len(c['presentationChanges']),opportunityCoverage=c['opportunityCoverage']))
                print('SC29J3 CAMPAIGN',c['seed'],len(c['questionEpisodes']),'question episodes',flush=True)
        require(campaigns,'No campaigns'); g=graph.output(); save(dest/'semantic-graph.json',g); req=requirements(g,campaigns,anchors); save(dest/'surface-requirements.json',req)
        cross={}
        for n in g['nodes']:
            if n['type']!='operation': continue
            k=n['name']; cross[k]=[dict(seed=c['seed'],campaign=c['campaign'],captainEpisodes=c['timing'].get(k,{}).get('episodes',0),institutionEpisodes=sum(k in d['alternativeKinds'] for d in c['institutionDecisionEpisodes']),selections=sum(v.get(k,0) for v in c['selectionCounts'].values())) for c in campaigns]
        save(dest/'scope-comparison.json',cross)
        save(dest/'presentation-candidates.json',[dict(seed=c['seed'],campaign=c['campaign'],changes=c['presentationChanges']) for c in campaigns])
        report.update(status='SEMANTIC_MINING_COMPLETE',distinctSeeds=sorted({c['seed'] for c in campaigns}),nodes=len(g['nodes']),edges=len(g['edges']),requirements=len(req['requirements']),scope='descriptive mining; associations not causal; candidate workspaces not ranked; no observer states consumed')
        lines=['# SC29J3 semantic mining','',f"Campaigns: {len(campaigns)}; distinct seeds: {len(report['distinctSeeds'])}; graph: {report['nodes']} nodes / {report['edges']} edges.",'','## Observed captain question episodes','','| Seed | Kind | Episodes | Closed median clocks | Censored | With selection |','|---|---|---:|---:|---:|---:|']
        for c in campaigns:
            for k,v in c['timing'].items(): lines.append(f"| {c['seed']} | {k} | {v['episodes']} | {v['closedDuration']['median']} | {v['rightCensored']} | {v['episodesWithSelection']} |")
        lines+=['','## Reconciliation','', 'See surface-requirements.json for evidence-linked workspace and capability candidates. See per-campaign records for native versus ranked/forecast coverage, unresolved series, observable consequences and information support. No causal or human-interest qualification is claimed.']
        (dest/'summary.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    except BaseException as e: report.update(status='FAILED',error=f'{type(e).__name__}: {e}'); raise
    finally: save(dest/'report.json',report); print('SC29J3 REPORT',dest/'report.json',report['status'],flush=True)

if __name__=='__main__': main()
