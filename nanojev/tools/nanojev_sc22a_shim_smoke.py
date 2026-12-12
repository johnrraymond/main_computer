"""SC22A: paired objective shims and held-out additive representation shims.
Research only; reuse verified SC22 receipts and frozen GS03 probability heads.
"""
from __future__ import annotations
import argparse, copy, hashlib, itertools, json, math, random
from pathlib import Path
from collections import defaultdict
from fractions import Fraction
import numpy as np
from tools import nanojev_sc22_probability as S

AXES=('progress','security','welfare','economy','legitimacy')
HEADS={'component_probability':'base-ridge','trajectory':'lora-ridge'}
ZERO=(0,)*5
EPS=1e-9

def need(ok,msg):
    if not ok:raise ValueError(msg)

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def digest(x):return S.A.digest(x)
def write(p,x):S.B.S.write(p,x)

def design(half=False):
    # First five nonzero columns of the 2^3 Walsh design. Full foldover
    # cancels even-order interactions in main contrasts; not all interactions identifiable.
    l8=[tuple(1 if (i & c).bit_count()%2==0 else -1 for c in range(1,6)) for i in range(8)]
    fold=[tuple(-v for v in x) for x in l8]
    oa=l8+fold
    need(len(set(oa))==16,'SC22A_DESIGN_DUPLICATE')
    x=np.array(oa,int);need(np.array_equal(x.T@x,16*np.eye(5,dtype=int)) and not x.sum(axis=0).any(),'SC22A_DESIGN_ORTHOGONALITY')
    need(all(not (x[:,j]*x[:,k]*x[:,l]).sum() for j,k,l in itertools.product(range(5),repeat=3)),'SC22A_FOLDOVER_ALIAS')
    rows=[dict(id='neutral',group='neutral',levels=ZERO)]
    for strength,group in [(1,'single')]+([(.5,'half')] if half else []):
        for j in range(5):
            for k in (-1,1):
                a=list(ZERO);a[j]=k*strength
                rows.append(dict(id=f'{group}-{j}-{k:+d}',group=group,levels=tuple(a)))
    rows.extend(dict(id=f'oa-{i}',group='oa',levels=a) for i,a in enumerate(oa))
    # Predeclared independent sign patterns outside the fitted array.
    missing=[a for a in itertools.product((-1,1),repeat=5) if a not in oa]
    hold=missing[::4]
    rows.extend(dict(id=f'hold-{i}',group='holdout',levels=a) for i,a in enumerate(hold))
    rows.extend([dict(id='scale',group='null',levels=ZERO,scale=2),dict(id='repeat',group='repeat',levels=ZERO)])
    return rows

def changed(data,row):
    x=copy.deepcopy(data);w=x['view']['weights'];need(len(w)==5 and all(math.isfinite(v) and v>=0 for v in w) and sum(w)>0,'SC22A_WEIGHTS')
    if any(row['levels']) or row.get('scale',1)!=1:
        weights=[float(a)*2**s*row.get('scale',1) for a,s in zip(w,row['levels'])]
        x['view']['weights']=[int(a) if a.is_integer() else a for a in weights]
    # Never mutate candidate data or other view fields.
    need(x['candidates']==data['candidates'],'SC22A_FORECAST_DRIFT')
    return x

def exact(data,index,mode):
    # Independent Fraction oracle. For half strengths, use the decimal
    # representation of the actual serialized floating weight, not irrational ideal.
    w=list(map(lambda a:Fraction(str(a)),data['view']['weights']));w=[a/sum(w) for a in w]
    c,b=(data['candidates'][str(k)]['forecasts'] for k in (index,0));pr=(Fraction(13,20),Fraction(7,20))
    eps=Fraction(1,100_000_000)
    def win(a):return Fraction(1) if a>eps else Fraction(0) if a< -eps else Fraction(1,2)
    def delta(k,h):return [Fraction(str(a))-Fraction(str(b0)) for a,b0 in zip(c[k][h]['vector'],b[k][h]['vector'])]
    if mode=='component_probability':return sum(p*sum(q*win(d) for q,d in zip(w,delta('responsive',h))) for h,p in enumerate(pr))
    need(mode=='trajectory','SC22A_MODE')
    return sum(p*win(sum(q*d for q,d in zip(w,delta(k,h)))) for k in ('one','responsive') for h,p in enumerate(pr))/2

def formulate(data,index,mode,row):
    d=changed(data,row);prompt,y=S.formulation(d,index,mode);ref=exact(d,index,mode)
    need(abs(float(ref)-y)<=1e-10,'SC22A_INDEPENDENT_ORACLE_DRIFT')
    return prompt,float(ref),d['view']['weights']

