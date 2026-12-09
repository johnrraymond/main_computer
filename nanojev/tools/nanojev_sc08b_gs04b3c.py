"""GS04B3C: universe-crossfit commerce coordination bakeoff; no new neural calls."""
from __future__ import annotations
import argparse,json,subprocess,traceback
from pathlib import Path
from contextlib import ExitStack
import numpy as np
from tools import nanojev_sc08b_gs04b3b as M
A0=M.A0; X=M.X; B=M.B; R=M.R; need=M.need
JS=Path(__file__).with_name('sc08b_gs04b3c.js')
SCHEMA='nanojev.gs04b3c.commerce-coordination.v1'
SCREEN_PLAN='b22f140ace15d8014e0435536280a6eb69e33c2998a88e6b56108dfab864380f'
GOODS=('food','energy'); SHUFFLES=32; LAMBDA=.1
MODES=('linear','contextual','trajectory','multidomain')
TARGETS=('utility','joint')
# Explicit features, all high=desirable; relative midranks avoid unlike units.
BASE=('population','foodCover','energyCover','foodDeficit','energyDeficit','fleet')
TREND=('foodNet','energyNet','foodRunway','energyRunway','foodBalance','energyBalance','foodDistribution','energyDistribution','populationPath','fleetPath')
DOMAIN=('military','economic','utility','capitalHeld','territory')

def log(*a):print('GS04B3C',*a,flush=True)
def invoke(state,actor,keys,capitalIDs):
    p=subprocess.run(['node',str(JS)],input=json.dumps(dict(state=state,actor=actor,keys=keys,capitalIDs=capitalIDs),allow_nan=False).encode(),stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=300)
    need(p.returncode==0,'TRACE_FAILED '+p.stderr.decode('utf8','replace')[-3000:]);return json.loads(p.stdout)
def sums(ns,g,k):return sum(n[k][g] for n in ns)
def local(s,ids):return [n for n in s['systems'] if n['id'] in ids]
def cover(n,g):
    d=n['demand'][g];return min(8.,n['stock'][g]/d) if d else 8.
def shortage(n,g):return max(0.,n['demand'][g]-n['stock'][g])
def mean(xs):return float(np.mean(xs)) if len(xs) else 0.
def trace_features(t,ids):
    z=t['trace'];need(len(z)==5,'TRACE_LENGTH_DRIFT');end=z[-1];caps=local(end,ids)
    out={'population':end['capitalPopulation'],'fleet':end['capitalFleet'],'populationPath':mean([s['capitalPopulation'] for s in z[1:]]),'fleetPath':mean([s['capitalFleet'] for s in z[1:]]),'military':end['vector'][1],'economic':end['vector'][3],'utility':end['utility'],'capitalHeld':end['minCapitalHeld'],'territory':end['minTerritory']}
    # Observe net stock movement from the actual law, including actions and routes.
    # No fabricated gross imports/exports: this is realized net flow under the continuation.
    for g in GOODS:
        stocks=[sums(local(s,ids),g,'stock') for s in z];net=(stocks[-1]-stocks[0])/4
        demand=sums(caps,g,'demand');prod=sums(caps,g,'production');
        out[g+'Cover']=mean([cover(n,g) for n in caps]);out[g+'Deficit']=-sum(shortage(n,g) for n in end['systems']);out[g+'Net']=net
        out[g+'Runway']=0. if not caps else min(8.,stocks[-1]/(-net)) if net<0 else 8.
        out[g+'Balance']=prod-demand
        # A local demand deficit remains a deficit even with excess at another system.
        out[g+'Distribution']=-mean([sum(shortage(n,g) for n in s['systems']) for s in z[1:]])
    return out

def context(initial,ids):
    caps=local(initial,ids);need(caps,'NO_OWN_CAPITAL')
    # Continuous context, not a crisis classifier. Bounded factors defined before fitting.
    return np.asarray([mean([1/(1+cover(n,g)) for n in caps]) for g in GOODS]+[mean([1/(1+cover(n,g)) for n in initial['systems']]) for g in GOODS],float)

