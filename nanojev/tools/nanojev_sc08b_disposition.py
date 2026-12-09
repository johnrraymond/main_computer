"""SC08 direct strategic disposition / bake-in screen, read-only replay, frozen heads."""
from __future__ import annotations
import argparse, hashlib, itertools, json, math, shutil, subprocess
from pathlib import Path
import numpy as np
from tools import nanojev_sc08b_decision_architecture as D

SCHEMA='sc08.strategic-disposition.v1'
BRIDGE=Path(__file__).with_name('sc08_disposition_observations.js')
ROOT=D.REPORTS/'SC08-disposition-bakein-01'
# Full factorial. No label-driven choice of design or prompt budget.
AXES=((.25,.5,.75),('shared','normalized','independent'),('reset','ema'),('logodds','linear'),(.5,1.),('immediate','terminal','balanced','minimax'),('mode','gate-mode','sample'))
CPU=('fixed','math','half-math','math-utility','math-geometry')
GPU=('direct-Wide','direct-LoRA','panel-Wide','panel-LoRA','direct-Wide-absolute','complementary','shuffled-complementary','shuffled-direct','shuffled-panel')
W=np.array([.65,.35]); EPS=1e-10

def compact(v):
    # Only L.observation. No state hash, true foreign inventories or later actions.
    a=v['actor']; p=v['polity']; nodes=[]
    for n in v['systems']:
        nodes.append([n['id'],n['owner'],n['kind'],n['capacity'],n['population'],n['fleet'],n['stock'],n['damage'],n['blockaded'],n['observedAt']])
    return ('Turn '+str(v['t'])+'; actor '+json.dumps({k:a[k] for k in ('p','role','credits','loyalty','objective')},separators=(',',':'))+'; own polity '+json.dumps({k:p[k] for k in ('technology','legitimacy','unrest')},separators=(',',':'))+'. Systems [id,owner,kind,capacity,population,fleet,stock,damage,blockaded,observedTurn] '+json.dumps(nodes,separators=(',',':'))+'. Routes '+json.dumps(v['routes'],separators=(',',':'))+'; links '+json.dumps([[l['a'],l['b'],l['capacity']] for l in v['links']],separators=(',',':'))+'; pacts '+json.dumps(v['pacts'],separators=(',',':'))+'; offers '+json.dumps(v['offers'],separators=(',',':'))+'.')

def vector_after(p,tag):
    a=p.index(tag)+len(tag);return json.JSONDecoder().raw_decode(p[a:])[0]

def tensors(d):
    n=len(d['legalKeys']);x=np.zeros((n,2,2,5));w=np.ones(5)/5
    if n==1:return x,w
    seen=set()
    for i,kind,p in d['prompts']:
        if kind!='trajectory':continue
        v=np.array(vector_after(p,'Candidate checkpoint vectors: '),float)
        wt=np.array(vector_after(p,'Objective weights (progress, security, welfare, economy, legitimacy): '),float)
        if i in seen or v.shape!=(2,2,5) or not np.isfinite(v).all() or wt.shape!=(5,) or not np.isfinite(wt).all() or np.any(wt<=0):raise ValueError('Forecast tensor drift')
        x[i]=v;w=wt/wt.sum();seen.add(i)
    if seen!=set(range(n)):raise ValueError('Incomplete trajectory input')
    # Cross-check independently recorded matched scalar inputs.
    u,_=D.forecast(d)
    if not np.allclose(x[:,1]@w@W,u,atol=1e-9,rtol=0):raise ValueError('Forecast scalar parity drift')
    return x,w

