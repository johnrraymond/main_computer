"""SC14A read-only recorded audit plus optional bounded game-law/forecast probes."""
from __future__ import annotations
import argparse, hashlib, json, statistics, subprocess, zipfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
CASES={'math':[(78,'route:2:3:energy:'),(90,'route:17:16:energy:')],
       'hybrid':[(60,'route:2:3:energy:'),(90,'route:17:16:energy:')]}
EPS=1e-10

def need(ok,message):
    if not ok: raise ValueError(message)

def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()

def read_campaign(path):
    with zipfile.ZipFile(path) as z:
        need(z.testzip() is None,'ZIP_INTEGRITY')
        names={n.replace('\\','/'):n for n in z.namelist() if not n.endswith(('/','\\'))}
        def read(suffix,binding=None):
            matches=[n for n in names if n.endswith('/'+suffix) or n==suffix];need(len(matches)==1,'AMBIGUOUS_MEMBER '+suffix)
            env=json.loads(z.read(names[matches[0]]));need(env['hash']==digest(env['payload']),'PAYLOAD_HASH '+suffix)
            need(binding is None or env['binding']==binding,'BINDING '+suffix);return env
        pe=read('plan.json');plan=pe['payload'];need(pe['binding']==digest(plan) and plan['schema']=='sc13a.space-captain.expanded.v1','PLAN')
        spec=plan['spec'];need(spec['seed']==62027017 and spec['turns']==12 and spec['variant']=='current','EXPERIMENT_MISMATCH')
        initial=read('initial.json'); binding=digest({'plan':digest(plan),'spec':spec,'initial':digest(initial['payload'])});need(initial['binding']==binding,'INITIAL_BINDING')
        state=initial['payload']['state'];start=state;records={}
        for step in range(1,229):
            item=read(f'step-{step:08d}.json',binding)['payload'];need(item['step']==step and item['previous']==digest(state) and item['stateDigest']==digest(item['state']),'STATE_CHAIN')
            need(item['previousMemory']==item['memoryDigest']==digest({}) and item['memory']=={},'MEMORY_CHAIN')
            records[step]=(state,item);state=item['state']
        need(state['t']==12 and state['metrics']['invalid']==0,'CAMPAIGN_NOT_COMPLETE')
        return plan,start,records

def rows_for(records):
    rows=[]
    for step,(state,item) in records.items():
        d=item.get('decision',{});keys=d.get('legalKeys',[])
        if 'shortScores' not in d:continue
        f={x['index'] for x in d['finalists']};eligible=d['eligibleFinalists'];w=keys.index(d['selected'])
        for i,key in enumerate(keys):
            k,a,b,g,_=key.split(':');a,b=int(a),int(b)
            if k not in ('ship','route') or g!='energy' or state['systems'][b]['kind'] not in ('fabricator','shipyard'):continue
            loc=next((j for j,v in enumerate(d['localRunwayKeys']) if v=={'id':b,'g':'energy'}),None)
            panels=d['rootLocalRunway'];vec=d['rootFaculties']
            def runway(index):return min(statistics.mean(v[loc] for v in h) for h in panels[index]) if loc is not None else None
            def coverage(index):return statistics.mean(v[16] for h in vec[index] for v in h)
            row={'step':step,'turn':d['turn'],'key':key,'source':state['systems'][a]['kind'],'destination':state['systems'][b]['kind'],'shortDelta':d['shortScores'][i]-d['shortScores'][0],
                 'runwayDelta':runway(i)-runway(0) if loc is not None else None,'coverageDelta':coverage(i)-coverage(0),'nominated':i in f,'eligible':i in eligible,'selected':i==w,'winner':d['selected']}
            if i in eligible:
                values=d['trialComposition']['values'];row['mathDeltaWait']=values[eligible.index(i)]-values[eligible.index(0)] if 0 in eligible else None
                row['finalDeltaWinner']=d['scores'][i]-d['scores'][w]
            rows.append(row)
    return rows

def summarize(rows):
    def one(a):return {'legal':len(a),'aboveWait':sum(x['shortDelta']>EPS for x in a),'runwayImproves':sum((x['runwayDelta'] or 0)>EPS for x in a),
                       'coverageImproves':sum(x['coverageDelta']>EPS for x in a),'nominated':sum(x['nominated'] for x in a),'eligible':sum(x['eligible'] for x in a),'selected':sum(x['selected'] for x in a),
                       'eligibleMathComparableToWait':sum(x.get('mathDeltaWait') is not None for x in a),'eligibleMathAboveWait':sum((x.get('mathDeltaWait') or 0)>EPS for x in a)}
    return {k:one([x for x in rows if x['key'].startswith(k+':')]) for k in ('route','ship')}

