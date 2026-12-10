"""SC14C paired action interaction diagnostic. No autonomous campaigns or model calls."""
from __future__ import annotations
import argparse, hashlib, json, subprocess, zipfile
from pathlib import Path
from tools import nanojev_sc14a_industrial_diagnostic as D
HERE=Path(__file__).resolve().parent
need=D.need

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,x):Path(p).write_text(json.dumps(x,indent=2,allow_nan=False),encoding='utf8')
def routekey(r):return f"route:{r['i']}:{r['j']}:{r['g']}:"
def pair_for(ref):
    installed={routekey(r) for r in ref['physical'][0]['frames'][0]['routes']}
    missing=[k for k in ref['chain'] if k not in installed]
    need(len(missing)>=2,'NOT_ENOUGH_MISSING_ROUTES')
    for a in missing:
        for b in missing:
            if a!=b and a.split(':')[2]==b.split(':')[1] and a.split(':')[3]==b.split(':')[3]:return a,b,'serial'
    return missing[0],missing[1],'parallel'
def readzip(p):
    with zipfile.ZipFile(p) as z:
        need(z.testzip() is None,'ZIP_INTEGRITY '+str(p));out={}
        for n in z.namelist():
            if not n.endswith('.json'):continue
            key=n.replace('\\','/').rsplit('/',1)[-1];need(key not in out,'DUPLICATE_MEMBER '+key);out[key]=json.loads(z.read(n))
        return out

def audit(a,b):
    need(b['summary.json']==b['progress.json'],'SC14B_PROGRESS_DRIFT');rows=[]
    for label,cases in D.CASES.items():
        for step,target in cases:
            name=f'{label}-{step:04d}-probe.json';x=a[name];y=b[name];need(x['step']==step and x['route']==target,'CASE_DRIFT');need(D.digest(x['physical'])==D.digest(y['old']['physical']),'PHYSICAL_DRIFT')
            A,B,kind=pair_for(x);installed={routekey(r) for r in x['physical'][0]['frames'][0]['routes']};missing=[k for k in x['chain'] if k not in installed]
            traces=[]
            for representation,deep in [('legacy',y['old']['deep']),('network',y['deep'])]:
                matches=[f for f in deep if f['paths'][0]['orders'][0]['key']==target];need(len(matches)==1,'TARGET_TRACE_DRIFT')
                for k,h in enumerate(matches[0]['paths']):
                    actor=h['orders'][0]['actor'];orders=[o['key'] for o in h['orders'] if o['actor']==actor];traces.append(dict(representation=representation,hypothesis=k,orders=orders,allMissingNominallyOrdered=set(missing)<=set(orders),pairNominallyOrdered={A,B}<=set(orders)))
            rows.append(dict(label=label,step=step,target=target,A=A,B=B,pairType=kind,missing=missing,recordedTraces=traces,physicalFinal={p['mode']:p['frames'][-1]['metrics'] for p in x['physical']}))
    return rows

def interactions(values):
    # Slot-matched contrasts; delayed singleton is NOT interchangeable with early singleton.
    return {'AB':values['AB']-values['AW']-values['WB']+values['WW'],'BA':values['BA']-values['BW']-values['WA']+values['WW'],'orderABminusBA':values['AB']-values['BA']}

def summarize_arm(arm,caps):
    from tools import nanojev_sc08b_composition_diagnostic as Q
    f=arm['forecast'];valid=all(x['rootLegal'] and len(x['receipt'])==1 and x['receipt'][0]['legal'] for x in f)
    physical=arm['physical'];pv=all(x['legal'] for x in physical['receipts']);first,last=physical['frames'][0],physical['frames'][-1]
    out={'physicalValid':pv,'forecastValid':valid,'physicalDelta':{k:last['metrics'][k]-first['metrics'][k] for k in ('shortages','production','attrition','populationLost')},'physicalPopulation':last['population'],'physicalCapacity':sum(n['capacity'] for n in last['nodes']),'physicalFleet':sum(n['fleet'] for n in last['nodes']),'physicalCoverage':last['flow']['values']}
    if valid:
        paths=[x['trace'] for x in f];scores=[h['score'] for h in paths];utility=.5*sum(scores)/2+.5*min(scores);components=Q.component_scores([[Q.D.faculties(h,caps) for h in paths]],[utility]);out['components']={k:float(v[0]) for k,v in components.items()};out['value']=float(Q.compositions(components)['utility+all-four-raw-25'][0])
    return out

