"""SC08 replay-driven decision architecture screen; no model load or game changes."""
from __future__ import annotations
import argparse, hashlib, itertools, json, math, re, subprocess
from pathlib import Path
import numpy as np

BASE = Path(__file__).resolve().parents[2]
LAB = BASE/'game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory'
REPORTS = BASE/'runtime/reports/space-captain-sc08b'
BRIDGE = Path(__file__).with_name('sc08_decision_architecture.js')
WAIT = 'wait:-1:-1::'

def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()

def read(path,binding=None):
    x=json.loads(path.read_text(encoding='utf-8-sig'))
    if x['hash']!=digest(x['payload']) or (binding is not None and x['binding']!=binding):
        raise ValueError(f'Seal mismatch: {path}')
    return x

def recording(root):
    p=read(root/'plan.json'); plan=p['payload']; spec=plan['spec']
    if p['binding']!=digest(plan) or plan['schema']!='sc08.smoke.small-world.v1' or spec['mode']!='sim':
        raise ValueError('Expected sealed autonomous smoke campaign')
    world=root/'worlds'/spec['id']; init=read(world/'initial.json'); initial=init['payload']['state']
    binding=digest({'plan':digest(plan),'spec':spec,'initial':digest(init['payload'])})
    if init['binding']!=binding: raise ValueError('Initial seal mismatch')
    files=sorted((world/'checkpoints').glob('step-*.json')); stride=len(initial['actors'])+1
    if len(files)!=spec['turns']*stride or spec['turns']<2: raise ValueError('Complete campaign of at least two turns required')
    steps=[]; state=initial
    for i,f in enumerate(files,1):
        x=read(f,binding)['payload']; t,j=divmod(i-1,stride)
        if f.name!=f'step-{i:08d}.json' or x['step']!=i or x['previous']!=digest(state) or x['stateDigest']!=digest(x['state']): raise ValueError(f'Broken state chain at {i}')
        if x['previousMemory']!=digest({}) or x['memoryDigest']!=digest({}) or x['memory']!={}:raise ValueError(f'Unexpected memory at {i}')
        if x['kind']!=('tick' if j==stride-1 else 'action'): raise ValueError(f'Wrong frame at {i}')
        if j<stride-1:
            d=x['decision']; keys=d['legalKeys']; s=np.asarray(d['scores'],float)
            if d['actor']!=(j+t)%(stride-1) or d['turn']!=t+1 or len(set(keys))!=len(keys) or len(keys)!=len(s) or not np.isfinite(s).all() or keys[int(s.argmax())]!=d['selected']: raise ValueError(f'Bad decision at {i}')
        state=x['state']; steps.append(x)
    return plan,initial,steps

def ranks(v):
    v=np.asarray(v,float); d=v[:,None]-v[None,:]
    return ((d>1e-10).sum(1)+.5*(np.abs(d)<=1e-10).sum(1))/len(v)

def forecast(d):
    """Read authored mathematical inputs, never parse model responses."""
    n=len(d['legalKeys']); w=np.zeros(n); b=np.zeros(n)
    if n==1:return w,b
    seen=set()
    for i,kind,p in d['prompts']:
        if kind!='matched_scalar':continue
        a=re.search(r'Objective weights for progress, security, welfare, economy, legitimacy: (\[[^\]]+\])',p)
        start=p.index('Candidate forecasts: ')+len('Candidate forecasts: ')
        data,_=json.JSONDecoder().raw_decode(p[start:]); weights=np.array(json.loads(a.group(1)),float); v=np.array([x['vector'] for x in data],float)
        if i in seen or v.shape!=(2,5) or weights.shape!=(5,) or not np.isfinite(v).all() or not np.isfinite(weights).all() or np.any(weights<=0) or np.any((v<0)|(v>100)): raise ValueError('Forecast schema mismatch')
        if 'first with probability 0.65 and second with probability 0.35' not in p: raise ValueError('Forecast probability mismatch')
        w[i]=np.dot([.65,.35],v@weights/weights.sum()); b[i]=np.min(v)
        seen.add(i)
    if seen!=set(range(n)):raise ValueError('Incomplete mathematical forecast input')
    return w,b

# 3 x 4 x 3 x 3 x 4 x 3 = 1296 predeclared combinations.
AXES=(('half','family','candidate'),('exponential','linear','sigmoid','quadratic'),('flat','mean','max'),('none','recent','accumulated'),('recorded','utility','blend','bottleneck'),('mode','sample','tempered'))

def normalize(x):
    x=np.asarray(x,float); return x/x.sum()

def modulation(x,method):
    # All are positive, monotone and neutral at x=0. Strength is fixed.
    if method=='exponential':return np.exp(3*x)
    if method=='linear':return np.maximum(.05,1+1.5*x)
    if method=='sigmoid':return 2/(1+np.exp(-4*x))
    if method=='quadratic':return (1+.9*x)**2
    raise ValueError(method)