def live_case(plan,initial,records,step,route,ticks):
    from tools import nanojev_sc13a_experiment as A
    state,item=records[step];d=item['decision'];keys=d['legalKeys'];actor=d['actor'];p=state['actors'][actor]['p'];caps=[n['id'] for n in initial['systems'] if n['owner']==p and n['kind']=='capital']
    need(plan['law']==A.S.law_hashes() and plan['runtimeSources']==A.source_hashes(),'LIVE_SOURCE_DRIFT')
    targets=[keys.index(route),keys.index(route.replace('route:','ship:',1)),keys.index(d['selected']),0];indices=list(dict.fromkeys(targets))
    args=dict(state=state,actor=actor,keys=keys,observationHash=d['observationHash'],capitalIDs=caps,indices=indices,route=route,variant=plan['spec']['variant'],ticks=ticks)
    proc=subprocess.run(['node',str(HERE/'sc14a_industrial_probe.js')],input=json.dumps(args,allow_nan=False),encoding='utf-8',capture_output=True,timeout=1800)
    need(proc.returncode==0,'SC14A_LIVE_REFUSED '+proc.stderr[-6000:]);out=json.loads(proc.stdout)
    original={x['index']:x for x in d['finalists']};new={x['index']:x for x in out['deep']}
    for i in indices:
        if i in original:need(digest(new[i])==digest({k:v for k,v in original[i].items() if k!='nomination'}),'DEEP_REPLAY_DRIFT '+keys[i])
    probes=[]
    for i in targets[:2]:
        f=list(original.values())+([] if i in original else [new[i]])
        eligible=[f[j]['index'] for j in A.R.eligible_finalists(f)]
        trial=A.C.compose({'legalKeys':keys,'finalists':f,'eligibleFinalists':eligible,'deepMathScores':[v['score'] for v in f]},caps)
        win=eligible[max(range(len(eligible)),key=trial['values'].__getitem__)]
        probes.append({'candidate':keys[i],'augmentedMathWinner':keys[win],'candidateEligible':i in eligible,'composition':trial})
    return dict(step=step,route=route,probes=probes,**out)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--hybrid',type=Path,required=True);p.add_argument('--math',type=Path,required=True);p.add_argument('--root',type=Path,required=True);p.add_argument('--live',action='store_true');p.add_argument('--ticks',type=int,default=8);a=p.parse_args(argv)
    need(4<=a.ticks<=12,'TICK_BOUNDS');root=a.root.resolve();root.mkdir(parents=True,exist_ok=True)
    report={'schema':'sc14a.industrial-diagnosis.v1','liveRequested':a.live,'campaigns':{}};data={}
    for label,path in [('math',a.math),('hybrid',a.hybrid)]:
        plan,initial,records=read_campaign(path);need(plan['spec']['mathOnly']==(label=='math'),'CONTROL_MISMATCH');data[label]=(plan,initial,records)
        rows=rows_for(records);report['campaigns'][label]=summarize(rows);report['campaigns'][label]['archiveSHA256']=hashlib.sha256(path.read_bytes()).hexdigest();(root/(label+'-alternatives.json')).write_text(json.dumps(rows,indent=2,allow_nan=False),encoding='utf8')
    need(digest(data['math'][1])==digest(data['hybrid'][1]),'START_MISMATCH');need(data['math'][0]['law']==data['hybrid'][0]['law'] and data['math'][0]['runtimeSources']==data['hybrid'][0]['runtimeSources'],'SOURCE_MISMATCH')
    need(all(hashlib.sha256((HERE/name).read_bytes()).hexdigest()==sha for name,sha in data['math'][0]['runtimeSources'].items()),'LOCAL_RUNTIME_SOURCE_DRIFT');report['runtimeSourceHashesMatched']=len(data['math'][0]['runtimeSources']);
    (root/'recorded-audit.json').write_text(json.dumps(report,indent=2),encoding='utf8');print(json.dumps(report),flush=True)
    if a.live:
        for label,cases in CASES.items():
            for step,route in cases:
                target=root/f'{label}-{step:04d}-probe.json'
                if target.exists():raise ValueError('Refusing to overwrite '+str(target))
                print('SC14A PROBE',label,step,route,flush=True)
                result=live_case(*data[label],step,route,a.ticks);target.write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf8')
    print('SC14A COMPLETE',root,flush=True)
if __name__=='__main__':main()
