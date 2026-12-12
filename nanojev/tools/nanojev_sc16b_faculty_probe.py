"""SC16B: reuse GS04B1's economic specialist on SC15K's actual forecast frontier.
No gameplay, new training, new planner or operational scoring changes.
"""
from __future__ import annotations
import argparse, hashlib, json, math, re, zipfile
from pathlib import Path
from collections import Counter
from itertools import combinations
import numpy as np
from tools import nanojev_sc08b_gs04b1 as B
from tools.nanojev_sc08b_replay import digest

MODES=('matched_scalar','component_probability')
SCHEMA='sc16b.faculty-probe.v1'
WAIT='wait:-1:-1::'

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def dump(path,obj):
    path=Path(path);tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(obj,indent=2,allow_nan=False),encoding='utf-8');tmp.replace(path)
def read_cases(archive):
    cases=[]; counts=Counter()
    with zipfile.ZipFile(archive) as z:
        for name in sorted(z.namelist()):
            if not re.search(r'checkpoints[/\\]step-\d+\.json$',name):continue
            envelope=json.loads(z.read(name));p=envelope['payload']
            if digest(p)!=envelope['hash']:raise ValueError('CHECKPOINT_HASH_DRIFT '+name)
            outer=p.get('decision')
            if not outer:continue
            d=outer.get('strategic') or outer;status=d.get('neuralStatus','FORCED');counts[status]+=1
            if status!='APPLIED':continue
            fs=d['finalists'];idx=[f['index'] for f in fs];keys=[d['legalKeys'][i] for i in idx];a=idx.index(0)
            if keys[a]!=WAIT:raise ValueError('WAIT_IDENTITY_DRIFT')
            x=np.array([[[[h['trace'][t]['vector'][k] for k in (1,3)] for t in (1,4)] for h in f['paths']] for f in fs],float)
            if x.shape!=(len(keys),2,2,2) or not np.isfinite(x).all():raise ValueError('FORECAST_SHAPE_DRIFT')
            old=d['neural'];rows=old['prompts'];means=[]
            for i,m,text in rows:
                if i!=len(means):raise ValueError('PROMPT_ORDER_DRIFT')
                panel=json.loads(text.split('Geometric capability panels: candidate ',1)[1].split('. What is the mean',1)[0]);means.append(float(np.mean(panel)))
            if len(means)!=len(keys) or len(old['wide'])!=len(keys):raise ValueError('WIDE_SHAPE_DRIFT')
            r=B.make_prompts({'id':str(p['step']),'keys':keys,'anchor':a,'rows':[]},x)
            ctl=r['forecastControls']['economic']; eligible=[idx.index(i) for i in d['trialComposition']['eligible']]
            c={'step':p['step'],'turn':outer['turn'],'actor':outer['actor'],'role':outer['actor']%6,'keys':keys,'eligible':eligible,'anchor':a,'math':d['trialComposition']['values'],'hybridScores':[d['scores'][i] for i in idx],'oldWide':old['wide'],'oldMean':means,'oldPrompts':rows,'oldTokenHashes':old['tokenHashes'],'oldSelected':outer['hybridComparison']['hybridWinner'],'rows':{m:r['prompts']['economic']['wide'][m] for m in MODES},'exact':{'matched_scalar':ctl['forecast-scalar'],'component_probability':ctl['forecast-probability']},'economic':x[:,:,:,1].tolist()}
            cases.append(c)
    return cases,dict(counts)

def pair_result(cases,readout,target):
    correct=wrong=ties=0
    for c in cases:
        a=readout(c);b=target(c)
        for i,j in combinations(c['eligible'],2):
            y=b[i]-b[j];x=a[i]-a[j]
            if abs(y)<=1e-10:continue
            if abs(x)<=1e-10:ties+=1
            elif x*y>0:correct+=1
            else:wrong+=1
    n=correct+wrong+ties
    return {'correct':correct,'reversed':wrong,'readoutTies':ties,'informative':n,'agreement':(correct+.5*ties)/n if n else None}

def choose(cases):
    # Fixed selection: one earliest informative industrial and commerce case per
    # two-turn block, not selected by neural output, score margin or winner.
    out=[]
    for start in range(1,13,2):
        for role in (1,5):
            pool=[c for c in cases if start<=c['turn']<start+2 and c['role']==role and all(len({c['exact'][m][i] for i in c['eligible']})>1 for m in MODES)]
            if pool:out.append(min(pool,key=lambda c:c['step']))
    return out

def outcome(c,values):
    i=max(c['eligible'],key=lambda i:values[i]);e=c['exact']['matched_scalar'];return {'key':c['keys'][i],'conditionalEconomicRegret':max(e[j] for j in c['eligible'])-e[i],'conditionalEconomicScore':e[i]}

