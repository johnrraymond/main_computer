"""Replay sealed, already learned SC22B/C shim artifacts. No refitting."""
from __future__ import annotations
import collections, math, traceback
from pathlib import Path
from types import SimpleNamespace
from tools import nanojev_ai18 as Q


def discover(root):
    out=[]
    if not root.is_dir():return out
    for p in sorted(root.rglob('representation-shards.json')):
        if not (p.parent/'plan.json').is_file():continue
        if (p.parent.parent/'context-shards.json').is_file() and p.parent.name=='capture':continue
        out.append({'kind':'SC22B','root':str(p.parent),'shards':Q.sha(p),'plan':Q.sha(p.parent/'plan.json')})
    for p in sorted(root.rglob('context-shards.json')):
        plan=p.parent/'capture'/'plan.json'
        if plan.is_file():out.append({'kind':'SC22C','root':str(p.parent),'shards':Q.sha(p),'plan':Q.sha(plan),'additive':Q.sha(plan.parent/'representation-shards.json') if (plan.parent/'representation-shards.json').is_file() else None})
    return out


def sum_metrics(items):
    out=collections.defaultdict(lambda:collections.Counter())
    for x in items:
        for g,v in x.items():
            if isinstance(v,dict) and 'informative' in v:
                for k in ('informative','correct','wrong','abstain','invalid','neutral','neutralCorrect','positive','positiveCorrect','negative','negativeCorrect'):out[g][k]+=v[k]
    return {g:dict(v,directionAccuracy=v['correct']/v['informative'] if v['informative'] else None,balancedDirectionAccuracy=(v['positiveCorrect']/v['positive']+v['negativeCorrect']/v['negative'])/2 if v['positive'] and v['negative'] else None) for g,v in out.items()}


def gate(metrics):
    # Diagnostic comparators only; no admission on directional results alone.
    for group in ('single','oa','holdout','singleReversal','strengthIncrement','oppositeContext'):
        v=metrics.get(group,{})
        if not v.get('informative') or v.get('directionAccuracy',0)<.90 or v.get('invalid'):return False
    return True


