"""Fixed-budget V3 screening examination. Historical outcomes are labels only."""
from __future__ import annotations
import argparse,json,subprocess
from pathlib import Path
import numpy as np
from tools import nanojev_sc08b_composition_diagnostic as Q
HERE=Path(__file__).resolve().parent
BRIDGE=HERE/'sc08b_transform_screen.js'
MODES={'utility-geo-bot-traj':('utility','geometric','bottleneck','trajectory'), 'utility-geo-bot-minimax':('utility','geometric','bottleneck','minimax'), 'utility-geo-traj-minimax':('utility','geometric','trajectory','minimax'), 'utility-bot-traj-minimax':('utility','bottleneck','trajectory','minimax'), 'utility-geo-bot-conditional':('utility','conditional','geometric','bottleneck'), 'utility-geo-minimax-conditional':('utility','conditional','geometric','minimax'), 'utility-all-four-diverse':('utility','conditional','all','distinct')}
METHODS=('v3',*MODES)
METRICS={k:1 for k in ('capitalPopulation','population','capitalFood','capitalEnergy','capitalFleet','fleet','capacity','technology','capitalHeld','territory','legitimacy','credits','production','trade')}|{'shortages':-1,'attrition':-1}
EPS=1e-10

def rpc(variant,op,**kwargs):
    p=subprocess.run(['node',str(BRIDGE)],input=json.dumps(dict(variant=variant,op=op,**kwargs),allow_nan=False),text=True,encoding='utf-8',capture_output=True,timeout=300)
    Q.need(p.returncode==0,'SCREENING_BRIDGE_FAILED '+p.stderr[-4000:]);return json.loads(p.stdout)

def components(root,ids):
    return Q.component_scores([[Q.D.faculties({'trace':t},ids) for t in h] for h in root['rootTraces']],root['short'])

def conditional(key):return key.split(':',1)[0] in ('offer','accept','trade','accept-trade')

def nominate(keys,old,f,method):
    """Exactly V3's per-position finalist budget, including wait."""
    Q.need(method in METHODS and old and 0 in old and len(old)==len(set(old)),'BAD_SCREEN_METHOD_OR_BASELINE')
    if method=='v3':return list(old)
    budget=len(old)-1;chosen=[]
    def pick(v,eligible=lambda i:True):
        for i in sorted(range(1,len(keys)),key=lambda i:(-float(v[i]),-float(f['utility'][i]),i)):
            if i not in chosen and eligible(i):chosen.append(i);return
    def coop():
        for i in old:
            if i and i not in chosen and conditional(keys[i]):chosen.append(i);return
        pick(f['utility'],lambda i:conditional(keys[i]))
    avg=np.mean([f[k] for k in Q.FEATURES],axis=0)
    for k in MODES[method]:
        if len(chosen)>=budget:break
        if k=='conditional':coop()
        elif k=='all':pick(avg)
        elif k=='distinct':pick(avg,lambda i:all(keys[i].split(':',1)[0]!=keys[j].split(':',1)[0] for j in chosen))
        else:pick(f[k])
    while len(chosen)<budget:
        before=len(chosen);pick(avg);Q.need(len(chosen)>before,'UNFILLABLE_BUDGET')
    result=chosen+[0];Q.need(len(result)==len(old) and len(set(result))==len(result),'BUDGET_DRIFT');return result

def compare(rows,method):
    stats={h:{m:{'opportunities':0,'retained':0} for m in METRICS} for h in ('next','final')};cond={'positions':0,'retained':0};cost=0
    for r in rows:
        ids=r['screens'][method];cost+=len(ids);cs=r['candidates'];base=cs[r['actualIndex']]
        if any(conditional(c['key']) for c in cs):
            cond['positions']+=1;cond['retained']+=any(conditional(cs[i]['key']) for i in ids)
        for h in stats:
            for m,sign in METRICS.items():
                good={i for i,c in enumerate(cs) if c[h] is not None and sign*(c[h][m]-base[h][m])>EPS}
                if good:
                    stats[h][m]['opportunities']+=1;stats[h][m]['retained']+=bool(good.intersection(ids))
    macro={h:float(np.mean([a['retained']/a['opportunities'] for a in v.values() if a['opportunities']])) if any(a['opportunities'] for a in v.values()) else 0 for h,v in stats.items()}
    return {'deepCalls':cost,'metrics':stats,'macroRecall':macro,'conditional':cond}