def case_for(d,pos,v):
    keys=d['legalKeys'];families=list(dict.fromkeys(k.split(':')[0] for k in keys));groups=[np.flatnonzero([k.split(':')[0]==f for k in keys]) for f in families];wi=families.index('wait')
    x,w=tensors(d);u=x@w@W; g=np.min(x,axis=(1,2,3));b=np.min(x@w,axis=(1,2));
    if 'composition' in d:
        f=np.asarray(d['composition']['faculties'],float)
        if f.shape!=(len(keys),2,4,7) or not np.isfinite(f).all() or np.any((f<0)|(f>1)):raise ValueError('Commerce faculty drift')
        g=(np.exp(np.log(f+.05).mean(3))-.05).mean((1,2))
    tactical={'immediate':D.ranks(u[:,0]),'terminal':D.ranks(u[:,1]),'balanced':.5*(D.ranks(u[:,1])+D.ranks(g)),'minimax':D.ranks(b)}
    # Uniform within-family mean forecast (NOT mean of nonlinear win probabilities).
    panels=np.array([x[ids].mean(0) for ids in groups]).round(8);ref=panels[wi]
    diff=panels-ref;wins=np.where(diff>EPS,1.,np.where(diff<-EPS,0.,.5));truth=(wins@w@W).mean(1)
    state=compact(v); prompts=[]
    for j,f in enumerate(families):
        if len(families)==1:break
        direct=f'{state} Available activity types: {", ".join(families)}. No specific order is selected yet. How desirable is undertaking the activity {f} for this actor in the observed situation? Give a numerical disposition from 0 (strongly discourage) through 50 (neutral) to 100 (strongly encourage). Return only the number.'
        panel=(f'Objective weights (progress, security, welfare, economy, legitimacy): {w.tolist()}. Two hypothetical forecasts have probabilities 0.65 and 0.35 in that order. First checkpoint is one action and tick; second is four turns with other actors. Activity {f} has mean forecast vectors across its legal implementations: {panels[j].round(8).tolist()}. Waiting checkpoint vectors: {ref.round(8).tolist()}. Choose a checkpoint equally, a hypothesis by its probability, and an objective component by its normalized weight. What is the probability the activity component is higher than waiting? Count equality as half. Return only a number from 0 to 1.')
        prompts.extend([(j,'direct',direct),(j,'panel',panel)])
    c=dict(pos,keys=keys,families=families,groups=groups,wait=wi,selected=keys.index(d['selected']),tactical=tactical,math=2*truth-1,mathUtility=relative(np.array([u[ids,1].mean() for ids in groups]),wi),mathGeometry=relative(np.array([g[ids].mean() for ids in groups]),wi),truth=truth,prompts=prompts)
    D.prepare(c);return c

def relative(raw,wi):
    # Ordinal modulation, not calibrated neural probabilities. Preserve exact ties.
    r=D.ranks(raw);return r-r[wi]

def evidence(c,mode,cache):
    if mode=='fixed':return np.zeros(len(c['families']))
    if mode=='math':return c['math']
    if mode=='half-math':return .5*c['math']
    if mode=='math-utility':return c['mathUtility']
    if mode=='math-geometry':return c['mathGeometry']
    if len(c['families'])==1:return np.zeros(1)
    def raw(typ,head):return np.array([cache[p][head] for _,k,p in c['prompts'] if k==typ])
    if mode=='direct-Wide-absolute':
        z=np.clip(raw('direct','Wide')/50-1,-1,1);z[c['wait']]=0.;return z
    if mode in GPU[:4]:
        typ,head=mode.split('-');return relative(raw(typ,head),c['wait'])
    a=relative(raw('direct','Wide'),c['wait']);b=relative(raw('panel','LoRA'),c['wait']);neural=(a+b)/2
    if mode.startswith('shuffled-'):
        ids=np.flatnonzero(np.arange(len(neural))!=c['wait']);rng=np.random.default_rng(71029000+c['step']);perm=rng.permutation(ids)
        if mode=='shuffled-direct':
            a[ids]=a[perm];return a
        if mode=='shuffled-panel':
            b[ids]=b[perm];return b
        neural[ids]=neural[perm]
    return .5*(c['math']+neural)

def modulate(prior,z,kind,strength):
    z=np.asarray(z,float)
    if kind=='logodds':return 1/(1+np.exp(-(math.log(prior/(1-prior))+4*strength*z)))
    return np.clip(prior+strength*.5*z,.001,.999)