def check_trace(t,old):
    need(old['status']=='OK','PARENT_FORECAST_INCOMPLETE')
    for j,k in ((1,0),(4,1)):
        x=t['trace'][j];y=old['checkpoints'][k];need(all(x[a]==v for a,v in y.items()),'AUDIT_TRACE_PARITY_DRIFT')

def build(q,p,d,trace):
    keys=d['legalKeys'];ids=q['request']['capitalIDs'];need(d['actor']==5 and p['role']=='commerce' and d['appliedPolicy']=='AB','ROLE_DRIFT')
    need([z['key'] for z in p['candidates']]==keys==[z['key'] for z in trace['candidates']],'CANDIDATE_DRIFT');need(len(keys)>0,'EMPTY_LEGAL_SET')
    need(keys[int(np.argmax(d['scores']))]==d['selected']==p['selected'],'AB_PARITY_DRIFT')
    f=[];ex=[]
    for c,z in zip(p['candidates'],trace['candidates']):
        need(len(z['forecast'])==len(c['forecast'])==2,'HYPOTHESIS_COUNT_DRIFT');check_trace(z['truth'],c['truth'])
        for h,o in zip(z['forecast'],c['forecast']):check_trace(h,o)
        v=[trace_features(h,ids) for h in z['forecast']];f.append({k:mean([a[k] for a in v]) for k in v[0]});ex.append(trace_features(z['truth'],ids))
    # Only observable initial own systems are used for context. Enforce equality with the archived observation.
    own=[n for n in p['observation']['systems'] if n['owner']==p['observation']['actor']['p']];actual=trace['initial']['systems'];need([n['id'] for n in own]==[n['id'] for n in actual] and all(all(n['stock'][g]==v['stock'][g] for g in GOODS) for n,v in zip(own,actual)),'OBSERVABLE_CONTEXT_DRIFT')
    # Compare context to both independently reconstructed observation-only initial states.
    for z in trace['candidates'][:1]:
        for h in z['forecast']:need(h['trace'][0]['systems']==actual,'HYPOTHESIS_OWN_STATE_DRIFT')
    anchor=keys.index(d['selected']);depletion=[max(0.,-f[anchor][g+'Net']) for g in GOODS]
    c={'id':q['id'],'seed':q['spec']['seed'],'world':q['spec']['id'],'keys':keys,'AB':d['scores'],'anchor':anchor,'forecast':{k:[v[k] for v in f] for k in f[0]},'exact':{k:[v[k] for v in ex] for k in ex[0]},'context':context(trace['initial'],ids).tolist()+[v/(1+v) for v in depletion]}
    return c

def matrix(c,mode,kind='forecast',perm=None):
    v=c[kind];ab=B.centered(c['AB']);fields=BASE if mode in ('linear','contextual') else (*BASE,*TREND) if mode=='trajectory' else (*BASE,*TREND,*DOMAIN)
    x=np.column_stack([B.centered(v[k]) for k in fields]);
    if perm is not None:x=x[perm]
    # All modes retain AB as an input. Interactions use continuous observed scarcity.
    cols=[ab[:,None],x]
    if mode in ('contextual','trajectory','multidomain'):
        for factor in c['context']:cols.append(np.column_stack([ab,x])*float(factor))
    return np.column_stack(cols)
def target(c,kind):
    y=B.centered(c['exact']['utility'])
    if kind=='utility':return y
    # Explicit alternative target, equal rank weight to strategic utility and local sustainability.
    # Sustainability block averages four measurements; no new game-law utility is asserted.
    s=np.mean([B.centered(c['exact'][k]) for k in ('population','fleet','foodCover','energyCover')],axis=0)
    return .5*y+.5*s

def fit(cases,mode,tgt,kind='forecast',shuffle=False):
    groups=[]
    for c in cases:
        perm=permutation(c,0) if shuffle else None;groups.append((matrix(c,mode,kind,perm),target(c,tgt)))
    # Equal decision weighting, same ridge regularizer used by B2B.
    return B.ridge(groups)