def prepare(archive):
    cases,counts=read_cases(archive);deck=choose(cases)
    metrics={'all':pair_result(cases,lambda c:c['oldWide'],lambda c:c['oldMean']),'inverted':pair_result(cases,lambda c:[-x for x in c['oldWide']],lambda c:c['oldMean'])}
    roles={}
    for role in range(6):
        cs=[c for c in cases if c['role']==role];roles[str(role)]={'applied':len(cs),'probabilityInformative':sum(len({c['exact']['component_probability'][i] for i in c['eligible']})>1 for c in cs),'meanReadout':pair_result(cs,lambda c:c['oldWide'],lambda c:c['oldMean'])}
    for c in cases:
        math_values=dict(zip(c['eligible'],c['math']));c['controls']={'mathematics':outcome(c,math_values),'recordedHybrid':outcome(c,c['hybridScores']),'oldWide':outcome(c,c['oldWide']),**{m:outcome(c,c['exact'][m]) for m in MODES}}
    def aggregate(cs):
        return {k:float(np.mean([c['controls'][k]['conditionalEconomicRegret'] for c in cs])) for k in cs[0]['controls']} | {'randomExpected':float(np.mean([max(c['exact']['matched_scalar'][j] for j in c['eligible'])-np.mean([c['exact']['matched_scalar'][j] for j in c['eligible']]) for c in cs])),'positions':len(cs)}
    economic=[c for c in cases if c['role'] in (1,5)]
    return {'schema':SCHEMA,'sourceSHA256':sha(archive),'sourcePromptSHA256':sha(B.__file__),'statusCounts':counts,'recordedMeanAudit':metrics,'roles':roles,'economicConditionalRegret':aggregate(economic),'deckConditionalRegret':aggregate(deck),'selection':'earliest informative industrial/commerce per two-turn block; applied historical cases only','deck':deck,'maximumNewPromptsIncludingParityWitnesses':len({r[2] for c in deck for m in MODES for r in c['rows'][m]}|{r[2] for c in deck[:1] for r in c['oldPrompts']})}

def capture(plan,cap):
    deck=plan['deck'];assert deck,'NO_INFORMATIVE_CASES'
    # Reuse model identity admission in frozen_model. Verify actual readout and
    # tokenization against the archived scalar prompt before trying new modes.
    c=deck[0];view={'candidates':[{'key':k} for k in c['keys']]};_,detail,_,hashes=cap.score(view,'A',c['oldPrompts'],None)
    if hashes!=c['oldTokenHashes'] or not np.allclose(detail['wide'],c['oldWide'],rtol=0,atol=1e-7):raise ValueError('HISTORICAL_WIDE_PARITY_FAILED')
    out=[]
    for c in deck:
        view={'candidates':[{'key':k} for k in c['keys']]};rec={'step':c['step'],'readouts':{},'hashes':{},'outcomes':{}}
        for m in MODES:
            _,d,_,h=cap.score(view,'A',c['rows'][m],None);v=d['wide']
            if len(v)!=len(c['keys']) or not all(math.isfinite(x) for x in v):raise ValueError('INVALID_WIDE_READOUT')
            rec['readouts'][m]=v;rec['hashes'][m]=h;rec['outcomes'][m]=outcome(c,v)
        out.append(rec);print('SC16B captured',c['step'],flush=True)
    bystep={c['step']:c for c in out}
    return {'scope':'conditional forecast labels only; no game action, calibration or deployment','parity':'PASS','modelCalls':cap.calls,'records':out,'conditionalRegret':{m:float(np.mean([r['outcomes'][m]['conditionalEconomicRegret'] for r in out])) for m in MODES},'agreement':{m:pair_result(deck,lambda c:bystep[c['step']]['readouts'][m],lambda c:c['exact'][m]) for m in MODES}}

def main(argv=None):
    p=argparse.ArgumentParser();p.add_argument('--archive',type=Path,required=True);p.add_argument('--root',type=Path,required=True);p.add_argument('--base',type=Path,default=Path(__file__).resolve().parents[2]/'runtime/reports/space-captain-sc08b');p.add_argument('--prepare-only',action='store_true');a=p.parse_args(argv)
    if a.root.exists() and any(a.root.iterdir()):raise ValueError('OUTPUT_NOT_EMPTY')
    a.root.mkdir(parents=True,exist_ok=True);plan=prepare(a.archive);dump(a.root/'plan.json',plan)
    print('SC16B',json.dumps({k:v for k,v in plan.items() if k!='deck'}),flush=True)
    if a.prepare_only:return
    from tools.nanojev_sc08b_smoke import frozen_model
    with frozen_model(a.base.resolve()) as model:result=capture(plan,model[3])
    dump(a.root/'report.json',result);print('SC16B',json.dumps({k:v for k,v in result.items() if k!='records'}),flush=True)
if __name__=='__main__':main()