def mass(c,z,cfg):
    p,arb,_,kind,strength,_,_=cfg;wi=c['wait'];ids=np.flatnonzero(np.arange(len(z))!=wi);out=np.zeros(len(z))
    if not len(ids):return np.ones(1)
    q=modulate(p,z[ids],kind,strength);odds=q/(1-q)
    if arb=='shared':
        act=float(modulate(p,np.max(z[ids]),kind,strength));out[wi]=1-act;out[ids]=act*D.normalize(odds)
    elif arb=='normalized':
        # Normalize family odds relative to neutral prior odds; family count alone cannot raise activity mass.
        out[wi]=1-p;out[ids]=p/len(ids)*odds/(p/(1-p));out=D.normalize(out)
    elif arb=='independent':
        out[wi]=np.prod(1-q)
        for j,i in enumerate(ids):
            poly=np.array([1.])
            for k,x in enumerate(q):
                if j!=k:poly=np.convolve(poly,[1-x,x])
            out[i]=q[j]*np.sum(poly/np.arange(1,len(poly)+1))
    else:raise ValueError(arb)
    if not np.isfinite(out).all() or np.any(out<0) or not np.isclose(out.sum(),1):raise ValueError('Invalid activity distribution')
    return D.normalize(out)

def distribution(c,z,cfg):
    m=mass(c,z,cfg);s=c['tactical'][cfg[5]];out=np.zeros(len(s))
    if cfg[-1] in ('mode','gate-mode'):
        j=D.firstmax(m)
        if cfg[-1]=='gate-mode' and len(m)>1:
            # First decide aggregate intervention versus waiting, then choose a family.
            wi=c['wait'];active=np.flatnonzero(np.arange(len(m))!=wi);j=wi if m[wi]>=.5-EPS else int(active[D.firstmax(m[active])])
        ids=c['groups'][j];out[ids[D.firstmax(s[ids])]]=1
    else:
        for j,ids in enumerate(c['groups']):out[ids]=m[j]*D.normalize(np.exp(4*s[ids]))
    return out

def policies(cases,ev,cfg):
    memory={};ps=[]
    for c,z0 in zip(cases,ev):
        z=z0.copy();actor=c['actor'];past=memory.setdefault(actor,{})
        if cfg[2]=='ema':
            # Last available disposition decays even when an activity is temporarily unavailable.
            for f in past:past[f]*=.5
            for j,f in enumerate(c['families']):z[j]=.5*z[j]+past.get(f,0.);past[f]=float(z[j])
        z-=z[c['wait']];ps.append(distribution(c,z,cfg))
    return ps