def rank_methods(rows):
    scores={m:compare(rows,m) for m in METHODS};base=scores['v3']
    acceptable=[m for m in METHODS if scores[m]['conditional']['retained']>=base['conditional']['retained'] and scores[m]['metrics']['final']['capitalPopulation']['retained']>=base['metrics']['final']['capitalPopulation']['retained']]
    winner=max(acceptable,key=lambda m:(sum(scores[m]['macroRecall'].values()),scores[m]['metrics']['final']['capitalPopulation']['retained'],-METHODS.index(m)))
    return scores,winner

def run(base,archive,root):
    root=Path(root);root.mkdir(parents=True,exist_ok=True);rows=[];sources={}
    for variant in Q.VARIANTS:
        plan,state,steps,checks=Q.load(base,variant,archive);initial=state;outcomes=Q.outcomes(variant,state,steps);out={a['step']:a for a in outcomes['positions']};sources[variant]={'planHash':Q.digest(plan),'verifiedSteps':outcomes['verifiedSteps'],'sourceChecks':checks}
        caps=[[n['id'] for n in initial['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(2)]
        for step in steps:
            if step['kind']=='action':
                d=step['decision'];keys=d['legalKeys'];actor=d['actor'];c=out[step['step']];Q.need([x['key'] for x in c['candidates']]==keys,'KEY_DRIFT')
                if len(keys)==1:fs={m:[0] for m in METHODS};f=None
                else:
                    r=rpc(variant,'screen',state=state,actor=actor,capitalIDs=caps[actor//6],width=plan['spec']['width']);old=r['selection']['indices']
                    Q.need(r['keys']==keys and r['selection']==d['nomination'] and np.allclose(r['short'],d['shortScores'],rtol=0,atol=EPS) and r['rootFaculties']==d['rootFaculties'],'ROOT_PARITY_DRIFT')
                    Q.need(old==[a['index'] for a in d['finalists']],'FINALIST_PARITY_DRIFT')
                    f=components(r,caps[actor//6]);fs={m:nominate(keys,old,f,m) for m in METHODS}
                rows.append(c|{'variant':variant,'actualIndex':keys.index(d['selected']),'screens':fs,'oldEligible':d.get('eligibleFinalists',[0]),'rootComponents':None if f is None else {k:v.tolist() for k,v in f.items()}})
                if len(rows)%12==0:print('SCREENING',len(rows),'positions',flush=True)
            state=step['state']
    scores,winner=rank_methods(rows);report={'schema':'sc08.existing-screening.v1','status':'COMPLETE_RETROSPECTIVE','sources':sources,'positions':len(rows),'alternatives':sum(len(r['candidates']) for r in rows),'newModelCalls':0,'rootParity':True,'sameBudget':all(len(set(len(x) for x in r['screens'].values()))==1 for r in rows),'results':scores,'winner':winner,'byVariant':{v:{m:compare([r for r in rows if r['variant']==v],m) for m in METHODS} for v in Q.VARIANTS},'limitations':['Historical fixed-suffix outcomes only; illegal continuations excluded.','Retention is nomination, not post-dominance eligibility or selection.','One historical seed; chosen on retrospective data.','Root forecasts unchanged; seven-capability snapshots are added.','Selection maximizes sum of next/final macro recall subject to no reduction in conditional nomination count and final capital-population recall.']}
    for n,d in [('summary-report.json',report),('decision-details.json',rows)]:
        p=root/n;t=p.with_suffix('.tmp');t.write_text(json.dumps(d,indent=2,allow_nan=False),encoding='utf-8');t.replace(p)
    print('SCREENING COMPLETE',winner,flush=True);return report

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,default=Q.BASE);p.add_argument('--archive',type=Path);p.add_argument('--root',type=Path,default=Q.BASE/'SC08-screening-diagnostic-01');a=p.parse_args();run(a.base,a.archive,a.root)
if __name__=='__main__':main()
