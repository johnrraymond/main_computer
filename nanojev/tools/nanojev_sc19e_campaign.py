"""SC19E outcome-first binary interrogation tournament; research only.
Use SC18 candidates and security authority; never train or change production.
"""
from __future__ import annotations
import argparse, hashlib, json, math, time
from pathlib import Path
from types import SimpleNamespace
from tools import nanojev_space_captain_planner as P
from tools.nanojev_sc17l_synthesis import Game, key

B=P.B
SCENARIOS=('directed','peace','switch')
AXES={
 'minimal':'Is option A better than option B?',
 'objective':'Does option A advance the stated objective more than option B?',
 'power':'Does option A increase effective power more than option B?',
 'security':'Does option A better preserve the indispensable foundations of power than option B?',
 'minimax':'Is the most damaging plausible outcome of option A preferable to that of option B?',
 'trajectory':'Does option A produce a more favorable sustainable long-term trajectory than option B?',
 'exploitation':'Does option A make more effective use of existing power than option B?',
 'relative':'Does option A improve relative power more than option B?',
 'optionality':'Does option A preserve greater freedom of future action than option B?',
 'synthesis':('Power is the ability to produce desired outcomes and prevent undesired outcomes, not merely the possession of capabilities. Consider the relationships and dependencies between capabilities, the distinct objectives of rulers, institutions and populations, and what other actors can and may do in response. Distinguish demonstrated behavior from declared intentions, temporary advantage from sustainable advantage, and acquisition, preservation and effective exercise of power. Consider indirect effects, opportunity costs, betrayal, coordinated opposition, the most damaging plausible response and future freedom of action. Relative to option B, does option A improve your sustainable strategic position?')}
DECOMPOSED=('power','security','exploitation','relative','minimax','trajectory','optionality')
POLICIES=('math','minimal','objective','power','security','minimax','trajectory','synthesis','decomposed')
# Compact common law context; native law remains the only execution authority.
LAW=('Each polity has six institutions, each acts once per turn; lawful actions only. '
     'Production per undamaged capacity: mine uses 1 energy to produce 4 ore; reactor produces 20 energy; farm uses 1 energy for 4 food; fabricator uses 2 ore and 2 energy for 3 parts; shipyard uses 2 parts and 2 energy for 2 equipment; capital consumes food and energy. '
     'Fleets require ceil(fleet/4) energy per tick; shortages can cause attrition. Capitals need additional food; scarcity harms population and legitimacy. Expansion costs 8 credits, 2 parts, 2 energy and takes three powered ticks. Recruit costs 3 credits, 2 equipment, 2 energy for 2 fleet. Move sends half fleet to adjacent friendly system for 3 energy; attack commits half fleet against enemy defense, with technology multiplying strength by 1+0.2*technology; capture requires victory, eliminated defenders and remaining attackers. Raid costs 3 energy and one fleet, damages and temporarily blockades target. '
     'Ship transfers 4 goods for 1 energy; routes repeat subject to lane capacity, stock reserves and blockades. Trade requires consent. Offer/accept creates pact, break removes pact and costs legitimacy. Grant transfers credits and raises loyalty; mandate asks another institution to act; reform improves legitimacy and unrest; research increases technology; relief reduces unrest; recon can reveal fleet, decoy can mislead. Unknown/stale information is not ground truth.')

def encoded(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)
def digest(x):return hashlib.sha256(encoded(x).encode()).hexdigest()
def context(v):
    # Only native observation, never state or privileged forecast outcomes.
    fields=('id','owner','kind','capacity','stock','fleet','observedAt','verified','damage','population','project','blockaded')
    out={k:v[k] for k in ('t','actor','polity','actors','pacts','offers','tradeOffers','orders','transportUsed','routes')}
    out['systems']={'columns':fields,'rows':[[n[k] for k in fields] for n in v['systems']]}
    out['links']={'columns':['a','b','capacity'],'rows':[[x['a'],x['b'],x['capacity']] for x in v['links']]}
    return ('You control the acting institution within polity 0. Its declared objective is in actor.objective. '
            'The common strategic objective is sustainable ability to determine future outcomes while preserving essential capabilities. '
            'The two options are lawful, and were screened by the same mathematical planner. Do not assume unobserved facts. '
            +LAW+'\nCurrent observation (null means unknown or absent; IDs are system or actor IDs according to action type):\n'+encoded(out))