def permutation(c,i):return np.random.default_rng(c['seed']*31+sum(map(ord,c['id']))+100003*i).permutation(len(c['keys']))
def fixed(c,kind='forecast',perm=None):
    v=np.mean([B.centered(c[kind][k]) for k in BASE],axis=0)
    if perm is not None:v=v[perm]
    return B.centered(c['AB'])+.5*B.centered(v)
def outcome(c,p,s):return M.outcome(c,p,s)
def outcome_cache(c,p):
    n=len(c['keys']);out=[]
    for i in range(n):
        v=np.zeros(n);v[i]=1.;z=outcome(c,p,v);z.pop('scores');out.append(z)
    def evaluate(scores,retain=True):
        s=R.stable(scores);v=dict(out[int(np.argmax(s))]);return v|{'scores':s.tolist()} if retain else v
    return evaluate
def scores(c,coefs):
    out={'AB':c['AB'],'fixed':fixed(c),'privileged-fixed':fixed(c,'exact')}
    # Preserve the historical population-only arm as a comparison.
    out['fixed-population']=B.centered(c['AB'])+.5*B.centered(c['forecast']['population'])
    for mode in MODES:
        for tgt in TARGETS:
            k=mode+'-'+tgt;out[k]=matrix(c,mode)@coefs[k];out['privileged-'+k]=matrix(c,mode,'exact')@coefs['privileged-'+k];out['shuffled-'+k]=matrix(c,mode,perm=permutation(c,0))@coefs['shuffled-'+k]
    return out

def train(cases):
    out={}
    for mode in MODES:
        for tgt in TARGETS:
            k=mode+'-'+tgt;out[k]=fit(cases,mode,tgt);out['privileged-'+k]=fit(cases,mode,tgt,'exact');out['shuffled-'+k]=fit(cases,mode,tgt,shuffle=True)
    return out

def summarize(ds):
    out={}
    for k in ds[0]['arms']:
        a=[d['arms'][k] for d in ds];s=[v['suffixDeltaFromAB'] for v in a if v['suffixDeltaFromAB'] is not None]
        out[k]={'positions':len(a),'meanUtilityRegret':mean([v['utilityRegret'] for v in a]),'meanPopulationRegret':mean([v['populationRegret'] for v in a]),'meanTerminalDeltaFromAB':{g:mean([v['deltaFromAB'][g] for v in a]) for g in a[0]['deltaFromAB']},'avoidableCapitalLosses':sum(v['avoidableCapitalLoss'] for v in a),'avoidableTerritoryLosses':sum(v['avoidableTerritoryLoss'] for v in a),'suffixComparable':len(s),'suffixPopulationImproved':sum(v['capitalPopulation']>0 for v in s),'suffixPopulationWorse':sum(v['capitalPopulation']<0 for v in s),'meanSuffixDeltaFromAB':{g:mean([v[g] for v in s]) for g in s[0]} if s else None}
    return out

