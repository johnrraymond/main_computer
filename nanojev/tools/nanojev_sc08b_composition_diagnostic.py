"""Offline qualification of existing SC08 composition mechanisms. No model calls or live changes."""
from __future__ import annotations
import argparse, hashlib, json, subprocess, zipfile
from pathlib import Path
import numpy as np
from tools import strategic_composition as S
from tools import nanojev_sc08b_gs04b3d as D
from tools.nanojev_sc08b_replay import digest
HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]/'game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory'
BASE=HERE.parents[1]/'runtime/reports/space-captain-sc08b'
VARIANTS=('current','restructured')
FEATURES=('geometric','bottleneck','trajectory','minimax')
COMBOS={'geometry+bottleneck':('geometric','bottleneck'),'geometry+trajectory':('geometric','trajectory'),'geometry+minimax':('geometric','minimax'),'all-four':FEATURES}
EPS=1e-10

def need(ok,msg):
    if not ok: raise ValueError(msg)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(root,variant,archive=None):
    name=f'SC08-transform-{variant}-sim-03'
    if archive:
        with zipfile.ZipFile(archive) as z:
            mapping={n.replace('\\','/'):n for n in z.namelist() if not n.endswith(('/','\\'))}
            data={k[len(name)+1:]:json.loads(z.read(v)) for k,v in mapping.items() if k.startswith(name+'/') and k.endswith('.json')}
    else:
        folder=Path(root)/name
        data={p.relative_to(folder).as_posix():json.loads(p.read_text(encoding='utf-8-sig')) for p in folder.rglob('*.json') if p.name in ('plan.json','initial.json') or p.name.startswith('step-')}
    def envelope(k,b=None):
        e=data[k];need(e['hash']==digest(e['payload']) and (b is None or e['binding']==b),'SEALED_RECEIPT_DRIFT '+k);return e
    pe=envelope('plan.json');plan=pe['payload'];need(pe['binding']==digest(plan) and plan['schema']=='sc08.transform.small-world.v3' and plan['spec']['variant']==variant,'PLAN_DRIFT')
    checks={'lab.js':sha(LAB/'lab.js')==plan['law']['lab.js'],'transform_game.js':sha(HERE/'sc08b_transform_game.js')==plan['runtimeSources']['sc08b_transform_game.js'],'strategic_composition.py':sha(HERE/'strategic_composition.py')==plan['runtimeSources']['strategic_composition.py'],'trade_planner.js':sha(HERE/'sc08b_transform_trade.js')==plan['bridge'],'smoke_game.js':sha(HERE/'sc08b_smoke_game.js')==plan['runtimeSources']['sc08b_smoke_game.js']}
    need(all(checks.values()),'SOURCE_DRIFT '+str(checks))
    initial=envelope('worlds/small-world/initial.json');b=digest({'plan':digest(plan),'spec':plan['spec'],'initial':digest(initial['payload'])});need(initial['binding']==b,'INITIAL_BINDING_DRIFT')
    state=initial['payload']['state'];steps=[]
    for i,k in enumerate(sorted(k for k in data if '/checkpoints/step-' in k),1):
        x=envelope(k,b)['payload'];need(x['step']==i and x['previous']==digest(state) and x['stateDigest']==digest(x['state']) and x['memory']=={} and x['previousMemory']==x['memoryDigest']==digest({}),'CHAIN_DRIFT');steps.append(x);state=x['state']
    need(len(steps)==13*plan['spec']['turns'] and state['t']==plan['spec']['turns'],'INCOMPLETE_RECORDING')
    return plan,initial['payload']['state'],steps,checks

def outcomes(variant,initial,steps):
    rows=[{k:r[k] for k in ('kind','step','state')}|({'decision':{k:r['decision'][k] for k in ('actor','turn','selected','legalKeys')}} if r['kind']=='action' else {}) for r in steps]
    p=subprocess.run(['node',str(HERE/'sc08b_composition_diagnostic.js')],input=json.dumps(dict(variant=variant,initial=initial,steps=rows)),capture_output=True,timeout=300,encoding='utf-8')
    need(p.returncode==0,'TRANSITION_DRIFT '+p.stderr[-4000:]);return json.loads(p.stdout)

def component_scores(vectors,utility):
    f=[]
    for v,u in zip(vectors,utility):
        x=np.asarray(v,float)[None,...];u=np.broadcast_to(float(u),(1,x.shape[1]));f.append(S.features(x,u))
    return {k:np.array([float(x[k][0]) for x in f]) for k in ('utility',*FEATURES)}