def evaluate(cases,cache,modes):
    early=[i for i,c in enumerate(cases) if c['turn']<=max(x['turn'] for x in cases)//2];late=[i for i in range(len(cases)) if i not in early];arms={};signatures={};choices={}
    def assess(ps):return {k:D.evaluate([cases[i] for i in ids],[ps[i] for i in ids]) for k,ids in [('all',list(range(len(cases)))),('early',early),('late',late)]}
    baseline=assess([np.eye(1,len(c['keys']),c['selected'])[0] for c in cases]);
    for mode in modes:
        ev=[evidence(c,mode,cache) for c in cases]
        for cfg in itertools.product(*AXES):
            name=mode+'/'+ '/'.join(map(str,cfg));ps=policies(cases,ev,cfg);arms[name]=assess(ps);signatures[name]=D.digest([np.round(p,12).tolist() for p in ps]);choices[name]=[int(D.firstmax(p)) for p in ps]
        print('SC08 DISPOSITION screened',mode,len(arms),flush=True)
    def ok(r):
        f=r['round'];d=f['conditionalMeanDelta'];return f['comparableMass']>=1-EPS and d is not None and d['utility']>EPS and d['capitalPopulation']>=-EPS and d['capitalFood']>=-EPS and d['capitalEnergy']>=-EPS and d['shortages']<=EPS and d['capitals']>=-EPS and d['territory']>=-EPS
    def score(r):return r['round']['conditionalMeanDelta']['utility'] if r['round']['conditionalMeanDelta'] is not None else -1e30
    shortlist={};summary={}
    for mode in modes:
        names=[k for k in arms if k.startswith(mode+'/')];eligible=sorted([k for k in names if ok(arms[k]['early'])],key=lambda k:score(arms[k]['early']),reverse=True)
        unique=list(dict.fromkeys(signatures[k] for k in eligible));by_sig={}
        for k in eligible:by_sig.setdefault(signatures[k],k)
        selected=[by_sig[s] for s in unique[:3]];shortlist[mode]=selected
        summary[mode]={'configurations':len(names),'earlyQualifiedDistinct':len(unique),'lateReplicatedDistinct':len({signatures[k] for k in eligible if ok(arms[k]['late'])}),'selected':{k:arms[k] for k in selected},'bestEarlyRegardlessOfSafety':max(names,key=lambda k:score(arms[k]['early']))}
        best=summary[mode]['bestEarlyRegardlessOfSafety'];summary[mode]['bestEarlyResults']=arms[best]
        # Descriptive closest fully comparable arm, not an admission or selection by late labels.
        comparable=[k for k in names if arms[k]['early']['round']['comparableMass']>=1-EPS]
        if comparable:
            def safety_key(k):
                d=arms[k]['early']['round']['conditionalMeanDelta'];return (min(0.,d['capitalPopulation']),min(0.,d['capitals']),min(0.,d['territory']),-max(0.,d['shortages']),min(0.,d['capitalFood']),min(0.,d['capitalEnergy']),d['utility'])
            safe=max(comparable,key=safety_key);summary[mode]['safetyFirstEarly']={'name':safe,'results':arms[safe]}
    # Matched counterpart and controls: same configuration, no refitting, selection early only.
    matched={}
    for mode,names in shortlist.items():
        compare=list(dict.fromkeys(names+[summary[mode]['bestEarlyRegardlessOfSafety']]+([summary[mode]['safetyFirstEarly']['name']] if 'safetyFirstEarly' in summary[mode] else [])))
        for k in compare:
            tail=k.split('/',1)[1];matched[k]={m:arms[m+'/'+tail] for m in modes}
    details={k:[{'step':c['step'],'role':c['role'],'actor':c['actor'],'recorded':c['keys'][c['selected']],'modal':c['keys'][i],'outcome':c['outcomes'][i]} for c,i in zip(cases,choices[k]) if i!=c['selected']] for names in shortlist.values() for k in names}
    return {'baseline':baseline,'arms':arms,'byEvidence':summary,'matchedControls':matched,'modalDetails':details,'uniqueDistributions':len(set(signatures.values())), 'configurations':len(arms),'liveAdmitted':False}

def node(bridge,lab,payload):
    proc=subprocess.run(['node',str(bridge),str(lab)],input=json.dumps(payload,allow_nan=False),capture_output=True,encoding='utf-8',timeout=600)
    if proc.returncode:raise RuntimeError(proc.stderr[-4000:])
    return json.loads(proc.stdout)

def prepare(replay,lab,root):
    plan,initial,steps=D.recording(replay);law={k:hashlib.sha256((lab/k).read_bytes()).hexdigest() for k in ('lab.js','planning.js','policy.js','../../decision.js')}
    if any(v!=plan['law'][k] for k,v in law.items()):raise ValueError('Historical law mismatch')
    payload=dict(initial=initial,steps=steps,law=law);obs=node(BRIDGE,lab,payload);positions=node(D.BRIDGE,lab,payload);actions=[s['decision'] for s in steps if s['kind']=='action']
    if not len(obs)==len(positions)==len(actions):raise ValueError('Replay position count mismatch')
    cases=[]
    for o,p,d in zip(obs,positions,actions):
        if o['step']!=p['step'] or d['legalKeys']!=[x['key'] for x in p['outcomes']]:raise ValueError('Replay alignment mismatch')
        cases.append(case_for(d,p,o['observation']))
    deck=list(dict.fromkeys(p for c in cases for _,_,p in c['prompts']));manifest={'schema':SCHEMA,'recording':D.digest({'plan':plan,'initial':initial,'steps':steps}),'law':law,'parent':plan['parent'],'axes':AXES,'evidence':CPU+GPU,'deckHash':D.digest(deck),'counterfactualHash':D.digest(positions),'sources':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (Path(__file__),BRIDGE,Path(D.__file__),D.BRIDGE)}}
    manifest=json.loads(json.dumps(manifest));root.mkdir(parents=True,exist_ok=True);mp=root/'plan.json'
    if mp.exists() and json.loads(mp.read_text())!=manifest:raise ValueError('Plan drift: use a new report root')
    D.write(mp,manifest);D.write(root/'deck.json',deck);D.write(root/'counterfactuals.json',positions)
    return plan,manifest,cases,deck