def run_one(a,spec,deck,bank,cache,planhash):
    import numpy as np
    from tools import nanojev_ai15_native as N
    from tools import nanojev_sc22b_shim_bakeoff as B
    from tools import nanojev_sc22c_context_shims as C
    from tools import nanojev_ai18_native as X
    D=B.Q;root=Path(spec['root']);cap=root/'capture' if spec['kind']=='SC22C' else root
    Q.need(Q.sha(cap/'plan.json')==spec['plan'],'STORED_SHIM_PLAN_DRIFT');p=Q.read(cap/'plan.json');Q.need(p.get('identity') and Q.read(root/'summary.json')['status']=='COMPLETE','STORED_SHIM_NOT_COMPLETE')
    for name,h in p['sourceHashes'].items():Q.need(Q.sha(Q.HERE/'tools'/name)==h,'STORED_SHIM_SOURCE_DRIFT '+name)
    ap=cap/'representation-shards.json';Q.need(Q.sha(ap)==(spec['additive'] if spec['kind']=='SC22C' else spec['shards']),'STORED_ADDITIVE_DRIFT');add=Q.read(ap);ctx={};layer=None
    if spec['kind']=='SC22C':
        path=root/'context-shards.json';Q.need(Q.sha(path)==spec['shards'],'STORED_CONTEXT_DRIFT');ctx=Q.read(path);r=Q.read(root/'summary.json');Q.need(r['capturePlanSHA256']==spec['plan'],'STORED_CAPTURE_RECEIPT');layer=r['layer']
        for name,h in r['sourceHashes'].items():Q.need(Q.sha(Q.HERE/'tools'/name)==h,'STORED_CONTEXT_SOURCE_DRIFT '+name)
    old={D.digest(B.reference(b['data'],b['index'],m,row)[0]) for m,blocks in p['blocks'].items() for b in blocks for row in p['design']}
    Q.need(bank['status']=='AVAILABLE','ORIGINAL_BANK_REQUIRED');aa=SimpleNamespace(**vars(a));aa.gamer_run=Path(bank['plan']['source_identities']['wide']['run']);base=Q.REPORTS/'space-captain-sc08b';lin=a.gs03_lineage or [base/x for x in ('GS03P2-prompt-bakeoff-01','GS03P-prompt-modes-01','GS03A-screen-01','GS03A-recovery-01','GS03-baseline-01')]
    all_rows=[];out={};design=D.design(True)
    with N.open_wide(aa,bank['plan']) as h:
        reader=C.LayerHistorical(h,lin,p['arms'],layer) if layer is not None else B.Historical(h,lin,p['arms']);Q.need(Q.digest(reader.identity)==Q.digest(p['identity']),'STORED_SHIM_READOUT_IDENTITY_DRIFT');identity=Q.digest(reader.identity)
        for model,mode in p['arms']:
            key=model+'/'+mode;vectors={}
            for method,v in add[key].items():Q.need(D.digest(v['vectors'])==v['hash'],'STORED_SHIM_VECTOR_DRIFT');vectors[method]=np.asarray(v['vectors'],float)
            pars={};layer_z=None
            if key in ctx:
                v=ctx[key];Q.need(D.digest(v['parameters'])==v['hash'],'STORED_SHIM_PARAMETER_DRIFT')
                pars={m:{k:np.asarray(z,float) if isinstance(z,list) else z for k,z in pp.items()} for m,pp in v['parameters'].items() if m!=C.LAYER_METHOD};layer_z=np.asarray(v['parameters'][C.LAYER_METHOD],float) if C.LAYER_METHOD in v['parameters'] else None
            out[key]={}
            for split,n in [('screen',a.shim_screen),('confirm',a.shim_confirm)]:
                blocks=[];skipped=0;cases=[c for c in deck if c['split']==split and c['population']=='forecast' and c['family']==mode]
                for c in cases:
                    rows=[dict(row,prompt=pp,exact=y) for row in design for pp,y,_ in [B.reference(c['forecast_data'],1,mode,row)]]
                    if any(D.digest(r['prompt']) in old or r['prompt'] in reader.arm_prompts[key] for r in rows):skipped+=1;continue
                    neutral=rows[0];capture=lambda prompt:cache.get([planhash,'stored-shim-capture',identity,key,Q.ph(prompt)],lambda:reader.capture(model,mode,prompt))['result'];z=capture(neutral['prompt']);Q.need(not z['trainingPromptOverlap'],'STORED_SHIM_TRAIN_OVERLAP');x=np.asarray(z['activation'],float)
                    for r in rows:
                        rr=capture(r['prompt']);Q.need(not rr['trainingPromptOverlap'],'STORED_SHIM_TRAIN_OVERLAP');r['raw']=rr['raw'];s=np.asarray(r['levels'],float)
                        for m,vec in vectors.items():r[m]=reader.predict(key,x+s@vec)
                        for m,p0 in pars.items():
                            for k in ('multiplicative','context-rbf'):r[m+'-'+k]=reader.predict(key,C.apply(x,r['levels'],p0,k))
                        if layer_z is not None:
                            delta=s@layer_z;v=cache.get([planhash,'stored-shim-layer',identity,key,Q.ph(neutral['prompt']),Q.digest(delta.tolist()),spec['shards']],lambda:reader.intervene(model,mode,neutral['prompt'],delta))['result'];Q.need(v['inputHash']==z['inputHash'] and not v['trainingPromptOverlap'],'STORED_LAYER_PROMPT_DRIFT');r[C.LAYER_METHOD]=v['raw']
                    fields=['raw',*vectors,*[m+'-'+k for m in pars for k in ('multiplicative','context-rbf')]]+([C.LAYER_METHOD] if layer_z is not None else [])
                    if layer_z is not None:
                        restored=cache.get([planhash,'stored-shim-restored',identity,key,c['id'],spec['shards']],lambda:reader.restore(model,mode,neutral['prompt']))['result'];Q.need(restored['inputHash']==z['inputHash'] and abs(restored['raw']-z['raw'])<=1e-5,'STORED_LAYER_RESTORE')
                    Q.need(all(abs(neutral[f]-neutral['raw'])<=1e-5 for f in fields),'STORED_SHIM_NEUTRAL_DRIFT')
                    blocks.append(rows)
                    if len(blocks)%8==0:Q.log('STORED_SHIM',spec['kind'],key,split,len(blocks),n)
                    if len(blocks)>=n:break
                met={}
                for field in fields if blocks else []:
                    v=sum_metrics(D.summarize(b,.002,field) for b in blocks)
                    # Disjoint position pairs keep the context test independent at the pair level.
                    for g,op in [('contextContrast',False),('oppositeContext',True)]:v[g]=sum_metrics([{g:C.context_contrast(blocks[i:i+2],field,.002,opposite=op)} for i in range(0,len(blocks)-1,2)]).get(g,{})
                    neutral_rows=[(Q.case('forecast',mode,b[0]['prompt'],str(b[0]['exact']),'probability',group=Q.ph(b[0]['prompt'])),b[0][field]) for b in blocks];neutral_metrics=Q.summarize(neutral_rows,'stored-shim',.5)
                    met[field]=dict(directional=v,neutral=neutral_metrics,passGate=len(blocks)==n and gate(v) and neutral_metrics['passGate'])
                out[key][split]={'positions':len(blocks),'requested':n,'overlapSkipped':skipped,'methods':met};all_rows.extend(dict(arm=key,split=split,rows=b) for b in blocks)
    Q.write(a.root/'stored-shims'/(Q.digest(spec)[:16]+'-rows.json'),all_rows)
    return {'status':'COMPLETE','spec':spec,'results':out,'scope':'frozen SC22 comparators; controlled forecasts; independent disjoint contextual pairs; no operational admission'}


def audit(a,specs,deck,bank,cache,planhash):
    out=[]
    for spec in specs:
        path=a.root/'stored-shims'/(Q.digest(spec)[:16]+'.json')
        if path.exists():r=Q.read(path);Q.need(r['plan']==planhash and r['hash']==Q.digest(r['value']),'STORED_SHIM_RECEIPT_DRIFT');out.append(r['value']);continue
        try:v=run_one(a,spec,deck,bank,cache,planhash)
        except Q.BudgetStop:raise
        except Exception as e:v=dict(status='BLOCKED_OR_EXECUTION_ERROR',spec=spec,error=f'{type(e).__name__}: {e}',traceback=traceback.format_exc())
        Q.seal(path,{'plan':planhash,'hash':Q.digest(v),'value':v});out.append(v);Q.log('STORED_SHIM_RESULT',spec['root'],v['status'])
    return out