def compositions(f):
    out={k:f[k] for k in FEATURES}
    for mode in ('raw','rank'):
        x=f if mode=='raw' else {k:S.ranks(v) for k,v in f.items()}
        for name,ks in {**{k:(k,) for k in FEATURES},**COMBOS}.items():
            y=np.mean([x[k] for k in ks],axis=0)
            if name in COMBOS:out[name+'-'+mode]=y
            for w in (.25,.5,.75):out[f'utility+{name}-{mode}-{int(w*100)}']=(1-w)*x['utility']+w*y
    return out

def choices(d):
    keys=d['legalKeys'];n=len(keys);actual=keys.index(d['selected']);need(actual==int(np.argmax(d['scores'])),'RECORDED_SELECTION_DRIFT')
    if n==1:return {'recorded':0,'math-only':0},{'recorded':0,'root-utility':0},{}
    finalists=d['finalists'];idx=[c['index'] for c in finalists];allowed=d['eligibleFinalists'];need(actual in allowed,'DOMINANCE_DRIFT');positions=[idx.index(i) for i in allowed]
    raw=np.asarray(d['deepMathScores']);adj=np.asarray(d['deepAdjustedScores']);need(actual==min(allowed,key=lambda i:(-adj[idx.index(i)],i)),'FINALIST_SELECTION_DRIFT')
    for j,c in enumerate(finalists):
        a=[.5*h['values'][-1]+.5*np.mean(h['values'])+h['tradeAdjustment'] for h in c['paths']];need(abs(raw[j]-(.5*np.mean(a)+.5*min(a)))<EPS,'DEEP_SCORE_DRIFT')
    f=component_scores([[h['vectors'] for h in finalists[j]['paths']] for j in positions],raw[positions]);root=component_scores(d['rootFaculties'],d['shortScores'])
    fs={'recorded':actual,'math-only':min(allowed,key=lambda i:(-raw[idx.index(i)],i))};rs={'recorded':actual,'root-utility':int(np.argmax(root['utility']))}
    for k,v in compositions(f).items():fs[k]=allowed[min(range(len(allowed)),key=lambda j:(-v[j],allowed[j]))]
    for k,v in compositions(root).items():rs[k]=int(np.argmax(v))
    diag={}
    for j,i in enumerate(idx):
        row={'key':keys[i],'index':i,'eligible':i in allowed,'rootUtilityRank':int(np.sum(root['utility']>root['utility'][i]+EPS))+1,'rootComponents':{a:float(v[i]) for a,v in root.items()},'math':float(raw[j]),'adjusted':float(adj[j]),'deepMathRank':int(np.sum(raw>raw[j]+EPS))+1,'pathCapitalPopulation':[[t['capitalPopulation'] for t in h['trace'][1:]] for h in finalists[j]['paths']]}
        if i in allowed:
            a=allowed.index(i);row['deepComponents']={k:float(v[a]) for k,v in f.items()};row['deepRanks']={k:int(np.sum(v>v[a]+EPS))+1 for k,v in f.items()}
        diag[keys[i]]=row
    return fs,rs,diag

def original7(d,capitals,baseline):
    """Use the original D1/D2 faculty adapter, not an invented objective."""
    out={k:baseline[k] for k in ('recorded','math-only')}
    if len(d['legalKeys'])==1:return out,{}
    idx=[c['index'] for c in d['finalists']];allowed=d['eligibleFinalists'];js=[idx.index(i) for i in allowed]
    x=np.asarray([[D.faculties(h,capitals) for h in c['paths']] for c in d['finalists']])
    if d.get('neural',{}).get('status')=='APPLIED':need(np.allclose(x,d['neural']['faculties'],rtol=0,atol=EPS),'ORIGINAL_FACULTY_DRIFT')
    f=component_scores(x[js],[d['deepMathScores'][j] for j in js])
    for k,v in compositions(f).items():out[k]=allowed[min(range(len(allowed)),key=lambda j:(-v[j],allowed[j]))]
    diag={d['legalKeys'][i]:{'components':{k:float(v[j]) for k,v in f.items()},'ranks':{k:int(np.sum(v>v[j]+EPS))+1 for k,v in f.items()}} for j,i in enumerate(allowed)}
    return out,diag