def choose_blocks(root,n,rows,modes):
    # Whole exact-probability decisions, never select on neural readouts/outcomes.
    choices=[];seen=set()
    for folder in sorted(root.glob('*-probability-math')):
        path=folder/'records.jsonl'
        if not path.is_file():continue
        S.verify(folder)
        for line_no,line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(),1):
            r=json.loads(line);e=(r.get('detail') or {}).get('experimental') or {}
            if e.get('arm')!='probability-math' or not e.get('rows'):continue
            for c in e['rows']:
                i=c['index'];data=e['data'];base=[];patterns=set()
                if i==0:continue
                for mode in modes:
                    yy=[formulate(data,i,mode,q)[1] for q in rows]
                    base.append(sum(abs(y-yy[0])>EPS for y in yy))
                    for q,y in zip(rows,yy):
                        if q['group']=='single' and abs(y-yy[0])>EPS:patterns.add((mode,q['id'],sgn(y-yy[0])))
                if not any(base):continue
                identity=digest([data['view'],data['candidates'][str(i)],data['candidates']['0']])
                if identity in seen:continue
                seen.add(identity)
                choices.append(dict(id=identity,source=str(path),sourceSHA256=sha(path),line=line_no,actor=r['actor'],index=i,key=r['keys'][i],data=data,coverage=base,patterns=patterns,position=(str(path),line_no)))
    selected=[];covered=set();positions=set();mode_counts=[0]*len(modes)
    while len(selected)<n:
        pool=[b for b in choices if b['position'] not in positions]
        need(pool,'SC22A_INSUFFICIENT_DISTINCT_INFORMATIVE_POSITIONS')
        b=max(pool,key=lambda b:(sum((v>0)/(1+c) for v,c in zip(b['coverage'],mode_counts)),len(b['patterns']-covered),sum(b['coverage']),b['id']))
        positions.add(b['position']);covered.update(b['patterns']);selected.append(b)
        mode_counts=[c+(v>0) for c,v in zip(mode_counts,b['coverage'])]
    for b in selected:b.pop('patterns');b.pop('position')
    return selected

def sgn(x,tol=EPS):return 1 if x>tol else -1 if x< -tol else 0

def evaluate_pairs(pairs,tol):
    # All invalids are failures for informative cases, not dropped denominators.
    z=dict(informative=0,correct=0,wrong=0,abstain=0,invalid=0,neutral=0,neutralCorrect=0,positive=0,positiveCorrect=0,negative=0,negativeCorrect=0)
    for truth,pred,valid in pairs:
        t=sgn(truth);p=sgn(pred,tol) if valid else 0
        if t:
            z['informative']+=1
            pole='positive' if t>0 else 'negative';z[pole]+=1;z[pole+'Correct']+=bool(valid and p==t)
            if not valid:z['invalid']+=1
            elif p==t:z['correct']+=1
            elif p==0:z['abstain']+=1
            else:z['wrong']+=1
        else:
            z['neutral']+=1;z['neutralCorrect']+=bool(valid and p==0)
    z['directionAccuracy']=z['correct']/z['informative'] if z['informative'] else None
    z['balancedDirectionAccuracy']=(z['positiveCorrect']/z['positive']+z['negativeCorrect']/z['negative'])/2 if z['positive'] and z['negative'] else None
    return z