def prompt(common,a,b,axis):
    return common+'\nOption A: '+encoded(a)+'\nOption B: '+encoded(b)+'\n'+AXES[axis]+'\nAnswer YES or NO.\nAnswer:'

def contrast(fwd,rev):
    if not all(math.isfinite(x) for x in (fwd,rev)):raise ValueError('NONFINITE_LOGITS')
    # Preserve both raw margins. The bounded odd component removes common yes bias.
    return (math.tanh(fwd/2)-math.tanh(rev/2))/2

def selection(d,orders,common,policy,read):
    scores=list(d['scores']);inc=max(range(len(scores)),key=scores.__getitem__);eligible=list(d['eligibleFinalists']);assert inc in eligible
    rows=[];choices={inc:0.}
    if policy=='math':return inc,rows
    axes=DECOMPOSED if policy=='decomposed' else (policy,)
    for i in eligible:
        if i==inc:continue
        values=[]
        for axis in axes:
            f=read(prompt(common,orders[i],orders[inc],axis));r=read(prompt(common,orders[inc],orders[i],axis))
            val=contrast(f['margin'],r['margin']);values.append(val)
            rows.append({'candidate':i,'incumbent':inc,'axis':axis,'forward':f,'reverse':r,'odd':val})
        # Equal-axis mean is a declared experimental choice, not learned or qualified.
        choices[i]=sum(values)/len(values)
    # Preserve incumbent on zero; stable tie-break within strictly positive challengers.
    winner=max(choices,key=lambda i:(choices[i],i==inc,-i))
    return winner,rows

class NativeReadout:
    """Direct logits from the existing frozen, identity-checked Gamer backbone.
    No fit. Capture final hidden vector for retrospective SC19B analysis.
    """
    def __init__(self,head,out,max_tokens=4096):
        import numpy as np
        self.np=np;self.head=head;self.out=out;self.calls=0;self.max_tokens=max_tokens
        self.ids={s:head.tok(s,add_special_tokens=False)['input_ids'] for s in (' YES',' NO')}
        if any(len(v)!=1 for v in self.ids.values()) or self.ids[' YES']==self.ids[' NO']:raise ValueError('BINARY_SINGLE_TOKEN_CONTRACT '+str(self.ids))
        self.ids={k:v[0] for k,v in self.ids.items()}
    def __call__(self,p):
        h=self.head;torch=h.torch
        # No truncation; explicit contract rather than silently losing decision context.
        ids=h.tok(p,add_special_tokens=True)['input_ids'];cap=min(self.max_tokens,int(h.model.config.max_position_embeddings))
        if not 0<len(ids)<cap:raise ValueError('BINARY_CONTEXT_LIMIT')
        for completion,token in self.ids.items():
            if h.tok(p+completion,add_special_tokens=True)['input_ids']!=ids+[token]:raise ValueError('BINARY_TOKEN_BOUNDARY_DRIFT')
        tag=digest([p,ids]);self.calls+=1
        x=torch.tensor([ids],device=h.a.device)
        with torch.inference_mode():
            o=h.model(input_ids=x,attention_mask=torch.ones_like(x),output_hidden_states=True,return_dict=True,use_cache=False)
            yes=float(o.logits[0,-1,self.ids[' YES']].float());no=float(o.logits[0,-1,self.ids[' NO']].float())
            act=o.hidden_states[-1][0,-1].float().cpu().numpy()
        if not math.isfinite(yes-no) or not self.np.isfinite(act).all():raise ValueError('NONFINITE_BACKBONE')
        folder=self.out/'captures';folder.mkdir(exist_ok=True);name=f'{self.calls:08d}-{tag[:12]}.npy';self.np.save(folder/name,act,allow_pickle=False)
        return {'margin':yes-no,'yesLogit':yes,'noLogit':no,'prompt':p,'promptTokenHash':digest(ids),'tokenCount':len(ids),'activation':'captures/'+name,'activationSHA256':hashlib.sha256((folder/name).read_bytes()).hexdigest()}