def capture(root,manifest,cases,deck,base,model_factory=None):
    from tools import nanojev_sc08b_smoke as S
    for i,n in enumerate(S.SOURCE_NAMES):
        if S.sha(base/n/('full-report.json' if i==0 else 'plan.json'))!=manifest['parent'][n]:raise ValueError('Frozen model parent differs from replay: '+n)
    binding=D.digest(manifest);folder=root/'capture';folder.mkdir(exist_ok=True);cache={};
    with (model_factory or S.frozen_model)(base) as (G,H,B4,cap):
        # Preflight all prompts before first inference; never truncate.
        tokens={p:D.digest(cap.N.native_ids(cap.h.tok,p,[],0,special=True,max_length=cap.context)) for p in deck}
        for c in cases:
            rows=c['prompts'];f=folder/f"{c['step']:04d}.json"
            if not rows:continue
            expected=[D.digest(p) for _,_,p in rows]
            if f.exists():
                x=D.read(f,binding)['payload']
                if x['prompts']!=expected or len(x['values'])!=len(rows):raise ValueError('Capture resume drift')
            else:
                # Capture.score('A') uses the existing Wide native readout. Read
                # the same activation for the existing LoRA probability ridge.
                unique=list(dict.fromkeys(p for _,_,p in rows if p not in cache));view={'candidates':[{'key':str(j)} for j in range(len(unique))]};before=cap.calls
                if unique:cap.score(view,'A',[(j,'matched_scalar',p) for j,p in enumerate(unique)],None)
                values=[]
                for _,kind,p in rows:
                    if p in cache:values.append(cache[p]);continue
                    ftr,token,wide=cap.cache[p];fit=cap.fits['component_probability'];lora=float(G.predict(G.A.feature(ftr[None],cap.feature),fit)[0]);values.append({'Wide':float(wide),'LoRA':lora,'tokenHash':token})
                x={'prompts':expected,'values':values,'newCalls':cap.calls-before};S.sealed(f,binding,x)
            for (_,_,p),value in zip(rows,x['values']):
                if value['tokenHash']!=tokens[p]:raise ValueError('Token identity drift')
                if not all(math.isfinite(value[k]) for k in ('Wide','LoRA')):raise ValueError('Nonfinite neural readout')
                if p in cache and cache[p]!=value:raise ValueError('Repeated prompt numerical drift')
                cache[p]=value
            # Release large raw activations; persist exact readouts per decision.
            cap.cache.clear();print('SC08 DISPOSITION captured step',c['step'],'unique',len(cache),'/',len(deck),flush=True)
    if set(cache)!=set(deck):raise ValueError('Incomplete direct neural capture')
    calls=sum(D.read(p,binding)['payload']['newCalls'] for p in folder.glob('*.json'))
    if calls!=len(deck):raise ValueError('Capture call count drift')
    return cache,calls

