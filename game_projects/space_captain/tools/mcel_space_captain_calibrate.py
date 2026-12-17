"""SC29J2: native semantic calibration; read-only capture, no policy/UI changes."""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
WAIT = 'wait:-1:-1::'


def canon(x):
    return json.dumps(x, sort_keys=True, separators=(',', ':'), allow_nan=False)


def save(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False)+'\n', encoding='utf-8')


def emit(stream, row):
    stream.write(canon(row)+'\n')


def action_id(a):
    return f"{a['kind']}:{a.get('target','')}"


def index_nodes(view):
    return {str(n['id']): n for n in view['systems']}


def actor_features(view):
    # Only native participant-visible information. Never fill missing fields from observer truth.
    nodes = index_nodes(view)
    captain = view['captain']; p = view['polity']['id']
    home = next((n for n in nodes.values() if n.get('owner') == p and n.get('kind') == 'capital'), None)
    def good(n, k):
        if n is None: return None
        return n.get(k, (n.get('stock') or {}).get(k))
    return dict(phase='busy' if captain.get('activity') else 'idle', fuel=captain.get('fuel'),
                expedition=bool(captain.get('expedition')), knownSystems=len(nodes),
                surveyed=sum(n.get('level')=='surveyed' for n in nodes.values()),
                contacts=len(view['contacts']), homeFood=good(home,'food'), homeEnergy=good(home,'energy'),
                ownedColonies=sum(n.get('owner')==p and n.get('kind')!='capital' and (n.get('population') or 0)>0 for n in nodes.values()),
                actionKinds=sorted({a['kind'] for a in view['legal']}))


def semantic_delta(old, new):
    a,b=index_nodes(old),index_nodes(new); changes=[]
    for key in sorted(a.keys()|b.keys()):
        x,y=a.get(key,{}),b.get(key,{})
        for field in ('level','owner','kind','settled','capacity','population'):
            if x.get(field)!=y.get(field):
                changes.append(dict(system=key, field=field, before=x.get(field), after=y.get(field)))
    previous=defaultdict(list); current=defaultdict(list)
    for a in old['legal']:previous[action_id(a)].append(canon(a))
    for a in new['legal']:current[action_id(a)].append(canon(a))
    for groups in (previous,current):
        for k in groups:groups[k].sort()
    contacts0={str(c['id']) for c in old['contacts']}; contacts1={str(c['id']) for c in new['contacts']}
    f,g=actor_features(old),actor_features(new)
    thresholds=[]
    for k in ('homeFood','homeEnergy','fuel'):
        if isinstance(f[k],(int,float)) and isinstance(g[k],(int,float)) and (f[k]==0)!=(g[k]==0):
            thresholds.append(dict(field=k,before=f[k],after=g[k]))
    return dict(knowledgeChanges=changes, gained=sorted(current.keys()-previous.keys()),lost=sorted(previous.keys()-current.keys()),
                changedOperands=sorted(k for k in previous.keys()&current.keys() if previous[k]!=current[k]),
                contactsGained=sorted(contacts1-contacts0),contactsLost=sorted(contacts0-contacts1),
                thresholds=thresholds, activityChanged=old['captain'].get('activity')!=new['captain'].get('activity'),
                expeditionChanged=f['expedition']!=g['expedition'])


# Candidate question families, not a hardcoded winning navigation sequence or a calibrated score.
FAMILIES={
    'travel':('exploration','Where can we travel, and can we return?'),
    'survey':('discovery','What can we learn here?'),
    'claim':('territory','Should we claim this system?'),
    'colonize':('settlement','Should we establish a colony here?'),
    'load-expedition':('settlement','Can we prepare an expedition?'),
    'refuel':('endurance','How should we replenish our fuel?'),
    'ship':('logistics','Where should available supplies be delivered?'),
    'route':('logistics','Which supply connection should we establish?'),
    'cancel-route':('logistics','Should we discontinue a supply route?'),
    'recon':('intelligence','What can we learn about another civilization?'),
    'reform':('government','How should we change our government?'),
    'research':('development','What capabilities should we develop?'),
    'move':('fleet','Where should we position our fleet?'),
}