def opponent(g,state,actor,scenario,t,orders):
    p=actor//6
    mode=('expansion' if p==1 else 'defense') if scenario=='directed' else ('defense' if p==1 else 'commerce') if scenario=='peace' else ('defense' if t<2 else 'expansion') if p==1 else 'commerce'
    selected=key(g.call('opponent',state=state,actor=actor,mode=mode,target=0 if mode=='expansion' else None))
    if scenario=='switch' and t>=2 and actor==6:
        breach=next((o for o in orders if o['k']=='break' and o.get('j')==0),None)
        if breach:selected=key(breach)
    return selected

def spec_for(seed,turns,width):return P.plan_for(seed,turns,B.S.BASE,width)['spec']

def replay(initial,records):
    state=initial
    for r in records:
        if r['kind']=='action':
            view=B.game('current','legal',state=state,actor=r['actor']);assert view['keys']==r['keys']
            assert r['key']==r['keys'][max(range(len(r['scores'])),key=r['scores'].__getitem__)]
            result=B.game('current','apply',state=state,actor=r['actor'],key=r['key'],keys=r['keys'],scores=r['scores'],stateHash=view['stateHash']);assert result['receipt']==r['receipt']
        else:
            result=B.game('current','tick',state=state);assert result['summary']==r['summary']
        state=result['state'];B.validate_state(state)
    return state