def assess(cases,positions):
    need(len(cases)==len(positions) and len({c['id'] for c in cases})==len(cases),'CASE_SET_DRIFT');seeds=sorted({c['seed'] for c in cases});need(len(seeds)==2,'TWO_SEED_REQUIRED');ds=[];folds={}
    for seed in seeds:
        tr=[c for c in cases if c['seed']!=seed];te=[(c,p) for c,p in zip(cases,positions) if c['seed']==seed];coef=train(tr);folds[str(seed)]={'fitSeeds':sorted({c['seed'] for c in tr}),'fitPositions':len(tr),'examPositions':len(te),'coefficients':{k:v.tolist() for k,v in coef.items()}}
        for c,p in te:
            evaluate=outcome_cache(c,p);opts=scores(c,coef);arms={k:evaluate(v) for k,v in opts.items()};sh={}
            for k in ('fixed','fixed-population',*(m+'-'+t for m in MODES for t in TARGETS)):
                permuted=[]
                for j in range(SHUFFLES):
                    perm=permutation(c,j)
                    if k=='fixed':v=fixed(c,perm=perm)
                    elif k=='fixed-population':v=B.centered(c['AB'])+.5*B.centered(c['forecast']['population'])[perm]
                    else:v=matrix(c,k.rsplit('-',1)[0],perm=perm)@coef[k]
                    permuted.append(evaluate(v,False))
                sh[k]=permuted
            ds.append({'id':c['id'],'seed':seed,'world':c['world'],'arms':arms,'shuffledInference':sh})
    overall=summarize(ds);by={str(seed):summarize([d for d in ds if d['seed']==seed]) for seed in seeds};gates={}
    for k in ('fixed','fixed-population',*(m+'-'+t for m in MODES for t in TARGETS)):
        a=overall[k];ab=overall['AB'];s=a['meanSuffixDeltaFromAB'];newloss=[d['id'] for d in ds if any(d['arms'][k][g] and not d['arms']['AB'][g] for g in ('avoidableCapitalLoss','avoidableTerritoryLoss'))];shuffle=mean([v['utilityRegret'] for d in ds for v in d['shuffledInference'][k]])
        checks={'utilityImproved':a['meanUtilityRegret']<ab['meanUtilityRegret']-R.EPS,'populationImproved':a['meanPopulationRegret']<ab['meanPopulationRegret']-R.EPS,'noWorseUtilitySeed':all(v[k]['meanUtilityRegret']<=v['AB']['meanUtilityRegret']+R.EPS for v in by.values()),'noWorsePopulationSeed':all(v[k]['meanPopulationRegret']<=v['AB']['meanPopulationRegret']+R.EPS for v in by.values()),'beatsShuffleUtility':a['meanUtilityRegret']<shuffle-R.EPS,'noNewAvoidableLoss':not newloss,'allSuffixComparable':a['suffixComparable']==len(ds),'suffixPopulationNotWorse':s is not None and a['suffixPopulationWorse']==0,'suffixEnergyNotWorseOnAverage':s is not None and s['capitalEnergy']>=-R.EPS,'suffixFoodNotWorseOnAverage':s is not None and s['capitalFood']>=-R.EPS}
        gates[k]={'shuffledMeanUtilityRegret':shuffle,'checks':checks,'developmentCandidate':all(checks.values()),'newAvoidableLossCases':newloss}
    eligible=[k for k,v in gates.items() if v['developmentCandidate']];selected=min(eligible,key=lambda k:(overall[k]['meanUtilityRegret'],overall[k]['meanPopulationRegret'],k)) if eligible else None
    final=train(cases);return {'decisionResults':overall,'bySeed':by,'folds':folds,'gates':gates,'selectedForFreshQualification':selected,'frozenCoefficients':None if selected is None or selected.startswith('fixed') else final[selected].tolist(),'decisions':ds,'liveAdmitted':False,'survivalQualified':False}

LIMITS=[
 'Retrospective development: 24 commerce positions, four correlated trajectories, two seed groups. Each held-out group is excluded from coefficient fitting; choosing a candidate after crossfit does not constitute independent qualification.',
 'Existing AB scores and actual sealed audit receipts retained for every legal action. No new GPU evaluations, backbone training or changes to game laws. Each complete position is checkpointed; finite bakeoff has no manual call-budget pauses.',
 'Nominal full-operation demand uses unchanged exported recipes, effective capacity, capital food consumption, fleet maintenance and active project requirements. Coverage is capped at eight turns; it is not a guaranteed duration. Net stock movement includes all realized production, consumption, actions and transfers in the authored conditional rollout. Gross realized imports/exports are not separately identified. Distribution is summed local deficits, not aggregate inventory.',
 'Observation-only features must reproduce archived forecast checkpoints; privileged exact replay is used for labels and separately named controls only. Four ticks use original institutional/mobilization continuation, not a prediction of actual neural play. Recorded-suffix comparisons keep later archived orders fixed; illegal suffixes are reported, not substituted.',
 'Context interactions use the acting polity’s observable capital and system stock coverage, plus forecast depletion pressure under the AB-preferred action. These are continuous variables, not a classifier. Both original utility rank target and explicitly experimental equal-rank joint utility/sustainability target are compared. Ridge .1, equal weight per decision; no learned emergency trigger or scripted order. All coefficients are learned on training seeds only, then frozen on held-out seeds. No automatic production admission.',
 'The development gate requires better mean utility and population regret, no worse seed in either, lower utility regret than shuffled advice, no new avoidable territorial/capital losses, complete comparable suffixes, no suffix population regression, and nonnegative mean suffix food and energy changes. Candidate selection is deterministic among passing arms; no passing arm means stop and report.'
]