def firstmax(x):
    x=np.asarray(x,float); return int(np.flatnonzero(x>=x.max()-1e-12)[0])

def distribution(keys,evidence,history,config):
    prior,mod,hierarchy,memory,_,selection=config
    if len(keys)==1:return np.ones(1)
    if WAIT not in keys:raise ValueError('No legal wait reference')
    families=list(dict.fromkeys(k.split(':')[0] for k in keys)); group=np.array([families.index(k.split(':')[0]) for k in keys]); g=len(families); wi=families.index('wait')
    counts=np.bincount(group,minlength=g); base=np.ones(g)
    if prior=='half':base[:]=.5/(g-1);base[wi]=.5
    elif prior=='candidate':base=counts.astype(float)
    if memory!='none' and history:
        past=history[-1:] if memory=='recent' else history
        freq=np.array([past.count(f)/len(past) for f in families]);base*=1+freq
    base=normalize(base)
    x=np.asarray(evidence,float); z=modulation(x-x[keys.index(WAIT)],mod)
    if hierarchy=='flat':
        p=normalize(base[group]*z/counts[group]); groups=np.bincount(group,weights=p,minlength=g)
    else:
        agg=np.array([(np.mean if hierarchy=='mean' else np.max)(z[group==j]) for j in range(g)])
        groups=normalize(base*agg);p=np.zeros(len(keys))
        for j in range(g):p[group==j]=groups[j]*normalize(z[group==j])
    if selection=='mode':
        if hierarchy=='flat':i=firstmax(p)
        else:
            ids=np.flatnonzero(group==firstmax(groups));i=int(ids[firstmax(p[ids])])
        p=np.eye(1,len(keys),i)[0]
    elif selection=='tempered':
        # Temper group and conditional distributions separately; do not
        # reintroduce family-size effects via candidate-wise temperature.
        groups=normalize(groups**2)
        for j in range(g):p[group==j]=groups[j]*normalize(p[group==j]**2)
    if not np.isfinite(p).all() or np.any(p<0) or not np.isclose(p.sum(),1):raise ValueError('Invalid probability distribution')
    return p

GATE_AXES=((.25,.5,.75),AXES[1],('mean','max'),('none','recent'),AXES[4])

def independent_gates(keys,evidence,history,config):
    """Each legal non-wait activity has an independent prior Bernoulli gate.

    If several gates open, choose uniformly among open families; if none
    open, wait. Integrate the exact distribution instead of drawing samples.
    A gate acts on a family, not on the number of destinations/alternatives.
    """
    p0,mod,aggregation,memory,_=config
    if len(keys)==1:return np.ones(1)
    families=list(dict.fromkeys(k.split(':')[0] for k in keys if k!=WAIT))
    wi=keys.index(WAIT);x=np.asarray(evidence,float);z=modulation(x-x[wi],mod)
    groups=[np.array([i for i,k in enumerate(keys) if k.split(':')[0]==f]) for f in families]
    odds=np.array([(np.mean if aggregation=='mean' else np.max)(z[ids]) for ids in groups])*p0/(1-p0)
    if memory=='recent' and history:odds*=np.array([2. if f==history[-1] else 1. for f in families])
    gate=odds/(1+odds);out=np.zeros(len(keys));out[wi]=np.prod(1-gate)
    for j,ids in enumerate(groups):
        # Distribution of number of OTHER open gates. Uniform arbitration
        # contributes E[1/(1+N)] conditional on this gate being open.
        poly=np.array([1.])
        for k,q in enumerate(gate):
            if k!=j:poly=np.convolve(poly,[1-q,q])
        mass=gate[j]*np.sum(poly/np.arange(1,len(poly)+1));out[ids]=mass*normalize(z[ids])
    if not np.isclose(out.sum(),1) or np.any(out<0):raise ValueError('Invalid gate distribution')
    return normalize(out)

def make_cases(steps,positions):
    actions=[s['decision'] for s in steps if s['kind']=='action']; hist={};cases=[]
    if len(actions)!=len(positions):raise ValueError('Missing counterfactual position')
    for d,pos in zip(actions,positions):
        keys=d['legalKeys']
        if keys!=[o['key'] for o in pos['outcomes']]:raise ValueError('Counterfactual alignment mismatch')
        u,b=forecast(d);r=ranks(d['scores']);q=ranks(u);g=ranks(b)
        evidence={'recorded':r,'utility':q,'blend':.5*(r+q),'bottleneck':.25*r+.25*q+.5*g}
        pos.update(keys=keys,evidence=evidence,history=hist.get(d['actor'],[])[:],selected=keys.index(d['selected']))
        hist.setdefault(d['actor'],[]).append(d['selected'].split(':')[0]);cases.append(pos)
    return cases