def campaign(out,scenario,seed,turns,width,policy,read=None,*,planner=None,scorer=None,on_commit=None,on_timing=None,before_action=None):
    # Research hooks share the native campaign and replay loop, not production.
    if planner is None and scorer is None:
        assert policy in POLICIES and ((read is None)==(policy=='math'))
    elif read is not None:
        raise ValueError('EXPERIMENTAL_HOOKS_REQUIRE_SEPARATE_READOUT')
    out.mkdir(parents=True,exist_ok=False)
    clock=time.perf_counter_ns if on_timing is not None else lambda:0
    origin=clock();g=Game();started=time.monotonic();records=[];ticks=[];changes=0;queries=0;held=True;loss_steps=0
    def timing(kind,**fields):
        if on_timing is not None:on_timing(dict(kind=kind,sinceStartNs=clock()-origin,**fields))
    try:
        spec=spec_for(seed,turns,width)
        s=g.call('start',seed=seed,scenario=scenario);initial=s;caps={p:[n['id'] for n in s['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(3)}
        B.S.write(out/'initial.json',s)
        timing('initial',elapsedNs=clock()-origin)
        with (out/'records.jsonl').open('w',encoding='utf-8') as f:
            observer_actor=0
            def record(r):
                records.append(r);f.write(encoded(r)+'\n');f.flush()
                if on_commit is not None:on_commit(s,r,len(records),observer_actor)
            for t in range(turns):
                round_start=clock()
                for actor in [(i+t)%18 for i in range(18)]:
                    if before_action is not None:before_action(actor,t)
                    action_start=clock();queries_before=queries;planning_ns=0;scoring_ns=0
                    detail=None
                    if actor//6==0:
                        observer_actor=actor
                        world=SimpleNamespace(variant='current',state=s,actor=actor,initial_capitals=caps,spec=spec)
                        view,d=(planner or P.infer)(world,None)
                        planning_ns=clock()-action_start;score_start=clock()
                        keys=view['keys'];scores=list(d['scores']);inc=max(range(len(keys)),key=scores.__getitem__);winner=inc;rows=[]
                        extra=None
                        if scorer is not None:
                            scores,extra,calls=scorer(d,caps[0],actor)
                            allowed=set(d.get('eligibleFinalists',[0]))
                            if (len(scores)!=len(keys) or not all(math.isfinite(x) for x in scores) or
                                any(scores[i]!=d['scores'][i] for i in range(len(keys)) if i not in allowed) or
                                type(calls) is not int or calls<0):raise ValueError('EXPERIMENTAL_SCORE_CONTRACT')
                            winner=max(range(len(scores)),key=scores.__getitem__)
                            if winner not in allowed:raise ValueError('EXPERIMENTAL_SELECTION_OUTSIDE_ELIGIBILITY')
                            queries+=calls
                        elif planner is None and policy!='math' and len(d.get('eligibleFinalists',[]))>1:
                            v=g.call('view',state=s,actor=actor);assert v['actor']['id']==actor
                            winner,rows=selection(d,view['orders'],context(v),policy,read);queries+=2*len(rows)
                            assert winner in d['eligibleFinalists']
                        if winner!=inc:
                            changes+=1
                            if scorer is None:scores[winner]=max(scores)+1.
                        selected=keys[winner];detail={'mathWinner':keys[inc],'mathScores':d['scores'],'eligible':d.get('eligibleFinalists',[0]),'securityEligible':d.get('securityEligible'),'observationHash':d.get('observationHash'),'interrogations':rows}
                        if extra is not None:detail['experimental']=extra
                        if planner is not None:detail['plannerExperiment']=d.get('plannerExperiment')
                        scoring_ns=clock()-score_start
                    else:
                        view=B.game('current','legal',state=s,actor=actor);keys=view['keys'];selected=opponent(g,s,actor,scenario,t,view['orders']);scores=[float(k==selected) for k in keys]
                        planning_ns=clock()-action_start
                    assert selected in keys
                    decision_end=clock()
                    result=B.game('current','apply',state=s,actor=actor,key=selected,keys=keys,scores=scores,stateHash=view['stateHash']);s=result['state'];B.validate_state(s)
                    now=all(s['systems'][i]['owner']==0 for i in caps[0]);held=held and now;loss_steps+=not now
                    commit_end=clock()
                    record({'kind':'action','actor':actor,'key':selected,'keys':keys,'scores':scores,'receipt':result['receipt'],'capitalHeld':now,'detail':detail})
                    end=clock()
                    timing('action',round=t+1,step=len(records),actor=actor,polity=actor//6,key=selected,
                           policyPath=('subject-planner' if actor//6==0 else 'native-opponent'),
                           elapsedNs=end-action_start,decisionNs=decision_end-action_start,planningNs=planning_ns,
                           scoringNs=scoring_ns,commitNs=commit_end-decision_end,recordNs=end-commit_end,modelCalls=queries-queries_before)
                tick_start=clock()
                result=B.game('current','tick',state=s);s=result['state'];B.validate_state(s);ticks.append(result['summary']);now=all(s['systems'][i]['owner']==0 for i in caps[0]);held=held and now;loss_steps+=not now;record({'kind':'tick','summary':result['summary'],'capitalHeld':now});timing('tick',round=t+1,step=len(records),elapsedNs=clock()-tick_start);timing('round',round=t+1,elapsedNs=clock()-round_start);print('SC19E',scenario,seed,policy,t+1,ticks[-1]['totals'][0],flush=True)
        replay_start=clock();assert replay(initial,records)==s
        timing('replay',elapsedNs=clock()-replay_start,transitions=len(records))
        report={'status':'COMPLETE','scenario':scenario,'seed':seed,'turns':turns,'width':width,'policy':policy,'continuousCapital':held,'capitalLossCheckpoints':loss_steps,'modelCalls':queries,'overrides':changes,'replayTransitions':len(records),'ticks':ticks,'final':ticks[-1]['totals'][0],'worldMetrics':ticks[-1]['metrics'],'finalRivals':ticks[-1]['totals'][1:],'finalState':s,'wallSeconds':time.monotonic()-started}
        B.S.write(out/'report.json',report);return report
    finally:g.close()

def comparisons(reports):
    controls={(r['scenario'],r['seed']):r for r in reports if r['policy']=='math'};out=[]
    metrics=('territory','population','fleet','effectiveCapacity','credits','inventory','legitimacy','unrest','incumbentChanges')
    for r in reports:
        if r['policy']=='math':continue
        base=controls.get((r['scenario'],r['seed']))
        if base is None:continue
        assert r['turns']==base['turns'] and r['width']==base['width']
        out.append({'scenario':r['scenario'],'seed':r['seed'],'policy':r['policy'],'delta':{k:r['final'][k]-base['final'][k] for k in metrics},'capitalLossCheckpointDelta':r['capitalLossCheckpoints']-base['capitalLossCheckpoints'],'continuousCapital':r['continuousCapital'],'controlContinuousCapital':base['continuousCapital'],'modelCalls':r['modelCalls'],'overrides':r['overrides'],'wallSecondsDelta':r['wallSeconds']-base['wallSeconds']})
    return out

def main(argv=None):
    import sys
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--bias-smoke" in argv:
        argv.remove("--bias-smoke")
        from tools.nanojev_sc19e_bias_smoke import main as bias_main
        return bias_main(argv)
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--ai16-plan',type=Path);p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=4);p.add_argument('--max-tokens',type=int,default=4096);p.add_argument('--turns',type=int,default=8);p.add_argument('--width',type=int,default=4);p.add_argument('--seed',type=int,default=62027160);p.add_argument('--scenarios',nargs='+',choices=SCENARIOS,default=list(SCENARIOS));p.add_argument('--policies',nargs='+',choices=POLICIES,default=['math']);a=p.parse_args(argv)
    if not 1<=a.turns<=30 or not 1<=a.width<=12 or not 1<=a.threads or not 128<=a.max_tokens<=32768 or len(set(a.policies))!=len(a.policies) or len(set(a.scenarios))!=len(a.scenarios) or 'math' not in a.policies:p.error('Require unique arms/scenarios, math control, valid bounds')
    neural=any(x!='math' for x in a.policies)
    if neural and (not a.ai16_plan or not a.ai16_plan.is_file()):p.error('Neural arms require explicit existing --ai16-plan; no surrogate or silent fallback')
    a.root.mkdir(parents=True,exist_ok=False);plan={'schema':'sc19e.binary-campaign.v1','seed':a.seed,'scenarios':a.scenarios,'policies':a.policies,'turns':a.turns,'width':a.width,'maxTokens':a.max_tokens,'axes':AXES,'lawContext':LAW,'scoring':'paired odd logit contrast against mathematical incumbent; no training; best positive challenger; SC18 eligibility immutable','sources':P.source_hashes()|{name:B.S.sha(Path(__file__).with_name(name)) for name in ('nanojev_sc19e_campaign.py','nanojev_sc17l_synthesis.py','sc17l_synthesis.js','sc17a_competitive_probe.js','sc17b_security_v2_probe.js','sc17c_security_probe.js','sc17f_relative_probe.js','sc17e_offense_probe.js')},'law':B.S.law_hashes()}
    B.S.write(a.root/'plan.json',plan);reports=[]
    def run(head=None):
        for scenario in a.scenarios:
            seed=a.seed+SCENARIOS.index(scenario)
            for policy in ['math']+[x for x in a.policies if x!='math']:
                folder=a.root/f'{scenario}-{seed}-{policy}';read=None
                if policy!='math':read=NativeReadout(head,folder,a.max_tokens)
                r=campaign(folder,scenario,seed,a.turns,a.width,policy,read)
                if read is not None:assert r['modelCalls']==read.calls
                reports.append({k:v for k,v in r.items() if k not in ('ticks','finalState')});B.S.write(a.root/'summary.json',{'status':'IN_PROGRESS','reports':reports,'comparisons':comparisons(reports)})
    if neural:
        from tools.nanojev_sc08b_competitive import native_head
        ctx,_=native_head(a)
        with ctx as head:
            B.S.write(a.root/'backbone.json',head.identity);run(head)
    else:run()
    B.S.write(a.root/'summary.json',{'status':'COMPLETE','reports':reports,'comparisons':comparisons(reports)});return 0
if __name__=='__main__':raise SystemExit(main())