def question_groups(actions, institution=False):
    groups={}
    for a in actions:
        kind=a.split(':',1)[0] if institution else a['kind']
        if kind=='wait':continue
        family,text=FAMILIES.get(kind,('unclassified:'+kind, 'What should we do with the available '+kind+' operation?'))
        q=groups.setdefault(kind,dict(kind=kind,family=family,question=text,alternatives=[],basis='native legal action',interestingness=None))
        q['alternatives'].append(a)
    return list(groups.values())


def entropy(counts):
    n=sum(counts.values())
    return -sum((v/n)*math.log2(v/n) for v in counts.values() if v) if n else None


def information(samples):
    """Descriptive plug-in entropy, separate decision episodes by actor role.
    Not causal information, not a learned ranking; show support and sparse groups.
    """
    output={}
    for role, rows in samples.items():
        counts=Counter(y for x,y in rows); groups=defaultdict(Counter)
        for x,y in rows:groups[x][y]+=1
        n=len(rows); h=entropy(counts)
        cond=sum(sum(c.values())/n*entropy(c) for c in groups.values()) if n else None
        output[role]=dict(episodes=n, actionCounts=dict(counts), contextGroups=len(groups), singletonGroups=sum(sum(c.values())==1 for c in groups.values()),
                          entropyBits=h, conditionalEntropyBits=cond, empiricalMutualInformationBits=max(0,h-cond) if n else None,
                          contextDefinition='captain: activity, expedition, observed action-kind set; institution: native legal non-wait kind set',
                          contexts=[dict(context=list(x),counts=dict(c)) for x,c in sorted(groups.items())])
    return output


