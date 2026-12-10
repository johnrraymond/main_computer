"""SC14B fixed-state comparison; no model calls, no autonomous campaigns."""
from __future__ import annotations
import argparse, hashlib, json, subprocess, zipfile
from pathlib import Path
from tools import nanojev_sc14a_industrial_diagnostic as D
from tools import nanojev_sc13a_experiment as A
from tools import nanojev_sc14b_experiment as B

HERE=Path(__file__).resolve().parent
need=D.need

def compose(finalists,keys,caps):
    eligible=[finalists[j]['index'] for j in A.R.eligible_finalists(finalists)]
    trial=A.C.compose({'legalKeys':keys,'finalists':finalists,'eligibleFinalists':eligible,'deepMathScores':[v['score'] for v in finalists]},caps)
    winner=eligible[max(range(len(eligible)),key=trial['values'].__getitem__)]
    return {'winner':keys[winner],'scores':{keys[i]:v for i,v in zip(eligible,trial['values'])},'eligible':[keys[i] for i in eligible]}

def probe(plan,initial,records,step,route,ticks,physical_reference):
    s,item=records[step];d=item['decision'];keys=d['legalKeys'];actor=d['actor'];p=s['actors'][actor]['p'];caps=[n['id'] for n in initial['systems'] if n['owner']==p and n['kind']=='capital']
    need(plan['law']==A.S.law_hashes() and plan['runtimeSources']==A.source_hashes(),'SC14B_HISTORICAL_SOURCE_DRIFT')
    indices=list(dict.fromkeys([f['index'] for f in d['finalists']]+[keys.index(route),keys.index(route.replace('route:','ship:',1))]))
    args=dict(state=s,actor=actor,keys=keys,observationHash=d['observationHash'],capitalIDs=caps,indices=indices,route=route,variant='current',ticks=ticks,width=plan['spec']['width'])
    proc=subprocess.run(['node',str(HERE/'sc14b_network_probe.js')],input=json.dumps(args,allow_nan=False),encoding='utf8',capture_output=True,timeout=1800)
    need(proc.returncode==0,'SC14B_PROBE_REFUSED '+proc.stderr[-6000:]);out=json.loads(proc.stdout)
    old={x['index']:x for x in out['old']['deep']};new={x['index']:x for x in out['deep']}
    for f in d['finalists']:need(D.digest(old[f['index']])==D.digest({k:v for k,v in f.items() if k!='nomination'}),'SC14B_OLD_FORECAST_DRIFT')
    need(D.digest(out['old']['physical'])==D.digest(physical_reference['physical']),'SC14B_PHYSICAL_REFERENCE_DRIFT')
    comparisons=[]
    for key in (route,route.replace('route:','ship:',1)):
        idx=list(dict.fromkeys([f['index'] for f in d['finalists']]+[keys.index(key)]))
        comparisons.append({'candidate':key,'legacy':compose([old[i] for i in idx],keys,caps),'network':compose([new[i] for i in idx],keys,caps)})
    q=out['plan'];need(q['keys']==keys and q['observationHash']==d['observationHash'],'SC14B_ROOT_DRIFT')
    out['comparisons']=comparisons;out['oldNomination']=[keys[i] for i in d['nomination']['indices']];out['newNomination']=[keys[i] for i in q['selection']['indices']];out['newMathematical']=compose(q['deep'],keys,caps)
    out['physicalCoverage']=[{'mode':a['mode'],'legacy': [x['flow']['values'] for x in a['frames']], 'network':[x['flow']['values'] for x in b['frames']]} for a,b in zip(out['old']['physical'],out['physical'])]
    return out

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--hybrid',type=Path,required=True);p.add_argument('--math',type=Path,required=True);p.add_argument('--sc14a',type=Path,required=True);p.add_argument('--root',type=Path,required=True);a=p.parse_args(argv)
    root=a.root.resolve();root.mkdir(parents=True,exist_ok=True);need(not (root/'summary.json').exists(),'SC14B_OUTPUT_EXISTS')
    write=lambda path,obj:path.write_text(json.dumps(obj,indent=2,allow_nan=False),encoding='utf8')
    report={'schema':'sc14b.network.diagnostic.v1','scope':'fixed historical states and fixed SC14A interventions; no neural inference; not autonomous gameplay','runtimeSources':B.source_hashes(),'probeSources':{n:hashlib.sha256((HERE/n).read_bytes()).hexdigest() for n in ('sc14b_network_probe.js','sc14a_industrial_probe.js','nanojev_sc14b_network_diagnostic.py')},'cases':[]}
    with zipfile.ZipFile(a.sc14a) as z:
        need(z.testzip() is None,'SC14A_ARCHIVE_INTEGRITY')
        names={n.replace('\\','/').rsplit('/',1)[-1]:n for n in z.namelist()}
        for label,file in [('math',a.math),('hybrid',a.hybrid)]:
            plan,initial,records=D.read_campaign(file);need(plan['spec']['mathOnly']==(label=='math'),'CONTROL_MISMATCH')
            for step,route in D.CASES[label]:
                print('SC14B PROBE',label,step,route,flush=True)
                name=f'{label}-{step:04d}-probe.json';target=root/name;need(not target.exists(),'SC14B_OUTPUT_EXISTS '+name)
                ref=json.loads(z.read(names[name]));need(ref['step']==step and ref['route']==route,'SC14A_REFERENCE_CASE_DRIFT')
                out=probe(plan,initial,records,step,route,8,ref);write(target,out)
                report['cases'].append({'label':label,'step':step,'comparisons':out['comparisons'],'oldNomination':out['oldNomination'],'newNomination':out['newNomination'],'newMathematical':out['newMathematical'],'physicalCoverage':out['physicalCoverage']})
                write(root/'progress.json',report)
    write(root/'summary.json',report);print('SC14B DIAGNOSTIC COMPLETE',root,flush=True)
if __name__=='__main__':main()