def diagnostics(cases,cache):
    out={}
    for typ in ('direct','panel'):
        for head in ('Wide','LoRA'):
            raw=[];pairs=[];errors=[]
            for c in cases:
                ps=[p for _,k,p in c['prompts'] if k==typ]
                if not ps:continue
                v=np.array([cache[p][head] for p in ps]);raw.extend(v.tolist())
                if typ=='panel':
                    t=c['truth'];a=t[:,None]-t[None,:];b=v[:,None]-v[None,:];m=np.abs(a)>EPS
                    if m.any():pairs.append(float(np.mean(np.where(a[m]*b[m]>EPS,1.,np.where(np.abs(b[m])<=EPS,.5,0.)))))
                    errors.extend(abs(v-t).tolist())
            out[typ+'-'+head]={'rows':len(raw),'min':min(raw),'max':max(raw),'outOfDeclaredRange':sum(x<0 or x>(100 if typ=='direct' else 1) for x in raw),'meanPanelPairAccuracy':float(np.mean(pairs)) if pairs else None,'panelMAE':float(np.mean(errors)) if errors else None}
    return out

def run(replay,lab,root,base,stage):
    from tools import nanojev_sc08b_smoke as S
    from tools import nanojev_sc08_set1_honest_smoke as H
    root=root.resolve();protected=[replay.resolve(),lab.resolve(),*(base.resolve()/n for n in S.SOURCE_NAMES)]
    if any(root==p or root in p.parents or p in root.parents for p in protected):raise ValueError('Report root must be separate from source roots')
    # Use existing OS execution lock; do not delete stale lock files or touch source artifacts.
    with H.lock(root):
        if shutil.disk_usage(root).free<4*1024**3:raise ValueError('DISK_RESERVE')
        plan,manifest,cases,deck=prepare(replay,lab,root)
        print('SC08 DISPOSITION prepared',len(cases),'positions',sum(len(c['keys']) for c in cases),'orders',len(deck),'new unique prompts maximum',flush=True)
        cache={};calls=0;modes=CPU
        if stage=='run':cache,calls=capture(root,manifest,cases,deck,base);modes=CPU+GPU
        out=evaluate(cases,cache,modes);out.update(schema=SCHEMA,status='COMPLETE' if stage=='run' else 'CPU_COMPLETE_GPU_PENDING',qualification='SINGLE_CAMPAIGN_RETROSPECTIVE_NOT_LIVE_ADMISSION',planHash=D.digest(manifest),positions=len(cases),legalCandidates=sum(len(c['keys']) for c in cases),activityPositions=sum(len(c['families']) for c in cases),uniquePrompts=len(deck),newModelCalls=calls,neuralDiagnostics=diagnostics(cases,cache) if cache else None,limitations=['Direct state prompts are new tasks, not calibrated probabilities; ordinal modulation relative to wait, with one separately tested clipped absolute Wide score. LoRA component probability ridge transferred unchanged, including direct scalar diagnostic.','Panel mean across legal implementations is not the forecast of the subsequently selected order. Mathematical exact comparison measures that panel, not a universal activity utility.','One fixed shuffled assignment per position is a relevance diagnostic, not a significance test; with one non-wait family, shuffling cannot change it. Same 72 correlated positions, history is teacher-forced; no new campaign qualification. Incompatible recorded continuations reported as missing, never counted as failures or successes.','Early-only shortlist, later descriptive replication; fixed/math/shuffled matched controls. No automatic live admission.'])
        D.write(root/('summary-report.json' if stage=='run' else 'cpu-report.json'),out)
        overview={k:out[k] for k in ('status','qualification','planHash','positions','legalCandidates','activityPositions','uniquePrompts','newModelCalls','configurations','uniqueDistributions','byEvidence','neuralDiagnostics','liveAdmitted','limitations')};D.write(root/('overview.json' if stage=='run' else 'cpu-overview.json'),overview);print('SC08 DISPOSITION',out['status'],root,flush=True);return out

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--replay',type=Path,default=D.REPORTS/'SC08-smoke-sim-01');p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--lab',type=Path,default=D.LAB);p.add_argument('--source-base',type=Path,default=D.REPORTS);p.add_argument('--stage',choices=('cpu','run'),default='run');a=p.parse_args();run(a.replay,a.lab,a.root,a.source_base,a.stage)
if __name__=='__main__':main()