def summarize(out,caps):
    arms={k:summarize_arm(v,caps) for k,v in out['arms'].items()};result={'arms':arms,'interactions':{}}
    if all(x['physicalValid'] for x in arms.values()):
        for metric in ('shortages','production','attrition','populationLost'):
            # Higher is better for every reported benefit.
            sign=1 if metric=='production' else -1;result['interactions'][metric+'Benefit']=interactions({k:sign*v['physicalDelta'][metric] for k,v in arms.items()})
    if all(x['forecastValid'] for x in arms.values()):result['interactions']['composedValue']=interactions({k:v['value'] for k,v in arms.items()})
    result['autonomous']={k:[{'rootLegal':h['rootLegal'],'commerceOrders':[o['key'] for o in h['trace']['orders'] if o['actor']==h['trace']['orders'][0]['actor']]} if h['rootLegal'] else {'rootLegal':False} for h in v] for k,v in out['autonomous'].items()}
    return result

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('math','hybrid','sc14a','sc14b','root'):p.add_argument('--'+n,type=Path,required=True)
    p.add_argument('--live',action='store_true');a=p.parse_args(argv);root=a.root.resolve();root.mkdir(parents=True,exist_ok=True);need(not any(root.iterdir()),'OUTPUT_NOT_EMPTY')
    old,new=readzip(a.sc14a),readzip(a.sc14b);rows=audit(old,new);data={label:D.read_campaign(getattr(a,label)) for label in ('math','hybrid')};need(D.digest(data['math'][1])==D.digest(data['hybrid'][1]),'START_MISMATCH');need(data['math'][0]['law']==data['hybrid'][0]['law'] and data['math'][0]['runtimeSources']==data['hybrid'][0]['runtimeSources'],'SOURCE_MISMATCH')
    for label,(plan,initial,records) in data.items():
        need(plan['spec']['mathOnly']==(label=='math'),'CONTROL_MISMATCH');need(sha(getattr(a,label))==old['recorded-audit.json']['campaigns'][label]['archiveSHA256'],'SC14A_CAMPAIGN_DRIFT');need(all(sha(HERE/k)==v for k,v in plan['runtimeSources'].items()),'SC13_SOURCE_DRIFT')
    need(all(sha(HERE/k)==v for k,v in new['summary.json']['runtimeSources'].items()),'SC14B_SOURCE_DRIFT')
    for row in rows:
        d=data[row['label']][2][row['step']][1]['decision'];row['rootLegal']={k:row[k] in d['legalKeys'] for k in ('A','B')};need(all(row['rootLegal'].values()),'PAIR_ROOT_ILLEGAL')
    report={'schema':'sc14c.action-composition.v1','liveRequested':a.live,'archiveSHA256':{k:sha(getattr(a,k)) for k in ('math','hybrid','sc14a','sc14b')},'diagnosticSources':{k:sha(HERE/k) for k in ('sc14c_action_probe.js','nanojev_sc14c_action_diagnostic.py')},'cases':rows,'completed':[]};write(root/'recorded-audit.json',report)
    if a.live:
        from tools import nanojev_sc13a_experiment as X
        for row in rows:
            label,step=row['label'],row['step'];plan,initial,records=data[label];need(plan['law']==X.S.law_hashes(),'GAME_LAW_DRIFT');s,item=records[step];d=item['decision'];id=d['actor'];caps=[n['id'] for n in initial['systems'] if n['owner']==s['actors'][id]['p'] and n['kind']=='capital'];name=f'{label}-{step:04d}-probe.json';print('SC14C PROBE',label,step,row['pairType'],row['A'],row['B'],flush=True)
            args=dict(state=s,actor=id,keys=d['legalKeys'],observationHash=d['observationHash'],capitalIDs=caps,a=row['A'],b=row['B'],target=row['target'],winner=d['selected'],variant='current',ticks=8)
            proc=subprocess.run(['node',str(HERE/'sc14c_action_probe.js')],input=json.dumps(args,allow_nan=False),encoding='utf8',capture_output=True,timeout=3600);need(proc.returncode==0,'SC14C_REFUSED '+proc.stderr[-6000:]);out=json.loads(proc.stdout);write(root/name,out)
            ref=next(p for p in old[name]['physical'] if p['mode']=='wait');frames=out['arms']['WW']['physical']['frames'];need(len(frames)==len(ref['frames']),'WAIT_LENGTH_DRIFT');need(all(x['metrics']==y['metrics'] and x['ledger']==y['ledger'] and x['nodes']==y['nodes'] and x['routes']==y['routes'] and x['credits']==y['credits'] for x,y in zip(frames,ref['frames'])),'PHYSICAL_WAIT_DRIFT')
            for f in new[name]['deep']:
                key=d['legalKeys'][f['index']];observed=out['autonomous'].get(key)
                if observed is not None:need(all(h['rootLegal'] and D.digest(h['trace'])==D.digest(expected) for h,expected in zip(observed,f['paths'])),'RECORDED_AUTONOMOUS_DRIFT '+key)
            report['completed'].append({'label':label,'step':step,**summarize(out,caps)});write(root/'progress.json',report)
    write(root/'summary.json',report);print('SC14C COMPLETE',root,flush=True)
if __name__=='__main__':main()