def summarize(records,tol,field='raw'):
    b=next(r for r in records if r['id']=='neutral');valid=lambda r:r.get(field) is not None and math.isfinite(r[field]) and 0<=r[field]<=1
    def diff(a,c):return (a['exact']-c['exact'],(a[field]-c[field]) if valid(a) and valid(c) else 0.,valid(a) and valid(c))
    out={g:evaluate_pairs([diff(r,b) for r in records if r['group']==g],tol) for g in ('single','half','oa','holdout','null','repeat')}
    idx={r['id']:r for r in records}
    out['singleReversal']=evaluate_pairs([diff(idx[f'single-{j}-+1'],idx[f'single-{j}--1']) for j in range(5)],tol)
    if all(f'half-{j}-+1' in idx for j in range(5)):
        out['strengthIncrement']=evaluate_pairs([diff(idx[f'single-{j}-{k:+d}'],idx[f'half-{j}-{k:+d}']) for j in range(5) for k in (-1,1)],tol)
    oa=[r for r in records if r['group']=='oa'];X=np.array([r['levels'] for r in oa],float);y=np.array([r['exact'] for r in oa]);e=(X.T@y/len(oa)).tolist()
    ok=all(valid(r) for r in oa);v=np.array([r[field] for r in oa],float) if ok else None
    p=(X.T@v/len(oa)).tolist() if ok else [None]*5
    out['mainEffects']={axis:dict(exact=a,observed=c) for axis,a,c in zip(AXES,e,p)}
    out['mainEffectSigns']=evaluate_pairs([(a,c or 0.,ok) for a,c in zip(e,p)],tol)
    out['outOfRange']=sum(r.get(field) is not None and not valid(r) for r in records)
    out['constantHalf']=evaluate_pairs([(r['exact']-b['exact'],0.,True) for r in records if r['group'] in ('single','oa','holdout')],tol)
    # Unfitted, sign-inverted observed differential and deterministic row permutation.
    probes=[r for r in records if r['group'] in ('single','oa','holdout')]
    out['reversedControl']=evaluate_pairs([(t,-p,v) for t,p,v in [diff(r,b) for r in probes]],tol)
    shuffled=probes.copy();random.Random(62027222).shuffle(shuffled)
    out['shuffledControl']=evaluate_pairs([(r['exact']-b['exact'],diff(q,b)[1],diff(q,b)[2]) for r,q in zip(probes,shuffled)],tol)
    out['mae']=sum(abs(r[field]-r['exact']) for r in records if r.get(field) is not None)/len(records) if all(r.get(field) is not None for r in records) else None
    return out

def representation_shims(records,reader,calibration_ids):
    """Learn additive readout-feature directions from paired activations only.
    No oracle labels used. Do not confuse feature-level edit with backbone injection.
    """
    artifacts={};by=defaultdict(list)
    for r in records:by[(r['block'],r['mode'])].append(r)
    for mode,kind in HEADS.items():
        if not any(m==mode for _,m in by):continue
        calibration=[]
        for block in calibration_ids:
            rr={r['id']:r for r in by[(block,mode)]}
            calibration.append(np.stack([(np.array(rr[f'single-{j}-+1']['activation'])-np.array(rr[f'single-{j}--1']['activation']))/2 for j in range(5)]))
        shims=np.mean(calibration,axis=0);need(np.isfinite(shims).all(),'SC22A_SHIM_NONFINITE')
        artifacts[mode]=dict(kind=kind,calibrationBlocks=list(calibration_ids),vectors=shims.tolist(),hash=digest(shims.tolist()))
        for (block,m),rr in by.items():
            if m!=mode or block in calibration_ids:continue
            base=next(r for r in rr if r['id']=='neutral');x=np.array(base['activation'],float)
            for r in rr:
                val=float(S.predict((x+np.asarray(r['levels'])@shims)[None,:],reader.params[kind])[0]);need(math.isfinite(val),'SC22A_LATENT_NONFINITE')
                r['latent']=val
            need(abs(base['latent']-base['raw'])<=1e-6,'SC22A_LATENT_ZERO_PARITY')
    return artifacts