METRICS=('utility','population','capitalPopulation','capitalFood','capitalEnergy','capitalFleet','capitals','territory','fleet','capacity','technology','legitimacy','credits','shortages','populationLost')

def prepare(c):
    for stage in ('round','final'):
        c[stage+'Mask']=np.array([o[stage] is not None for o in c['outcomes']],float)
        c[stage+'Matrix']=np.array([[o[stage][k] if o[stage] is not None else 0. for k in METRICS] for o in c['outcomes']],float)

def evaluate(cases,probs):
    n=len(cases); result={'positions':n,'changedMass':float(np.mean([1-p[c['selected']] for c,p in zip(cases,probs)])), 'waitMass':float(np.mean([p[c['keys'].index(WAIT)] for c,p in zip(cases,probs)]))}
    for stage in ('round','final'):
        mass=sum(float(p@c[stage+'Mask']) for c,p in zip(cases,probs)); sums=sum((p@c[stage+'Matrix'] for c,p in zip(cases,probs)),start=np.zeros(len(METRICS)))
        result[stage]={'comparableMass':mass/n,'conditionalMeanDelta':dict(zip(METRICS,(sums/mass).tolist())) if mass>1e-12 else None}
    return result

def screen(cases):
    for c in cases:prepare(c)
    split=max(c['turn'] for c in cases)//2
    dev=[i for i,c in enumerate(cases) if c['turn']<=split]; exam=[i for i,c in enumerate(cases) if c['turn']>split]
    def results(ps):
        return {label:evaluate([cases[i] for i in ids],[ps[i] for i in ids]) for label,ids in [('all',range(len(cases))),('early',dev),('late',exam)]}
    controls={}
    for name in ('recorded','utility','bottleneck','wait','uniform','neutral-half'):
        ps=[]
        for c in cases:
            n=len(c['keys']); idx=c['selected'] if name=='recorded' else c['keys'].index(WAIT) if name=='wait' else int(np.argmax(c['evidence'].get(name,np.zeros(n))))
            p=np.eye(1,n,idx)[0] if name not in ('uniform','neutral-half') else np.ones(n)/n if name=='uniform' else distribution(c['keys'],np.zeros(n),[],('half','exponential','mean','none','recorded','sample'))
            ps.append(p)
        controls[name]=results(ps)
    arms={}; signatures={}; choices={}
    def register(name,ps):
        arms[name]=results(ps)
        sig=digest([np.round(p,12).tolist() for p in ps]);signatures[name]=sig
        choices[name]=[int(firstmax(p)) for p in ps]
    for cfg in itertools.product(*AXES):
        ps=[distribution(c['keys'],c['evidence'][cfg[4]],c['history'],cfg) for c in cases]
        register('/'.join(cfg),ps)
    for cfg in itertools.product(*GATE_AXES):
        ps=[independent_gates(c['keys'],c['evidence'][cfg[4]],c['history'],cfg) for c in cases]
        register('gate/'+ '/'.join(map(str,cfg)),ps)
    # Selection by early half only; late results are descriptive, not an independent test.
    # Full comparability required for selected deterministic arms; no hiding illegal suffixes.
    def qualifies(a):
        f=a['early']['final'];d=f['conditionalMeanDelta'];return f['comparableMass']>=1-1e-10 and d is not None and d['utility']>1e-10 and d['capitalPopulation']>=-1e-10 and d['capitals']>=-1e-10 and d['territory']>=-1e-10 and d['shortages']<=1e-10
    eligible=[k for k,v in arms.items() if qualifies(v)]
    eligible.sort(key=lambda k:(arms[k]['early']['final']['conditionalMeanDelta']['utility'],arms[k]['early']['final']['conditionalMeanDelta']['capitalPopulation'], -arms[k]['early']['final']['conditionalMeanDelta']['shortages']),reverse=True)
    # Round screen: do not confuse exact continuation compatibility with
    # policy quality. Select on early turns only; report late unchanged.
    def round_ok(a,split='early'):
        r=a[split]['round'];d=r['conditionalMeanDelta']
        return r['comparableMass']>=1-1e-10 and d is not None and d['utility']>1e-10 and d['capitalPopulation']>=-1e-10 and d['capitals']>=-1e-10 and d['territory']>=-1e-10 and d['shortages']<=1e-10
    local=[k for k,v in arms.items() if round_ok(v)]
    local.sort(key=lambda k:arms[k]['early']['round']['conditionalMeanDelta']['utility'],reverse=True)
    def unique(names):
        seen=set();out=[]
        for k in names:
            if signatures[k] not in seen:seen.add(signatures[k]);out.append(k)
        return out
    shortlist=unique(local)[:5]
    details={}
    for k in shortlist:
        details[k]=[{'step':c['step'],'role':c['role'],'polity':c['polity'],'turn':c['turn'],'recorded':c['keys'][c['selected']],'modal':c['keys'][i],'outcome':c['outcomes'][i]} for c,i in zip(cases,choices[k]) if i!=c['selected']]
    oracle={}
    for stage in ('round','final'):
        counts={'positionsWithPopulationGain':0,'positionsWithUtilityGain':0,'positionsWithBoth':0,'positionsWithShortageReduction':0}
        for c in cases:
            a=[o[stage] for o in c['outcomes'] if o[stage] is not None]
            counts['positionsWithPopulationGain']+=any(x['capitalPopulation']>0 for x in a)
            counts['positionsWithUtilityGain']+=any(x['utility']>1e-10 for x in a)
            counts['positionsWithBoth']+=any(x['capitalPopulation']>0 and x['utility']>1e-10 for x in a)
            counts['positionsWithShortageReduction']+=any(x['shortages']<0 for x in a)
        oracle[stage]=counts
    return {'axes':AXES,'gateAxes':GATE_AXES,'arms':arms,'controls':controls,'uniqueDistributions':len(set(signatures.values())),'earlyQualified':unique(eligible),'earlySelected':unique(eligible)[:5],'earlyRoundQualified':unique(local),'earlyRoundSelected':shortlist,'lateRoundReplicated':[k for k in unique(local) if round_ok(arms[k],'late')],'selectedDecisionDetails':details,'oracleOpportunities':oracle,'splitTurn':split}