def verify_parent(G,game,fit,audit,screen):
    A=G.A;p,r,law=A0.verify_sources(G,game,fit);rounds=A0.source_rounds(G,game,p,r);ap=A.read(audit/'plan.json');ar=A.read(audit/'summary-report.json');ak=A.digest(ap)
    need(ak==M.PARENT and ar['schema']==A0.SCHEMA and ar['status']=='COMPLETE' and ar['planHash']==ak and ar['roundsComplete']==24 and ap['sourcePlanHash']==A.digest(p) and ap['sourceSummarySHA']==A.sha(game/'summary-report.json') and ap['law']==law and ap['sources']=={'runner':A.sha(A0.__file__),'bridge':A.sha(A0.JS)},'AUDIT_PARENT_DRIFT')
    need(ap['rounds']==[{'id':q['id'],'inputHash':A.digest(q)} for q in rounds] and len(rounds)==24,'AUDIT_ROUND_PLAN_DRIFT')
    sp=A.read(screen/'plan.json');sr=A.read(screen/'summary-report.json');sk=A.digest(sp);sc=A.read(screen/'cases.json')['cases']
    need(sk==SCREEN_PLAN and sr['schema']==M.SCHEMA and sr['status']=='COMPLETE' and sr['planHash']==sk and sp['auditPlanHash']==ak and sp['auditReportSHA']==A.sha(audit/'summary-report.json') and sp['gamePlanHash']==A.digest(p) and sp['sourceHashes']=={'runner':A.sha(M.__file__),'audit':A.sha(A0.__file__)} and sp['casesHash']==A.digest(sc),'SCREEN_PARENT_DRIFT')
    need(len(sc)==4 and sr['committedNewModelCalls']==663,'SCREEN_CAPTURE_COUNT_DRIFT');prior={};calls=0
    for c in sc:
        g={}
        for m in M.MODES:
            z=A0.read_sealed(G,screen/'capture'/f"{c['id']}-{m}.json",sk);need(all(z[k]==c[k] for k in ('id','stateHash','keys')) and z['mode']==m and len(z['scores'])==len(c['keys']) and np.isfinite(z['scores']).all(),'SCREEN_CAPTURE_DRIFT');g[m]=z['scores'];calls+=z['modelCalls']
        prior[c['id']]=(c,g)
    need(calls==663,'SCREEN_CALL_RECEIPT_DRIFT')
    return rounds,ak,sk,prior,sr,law

