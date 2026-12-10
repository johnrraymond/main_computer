"""Trace historical opportunity omissions using existing V3 forecasts. Outcome labels are diagnostic only."""
from __future__ import annotations
import argparse,json
from pathlib import Path
import numpy as np
from tools import nanojev_sc08b_screening as N
from tools import nanojev_sc08b_composition_trial as C
from tools import nanojev_sc08b_omission_screen as O
Q=N.Q

def trace_position(variant,state,d,row,caps,width):
    keys=d['legalKeys']; actual=row['actualIndex']; base=row['candidates'][actual]['final']; good=[i for i,c in enumerate(row['candidates']) if c['final'] is not None and c['final']['capitalPopulation']>base['capitalPopulation']]
    if not good:return None
    old=[x['index'] for x in d['finalists']]; eligible=d['eligibleFinalists'];p=N.rpc(variant,'screen',state=state,actor=d['actor'],capitalIDs=caps,width=width)
    Q.need(p['keys']==keys and p['selection']==d['nomination'] and np.allclose(p['short'],d['shortScores'],rtol=0,atol=1e-10),'ROOT_DRIFT')
    f=N.components(p,caps);avg=np.mean([f[k] for k in Q.FEATURES],axis=0); comp=.75*f['utility']+.25*avg
    deep={x['index']:x for x in d['finalists']}; omitted=[i for i in good if i not in old]
    for i in omitted:
        b=N.rpc(variant,'deepen',state=state,actor=d['actor'],capitalIDs=caps,width=width,indices=[i,0]);Q.need(b['keys']==keys,'KEY_DRIFT');deep[i]=b['deep'][0]
    local=p['selection']['localOpportunity'];lp=p['rootLocalRunway'];rv=np.array([np.min(np.mean(h,axis=1),axis=0) for h in lp]);runway=[{'key':key,'wait':float(rv[0,j]),'best':float(max(rv[:,j]))} for j,key in enumerate(p['localRunwayKeys'])]
    rows=[]
    for i in good:
        v=deep[i];vs=[deep[j] for j in old]+([] if i in old else [v]);eligible_probe=[vs[j]['index'] for j in C.R.eligible_finalists(vs)]
        pd={'legalKeys':keys,'finalists':vs,'eligibleFinalists':eligible_probe,'deepMathScores':[x['score'] for x in vs],'shortScores':p['short']};trial=C.compose(pd,caps);score=trial['values'][trial['eligible'].index(i)] if i in eligible_probe else None
        best=trial['eligible'][int(np.argmax(trial['values']))]
        rows.append({'index':i,'key':keys[i],'stage':'nomination' if i not in old else 'dominance' if i not in eligible else 'selection','rootRanks':{k:int(np.sum(x>x[i]+1e-10))+1 for k,x in (f|{'composition':comp}).items()},'localRank':None if local is None else int(1+np.sum(rv[:,local['j']]>rv[i,local['j']]+1e-10)),'improvedRunways':[{'key':k['key'],'wait':k['wait'],'candidate':float(rv[i,j])} for j,k in enumerate(runway) if rv[i,j]>k['wait']+1e-10],'deepEligible':i in eligible_probe,'deepScore':score,'probeWinner':keys[best],'probeSelects':best==i,'finalPopulationGain':row['candidates'][i]['final']['capitalPopulation']-base['capitalPopulation']})
    return {'variant':variant,'step':row['step'],'turn':d['turn'],'actor':d['actor'],'legal':len(keys),'selected':keys[actual],'old':[{'key':keys[i],'index':i,'reason':p['selection']['reason'][str(i)]} for i in old],'localOpportunity':local,'runways':runway,'opportunities':rows}

def run(archive,details,root):
    root=Path(root);root.mkdir(parents=True,exist_ok=True);rows=json.loads(Path(details).read_text());out=[]
    for variant in Q.VARIANTS:
        plan,state,steps,_=Q.load(Q.BASE,variant,archive);caps=[[n['id'] for n in state['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(2)];by={r['step']:r for r in rows if r['variant']==variant};labels={r['step']:r for r in Q.outcomes(variant,state,steps)['positions']}
        for step in steps:
            if step['kind']=='action':
                d=step['decision'];row=by[step['step']];Q.need(row['candidates']==labels[step['step']]['candidates'] and row['actualIndex']==d['legalKeys'].index(d['selected']),'COUNTERFACTUAL_LABEL_DRIFT');Q.need(row['screens']['v3']==[x['index'] for x in d.get('finalists',[])] if len(d['legalKeys'])>1 else row['screens']['v3']==[0],'SCREEN_LABEL_DRIFT');
                for method in O.METHODS[1:]:row['screens'][method]=O.nominate(d['legalKeys'],d['nomination'],d['rootLocalRunway'],row['rootComponents'],method) if len(d['legalKeys'])>1 else [0]
                r=trace_position(variant,state,d,row,caps[d['actor']//6],plan['spec']['width']);
                if r:out.append(r);print(variant,r['step'],[(x['stage'],x['key'],x['probeSelects']) for x in r['opportunities']],flush=True)
            state=step['state']
    (root/'omissions.json').write_text(json.dumps(out,indent=2,allow_nan=False),encoding='utf-8');report={'methods':{m:N.compare(rows,m) for m in O.METHODS},'changed':{m:sum(set(r['screens'][m])!=set(r['screens']['v3']) for r in rows) for m in O.METHODS}}; (root/'screen-comparison.json').write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8');return out
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--archive',type=Path,required=True);p.add_argument('--details',type=Path,required=True);p.add_argument('--root',type=Path,required=True);a=p.parse_args();run(a.archive,a.details,a.root)