def capture(native, data, aligned, folder):
    """One authoritative replay, every receipt, full native state and separate visible perspectives."""
    state=data['initial']; h=native.call('captain-legal',state=state,polity=0)['stateHash']
    by_index={a['index']:a['decision'] for a in aligned}; prior={}; last_notable={}; moments=[]; open_windows={}; windows=[]; scope=defaultdict(lambda:dict(opportunities=0, decisions=0, first=None, last=None, examples=[])); samples=defaultdict(list)
    decisions=data['captain-decisions']; episodes={(d['clock'],d['polity']):d for d in decisions}; seen_episodes=set()
    institution_status=Counter(); gaps=[]; counts=Counter(); frames=0
    def register(q, clock, frame, p, actor=None):
        k=q['kind']; s=scope[k]; s['opportunities']+=1
        s['first']=clock if s['first'] is None else min(s['first'],clock);s['last']=clock
        s['family']=q['family'];s['question']=q['question']
        if len(s['examples'])<5:s['examples'].append(dict(frame=frame,clock=clock,polity=p,actor=actor,alternatives=len(q['alternatives'])))
    def track_windows(p,frame,clock,questions):
        kinds={q['kind'] for q in questions}
        for key in [k for k in open_windows if k[0]==p and k[1] not in kinds]:
            row=open_windows.pop(key);row.update(endFrame=frame,endClock=clock,elapsedClocks=clock-row['startClock'],rightCensored=False);windows.append(row)
        for kind in sorted(kinds):
            if (p,kind) not in open_windows:open_windows[p,kind]=dict(polity=p,kind=kind,startFrame=frame,startClock=clock)
    def notable(p, frame, clock, delta, reasons):
        gap=clock-last_notable[p] if p in last_notable else None; last_notable[p]=clock
        moments.append(dict(frame=frame,clock=clock,polity=p,elapsedClocks=gap,reasons=reasons,delta=delta))
    with (folder/'observer-states.jsonl').open('w',encoding='utf-8') as obs, (folder/'participant-frames.jsonl').open('w',encoding='utf-8') as views, (folder/'institution-opportunities.jsonl').open('w',encoding='utf-8') as inst:
        for frame in range(len(data['journal'])+1):
            clock=state['origins']['clock']; following=data['journal'][frame] if frame<len(data['journal']) else None
            emit(obs,dict(frame=frame,stateHash=h,state=state,previousReceipt=data['journal'][frame-1] if frame else None)); frames+=1
            for p in range(len(state['polities'])):
                view=native.call('captain-view',state=state,polity=p)
                f=actor_features(view); delta=semantic_delta(prior[p],view) if p in prior else None
                qs=question_groups(view['legal']); reasons=[]
                track_windows(p,frame,clock,qs)
                if delta:
                    reasons=[k for k,v in delta.items() if v and k!='changedOperands']
                    if reasons:notable(p,frame,clock,delta,reasons)
                else:notable(p,frame,clock,None,['initial'])
                for q in qs:register(q,clock,frame,p)
                d=episodes.get((clock,p)); episode=None
                # At committed command's exact pre-state; for non-commands no exact decision frame recorded,
                # retain clock-level record separately rather than misalign it to a chosen frame.
                if following and following['op']=='captain-command' and following['args']['polity']==p:
                    episode=by_index[frame]; require(episode==d,'Captain alignment drift')
                    if episode['selected'] not in view['legal']:
                        counts['captainSelectedNotExactViewMatch']+=1
                    seen_episodes.add((clock,p));kind=episode['selected']['kind'];scope[kind]['decisions']+=1
                    samples['captain'].append(((f['phase'],str(f['expedition']),','.join(f['actionKinds'])),kind))
                emit(views,dict(frame=frame,clock=clock,polity=p,stateHash=h,view=view,features=f,delta=delta,questions=qs,decision=episode,selectedExactViewMatch=episode['selected'] in view['legal'] if episode else None,notable=bool(reasons) or delta is None))
                prior[p]=view
            if following and following['op']=='apply':
                a=following['args']; d=by_index[frame]; actor=a['actor']; legal=native.call('legal',state=state,actor=actor)
                require(set(a['keys']).issubset(legal['keys']),'Institution legal drift')
                require(a['key'] in a['keys'],'Selected institution order absent')
                qs=question_groups(legal['keys'],True)
                ranked={r['id']:r for r in d['ranking']['rows']}; outcomes=d['conditionalOutcomes']
                rows=[dict(key=k,recordedPolicyCandidate=k in a['keys'],ranked=k in ranked,rankFeasible=ranked.get(k,{}).get('feasible'),forecastPresent=k in outcomes) for k in legal['keys']]
                for q in qs:register(q,clock,frame,d['polity'],actor)
                kind=d['selected'].split(':',1)[0];scope[kind]['decisions']+=1
                samples[d['role']].append(((','.join(sorted({k.split(':',1)[0] for k in legal['keys'] if k!=WAIT})),),kind))
                flags=[]
                if not any(k!=WAIT for k in legal['keys']):flags.append('NO_NATIVE_NONWAIT')
                if not any(r['key']!=WAIT and r['rankFeasible'] is True for r in rows):flags.append('NO_RANKED_NONWAIT')
                if d['selected'] not in ranked:flags.append('SELECTED_OUTSIDE_RANKING')
                if d['selected'] not in outcomes:flags.append('SELECTED_WITHOUT_FORECAST')
                if d['selected']!=d['ranking']['selected']:flags.append('RANK_SELECTION_DIFFERS')
                for flag in flags:institution_status[(d['role'],flag)]+=1
                if flags:gaps.append(dict(frame=frame,clock=clock,polity=d['polity'],actor=actor,role=d['role'],flags=flags))
                emit(inst,dict(frame=frame,clock=clock,stateHash=h,actor=actor,polity=d['polity'],role=d['role'],nativeLegal=legal,recordedDecision=d,candidates=rows,questions=qs,flags=flags))
                counts['institutionOpportunities']+=1
            if following is None:break
            require(following['receipt']['before']==h,'Native pre-state mismatch')
            r=native.call(following['op'],state=state,stateHash=h,**following['args'])
            require(r['receipt']==following['receipt'] and r['stateHash']==following['receipt']['after'],'Native receipt mismatch')
            state,h=r['state'],r['stateHash'];counts['transitions']+=1
            if frame%100==99:print('SC29J2 REPLAY',frame+1,'/',len(data['journal']),flush=True)
    require(state==data['final'],'Native final state mismatch')
    require(len(seen_episodes)==sum(bool(d.get('selected')) for d in decisions),'Missing captain episode')
    for row in open_windows.values():
        row.update(endFrame=frames-1,endClock=state['origins']['clock'],elapsedClocks=state['origins']['clock']-row['startClock'],rightCensored=True);windows.append(row)
    save(folder/'capability-windows.json',sorted(windows,key=lambda x:(x['startFrame'],x['polity'],x['kind'])))
    # Open questions without an actionable answer are evidence, not fabricated commands.
    unresolved=[]
    for d in decisions:
        if d['reason']=='no-safe-mission-or-resupply':
            unresolved.append(dict(clock=d['clock'],polity=d['polity'],kind='endurance',question='How can we restore safe mission or resupply access?',basis='recorded captain abstention',evidence=d,frame=None))
    for g in gaps:
        if 'NO_NATIVE_NONWAIT' in g['flags'] or 'NO_RANKED_NONWAIT' in g['flags']:
            unresolved.append(dict(**g,kind='institution-feasibility',question='What meaningful operation is unavailable to this institution, and why?',basis='native legality and ranked feasibility comparison'))
    save(folder/'unresolved-questions.json',unresolved)
    save(folder/'captain-decision-episodes.json',decisions)
    save(folder/'notable-moments.json',moments);save(folder/'semantic-scope.json',dict(scope));save(folder/'capability-observations.json',gaps);save(folder/'information.json',information(samples))
    return dict(frames=frames, participantFrames=frames*len(state['polities']), nativeReplayVerified=counts['transitions'], institutionOpportunities=counts['institutionOpportunities'], notableMoments=len(moments), capabilityWindows=len(windows), unresolvedQuestionRecords=len(unresolved), scopeKinds=len(scope), committedCaptainEpisodes=len(seen_episodes), captainSelectedNotExactViewMatch=counts['captainSelectedNotExactViewMatch'], idleCaptainEpisodes=len(decisions)-len(seen_episodes), institutionalFlags=[dict(role=k[0],flag=k[1],count=v) for k,v in sorted(institution_status.items())], semanticScope=dict(scope))