def aggregate(rows,scope):
    names=sorted(set().union(*(r[scope] for r in rows)));out={}
    for name in names:
        next_d=[];end_d=[];changed=0
        for r in rows:
            i=r[scope].get(name,r['actualIndex']);base=r['candidates'][r['actualIndex']];a=r['candidates'][i];changed+=i!=r['actualIndex']
            for field,arr in [('next',next_d),('final',end_d)]:
                if a[field] is not None:arr.append({k:a[field][k]-base[field][k] for k in a[field]})
        def summary(ds):return {'comparable':len(ds),'meanDelta':{k:float(np.mean([x[k] for x in ds])) for k in ds[0]} if ds else {},'capitalImproved':sum(x['capitalPopulation']>0 for x in ds),'capitalWorse':sum(x['capitalPopulation']<0 for x in ds),'capitalLost':sum(x['capitalHeld']<0 for x in ds),'territoryLost':sum(x['territory']<0 for x in ds)}
        out[name]={'positions':len(rows),'changed':changed,'next':summary(next_d),'final':summary(end_d)}
    return out

def run(base,archive,root):
    root=Path(root);root.mkdir(parents=True,exist_ok=True);rows=[];sources={}
    for variant in VARIANTS:
        plan,initial,steps,checks=load(base,variant,archive);o=outcomes(variant,initial,steps);by={r['step']:r for r in o['positions']};sources[variant]={'planHash':digest(plan),'verifiedSteps':o['verifiedSteps'],'sourceChecks':checks}
        for r in steps:
            if r['kind']!='action':continue
            d=r['decision'];fs,rs,diag=choices(d);a=by[r['step']];caps=[n['id'] for n in initial['systems'] if n['kind']=='capital' and n['owner']==d['actor']//6];seven,seven_diag=original7(d,caps,fs);need([c['key'] for c in a['candidates']]==d['legalKeys'],'COUNTERFACTUAL_KEY_DRIFT');rows.append(a|{'variant':variant,'actualIndex':d['legalKeys'].index(d['selected']),'finalist':fs,'root':rs,'original7':seven,'original7Diagnostic':seven_diag,'diagnostic':diag})
        print('COMPOSITION',variant,'verified',o['verifiedSteps'],'positions',len(o['positions']),flush=True)
    counts={'positions':len(rows),'legalAlternatives':sum(len(r['candidates']) for r in rows),'nextComparable':sum(c['next'] is not None for r in rows for c in r['candidates']),'finalComparable':sum(c['final'] is not None for r in rows for c in r['candidates'])}
    report={'schema':'sc08.existing-composition-diagnostic.v1','status':'COMPLETE_RETROSPECTIVE','sources':sources,'counts':counts,'newModelCalls':0,'liveAdmitted':False,'facultyAdapterHash':sha(HERE/'nanojev_sc08b_gs04b3d.py'),'scopeNote':'Finalist policies retain recorded dominance eligibility and coordinated forecasts. Root policies select directly from all legal orders using shallower forecasts, not equivalent to a new full planner. No learning or refitting. Fixed suffix labels are post hoc only. Global production/shortages/losses are campaign-wide; other metrics are acting polity. Missing suffixes excluded, not successes or failures. Means with unequal coverage not directly comparable. Original7 uses the existing D1/D2 faculty adapter; archived neural input parity checked when applied. One shared starting seed.','results':{s:aggregate(rows,s) for s in ('finalist','root','original7')},'byVariant':{v:{s:aggregate([r for r in rows if r['variant']==v],s) for s in ('finalist','root','original7')} for v in VARIANTS},'byHalf':{h:{s:aggregate([r for r in rows if (r['turn']<=3)==(h=='early')],s) for s in ('finalist','root','original7')} for h in ('early','late')},'focus':[{k:v for k,v in r.items() if k!='candidates'}|{'candidates':[c for c in r['candidates'] if c['key'] in r['diagnostic']]} for r in rows if r['variant']=='current' and r['step'] in (42,54)]}
    report['distinctChoiceVectors']={scope:len({tuple(r[scope].get(n,r['actualIndex']) for r in rows) for n in report['results'][scope]}) for scope in ('finalist','root','original7')}
    for name,data in [('summary-report.json',report),('decision-details.json',rows)]:
        p=root/name;t=p.with_suffix('.tmp');t.write_text(json.dumps(data,indent=2,allow_nan=False),encoding='utf-8');t.replace(p)
    print('COMPOSITION COMPLETE',counts,root,flush=True);return report

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,default=BASE);p.add_argument('--archive',type=Path);p.add_argument('--root',type=Path,default=BASE/'SC08-composition-diagnostic-01');a=p.parse_args();run(a.base,a.archive,a.root)
if __name__=='__main__':main()