def run(root,source,blocks=4,modes=tuple(HEADS),half=False,tol=.002,reader=None):
    rows=design(half);bb=choose_blocks(source,blocks,rows,modes);root.mkdir(parents=True,exist_ok=False)
    plan=dict(schema='sc22a.directional-shim-smoke.v1',source=str(source),axes=AXES,design=rows,blocks=bb,modes=modes,tolerance=tol,calibrationBlocks=[b['id'] for b in bb[:2]],identity=None if reader is None else reader.identity,sourceHashes={Path(__file__).name:sha(__file__),Path(S.__file__).name:sha(S.__file__)},productionAdmitted=False)
    write(root/'plan.json',plan);records=[];before=reader.calls if reader else 0
    for j,b in enumerate(bb):
        for mode in modes:
            for q in rows:
                prompt,y,w=formulate(b['data'],b['index'],mode,q)
                r=dict(q,block=b['id'],mode=mode,weights=w,exact=y,prompt=prompt)
                if reader:
                    result=reader(HEADS[mode],mode,prompt);need(result['prompt']==prompt and result['kind']==HEADS[mode] and result['mode']==mode and result['activationHash']==digest(result['activation']) and math.isfinite(result['raw']),'SC22A_READOUT_DRIFT');r.update(result)
                else:r['raw']=None
                records.append(r)
                with (root/'prompt-records.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(r,allow_nan=False)+'\n')
            print('SC22A',j+1,'/',len(bb),mode,'rows',len(rows),'calls',0 if reader is None else reader.calls-before,flush=True)
    artifacts=representation_shims(records,reader,plan['calibrationBlocks']) if reader else {}
    write(root/'representation-shards.json',artifacts)
    write(root/'records.json',records)
    reports=[]
    for b in bb:
        for m in modes:
            rr=[r for r in records if r['block']==b['id'] and r['mode']==m]
            rep=dict(trainingPromptOverlap=sum(r.get('trainingPromptOverlap',False) for r in rr),block=b['id'],actor=b['actor'],key=b['key'],mode=m,partition='calibration' if b['id'] in plan['calibrationBlocks'] else 'heldout',prompt=summarize(rr,tol) if reader else None,reference=summarize([dict(r,raw=r['exact']) for r in rr],EPS))
            if reader and rep['partition']=='heldout':rep['representation']=summarize(rr,tol,'latent')
            reports.append(rep)
    def totals(field):
        agg={}
        for r in reports:
            if r['partition']!='heldout' or not r.get(field):continue
            if field!='reference' and r['trainingPromptOverlap']:continue
            mm=agg.setdefault(r['mode'],{})
            for g in ('single','singleReversal','strengthIncrement','oa','holdout','mainEffectSigns','null','repeat','constantHalf','reversedControl','shuffledControl'):
                if g not in r[field]:continue
                a=mm.setdefault(g,defaultdict(int))
                for k in ('informative','correct','wrong','abstain','invalid','neutral','neutralCorrect','positive','positiveCorrect','negative','negativeCorrect'):a[k]+=r[field][g][k]
        for mm in agg.values():
            for a in mm.values():
                a['directionAccuracy']=a['correct']/a['informative'] if a['informative'] else None
                a['balancedDirectionAccuracy']=(a['positiveCorrect']/a['positive']+a['negativeCorrect']/a['negative'])/2 if a['positive'] and a['negative'] else None
        return agg
    calls=0 if reader is None else reader.calls-before;need(calls==(len(records) if reader else 0),'SC22A_CALL_ACCOUNTING')
    out=dict(status='COMPLETE',backend='historical-probability-specialists' if reader else 'math-only',modelCalls=calls,rows=len(records),trainingPromptOverlap=sum(r.get('trainingPromptOverlap',False) for r in records),reports=reports,heldoutPrompt=totals('prompt'),heldoutRepresentation=totals('representation'),heldoutReference=totals('reference'),productionAdmitted=False)
    out['heldoutCoverage']={m:{'distinctPositions':sum(r['mode']==m and r['partition']=='heldout' and not r['trainingPromptOverlap'] for r in reports),'informativeSingle':out['heldoutReference'].get(m,{}).get('single',{}).get('informative',0),'informativeArray':out['heldoutReference'].get(m,{}).get('oa',{}).get('informative',0)} for m in modes}
    write(root/'summary.json',out);print('SC22A COMPLETE',root/'summary.json',flush=True);return out

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--campaign-root',type=Path,required=True);p.add_argument('--blocks',type=int,default=4);p.add_argument('--modes',nargs='+',choices=HEADS,default=list(HEADS));p.add_argument('--half-strength',action='store_true');p.add_argument('--tolerance',type=float,default=.002);p.add_argument('--math-only',action='store_true');p.add_argument('--ai16-plan',type=Path);p.add_argument('--gs03-lineage',nargs=5,type=Path,metavar=('P2','P1','SCREEN','PARENT','GS03'));p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=4);a=p.parse_args(argv)
    if not 3<=a.blocks<=12 or len(set(a.modes))!=len(a.modes) or not math.isfinite(a.tolerance) or not 0<=a.tolerance<.5 or a.threads<1 or not a.campaign_root.is_dir() or a.root.exists():p.error('Invalid bounds or paths; new root and >=3 distinct positions required')
    args=(a.root,a.campaign_root,a.blocks,a.modes,a.half_strength,a.tolerance)
    if a.math_only:run(*args)
    else:
        if not a.ai16_plan or not a.ai16_plan.is_file() or not a.gs03_lineage or not all(v.is_dir() for v in a.gs03_lineage):p.error('Historical AI16 and GS03 lineage required; no generic Wide fallback')
        S.P3.validate(*a.gs03_lineage)
        from tools.nanojev_sc08b_competitive import native_head
        ctx,_=native_head(a)
        with ctx as h:run(*args,reader=S.HistoricalProbability(h,a.gs03_lineage))
    return 0
if __name__=='__main__':raise SystemExit(main())