def main(argv=None):
    from tools import nanojev_sc08b_gs04a as H
    G=H.G;A=G.A;p=argparse.ArgumentParser(description=__doc__)
    for k in ('gs04b','gs04b3','gs04b3a','gs04b3b','root'):p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args(argv);fit,game,audit,screen,root=[getattr(a,k).resolve() for k in ('gs04b','gs04b3','gs04b3a','gs04b3b','root')];sources=(fit,game,audit,screen);need(all(s.is_dir() and root!=s and root not in s.parents and s not in root.parents for s in sources),'SOURCE_OR_OUTPUT_DRIFT')
    with ExitStack() as st:
        for s in (*sources,root):st.enter_context(G.H.lock(s))
        try:
            rounds,ak,sk,prior,sr,law=verify_parent(G,game,fit,audit,screen)
            plan={'schema':SCHEMA,'auditPlanHash':ak,'screenPlanHash':sk,'auditReportSHA':A.sha(audit/'summary-report.json'),'screenReportSHA':A.sha(screen/'summary-report.json'),'law':law,'sources':{'runner':A.sha(__file__),'bridge':A.sha(JS),'auditRunner':A.sha(A0.__file__),'auditBridge':A.sha(A0.JS),'rank':A.sha(R.__file__),'ridge':A.sha(B.__file__)},'positions':[{'id':q['id'],'inputHash':A.digest(q)} for q in rounds],'base':list(BASE),'trend':list(TREND),'domain':list(DOMAIN),'modes':list(MODES),'targets':list(TARGETS),'ridge':LAMBDA,'shuffles':SHUFFLES,'freshQualificationSeeds':[62027013,62027014,62027015,62027016],'freshQualificationTurn':3}
            need(B.LAMBDA==LAMBDA,'RIDGE_REGULARIZER_DRIFT');A.seal(root/'plan.json',plan);pk=A.digest(plan);cases=[];positions=[];screen_cases=[];screen_positions=[];screen_gpu=[]
            for q in rounds:
                z=A0.read_sealed(G,audit/'rounds'/f"{q['id']}.json",ak);need(z['inputHash']==A.digest(q),'AUDIT_RECEIPT_DRIFT');rp=z['replay'];A0.summarize_round(q,rp)
                i=next(i for i,d in enumerate(q['decisions']) if d['actor']==5);d=q['decisions'][i];state=q['request']['state'] if i==0 else q['request']['actions'][i-1]['after'];pos=next(t for t in rp['positions'] if t['actor']==5);f=root/'positions'/f"{q['id']}.json";f.parent.mkdir(parents=True,exist_ok=True)
                if f.exists():saved=A0.read_sealed(G,f,pk);need(saved['inputHash']==A.digest(q),'POSITION_CACHE_DRIFT');t=saved['trace']
                else:t=invoke(state,5,d['legalKeys'],q['request']['capitalIDs'])
                c=build(q,pos,d,t)
                if not f.exists():G.M.sealed(f,pk,{'inputHash':A.digest(q),'trace':t,'featuresHash':A.digest(c)})
                else:need(saved['featuresHash']==A.digest(c),'FEATURE_CACHE_DRIFT')
                if q['id'] in prior:
                    old,g=prior[q['id']];need(old['keys']==c['keys'] and np.allclose(old['AB'],c['AB'],rtol=0,atol=R.EPS) and np.allclose(old['forecast']['scalar'],c['forecast']['population'],rtol=0,atol=R.EPS),'HISTORICAL_SCALAR_DRIFT');screen_cases.append(old);screen_positions.append(pos);screen_gpu.append(g)
                cases.append(c);positions.append(pos);log('POSITION',len(cases),24,q['id'],len(c['keys']),'legal actions')
                A.write(root/'summary-report.json',{'schema':SCHEMA,'status':'PARTIAL','planHash':pk,'positionsComplete':len(cases),'newModelCalls':0})
            need(len(cases)==24 and {c['seed'] for c in cases}==set(X.SEEDS) and sum(len(c['keys']) for c in cases)==1226,'COMMERCE_DECK_DRIFT')
            old=M.assess(screen_cases,screen_positions,screen_gpu)
            # Verify all former decision scores and choices rather than trusting summary averages.
            prev={v['id']:v for v in sr['decisions']};need(len(prev)==4,'SCREEN_RESULT_COUNT_DRIFT')
            for row in old['decisions']:
                for k,v in row['arms'].items():
                    w=prev[row['id']]['arms'][k];need(v['selected']==w['selected'] and np.allclose(v['scores'],w['scores'],rtol=0,atol=R.EPS) and abs(v['utilityRegret']-w['utilityRegret'])<=R.EPS,'HISTORICAL_SCREEN_PARITY_DRIFT')
            log('HISTORICAL_SCREEN_PARITY_PASS',len(old['decisions']));A.seal(root/'cases.json',{'cases':cases});res=assess(cases,positions)
            result={'schema':SCHEMA,'status':'COMPLETE','qualification':'TWO_SEED_RETROSPECTIVE_DEVELOPMENT_NOT_LIVE_ADMISSION','planHash':pk,'positionsComplete':24,'legalCandidates':sum(len(c['keys']) for c in cases),'newModelCalls':0,'historicalScreenParity':True,**res,'limitations':LIMITS};G.M.sealed(root/'assessment.json',pk,result);A.write(root/'summary-report.json',result);log('COMPLETE',res['selectedForFreshQualification'],root/'summary-report.json');return 0
        except KeyboardInterrupt:return 130
        except Exception as e:A.write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise
if __name__=='__main__':raise SystemExit(main())