def require(test,message):
    if not test:raise ValueError(message)


def inventory(root):
    # Explicit anchors only. Presence is not implementation or qualification.
    paths={'native-authority':'nanojev/tools/sc29a_origins.js','native-transport':'game_projects/space_captain/mcel_space_captain_play.py','economy':'nanojev/tools/sc29i_economy.js','intelligence':'game_projects/space_captain/tools/mcel_space_captain_origins_intelligence.py','mathematics':'nanojev/tools/sc29b_mathematics.py','replay':'game_projects/space_captain/mcel_space_captain_origins_replay.py','surface':'mcel_apps/space-captain/application.js','visualization':'game_projects/webgl-demo/web/scripts/mcel-space-captain-visualization.js','instruments':'mcel_apps/space-captain/instruments.json','application-contract':'mcel_apps/space-captain/mcel.app.json'}
    return {k:dict(path=v,sha256=hashlib.sha256((root/v).read_bytes()).hexdigest() if (root/v).is_file() else None,status='PRESENT_UNQUALIFIED' if (root/v).is_file() else 'ANCHOR_ABSENT') for k,v in paths.items()}


def generate(seed,clocks,folder,timeout):
    # Existing public smoke entrypoint; native report is separate from browser acceptance.
    cmd=[sys.executable,'-u','-m','game_projects.space_captain.tools.mcel_space_captain_smoke','--run','--origins','--seed',str(seed),'--clocks',str(clocks),'--browser-timeout','600']
    print('SC29J2 GENERATE',seed,clocks,flush=True)
    r=subprocess.run(cmd,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',timeout=timeout)
    (folder/f'generate-{seed}.log').write_text(r.stdout,encoding='utf-8')
    prefix='MCEL ORIGINS REPLAY REPORT '
    paths=[Path(line[len(prefix):].strip()) for line in r.stdout.splitlines() if line.startswith(prefix)]
    require(len(paths)==1,'Could not identify unique native campaign report; see generation log')
    native=paths[0].parent/'native';require((native/'report.json').is_file(),'Native source report absent')
    return native,dict(seed=seed,smokeExitCode=r.returncode,smokeReport=str(paths[0]),nativeSource=str(native))


def write_summary(folder,report,merged):
    lines=['# SC29J2 calibration capture','', 'Native trajectories; candidate question families, not a qualified game-surface design.','', '| Seed | Frames | Native receipts | Participant frames | Notable moments | Capability windows | Unresolved records |','|---:|---:|---:|---:|---:|---:|---:|']
    for r in report['runs']:
        lines.append('| {seed} | {frames} | {nativeReplayVerified} | {participantFrames} | {notableMoments} | {capabilityWindows} | {unresolvedQuestionRecords} |'.format(**r))
    lines+=['','## Observed action scope','','Opportunity counts include repeated frame exposures for captains and active decision opportunities for institutions; do not compare them as independent sample counts.','','| Action kind | Candidate question | Exposures | Decisions | Distinct seeds |','|---|---|---:|---:|---:|']
    for k,v in sorted(merged.items()):lines.append(f"| {k} | {v.get('question') or 'No question assigned'} | {v['opportunities']} | {v['decisions']} | {len(v['seeds'])} |")
    lines+=['','## Reconciliation','', 'Inspect capability-observations.json and unresolved-questions.json for native vs ranked gaps, and repository-anchors.json for explicit source anchors. An absent ranked action is not proof of an absent native system; a present source file is not proof of semantic qualification.','','## Next analysis','','Compare event intervals and capability windows, inspect conditional action entropy with its sample support, and derive candidate navigation/instrument requirements. Validate those candidates using human play and controlled modulation.']
    (folder/'summary.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,nargs='+',default=[],help='SC29I source ZIP or native/run directory')
    parser.add_argument('--seeds',type=int,nargs='+',default=[],help='Generate fresh runs through existing origins smoke command')
    parser.add_argument('--clocks',type=int,default=64);parser.add_argument('--generation-timeout',type=int,default=1200)
    args=parser.parse_args(argv);require(args.source or args.seeds,'Supply --source and/or --seeds');require(args.clocks>0,'Positive clocks required')
    from game_projects.space_captain.tools.mcel_space_captain_action_audit import align,load,source_identity
    from game_projects.space_captain.mcel_space_captain_play import Native
    folder=ROOT/'runtime/reports/space-captain/SC29J2-calibration'/datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S-%fZ');folder.mkdir(parents=True)
    report=dict(schema='sc29j2.semantic-calibration.v1',status='RUNNING',runs=[],generation=[],productionAdmitted=False,earlyIntelligenceQualified=False,fullL27Admitted=False,scope='native replay calibration; candidate questions, no learned priority or human usability qualification')
    print('SC29J2 REPORT',folder/'report.json',flush=True);save(folder/'report.json',report)
    try:
        sources=list(args.source)
        for seed in dict.fromkeys(args.seeds):
            path,g=generate(seed,args.clocks,folder,args.generation_timeout);sources.append(path);report['generation'].append(g);save(folder/'report.json',report)
        merged=defaultdict(lambda:dict(opportunities=0,decisions=0,seeds=[]));seen=set()
        for index,source in enumerate(sources):
            data=load(source);aligned=align(data);r=data['report'];identity=source_identity(r)
            require(all(x['match'] for x in identity.values()),'Source identity mismatch; exact SC29I engine required')
            fingerprint=hashlib.sha256(canon(data['journal']).encode()).hexdigest();require(fingerprint not in seen,'Duplicate trajectory is not independent evidence');seen.add(fingerprint)
            dest=folder/f"campaign-{index:02d}-seed-{r['seed']}";dest.mkdir()
            save(dest/'source-report.json',r);save(dest/'source-identity.json',identity)
            native=Native()
            try:result=capture(native,data,aligned,dest)
            finally:native.close()
            report['runs'].append(dict(seed=r['seed'],source=str(source),folder=dest.name,journalDigest=fingerprint,**result));save(folder/'report.json',report)
            for kind,s in result['semanticScope'].items():
                m=merged[kind];m['opportunities']+=s['opportunities'];m['decisions']+=s['decisions'];m['seeds']=sorted(set(m['seeds']+[r['seed']]));m['family']=s.get('family');m['question']=s.get('question')
        save(folder/'scope-across-campaigns.json',dict(merged));save(folder/'repository-anchors.json',inventory(ROOT))
        report['distinctSeeds']=sorted({r['seed'] for r in report['runs']});report['status']='CALIBRATION_CAPTURE_COMPLETE'
        write_summary(folder,report,merged)
    except BaseException as e:
        report['status']='FAILED';report['error']=f'{type(e).__name__}: {e}';raise
    finally:save(folder/'report.json',report);print('SC29J2',report['status'],folder/'report.json',flush=True)

if __name__=='__main__':main()