def run(replay,lab,root):
    plan,initial,steps=recording(replay); source_hashes={k:hashlib.sha256((lab/k).read_bytes()).hexdigest() for k in ('lab.js','planning.js','policy.js','../../decision.js')}
    if any(v!=plan['law'][k] for k,v in source_hashes.items()):raise ValueError('Historical law mismatch')
    root.mkdir(parents=True,exist_ok=True)
    manifest={'schema':'sc08.decision-architecture.v1','recording':digest({'plan':plan,'initial':initial,'steps':steps}),'law':source_hashes,'runner':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'bridge':hashlib.sha256(BRIDGE.read_bytes()).hexdigest(),'axes':AXES,'gateAxes':GATE_AXES}
    # Canonical roundtrip turns tuples into JSON arrays.
    manifest=json.loads(json.dumps(manifest)); mp=root/'plan.json'
    if mp.exists() and json.loads(mp.read_text())!=manifest:raise ValueError('Report root has different source/plan')
    write(mp,manifest)
    print('SC08 DA validating and executing all single-order counterfactual suffixes',flush=True)
    proc=subprocess.run(['node',str(BRIDGE),str(lab)],input=json.dumps({'initial':initial,'steps':steps,'law':source_hashes}),capture_output=True,encoding='utf-8',timeout=600)
    if proc.returncode:raise RuntimeError(proc.stderr[-4000:])
    positions=json.loads(proc.stdout);write(root/'counterfactuals.json',positions)
    cases=make_cases(steps,positions);print('SC08 DA screening 1296 compositions plus 192 independent-gate configurations',flush=True)
    out=screen(cases); out.update(status='COMPLETE',qualification='SINGLE_CAMPAIGN_RETROSPECTIVE_NOT_LIVE_ADMISSION',planHash=digest(manifest),positions=len(cases),legalCandidates=sum(len(c['keys']) for c in cases),newModelCalls=0,fullSuffixCandidates=sum(o['final'] is not None for c in cases for o in c['outcomes']),roundCandidates=sum(o['round'] is not None for c in cases for o in c['outcomes']),liveAdmitted=False)
    write(root/'summary-report.json',out)
    overview={k:out[k] for k in ('status','qualification','planHash','positions','legalCandidates','newModelCalls','fullSuffixCandidates','roundCandidates','uniqueDistributions','oracleOpportunities','earlySelected','earlyRoundSelected','liveAdmitted')}
    overview.update(configurations=len(out['arms']),earlyRoundQualified=len(out['earlyRoundQualified']),lateRoundReplicated=len(out['lateRoundReplicated']),selected={k:out['arms'][k] for k in out['earlyRoundSelected']})
    write(root/'overview.json',overview)
    print('SC08 DA COMPLETE',out['positions'],out['legalCandidates'],'eligible',len(out['earlyQualified']),'report',root/'summary-report.json',flush=True)
    return out

def write(path,x):
    tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(json.dumps(x,indent=2,allow_nan=False),encoding='utf-8');tmp.replace(path)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--replay',type=Path,default=REPORTS/'SC08-smoke-sim-01');p.add_argument('--root',type=Path,default=REPORTS/'SC08-decision-architecture-01');p.add_argument('--lab',type=Path,default=LAB);a=p.parse_args();run(a.replay,a.lab,a.root)
if __name__=='__main__':main()
