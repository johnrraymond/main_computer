"""GS03A Run 1: frozen-representation mathematical recovery. No affixes, no generation, no production promotion."""
from __future__ import annotations
import argparse, collections, hashlib, json, math, os, random, shutil, time, traceback
from fractions import Fraction as F
from pathlib import Path
from types import SimpleNamespace
import numpy as np

SCHEMA='nanojev.gs03a.recovery.v1'
FAMILIES=('arithmetic','signed_difference','zero_line','magnitude','comparison','probability','ratio','weighted_aggregation','temporal','composition')
SPLITS=('train','dev','exam')
FEATURES=('final_last','final_mean','layer9_last','layer9_mean','layer9_final')
STEPS=(0,100,300,600,1000,2000)
METRICS=('minCapitals','minTerritory','population','fleet','effectiveCapacity','technology','minCapitalFood','minCapitalEnergy')
def need(x,m):
    if not x:raise ValueError(m)
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()
def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,v):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);t=p.with_suffix(p.suffix+'.tmp');t.write_text(json.dumps(v,allow_nan=False,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');t.replace(p)
def seal(p,v):
    if p.exists():need(read(p)==v,'SEALED_PLAN_OR_DECK_DRIFT '+str(p))
    else:write(p,v)
def log(*v):print('GS03A',*v,flush=True)
def num(x):return float(F(str(x)))
def signed_log(y):return np.sign(y)*np.log1p(np.abs(y))
def inv(y):return np.sign(y)*np.expm1(np.minimum(np.abs(y),35))
def rng_for(*x):return random.Random(int(digest(x)[:16],16))
def row(split,family,group,p,y,**kw):
    y=F(y);v=float(y);need(math.isfinite(v),'NONFINITE_TARGET');return dict(split=split,family=family,group=group,prompt=p,target=v,exact=str(y),**kw)

def synthetic(seed,counts):
    """Matched triplets, source-native exact rational labels. Test templates and operand regimes distinct.
    All family names, group IDs and gold labels stay outside the model input."""
    rows=[];seen=set()
    for split,n in zip(SPLITS,counts):
        for family in FAMILIES:
            for i in range(n):
                r=rng_for(seed,split,family,i);lo,hi={'train':(11,180),'dev':(201,350),'exam':(401,750)}[split]
                a=r.randint(lo,hi);b=r.randint(2,19);d=r.randint(1,9);q=r.choice([1,2,4,10,100]);group=f'{split}:{family}:{i}'
                for s in (-1,0,1):
                    if family=='arithmetic':
                        x=s*a;z=b;y=F(x+z);body=(f'Add {x} and {z}.',f'What is the sum of ({x}) and ({z})?',f'A signed register starts at {x}. Increment it by {z}. What is its new value?')
                    elif family=='signed_difference':
                        x=a+s*d;y=F(x-a);body=(f'Compute {x} minus {a}.',f'Subtract {a} from {x}.',f'A reference quantity is {a}; a new reading is {x}. Find new reading minus reference.')
                    elif family=='zero_line':
                        x=F(a*q+s*d,q);y=x-a;body=(f'Find the signed difference ({x}) - {a}.',f'How much does {x} exceed {a}? Give a signed value.',f'At equilibrium the reference is {a}. Actual value is {x}. Compute actual minus equilibrium.')
                    elif family=='magnitude':
                        x=s*a*10**(i%4);y=F(x);body=(f'Read this signed integer: {x}.',f'What numerical value is recorded in [{x}]?',f'The counter contains the signed number {x}. Report its value unchanged.')
                    elif family=='comparison':
                        x=a+s*d;y=F(s);body=(f'Compare {x} with {a}: return -1 if smaller, 0 if equal, 1 if larger.',f'Return the sign of {x} minus {a}: -1, 0 or 1.',f'Option A has value {x}; B has value {a}. Code A worse as -1, tie as 0, A better as 1.')
                    elif family=='probability':
                        x=a+s*d;total=a+x+b;y=F(x,total);body=(f'An urn contains {x} red and {a+b} blue objects. Probability of red?',f'Among {total} equally likely outcomes, {x} qualify. Find the probability of qualification.',f'Exactly {x} of {total} equiprobable events produce success. Calculate the chance of success as a fraction.')
                    elif family=='ratio':
                        x=a+s*d;y=F(x,b);body=(f'Compute ratio {x}/{b}.',f'Divide {x} units equally among {b} recipients. Amount each?',f'A process yields {x} units in {b} intervals. What is the mean yield per interval?')
                    elif family=='weighted_aggregation':
                        x=a+s*d;y=F(b*x+d*a,b+d);body=(f'Weighted mean of {x} and {a} with weights {b} and {d}, respectively?',f'Calculate ({b}*{x}+{d}*{a})/({b}+{d}).',f'There are {b} observations of value {x} and {d} observations of value {a}. Calculate their overall mean.')
                    elif family=='temporal':
                        x=s*d;y=F(a+b*x);body=(f'Initial stock {a}, change {x} each turn, for {b} turns. Final stock?',f'A balance of {a} changes by {x} per interval over {b} intervals. Compute the ending balance.',f'At time zero the inventory is {a}. Every one of the next {b} ticks adds the signed amount {x}. What is inventory after the last tick?')
                    else:
                        x=a+s*d;y=F((x-a)*b+d);body=(f'Calculate (({x}-{a})*{b})+{d}.',f'Subtract {a} from {x}, multiply the result by {b}, then add {d}.',f'A difference register receives {x} minus {a}. Scale that difference by {b}, then apply offset {d}. Final value?')
                    p=body[SPLITS.index(split)]+' Return only the number.'
                    # Some zero/literal questions repeat. Distinguish literal register context, never add answers or split labels.
                    # Repeated prompts within a split are allowed; the capture is deduplicated.
                    # Do not inject artificial identifiers into numerical questions.
                    seen.add(p)
                    rows.append(row(split,family,group,p,y,source='new_exact_fraction',case=str(s)))
                    if family in ('signed_difference','zero_line') and s:
                        rev=(f'Compute {a} minus {x}.',f'Subtract {x} from {a}.',f'A reference quantity is {x}; a new reading is {a}. Find new reading minus reference.')[SPLITS.index(split)]+' Return only the number.'
                        rows.append(row(split,family,group,rev,-y,source='new_exact_fraction',case='reverse'+str(s),reverseOf=str(s)))
    return rows

def historical(path):
    rows=[];seen=set()
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        if not line.strip():continue
        x=json.loads(line);need(x['oracle_verified'] and x['table_verified'],'UNVERIFIED_HISTORICAL_ROW')
        sp={'train':'train','dev':'dev','test':'regression'}[x['split']];p=x['prompt_08'];need(p not in seen,'HISTORICAL_DUPLICATE');seen.add(p)
        rows.append(row(sp,'game:'+x['game_id'],f'historical:{x["split"]}:{x["game_id"]}',p,F(str(x['answer'])),source='historical_certified',case=x['case_sha256']))
    return rows

def fresh_ai15(old,seed):
    from tools import nanojev_ai15 as A
    seen={A.textsha(x['prompt']) for x in old};out=[];excluded=collections.Counter()
    for f in A.MATH:
        for split in SPLITS:
            for level in (0,1):
                n=0
                for i in range(256):
                    c=A.math_case(f,level,i,int(digest([seed,split,f])[:12],16));p=c['prompt']
                    try:y=F(str(c['expected']))
                    except (ValueError,ZeroDivisionError):excluded[f]+=1;continue
                    if A.textsha(p) in seen:continue
                    if not math.isfinite(float(y)) or abs(y)>10**12:excluded[f]+=1;continue
                    seen.add(A.textsha(p));out.append(row(split,'AI15:'+f,f'AI15:{split}:{f}:{level}',p,y,source='AI15_native_scalar',case=str(i)));n+=1
                    if n==8:break
    return out,dict(excluded)

def fresh_games(old,seed):
    from tools import nanojev_ai15 as A
    seen={A.textsha(x['prompt']) for x in old};out=[]
    reg=A.registry.source_registry();A.registry._verify_counts(reg)
    for g,(_,fam,scope) in reg.items():
        if scope=='catalog_only':continue
        for split in SPLITS:
            candidates=A.game_candidates(g,int(digest([seed,split,g])[:12],16),seen)
            for high,c,_ in candidates:
                p=c['prompt_08'];need(A.textsha(p) not in seen,'GAME_PROMPT_OVERLAP');seen.add(A.textsha(p));out.append(row(split,'game:'+g,f'fresh:{split}:{g}',p,F(str(c['answer'])),source='new_certified_game',case=c['case_sha256'],game_scope=scope))
    return out

def strategy_rows(item,split):
    from tools import nanojev_sc08b_gs03 as G
    v=item['view'];cs=v['candidates'];gid='strategic:'+item['position']['id'];out=[]
    # Retain every legal alternative; missing projected alternatives block the position.
    need(all(G.expected(c,'responsive',v['weights']) is not None for c in cs),'UNAVAILABLE_PROJECTION '+gid)
    for c in cs:
        a=G.expected(c,'responsive',v['weights']);t=G.truth(c,'responsive',v['weights']);m=c['truth']['responsive']['metrics']
        out.append(row(split,'strategic:'+item['position']['role'],gid,G.prompt(v,c,'compact-responsive'),F(str(a)),source='authoritative_counterfactual',case=c['key'],truth=float(t),metrics={k:m[k] for k in METRICS},world=item['position']['run']))
    return out

def strategy(campaigns,gs03,root,plan,counts):
    from tools import nanojev_sc08b_gs03 as D
    store=D.R.ReplayStore(campaigns);need(store.plan['sources']==D.G.sources(),'GS01_SOURCE_DRIFT')
    old=D.R.envelope(gs03/'plan.json');need(old['binding']==D.H.digest(old['payload']) and old['payload']['sourcePlanHash']==D.H.digest(store.plan) and old['payload']['sources']==D.source_hashes(),'GS03_BINDING_OR_SOURCE_DRIFT')
    rows=[];binding=digest(plan);seen_world=set();scenario_split=dict(zip(D.G.SCENARIOS,('train','train','train','dev','exam','exam')))
    for i,scenario in enumerate(D.G.SCENARIOS):
        split=scenario_split[scenario]
        for j,policy in enumerate(('institutional','mobilization')):
            run=scenario+'-'+policy;w=store.load(run);need(w['complete'],'INCOMPLETE_WORLD '+run);seen_world.add(run)
            for k in range(3):
                role=(i+j*3+k)%6;turn=1+k;actor=role
                ids=[n for n,f in enumerate(w['frames']) if f.get('decision',{}).get('actor')==actor and f['decision']['turn']==turn+1];need(len(ids)==1,'POSITION_MISSING');n=ids[0];state=w['frames'][n-1]['state'];p={'id':f'{run}-t{turn:02d}-a{actor:02d}','run':run,'role':D.ROLES[role],'actor':actor,'stateHash':D.H.digest(state)}
                path=root/'strategic'/f'{p["id"]}.json';path.parent.mkdir(parents=True,exist_ok=True)
                if path.exists():item=D.M.sealed(path,binding);need(item['position']==p,'STRATEGIC_POSITION_DRIFT')
                else:item={'position':p,'view':D.rpc(state,actor,4,path.parent)};D.M.sealed(path,binding,item)
                rows.extend(strategy_rows(item,split));log('STRATEGIC',split,p['id'],len(item['view']['candidates']))
    for p in old['payload']['positions']:
        if p['split']!='test':continue
        need(p['run'] not in seen_world,'REGRESSION_WORLD_OVERLAP');item=D.M.sealed(gs03/'cases'/p['id']/'case.json',old['binding']);need(item['position']==p,'GS03_POSITION_DRIFT');rows.extend(strategy_rows(item,'regression'))
    return rows

def groups(rows,split):
    d=collections.defaultdict(list)
    for i,r in enumerate(rows):
        if r['split']==split:d[r['group']].append(i)
    return d

def deck_audit(rows):
    g={};p=collections.defaultdict(set);worlds=collections.defaultdict(set)
    for r in rows:
        need(g.setdefault(r['group'],r['split'])==r['split'],'GROUP_LEAKAGE');p[r['prompt']].add(r['split'])
        if r.get('world'):worlds[r['world']].add(r['split'])
    need(all(len(s)==1 for s in worlds.values()),'WORLD_LEAKAGE')
    # Identical strategic questions can arise from projection aliasing; do not remove legal actions.
    overlap={s:sum(s in v and 'train' in v for v in p.values()) for s in ('dev','exam','regression')}
    for r in rows:
        if r['source']!='authoritative_counterfactual' and r['split']=='exam':need(not ({'train','dev','regression'}&p[r['prompt']]),'MATH_EXAM_PROMPT_LEAKAGE')
    return {'counts':dict(collections.Counter(r['split'] for r in rows)),'families':{s:dict(collections.Counter(r['family'] for r in rows if r['split']==s)) for s in (*SPLITS,'regression')},'groupCounts':dict(collections.Counter(g.values())),'uniquePrompts':len(p),'trainPromptOverlap':overlap,'worlds':{k:sorted(v) for k,v in worlds.items()}}

def capture_features(torch,model,tok,prompt,device,context,native_ids):
    ids=native_ids(tok,prompt,[],0,special=True,max_length=context);x=torch.tensor([ids],device=device)
    with torch.inference_mode():
        out=model(input_ids=x,attention_mask=torch.ones_like(x),output_hidden_states=True,return_dict=True,use_cache=False);h=out.hidden_states;need(len(h)>10,'MISSING_LAYER9')
        vectors=[h[-1][0,-1].float(),h[-1][0].float().mean(0),h[9][0,-1].float(),h[9][0].float().mean(0)]
        a=np.stack([v.cpu().numpy() for v in vectors]);need(np.isfinite(a).all(),'NONFINITE_FEATURES')
    return a,digest(ids)

def atomic_npz(path,**v):
    t=path.with_suffix('.tmp');path.parent.mkdir(parents=True,exist_ok=True)
    with t.open('wb') as f:np.savez_compressed(f,**v);f.flush();os.fsync(f.fileno())
    t.replace(path)
def cache_capture(head,rows,root,plan):
    from tools import nanojev_ai15_native as N
    from tools import nanojev_qwen_c0_compressive_train as C
    from contextlib import nullcontext
    torch=head.torch;model=head.model;tok=head.tok;device=head.a.device;context=plan['context'];prompts=list(dict.fromkeys(r['prompt'] for r in rows));idx={p:i for i,p in enumerate(prompts)};reindex=np.array([idx[r['prompt']] for r in rows]);allfeatures={};native=None;capture_report={}
    need(hasattr(model,'disable_adapter'),'BASE_ADAPTER_DISABLE_UNAVAILABLE');need(shutil.disk_usage(root).free>4*1024**3+2*len(prompts)*4*int(model.config.hidden_size)*4,'INSUFFICIENT_CAPTURE_DISK_RESERVE');need(head.identity==plan['headIdentity'],'HEAD_IDENTITY_DRIFT')
    # Identity receipt records actual loaded backbone and adapter tensor bytes (streamed one tensor at a time).
    h=hashlib.sha256()
    for name,t in model.state_dict().items():
        h.update(name.encode());h.update(str(t.dtype).encode());h.update(str(tuple(t.shape)).encode());h.update(t.detach().cpu().contiguous().reshape(-1).view(torch.uint8).numpy().tobytes())
    ident={'head':head.identity,'modelTensorSHA256':h.hexdigest(),'tokenizer':N.tok_signature(tok),'context':context,'dtype':str(next(model.parameters()).dtype),'deck':digest(rows),'source':plan['sources']};seal(root/'capture-identity.json',ident)
    for mode in ('lora','base'):
        chunks=[];scores=[];live=0;reused=0;seconds=0.;folder=root/'features'/mode;folder.mkdir(parents=True,exist_ok=True)
        with (model.disable_adapter() if mode=='base' else nullcontext()):
            for start in range(0,len(prompts),32):
                ps=prompts[start:start+32];p=folder/f'{start:06d}.npz';m=p.with_suffix('.json');key=digest([ident,mode,start,ps]);
                if m.exists():
                    receipt=read(m);need(receipt['key']==key and p.exists() and sha(p)==receipt['sha256'],'FEATURE_CACHE_DRIFT '+str(p))
                    with np.load(p,allow_pickle=False) as z:x=z['x'];s=z['scores']
                    reused+=len(ps);seconds+=receipt['seconds']
                else:
                    need(shutil.disk_usage(root).free>4*1024**3,'DISK_RESERVE_CAPTURE');aa=[];ids=[];started=time.monotonic()
                    for prompt in ps:
                        v,ih=capture_features(torch,model,tok,prompt,device,context,N.native_ids);aa.append(v);ids.append(ih)
                    x=np.stack(aa);s=C.eval_heads(torch,head.net,x[:,0],None,0.,1.,device,1)[0] if mode=='lora' else np.zeros(len(ps));atomic_npz(p,x=x,scores=s);elapsed=time.monotonic()-started;live+=len(ps);seconds+=elapsed;write(m,{'key':key,'sha256':sha(p),'inputHashes':ids,'conditioningTokens':0,'seconds':elapsed})
                need(x.ndim==3 and x.shape[:2]==(len(ps),4) and s.shape==(len(ps),) and np.isfinite(x).all() and np.isfinite(s).all(),'CACHE_SHAPE_DRIFT');chunks.append(x);scores.append(s);log('CAPTURE',mode,min(start+len(ps),len(prompts)),len(prompts))
        capture_report[mode]={'liveCallsThisInvocation':live,'reusedCallsThisInvocation':reused,'uniquePrompts':len(prompts),'cumulativeCaptureSeconds':seconds,'hiddenWidth':int(chunks[0].shape[2])};allfeatures[mode]=np.concatenate(chunks)[reindex]
        if mode=='lora':native=np.concatenate(scores)[reindex]
    write(root/'capture-report.json',{'status':'COMPLETE','identity':ident,'modes':capture_report});return allfeatures,native

def feature(x,name):
    if name=='layer9_final':return np.concatenate((x[:,3],x[:,0]),axis=1)
    return x[:,FEATURES.index(name)]
def rank(s,y):
    ii,jj=np.triu_indices(len(y),1);dy=y[ii]-y[jj];ds=s[ii]-s[jj];m=np.abs(dy)>1e-8
    return float(np.mean(np.where(abs(ds[m])<1e-10,.5,np.sign(ds[m])==np.sign(dy[m])))) if m.any() else None

def metrics(rows,idx,pred,*,absolute=True):
    y=np.array([rows[i]['target'] for i in idx]);p=np.asarray(pred,dtype=float);need(p.shape==y.shape and np.isfinite(p).all(),'BAD_PREDICTION')
    by=collections.defaultdict(list);gg=collections.defaultdict(list)
    for j,i in enumerate(idx):by[rows[i]['family']].append(j);gg[rows[i]['group']].append(j)
    def one(j):
        t=y[j];v=p[j];err=np.abs(v-t);tol=np.maximum(.05,.05*np.abs(t));rec={str(k):float(np.mean(np.sign(np.where(abs(v[t==0])<=.05,0,v[t==0]))==0)) if k==0 else float(np.mean(np.sign(v[np.sign(t)==k])==k)) for k in (-1,0,1) if (np.sign(t)==k).any()}
        return {'n':len(t),'mae':float(err.mean()),'normalizedMAE':float(np.mean(err/np.maximum(1,abs(t)))),'withinTolerance':float(np.mean(err<=tol)),'withinOne':float(np.mean(err<=1.)),'exactWithin1e6':float(np.mean(err<=1e-6)),'strictSign':float(np.mean(np.sign(v)==np.sign(t))),'balancedSign':float(np.mean(list(rec.values()))),'signRecall':rec,'zeroWithin005':rec.get('0')}
    def ranks(js):
        rs=[rank(p[j],y[j]) for j in js if len(j)>1];rs=[v for v in rs if v is not None];return float(np.mean(rs)) if rs else None
    out={'count':len(idx),'pairAccuracy':ranks(gg.values()),'families':{},'strategic':{},'matchedTriples':{},'reversal':{}}
    if absolute:out.update(one(np.arange(len(idx))))
    for f,j in by.items():
        jset=set(j);gs=[k for k in gg.values() if k[0] in jset];v={'count':len(j),'pairAccuracy':ranks(gs)}
        if absolute:v.update(one(j))
        out['families'][f]=v
    for name,j in gg.items():
        if rows[idx[j[0]]]['source']=='new_exact_fraction' and absolute:
            original={rows[idx[k]]['case']:k for k in j if rows[idx[k]]['case'] in ('-1','0','1')};jj=list(original.values());a=y[jj];b=p[jj];good=(np.sign(a)==np.sign(b))|((a==0)&(abs(b)<=.05));f=rows[idx[j[0]]]['family'];out['matchedTriples'].setdefault(f,[]).append(bool(good.all()))
            for k in j:
                rev=rows[idx[k]].get('reverseOf')
                if rev is not None:
                    v=original[rev];out['reversal'].setdefault(f,[]).append({'bothSigns':bool(np.sign(p[k])==np.sign(y[k]) and np.sign(p[v])==np.sign(y[v])),'antisymmetryError':float(abs(p[k]+p[v]))})
        if rows[idx[j[0]]]['source']=='authoritative_counterfactual':
            rr=[rows[idx[k]] for k in j];truth=np.array([r['truth'] for r in rr]);s=p[j];k=int(np.argmax(s));out['strategic'][name]={'arithmeticRank':rank(s,y[j]),'truthRank':rank(s,truth),'regret':float(max(truth)-truth[k]),'randomRegret':float(max(truth)-truth.mean()),'avoidableCapitalLoss':rr[k]['metrics']['minCapitals']<max(r['metrics']['minCapitals'] for r in rr),'avoidableTerritoryLoss':rr[k]['metrics']['minTerritory']<max(r['metrics']['minTerritory'] for r in rr),'selected':rr[k]['case'],'truthOptimal':bool(max(truth)-truth[k]<=1e-8)}
    out['matchedTriples']={f:{'groups':len(v),'allSignsCorrect':float(np.mean(v))} for f,v in out['matchedTriples'].items()}
    out['reversal']={f:{'pairs':len(v),'bothSigns':float(np.mean([x['bothSigns'] for x in v])),'meanAntisymmetryError':float(np.mean([x['antisymmetryError'] for x in v]))} for f,v in out['reversal'].items()}
    ss=list(out['strategic'].values());valid=[x['truthRank'] for x in ss if x['truthRank'] is not None]
    out['strategicSummary']={'positions':len(ss),'meanRegret':float(np.mean([x['regret'] for x in ss])) if ss else None,'randomRegret':float(np.mean([x['randomRegret'] for x in ss])) if ss else None,'meanTruthRank':float(np.mean(valid)) if valid else None,'avoidableCapitalLossPositions':sum(x['avoidableCapitalLoss'] for x in ss),'avoidableTerritoryLossPositions':sum(x['avoidableTerritoryLoss'] for x in ss)}
    return out

def objective(m,absolute=True):
    # DEV selection only; population and family macro averages prevent the 146 games
    # and large commerce candidate sets from swamping the targeted competencies.
    buckets=collections.defaultdict(list)
    for f,v in m['families'].items():
        r=v['pairAccuracy'];r=.5 if r is None else r
        loss=1-r
        if absolute:loss+=math.log1p(v['normalizedMAE'])+1-v['balancedSign']
        buckets[f.split(':')[0] if ':' in f else 'synthetic'].append(loss)
    return float(np.mean([np.mean(v) for v in buckets.values()]))

def indices(rows,split):return np.array([i for i,r in enumerate(rows) if r['split']==split],dtype=int)
def ridge(torch,x,y,train,device,lam=1.):
    mu=x[train].mean(0);sd=np.maximum(x[train].std(0),1e-5);z=np.clip((x-mu)/sd,-20,20).astype(np.float32);a=torch.tensor(z[train],device=device);b=torch.tensor(signed_log(y[train]),dtype=torch.float32,device=device);bm=b.mean();d=a.shape[1];w=torch.linalg.solve(a.T@a+lam*torch.eye(d,device=device),a.T@(b-bm));pred=[]
    for start in range(0,len(z),256):pred.extend((torch.tensor(z[start:start+256],device=device)@w+bm).cpu().numpy())
    return inv(np.array(pred,dtype=float)),{'mean':mu,'std':sd,'coef':w.cpu().numpy(),'bias':np.array(float(bm))}

def geometric(x,y,train):
    mu=x[train].mean(0);sd=np.maximum(x[train].std(0),1e-5);z=np.clip((x-mu)/sd,-20,20);z=z/np.maximum(np.linalg.norm(z,axis=1,keepdims=True),1e-9);fit=z[train];out=[]
    for start in range(0,len(z),128):
        sim=z[start:start+128]@fit.T;nn=np.argpartition(sim,-5,axis=1)[:,-5:];w=np.exp(8*(np.take_along_axis(sim,nn,1)-1));out.extend(inv((w*signed_log(y[train][nn])).sum(1)/w.sum(1)))
    return np.array(out),{'mean':mu,'std':sd,'fit':fit,'target':y[train]}

def strategic_centered_ridge(x,rows,target):
    from tools import nanojev_sc08b_gs03 as D
    fit=[j for j in groups(rows,'train').values() if 'truth' in rows[j[0]]]
    need(len(fit)>=2,'INSUFFICIENT_STRATEGIC_FIT_GROUPS')
    y=np.array([r.get('truth',r['target']) if target=='truth' else r['target'] for r in rows])
    coef=D.fit_ridge([(x[j],y[j]) for j in fit]);out=np.zeros(len(rows))
    for split in (*SPLITS,'regression'):
        for j in groups(rows,split).values():
            if 'truth' in rows[j[0]]:out[j]=D.centered(x[j].astype(np.float64))@coef
    return out,coef


def train_arm(torch,C,x,rows,kind,initial,root,plan,device):
    """Real gradient training. Same seeded grouped minibatches for matched arms.
    Independent sign/magnitude networks, pairwise difference objective, joint objective.
    No arithmetic features, targets or family routing enter a network at inference."""
    started=time.monotonic();nn=torch.nn;fn=nn.functional;train=indices(rows,'train');dev=indices(rows,'dev');ys=np.array([r['target'] for r in rows],dtype=float);absolute=kind!='pairwise';strategic=kind=='outcome';multi=kind=='consequences'
    if strategic or multi:
        train=np.array([i for i in train if 'truth' in rows[i]],dtype=int);dev=np.array([i for i in dev if 'truth' in rows[i]],dtype=int);ys=np.array([r.get('truth',r['target']) for r in rows]);absolute=True
    need(len(train)>0 and len(dev)>0,'EMPTY_TRAIN_OR_DEV');torch.manual_seed(plan['seed']);width=x.shape[1]
    class Head(nn.Module):
        def __init__(self):
            super().__init__();self.body=nn.Sequential(nn.LayerNorm(width),nn.Linear(width,512),nn.GELU(),nn.Linear(512,128),nn.GELU());self.value=nn.Linear(128,1);self.sign=nn.Linear(128,3);self.mag=nn.Linear(128,1)
        def forward(self,x):
            h=self.body(x);return self.value(h).flatten(),self.sign(h),self.mag(h).flatten()
    if kind in ('wide','continued','revised','outcome'):
        net=C.make_network(torch,width,C.VARIANTS['wide'])
        if initial is not None:net.load_state_dict(initial,strict=True)
    elif kind=='separate':net=nn.ModuleDict({'sign':Head(),'magnitude':Head()})
    elif multi:net=nn.Sequential(nn.LayerNorm(width),nn.Linear(width,512),nn.GELU(),nn.Linear(512,len(METRICS)))
    else:net=Head()
    net.to(device);opt=torch.optim.AdamW(net.parameters(),lr=2e-4,weight_decay=1e-4);root.mkdir(parents=True,exist_ok=True);binding=digest([plan,kind,root.name,x.shape]);latest=root/'latest.pt';best=root/'best.pt';progress=root/'progress.json';history=[];step=0;bestloss=float('inf');beststate=None;beststep=None
    # One atomic resume bundle carries both current and selected state; no cross-file crash window.
    if latest.exists():
        st=torch.load(latest,map_location=device,weights_only=True);need(st['binding']==binding,'TRAIN_RESUME_DRIFT');net.load_state_dict(st['net']);opt.load_state_dict(st['opt']);step=st['step'];history=st['history'];bestloss=st['bestloss'];beststate=st['beststate'];beststep=st['beststep'];del st
    train_groups=collections.defaultdict(list)
    for i in train:train_groups[rows[i]['group']].append(int(i))
    fam=collections.defaultdict(list)
    for g,j in train_groups.items():fam[rows[j[0]]['family']].append(g)
    families=sorted(fam);buckets=collections.defaultdict(list)
    for f in families:buckets[f.split(':')[0] if ':' in f else 'synthetic'].append(f)
    population=sorted(buckets);T=torch.tensor(x,dtype=torch.float32);target=torch.tensor(signed_log(ys),dtype=torch.float32);sign=torch.tensor(np.sign(ys)+1,dtype=torch.long)
    target_metrics=torch.tensor(signed_log(np.array([[r.get('metrics',{}).get(m,0) for m in METRICS] for r in rows],dtype=float)),dtype=torch.float32)
    def forward(z):
        if kind in ('wide','continued','revised','outcome'):return net(z)
        if kind=='separate':return net['sign'](z)[1],net['magnitude'](z)[2]
        return net(z)
    def pred(ii):
        net.eval();out=[]
        with torch.inference_mode():
            for j in np.array_split(ii,max(1,math.ceil(len(ii)/128))):
                q=forward(T[j].to(device))
                if kind=='separate':v=(q[0].argmax(1)-1).float()*torch.expm1(q[1].clamp(0,35))
                elif multi:v=q
                elif kind=='pairwise':v=q[0]
                else:v=torch.sign(q[0])*torch.expm1(q[0].abs().clamp(0,35))
                out.append(v.cpu().numpy())
        return np.concatenate(out)
    def evaluate(ii):
        p=pred(ii)
        if multi:
            ys0=np.array([[rows[i]['metrics'][m] for m in METRICS] for i in ii]);pp=inv(p);gg=collections.defaultdict(list)
            for k,i in enumerate(ii):gg[rows[i]['group']].append(k)
            by={}
            for j,m in enumerate(METRICS):
                vals=[rank(pp[g,j],ys0[g,j]) for g in gg.values()];vals=[v for v in vals if v is not None];by[m]={'mae':float(abs(pp[:,j]-ys0[:,j]).mean()),'informativePositions':len(vals),'meanPairAccuracy':float(np.mean(vals)) if vals else None}
            return {'metricResults':by,'loss':float(np.mean(abs(pp-ys0)/np.maximum(1,abs(ys0))))}
        if strategic:
            m=metrics(rows,ii,p,absolute=False);m['truthMAE']=float(np.mean(abs(p-np.array([rows[i]['truth'] for i in ii]))));return m
        return metrics(rows,ii,p,absolute=absolute)
    def save(path,val):
        t=path.with_suffix('.tmp');torch.save(val,t);t.replace(path)
    for s in range(step,plan['steps']+1):
        if (s==0 and not history) or (s>step and (s in STEPS or s==plan['steps'])):
            m=evaluate(dev);loss=m['loss'] if multi else (m['strategicSummary']['meanRegret'] if strategic else objective(m,absolute));need(math.isfinite(loss),'NONFINITE_DEV');history.append({'step':s,'devSelectionLoss':loss,'dev':m});
            if loss<bestloss:bestloss=loss;beststep=s;beststate={k:v.detach().cpu().clone() for k,v in net.state_dict().items()}
            need(shutil.disk_usage(root).free>4*1024**3,'DISK_RESERVE_TRAIN');save(latest,{'binding':binding,'net':net.state_dict(),'opt':opt.state_dict(),'step':s,'bestloss':bestloss,'history':history,'beststate':beststate,'beststep':beststep});write(progress,{'step':s,'bestDevLoss':bestloss});log('TRAIN',root.name,s,'dev',round(loss,5))
        if s==plan['steps']:break
        net.train();r=rng_for(plan['seed'],'batch',s);a=[];b=[]
        for _ in range(plan['batch_groups']):
            f=r.choice(buckets[r.choice(population)]);g=r.choice(fam[f]);j=train_groups[g];u=r.choice(j);v=r.choice(j);a.append(u);b.append(v)
        batch=np.array(a+b);z=T[batch].to(device);t=target[batch].to(device);sig=sign[batch].to(device);q=forward(z);n=len(a);delta=t[:n]-t[n:]
        if kind in ('wide','continued','revised','outcome'):
            loss=C.neural_loss(torch,q[0],q[1],t,beta=1.,aux_weight=.25)
            if kind=='revised':
                loss=loss+fn.smooth_l1_loss(q[0][:n]-q[0][n:],delta)
                nonzero=sig!=1;zero=sig==1
                if nonzero.any():loss=loss+.25*fn.softplus(-t[nonzero].sign()*q[0][nonzero]).mean()
                if zero.any():loss=loss+.25*fn.smooth_l1_loss(q[0][zero],t[zero])
        elif kind=='separate':loss=fn.cross_entropy(q[0],sig)+fn.smooth_l1_loss(q[1],t.abs())
        elif kind=='pairwise':
            diff=q[0][:n]-q[0][n:];mask=delta.abs()>1e-8;loss=fn.softplus(-delta[mask].sign()*diff[mask]).mean() if mask.any() else (diff**2).mean()
            if (~mask).any():loss=loss+.1*(diff[~mask]**2).mean()
        elif multi:loss=fn.smooth_l1_loss(q,target_metrics[batch].to(device))
        else:loss=fn.smooth_l1_loss(q[0],t)+fn.cross_entropy(q[1],sig)+.5*fn.smooth_l1_loss(q[2],t.abs())+.5*fn.smooth_l1_loss(q[0][:n]-q[0][n:],delta)
        need(bool(torch.isfinite(loss)),'NONFINITE_TRAIN_LOSS');opt.zero_grad(set_to_none=True);loss.backward();nn.utils.clip_grad_norm_(net.parameters(),1.);opt.step()
    need(beststate is not None,'NO_SELECTED_STATE');net.load_state_dict(beststate);save(best,{'binding':binding,'net':beststate,'step':beststep,'kind':kind,'inputWidth':width});report={'kind':kind,'sessionSeconds':time.monotonic()-started,'parameters':sum(p.numel() for p in net.parameters()),'bestStep':beststep,'history':history,'checkpoint':str(best),'sha256':sha(best),'absolute':absolute,'splits':{}}
    for split in ('exam','regression'):
        ii=indices(rows,split)
        if strategic or multi:ii=np.array([i for i in ii if 'truth' in rows[i]],dtype=int)
        report['splits'][split]=evaluate(ii)
    write(root/'report.json',report);return report

def sources():
    from tools import nanojev_sc08b_gs03 as D
    from tools import nanojev_ai15 as A
    from tools import nanojev_ai15_native as N
    from tools import nanojev_qwen_c0_compressive_train as C
    from tools import nanojev_gamer_v1_handoff as G
    return {**D.source_hashes(),**{m.__name__:sha(m.__file__) for m in (A,N,C,G,A.pairs,A.game_sampling)},'GS03A':sha(__file__)}

def run(a):
    from tools import nanojev_sc08b_gs03 as D
    from tools import nanojev_qwen_c0_compressive_train as C
    root=a.root.resolve();campaigns=a.campaigns.resolve();gs03=a.gs03.resolve();p=D.R.ReplayStore(campaigns).plan;ref=p['headIdentity'];gamer=Path(ref['run']);historical_path=gamer/'certified_pairs.jsonl';need(historical_path.exists() and sha(historical_path)==ref['dataset_sha256'],'ORIGINAL_DATASET_DRIFT')
    for src in (campaigns,gs03,gamer):need(root!=src and root not in src.parents and src not in root.parents,'OUTPUT_MUST_BE_SEPARATE')
    plan={'schema':SCHEMA,'seed':a.seed,'counts':list(a.groups),'steps':a.steps,'batch_groups':a.batch_groups,'device':p['device'],'threads':p['threads'],'context':p['context'],'headIdentity':ref,'campaignPlan':digest(p),'gs03Plan':sha(gs03/'plan.json'),'gs03ReportSHA':sha(gs03/'report.json'),'ai16PlanSHA':sha(Path(p['ai16Plan'])),'sources':sources(),'conditioning':'NONE_EMPTY_TOKEN_SEQUENCE','qualification':'EXPERIMENTAL_NOT_PRODUCTION_ADMISSION'}
    with D.H.lock(root):
        try:
            seal(root/'plan.json',plan);path=root/'deck.json';receipt=root/'deck-receipt.json'
            if receipt.exists():need(sha(path)==read(receipt)['sha256'] and read(receipt)['plan']==digest(plan),'DECK_DRIFT');rows=read(path)
            else:
                old=historical(historical_path);new=synthetic(a.seed,a.groups);survey=read(Path(p['ai16Plan']));previous=[{'prompt':c['prompt']} for c in survey['survey']+survey['confirmation']];ai15,excluded=fresh_ai15(old+new+previous,a.seed);write(root/'ai15-scalar-exclusions.json',excluded);rows=old+new+ai15+fresh_games(old+new+ai15+previous,a.seed)+strategy(campaigns,gs03,root,plan,a.groups);audit=deck_audit(rows);write(path,rows);write(receipt,{'sha256':sha(path),'plan':digest(plan)})
            audit=deck_audit(rows);write(root/'prepare-report.json',{'status':'COMPLETE','audit':audit,'modelCallsUpperBound':2*audit['uniquePrompts'],'qualification':plan['qualification'],'scalarAI15Exclusions':read(root/'ai15-scalar-exclusions.json')});log('PREPARED',audit['counts'],'unique',audit['uniquePrompts'])
            if a.stage=='prepare':return
            os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';ctx,_=D.B.native_head(SimpleNamespace(device=p['device'],threads=p['threads'],ai16_plan=Path(p['ai16Plan'])))
            with ctx as head:
                need(D.U.configure(head,p['context'],1)==p['execution'],'EXECUTION_DRIFT');features,native=cache_capture(head,rows,root,plan);initial={k:v.detach().cpu().clone() for k,v in head.net.state_dict().items()};torch=head.torch
            # Release frozen model before training. References must be dropped explicitly.
            del head,ctx
            import gc;gc.collect()
            if torch.cuda.is_available():torch.cuda.empty_cache()
            if a.stage=='capture':return
            y=np.array([r['target'] for r in rows]);tr=indices(rows,'train');dv=indices(rows,'dev');report={'schema':SCHEMA,'status':'COMPLETE','planHash':digest(plan),'qualification':plan['qualification'],'audit':audit,'arms':{},'representations':{},'controls':{}}
            def evaluate(p,absolute=True):return {s:metrics(rows,indices(rows,s),p[indices(rows,s)],absolute=absolute) for s in ('dev','exam','regression')}
            report['controls']['nativeWide']=evaluate(native)
            prior=read(gs03/'report.json');need(prior['status']=='COMPLETE' and prior['planHash']==D.R.envelope(gs03/'plan.json')['binding'],'GS03_REPORT_DRIFT');report['controls']['historicalGS03']={k:v['summary'] for k,v in prior['arms'].items()}
            report['controls']['randomStrategic']={}
            for split in ('exam','regression'):
                rr=[]
                for j in groups(rows,split).values():
                    if 'truth' not in rows[j[0]]:continue
                    t=np.array([rows[i]['truth'] for i in j]);c=[rows[i]['metrics']['minCapitals'] for i in j];g=[rows[i]['metrics']['minTerritory'] for i in j];rr.append({'regret':float(t.max()-t.mean()),'capitalLossProbability':float(np.mean(np.array(c)<max(c))),'territoryLossProbability':float(np.mean(np.array(g)<max(g)))})
                report['controls']['randomStrategic'][split]={'positions':len(rr),'expectedRegret':float(np.mean([r['regret'] for r in rr])),'expectedAvoidableCapitalLossPositions':sum(r['capitalLossProbability'] for r in rr),'expectedAvoidableTerritoryLossPositions':sum(r['territoryLossProbability'] for r in rr)}
            report['controls']['exactArithmeticStrategic']={s:metrics(rows,np.array([i for i in indices(rows,s) if 'truth' in rows[i]]),np.array([y[i] for i in indices(rows,s) if 'truth' in rows[i]]),absolute=False) for s in ('exam','regression')}
            for mode,raw in features.items():
                scores={};report['representations'][mode]={}
                for name in FEATURES:
                    x=feature(raw,name);pr,coef=ridge(torch,x,y,tr,p['device']);d=metrics(rows,dv,pr[dv]);scores[name]=objective(d);atomic_npz(root/'readouts'/f'{mode}-{name}-ridge.npz',**coef);report['representations'][mode][name]={'devSelectionLoss':scores[name],'scores':evaluate(pr)};log('RIDGE',mode,name,round(scores[name],5))
                chosen=min(scores,key=scores.get);report['representations'][mode]['selectedByDev']=chosen
                x=feature(raw,chosen)
                for target in ('arithmetic','truth'):
                    pr,coef=strategic_centered_ridge(x,rows,target);atomic_npz(root/'readouts'/f'{mode}-{chosen}-centered-{target}.npz',coef=coef);report['arms'][mode+'-centered-'+target]={'representation':chosen,'absolute':False,'splits':{}}
                    for split in ('dev','exam','regression'):
                        ii=np.array([i for i in indices(rows,split) if 'truth' in rows[i]],dtype=int);report['arms'][mode+'-centered-'+target]['splits'][split]=metrics(rows,ii,pr[ii],absolute=False)
                pr,coef=geometric(x,y,tr);atomic_npz(root/'readouts'/f'{mode}-{chosen}-geometric.npz',**coef);report['arms'][mode+'-geometric']=evaluate(pr)
                arms=[('fresh-wide-final','wide','final_last',None),('revised-wide-final','revised','final_last',None),('separate','separate',chosen,None),('pairwise','pairwise',chosen,None),('joint','joint',chosen,None),('outcome','outcome',chosen,None),('consequences','consequences',chosen,None)]
                if chosen!='final_last':arms.append(('fresh-wide-selected','wide',chosen,None))
                if mode=='lora':arms.extend([('continued-wide','continued','final_last',initial),('continued-revised','revised','final_last',initial)])
                for label,kind,f,init in arms:
                    key=mode+'-'+label;folder=root/'training'/key;report['arms'][key]=train_arm(torch,C,feature(raw,f),rows,kind,init,folder,plan,p['device']);report['arms'][key]['representation']=f;write(root/'partial-report.json',{**report,'status':'RUNNING'});log('ARM_COMPLETE',key)
            report['limitations']=['One seed per neural arm; diagnosis, not final independent qualification.','Base adapter disabled under the same loaded checkpoint and precision; no alternative backbone trained.','Fresh synthetic prompts use distinct templates and operand regimes; certified game questions use fresh operands but existing objective families.','Strategic exam worlds and scenarios are excluded from fitting, but share the same map topology and continuation laws. Truth denotes declared responsive counterfactuals, not certain futures.','Scalar AI15 subset only: unit, symbolic, coordinate and other non-scalar answers outside scope unless their native target is numeric.','Only last token and token means at final and hidden_states[9], plus combined features; not the expensive 100-token expanded head.','Pairwise and centered readouts are relative scores, not calibrated scalar answers.','All exam results are diagnostic; Run 3 needs a new sealed examination.']
            report['artifactBytes']=sum(f.stat().st_size for f in root.rglob('*') if f.is_file());write(root/'report.json',report);log('COMPLETE',root/'report.json')
        except Exception as e:write(root/'failure.json',{'error':str(e),'traceback':traceback.format_exc()});raise

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--campaigns',type=Path,required=True);p.add_argument('--gs03',type=Path,required=True);p.add_argument('--root',type=Path,required=True);p.add_argument('--stage',choices=('prepare','capture','run'),default='run');p.add_argument('--seed',type=int,default=20261210);p.add_argument('--groups',type=int,nargs=3,default=(60,20,34));p.add_argument('--steps',type=int,default=2000);p.add_argument('--batch-groups',type=int,default=24);a=p.parse_args(argv);need(min(a.groups)>0 and a.steps>0 and a.batch_groups>0,'INVALID_BUDGET')
    try:run(a)
    except KeyboardInterrupt:log('INTERRUPTED',a.root);return 130
    return 0
if __name__=='__main__':raise SystemExit(main())
