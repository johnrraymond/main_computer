"""AI16: fixed-bank prefunk addressing probe. Source AI15 is read-only.
Default invocation resumes the deterministic campaign. No backbone training.
"""
from __future__ import annotations
import argparse
import collections
import math
import os
from pathlib import Path
import random
import time
import numpy as np
from tools import nanojev_ai15 as A
from tools import nanojev_ai15_native as N

SCHEMA = 'nanojev.ai16.prefunk-address.v1'
OUTPUT = A.ROOT / 'runtime/reports/nanojev_ai16'
DEFAULT_SOURCE = A.OUTPUT / 'cfd11cd9206243f6aad048b3b35b49fd'
HEADS = ('wide', 'semantic', 'vocabulary', 'dual')
DEFAULT_HEADS = HEADS[:3]
# Explicit migration of the published AI16 v1 runner; never rewrite the sealed plan.
V1_RUNNER_SHA256 = 'b54f29fe22f7ef4fe4b18ab56cb82d6ade6438a85884f205872f7ad8929df635'
ENGINE = 'ai16-resume-v2'
METHODS = ('baseline', 'random', 'global', 'nearest', 'ridge', 'oracle')


def log(*v): print('AI16', *v, flush=True)


def address(body, side):
    return A.digest({'ids': list(body), 'side': int(side) if body else 0})


def entry(body, side):
    body = list(body); side = int(side) if body else 0
    A.need(side in (0, 1) and all(type(x) is int and x >= 0 for x in body), 'BAD_ADDRESS')
    return {'address': address(body, side), 'ids': body, 'side': side}


def utility(score, head):
    # Numeric regression is NOT selected on exact 1e-6 correctness alone.
    if head == 'wide' or head.startswith('dual_'):
        e = score.get('normalized_error')
        return 1.0 / (1.0 + e) if e is not None and math.isfinite(e) and e >= 0 else 0.0
    return float(score['correct'])


def source_inputs(source):
    report = A.read(source/'report.json'); plan = A.read(source/'plan.json'); donors = A.read(source/'donors.json')
    A.need(report['schema'] == A.SCHEMA and A.digest(plan) == report['plan_sha256'], 'AI15_PLAN_DRIFT')
    A.need(donors['identity'] == report['execution_identity'] and A.digest(donors['inventory']) == donors['digest'], 'AI15_DONOR_DRIFT')
    A.need(donors['identity']['plan_sha256'] == report['plan_sha256'], 'AI15_DONOR_PLAN_DRIFT')
    A.need(plan['L8'] == [list(x) for x in A.L8], 'AI15_L8_DRIFT')
    A.need(len(plan['survey'])==404 and len(plan['confirmation'])==404, 'AI15_SOURCE_POPULATION_DRIFT')
    return report, plan, donors


def source_body(c, condition, rep, row, inventory, plan, report):
    if condition == 'baseline': return [], 0
    if condition == 'taguchi':
        b, s, _ = A.donors_for(c, rep, row, inventory, plan['seed']); return b, s
    A.need(condition == 'ai14_transfer', 'UNKNOWN_AI15_CONDITION')
    historical = report['ai14_verified']; preferred = {'signed_arithmetic':'mixed','arithmetic_operators':'multiply','algebra':'substitute'}.get(c['family'])
    names = sorted(historical); name = preferred if preferred in historical else names[A.seed(c['donor_group'],'historical') % len(names)]
    return historical[name]['ids'], 0


def harvest(source, report, plan, donors):
    """Only original survey predictions. Recompute all scores from gold + raw output."""
    inv = {k:v for k,v in donors['inventory'].items() if v['split']=='survey'}
    cases = {c['id']:c for c in plan['survey']}; bank = {}; rows = {}; receipts = collections.Counter()
    for head in HEADS:
        ident = report.get('head_identities', {}).get(head)
        if report.get('head_admission', {}).get(head, {}).get('status') != 'COMPLETE' or not ident: continue
        for path in sorted((source/'predictions'/head/'survey').glob('*.json')):
            v = A.read(path); k = v['key']; batch = v['rows']
            A.need(k['head_identity'] == A.digest(ident) and k['plan'] == report['plan_sha256'] and k['case'] in cases and A.digest(batch) == v['sha256'], 'AI15_SOURCE_SHARD_DRIFT:'+str(path))
            A.need(path.stem == A.digest([k['case'],k['condition'],k['rep'],k['row']]), 'AI15_SOURCE_FILENAME_DRIFT')
            if not batch or not all(r['status']=='OK' for r in batch): continue
            c = cases[k['case']]; body, side = source_body(c,k['condition'],k['rep'],k['row'],inv,plan,report); e = entry(body,side); addr=e['address'];bank[addr]=e
            for r in batch:
                A.need(all(r[x]==k[x] for x in ('case','condition','rep','row')) and r['body_sha256']==A.digest(body) and r['body_tokens']==len(body), 'AI15_BODY_RECONSTRUCTION_DRIFT')
                h=r['head']; A.need(h==head or head=='dual' and h in ('dual_direct','dual_complex'), 'AI15_SOURCE_HEAD_DRIFT')
                key=(h,c['id'],addr); result={'prediction':r['prediction'],'score':A.score(c,r['prediction'],h),'shard':str(path.relative_to(source)),'shard_sha256':v['sha256']}
                # Identical fixed inputs should be deterministic; do not select a lucky replay.
                if key in rows:
                    A.need(rows[key]['score']==result['score'], 'AI15_IDENTICAL_INPUT_SCORE_DRIFT:'+str(key))
                else:rows[key]=result
                receipts[head]+=1
        A.need(receipts[head]>0,'AI15_COMPLETE_HEAD_WITHOUT_SURVEY_SHARDS:'+head)
        log('HARVEST',head,receipts[head])
    A.need(rows and address([],0) in bank, 'NO_AI15_SURVEY_PREDICTIONS')
    return bank, rows, dict(receipts)


def select_bank(candidates, rows, historical, size):
    """Greedy observed coverage, equal weight per readout; missing cells are unknown.
    Pin AI14 strings as historical controls, then one strongest candidate per readout.
    """
    base=address([],0); chosen=[base]; provenance={base:'unaugmented'}
    bank=dict(candidates)
    for name,v in sorted(historical.items()):
        e=entry(v['ids'],0);bank[e['address']]=e
        if e['address'] not in chosen and len(chosen)<size+1:
            chosen.append(e['address']);provenance[e['address']]='AI14:'+name
    by=collections.defaultdict(list);baseline={};counts=collections.Counter()
    for (h,q,a),v in rows.items():
        u=utility(v['score'],h)
        if a==base:baseline[h,q]=u;counts[h]+=1
        else:by[a].append((h,q,u))
    best=dict(baseline)
    def add(a,why):
        chosen.append(a);provenance[a]=why
        for h,q,u in by[a]:
            if (h,q) in best:best[h,q]=max(best[h,q],u)
    for a in chosen[1:]:
        for h,q,u in by[a]:
            if (h,q) in best:best[h,q]=max(best[h,q],u)
    def gain(a,head=None):
        return sum(max(0.,u-best[h,q])/counts[h] for h,q,u in by[a] if (h,q) in best and (head is None or head==h))
    for h in ('wide','semantic','vocabulary','dual_direct','dual_complex'):
        if len(chosen)>=size+1:break
        pool=sorted(set(bank)-set(chosen));a=max(pool,key=lambda x:(gain(x,h),x),default=None)
        if a is not None and gain(a,h)>0:add(a,'survey_marginal:'+h)
    while len(chosen)<size+1:
        pool=sorted(set(bank)-set(chosen));a=max(pool,key=lambda x:(gain(x),len(by[x]),x),default=None)
        if a is None:break
        add(a,'survey_marginal:all' if gain(a)>0 else 'survey_coverage_control')
    A.need(len(chosen)==size+1,'INSUFFICIENT_DISTINCT_ADDRESSES')
    return [dict(bank[a],index=i,selection=provenance[a]) for i,a in enumerate(chosen)]


def historical_exclusions(source, report):
    paths=set((A.ROOT/'runtime/reports/gamer-v1').rglob('certified_pairs.jsonl'))
    run=report.get('head_identities',{}).get('wide',{}).get('run')
    if run:paths.add(Path(run)/'certified_pairs.jsonl')
    excluded=set()
    import json
    for p in sorted(paths):
        with p.open(encoding='utf-8-sig') as f:
            for line in f:
                if line.strip():excluded.add(A.textsha(json.loads(line)['prompt_08']))
    return excluded


def receipts():
    return {'ai16':A.ai14.file_sha(__file__), 'ai15':A.source_receipts()}


def verify_plan_receipts(plan):
    old=plan['receipts']; now=receipts()
    A.need(old == now or (set(old)==set(now) and old['ai16']==V1_RUNNER_SHA256 and old['ai15']==now['ai15']), 'AI16_RESUME_PLAN_DRIFT')
    return {'engine':ENGINE,'sealed_runner_sha256':old['ai16'],'current_runner_sha256':now['ai16']}


def prepare(a,d):
    source=a.source.resolve();report,old,donors=source_inputs(source)
    bank,rows,observed=harvest(source,report,old,donors)
    selected=select_bank(bank,rows,report.get('ai14_verified',{}),a.bank_size)
    excluded=historical_exclusions(source,report)|{c['prompt_sha256'] for split in ('survey','confirmation') for c in old[split]}
    # AI15's observed confirmation deck is NEVER reused as the new test deck.
    fresh=A.make_deck(A.seed(a.seed,'AI16-unseen'),excluded)
    A.need(not excluded & {c['prompt_sha256'] for c in fresh}, 'AI16_HOLDOUT_OVERLAP')
    selected_addrs={x['address'] for x in selected}
    cache=[dict(head=h,case=q,address=addr,**v) for (h,q,addr),v in sorted(rows.items()) if addr in selected_addrs]
    plan={'schema':SCHEMA,'seed':a.seed,'source':str(source),'source_plan':report['plan_sha256'],'source_inventory':donors['digest'],'source_report_sha256':A.ai14.file_sha(source/'report.json'),'source_identities':report['head_identities'],'source_observations':observed,'candidate_addresses':len(bank),'bank':selected,'survey':old['survey'],'confirmation':fresh,'excluded_prompt_count':len(excluded),'legacy_sha256':A.digest(cache),'receipts':receipts()}
    A.write(d/'legacy.json',cache); A.write(d/'plan.json',plan)
    return plan,cache


def checked_cache(path,key,compute):
    if path.exists():
        x=A.read(path);A.need(x['key']==key and x['sha256']==A.digest(x['value']), 'AI16_CACHE_DRIFT:'+str(path));return x['value'],True
    v=compute();A.write(path,{'key':key,'value':v,'sha256':A.digest(v)});return v,False


def feature(vocab,prompt):
    # No question ID, class, oracle, native label, or chosen string in this call.
    ids,_=N.chat_bounds(vocab.tok,prompt);torch=vocab.torch
    x=torch.tensor([ids],device=vocab.a.device);model=vocab.model
    A.need(len(ids)<=int(model.config.max_position_embeddings),'AI16_FEATURE_CONTEXT_LIMIT')
    decoder=model.get_decoder() if hasattr(model,'get_decoder') else model.model
    with torch.inference_mode():
        h=decoder(input_ids=x,attention_mask=torch.ones_like(x),use_cache=False,return_dict=True).last_hidden_state[0,-1,:].float().cpu().numpy()
    A.need(h.ndim==1 and np.isfinite(h).all(),'AI16_INVALID_FEATURE');return h.tolist()


def make_features(a,d,plan,vocab):
    ident={'model':vocab.identity,'boundary':'empty-thinking final decoder token; original prompt only'}
    out={}
    for split in ('survey','confirmation'):
        for i,c in enumerate(plan[split]):
            key={'identity':ident,'prompt_sha256':c['prompt_sha256']}
            v,old=checked_cache(d/'features'/split/(c['prompt_sha256']+'.json'),key,lambda:feature(vocab,c['prompt']))
            out[split,c['id']]=v
            if not old and (i%20==0 or i+1==len(plan[split])):log('FEATURE',split,i+1,len(plan[split]))
    return out,ident


def restore_features(d,plan,identity):
    ident={'model':identity,'boundary':'empty-thinking final decoder token; original prompt only'}
    out={}
    for split in ('survey','confirmation'):
        for c in plan[split]:
            path=d/'features'/split/(c['prompt_sha256']+'.json')
            if not path.is_file():return None
            v,_=checked_cache(path,{'identity':ident,'prompt_sha256':c['prompt_sha256']},lambda:None)
            A.need(np.asarray(v).ndim==1 and np.isfinite(v).all(),'AI16_INVALID_FEATURE')
            out[split,c['id']]=v
    log('FEATURE_RESTORE',len(out))
    return out,ident


class VocabularyExecution:
    """Keep the original cache namespace; explicitly record the real backend.
    Cross-device execution is admitted only after raw-output witness parity.
    This is a mixed-backend continuation, not a bitwise equivalence proof.
    """
    def __init__(self,adapter,identity):
        self.adapter=adapter;self.identity=identity;self.execution_identity=adapter.identity
        self.execution_threads=getattr(getattr(adapter,'a',None),'threads',None)
        self.heads=adapter.heads;self.tok=adapter.tok
        A.need({k:v for k,v in identity.items() if k!='device'}=={k:v for k,v in adapter.identity.items() if k!='device'},'AI16_VOCAB_BACKEND_LINEAGE_DRIFT')
    def eligible(self,c):return self.adapter.eligible(c)
    def predict(self,c,body,side):return self.adapter.predict(c,body,side)


def admit_vocab_backend(d,plan,adapter,identity):
    wrapped=VocabularyExecution(adapter,identity)
    if adapter.identity==identity:return wrapped
    # Deterministically sample only already completed LIVE survey cells. Never
    # use holdout results or overwrite an existing observation during admission.
    witnesses=[]
    for c in plan['survey']:
        if not wrapped.eligible(c):continue
        for e in plan['bank']:
            path=d/'matrix/vocabulary/survey'/(c['prompt_sha256']+'-'+str(e['index'])+'.json')
            if not path.exists():continue
            key={'plan':plan_sha(plan),'identity':identity,'split':'survey','prompt_sha256':c['prompt_sha256'],'address':e['address']}
            v,_=checked_cache(path,key,lambda:None)
            if v['source']=='LIVE' and v.get('execution_identity',identity)==identity:
                witnesses.append((c,e,v))
    A.need(len(witnesses)>=4,'AI16_BACKEND_PARITY_REQUIRES_4_ORIGINAL_LIVE_SURVEY_CELLS')
    # Spread witnesses over the available range, up to eight; no outcome selection.
    indexes=np.linspace(0,len(witnesses)-1,min(8,len(witnesses)),dtype=int).tolist()
    chosen=[witnesses[i] for i in indexes]
    key={'plan':plan_sha(plan),'from':identity,'to':adapter.identity,'threads':wrapped.execution_threads,'witnesses':[[c['prompt_sha256'],e['address'],A.digest(v)] for c,e,v in chosen]}
    def verify():
        results=[]
        for i,(c,e,v) in enumerate(chosen):
            start=time.perf_counter();pred=wrapped.predict(A.public(c),e['ids'],e['side']);elapsed=time.perf_counter()-start
            same=pred==v['predictions'];log('VOCAB_BACKEND_WITNESS',i+1,len(chosen),'MATCH' if same else 'MISMATCH',round(elapsed,2),'seconds')
            results.append({'prompt_sha256':c['prompt_sha256'],'address':e['address'],'match':same,'seconds':elapsed,'original_seconds':v.get('seconds'),'expected_sha256':A.digest(v['predictions']),'observed_sha256':A.digest(pred)})
            A.need(same,'AI16_BACKEND_RAW_OUTPUT_MISMATCH_USE_ORIGINAL_DEVICE')
        return results
    results,_=checked_cache(d/'backend-admission'/('vocabulary-'+A.digest(key)+'.json'),key,verify)
    old=[r['original_seconds'] for r in results if r['original_seconds'] is not None]
    if len(old)==len(results):
        current=sum(r['seconds'] for r in results); prior=sum(old)
        log('VOCAB_BACKEND_TIMING','original_seconds',round(prior,2),'new_seconds',round(current,2),'speed_ratio',round(prior/max(current,1e-9),2))
    log('VOCAB_BACKEND_ADMITTED',identity['device'],adapter.identity['device'],len(chosen),'raw-output witnesses; mixed backend')
    return wrapped


def fit_probe(x,y):
    """Fit only on training prompts and their measured bank outcomes."""
    x=np.asarray(x,dtype=np.float64);y=np.asarray(y,dtype=np.float64)
    A.need(x.ndim==y.ndim==2 and len(x)==len(y) and len(x)>0 and y.shape[1]>1 and np.isfinite(x).all() and np.isfinite(y).all(),'AI16_PROBE_INPUT_INVALID')
    center=x.mean(axis=0);x=x-center
    x=x/np.maximum(np.linalg.norm(x,axis=1,keepdims=True),1e-12)
    mean=y.mean(axis=0);dual=np.linalg.solve(x@x.T+np.eye(len(x)),y-mean)
    # The ridge readout is stored in primal form: one dot product per address.
    return {'center':center.tolist(),'training_vectors':x.tolist(),'training_utilities':y.tolist(),'global_utility':mean.tolist(),'ridge_weights':(x.T@dual).tolist(),'k':min(5,len(x)),'ridge_lambda':1.0}


def resolve_features(probe,z,seed=0):
    """Reusable prefunk: vectors only, no question labels or gold answers."""
    x=np.asarray(probe['training_vectors']);y=np.asarray(probe['training_utilities']);z=np.asarray(z,dtype=np.float64)
    A.need(z.ndim==2 and z.shape[1]==x.shape[1] and np.isfinite(z).all(),'AI16_RESOLUTION_INPUT_INVALID')
    z=z-np.asarray(probe['center']);z=z/np.maximum(np.linalg.norm(z,axis=1,keepdims=True),1e-12)
    sim=z@x.T;idx=np.argsort(-sim,axis=1,kind='stable')[:,:probe['k']];knn=y[idx].mean(axis=1)
    mean=np.asarray(probe['global_utility']);ridge=mean+z@np.asarray(probe['ridge_weights'])
    rng=random.Random(seed)
    # First address on exact ties is the no-augmentation address.
    picks={'baseline':[0]*len(z),'random':[rng.randrange(y.shape[1]) for _ in z],'global':[int(mean.argmax())]*len(z),'nearest':knn.argmax(axis=1).tolist(),'ridge':ridge.argmax(axis=1).tolist()}
    return picks,{'nearest_scores':knn.tolist(),'ridge_scores':ridge.tolist()}


def fit_addresses(x,y,z,seed):
    probe=fit_probe(x,y);picks,scores=resolve_features(probe,z,seed)
    return picks,{'global_utility':probe['global_utility'],'k':probe['k'],'ridge_lambda':probe['ridge_lambda'],**scores}


def run_matrix(a,d,plan,adapter,legacy,split):
    # Per-head identity and per-cell atomic checkpoints; reuse only exact verified
    # AI15 train inputs (including insertion side). Never reuse confirmation.
    bank=plan['bank'];heads=adapter.heads;cases=[c for c in plan[split] if adapter.eligible(c)];out={h:{} for h in heads};counts=collections.Counter();n=len(cases)*len(bank)
    ph=A.digest(plan)
    for i,c in enumerate(cases):
        for e in bank:
            key={'plan':ph,'identity':adapter.identity,'split':split,'prompt_sha256':c['prompt_sha256'],'address':e['address']}
            def compute():
                cached=[legacy.get((h,c['id'],e['address'])) for h in heads]
                old_ident=plan['source_identities'].get('dual' if heads[0].startswith('dual_') else heads[0])
                if split=='survey' and old_ident==adapter.identity and all(v is not None for v in cached):
                    return {'predictions':{h:v['prediction'] for h,v in zip(heads,cached)},'source':'AI15_SURVEY','receipts':[v['shard_sha256'] for v in cached]}
                start=time.perf_counter()
                if heads[0]=='vocabulary':log('VOCAB_CELL_BEGIN',split,i+1,len(cases),'address',e['index'],getattr(adapter,'execution_identity',adapter.identity).get('device','unknown'))
                p=adapter.predict(A.public(c),e['ids'],e['side']);A.need(set(p)==set(heads),'AI16_NATIVE_SCHEMA')
                result={'predictions':p,'source':'LIVE','seconds':time.perf_counter()-start}
                if hasattr(adapter,'execution_identity'):
                    result['execution_identity']=adapter.execution_identity;result['execution_threads']=adapter.execution_threads
                return result
            v,saved=checked_cache(d/'matrix'/heads[0]/split/(c['prompt_sha256']+'-'+str(e['index'])+'.json'),key,compute)
            counts['resumed' if saved else v['source']]+=1
            if heads[0]=='vocabulary' and not saved and v['source']=='LIVE':log('VOCAB_CELL_SAVED',split,i*len(bank)+e['index']+1,n,'seconds',round(v['seconds'],2))
            for h,p in v['predictions'].items():out[h].setdefault(c['id'],[]).append(A.score(c,p,h))
        if i%8==0 or i+1==len(cases):log('MATRIX',heads[0],split,(i+1)*len(bank),n,dict(counts))
    return cases,out,dict(counts)


def plan_sha(plan):return A.digest(plan)


def measure(cases, scores, choices, head):
    def metrics(indexes,method):
        picked=[scores[cases[i]['id']][choices[method][i]] for i in indexes];base=[scores[cases[i]['id']][0] for i in indexes];n=len(picked)
        wins=sum(p['correct'] and not b['correct'] for p,b in zip(picked,base));losses=sum(b['correct'] and not p['correct'] for p,b in zip(picked,base))
        r={'questions':n,'accuracy':sum(p['correct'] for p in picked)/n,'utility':sum(utility(p,head) for p in picked)/n,'corrections':wins,'regressions':losses,'address_counts':dict(collections.Counter(str(choices[method][i]) for i in indexes))}
        for field in ('normalized_error','within_5pct','rounded_correct','sign_correct','g1_f1','g2_f1'):
            vals=[float(p[field]) for p in picked if p.get(field) is not None];r[field+'_coverage']=len(vals)
            if vals:r[field+'_mean']=sum(vals)/len(vals)
            pairs=[(float(p[field]),float(b[field])) for p,b in zip(picked,base) if p.get(field) is not None and b.get(field) is not None]
            if pairs:r[field+'_paired_delta']=sum(p-b for p,b in pairs)/len(pairs)
        return r
    groups=collections.defaultdict(list)
    for i,c in enumerate(cases):
        groups['ALL'].append(i);groups[c['population']].append(i);groups[c['population']+'|'+c['family']].append(i)
    return {g:{m:metrics(ii,m) for m in METHODS} | {'exact_oracle_ceiling':sum(any(p['correct'] for p in scores[cases[i]['id']]) for i in ii)/len(ii)} for g,ii in groups.items()}


def run_head(a,d,report,plan,adapter,features,feature_ident,legacy):
    name=adapter.heads[0];ident=adapter.identity
    source=plan['source_identities'].get('dual' if name.startswith('dual_') else name)
    if source:
        def lineage(v):return {k:x for k,x in v.items() if k not in ('device','torch')}
        A.need(lineage(source)==lineage(ident),'AI16_AI15_NATIVE_LINEAGE_DRIFT:'+name)
    old=report.setdefault('head_identities',{}).get(name);A.need(old is None or old==ident,'AI16_HEAD_IDENTITY_DRIFT:'+name);report['head_identities'][name]=ident;A.write(d/'report.json',report)
    # Ensure address bank is meaningful on this tokenizer.
    tok=adapter.tok if hasattr(adapter,'tok') else adapter.models[4]
    special=set(tok.all_special_ids);A.need(all(not special.intersection(e['ids']) and all(i<len(tok) for i in e['ids']) for e in plan['bank']),'AI16_BANK_TOKENIZER_DRIFT')
    log('HEAD_BEGIN',name)
    train,rows,train_counts=run_matrix(a,d,plan,adapter,legacy,'survey')
    test=[c for c in plan['confirmation'] if adapter.eligible(c)];A.need(train and test,'AI16_EMPTY_HEAD_POPULATION')
    x=[features['survey',c['id']] for c in train];z=[features['confirmation',c['id']] for c in test];sealed={}
    for h in adapter.heads:
        y=[[utility(v,h) for v in rows[h][c['id']]] for c in train]
        key={'plan':plan_sha(plan),'head_identity':ident,'feature_identity':feature_ident,'train_matrix_sha256':A.digest(y),'train_features_sha256':A.digest(x),'test_features_sha256':A.digest(z),'test_prompts':[c['prompt_sha256'] for c in test],'methods':'fixed cosine k5, ridge lambda1, global, random, null'}
        probe_key={k:v for k,v in key.items() if k not in ('test_features_sha256','test_prompts')}
        probe,_=checked_cache(d/(h+'-prefunk-model.json'),probe_key,lambda:fit_probe(x,y))
        key['probe_sha256']=A.digest(probe)
        def compute():
            picks,details=resolve_features(probe,z,A.seed(plan['seed'],h,'random'));return {'choices':picks,'scores':details,'cases':[c['id'] for c in test]}
        sealed[h],_=checked_cache(d/(h+'-sealed-addresses.json'),key,compute)
        log('ADDRESS_SELECTION_SEALED',h,len(test))
    # Only now evaluate held-out outputs and compare against the offline oracle.
    cases,testrows,test_counts=run_matrix(a,d,plan,adapter,legacy,'confirmation');A.need([c['id'] for c in cases]==[c['id'] for c in test],'AI16_TEST_ORDER_DRIFT')
    for h in adapter.heads:
        scores=testrows[h];picks=dict(sealed[h]['choices']);picks['oracle']=[max(range(len(plan['bank'])),key=lambda i:(utility(scores[c['id']][i],h),-i)) for c in test]
        atlas=measure(test,scores,picks,h);A.write(d/(h+'-holdout-atlas.json'),atlas)
        A.write(d/(h+'-holdout-choices.json'),{'cases':[c['id'] for c in test],'choices':picks})
        report.setdefault('heads',{})[h]={'status':'COMPLETE','train_questions':len(train),'test_questions':len(test),'train_cells':train_counts,'test_cells':test_counts,'holdout':atlas['ALL']};A.write(d/'report.json',report)
        log('HEAD_COMPLETE',h,{m:round(atlas['ALL'][m]['utility'],4) for m in METHODS})


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,default=DEFAULT_SOURCE);p.add_argument('--seed',type=int,default=1602026);p.add_argument('--bank-size',type=int,default=8);p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=2);p.add_argument('--plan-only',action='store_true');p.add_argument('--vocab-device',choices=('cuda','cpu'),help='Optional vocabulary-only backend; original cache identity retained after parity admission');p.add_argument('--vocab-threads',type=int,default=4);p.add_argument('--head',choices=HEADS,action='append');p.add_argument('--gamer-run',type=Path);p.add_argument('--semantic-root',type=Path,default=A.ROOT/'runtime/reports/gamer-v1')
    for k in ('dual-checkpoint','stage1-checkpoint','text-checkpoint','baseline','backbone','activation','format'):p.add_argument('--'+k,type=Path)
    a=p.parse_args(argv);A.need(1<=a.bank_size<=32 and 1<=a.threads<=16 and 1<=a.vocab_threads<=32,'AI16_INVALID_CONFIG');os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
    a.source=a.source.resolve();d=OUTPUT/(a.source.name+'-s'+str(a.seed)+'-b'+str(a.bank_size));d.mkdir(parents=True,exist_ok=True)
    log('REPORT',d/'report.json')
    with A.ai14.exclusive(d/'campaign.lock'):
        rp=d/'report.json';report=A.read(rp) if rp.exists() else {'schema':SCHEMA,'status':'PLANNING','heads':{},'source':str(a.source)}
        try:
            if (d/'plan.json').exists():
                plan=A.read(d/'plan.json');cache=A.read(d/'legacy.json');A.need(plan['schema']==SCHEMA and plan['source']==str(a.source) and A.digest(cache)==plan['legacy_sha256'],'AI16_RESUME_PLAN_DRIFT')
                A.need(report.get('plan_sha256',plan_sha(plan))==plan_sha(plan),'AI16_RESUME_HASH_DRIFT')
            else:plan,cache=prepare(a,d)
            report['engine_migration']=verify_plan_receipts(plan)
            A.need(all(e['address']==address(e['ids'],e['side']) and e['index']==i for i,e in enumerate(plan['bank'])) and plan['bank'][0]['ids']==[] and len({e['address'] for e in plan['bank']})==len(plan['bank']),'AI16_BANK_DRIFT')
            report.update(plan_sha256=plan_sha(plan),status='PLANNED',addresses=len(plan['bank']),candidate_addresses=plan['candidate_addresses'],train_questions=len(plan['survey']),test_questions=len(plan['confirmation']),source_observations=plan['source_observations']);A.write(rp,report)
            log('PLAN',report['train_questions'],report['test_questions'],'addresses',report['addresses'],'legacy_cells',len(cache))
            if a.plan_only:return 0
            legacy={(v['head'],v['case'],v['address']):v for v in cache};requested=tuple(dict.fromkeys(a.head or DEFAULT_HEADS));report['requested_heads']=list(requested)
            def complete(h):return all(report['heads'].get(k,{}).get('status')=='COMPLETE' for k in (('dual_direct','dual_complex') if h=='dual' else (h,)))
            pending=[h for h in requested if not complete(h)]
            if not pending:report['status']='COMPLETE';A.write(rp,report);log('ALREADY_COMPLETE');return 0
            report['status']='RUNNING';A.write(rp,report)
            # Use original AI15 Wide/semantic paths by default, not a newer model.
            if not a.gamer_run and plan['source_identities'].get('wide',{}).get('run'):a.gamer_run=Path(plan['source_identities']['wide']['run'])
            if plan['source_identities'].get('semantic',{}).get('root') and a.semantic_root==A.ROOT/'runtime/reports/gamer-v1':a.semantic_root=Path(plan['source_identities']['semantic']['root'])
            # The feature identity belongs to the sealed experiment, not an optional
            # execution backend for remaining vocabulary generation.
            feature_model=plan['source_identities'].get('vocabulary')
            if feature_model:feature_model=dict(feature_model,device=a.device)
            restored=restore_features(d,plan,feature_model) if feature_model else None
            if restored is not None:features,fi=restored
            else:
                with N.open_vocab(a) as vocab:features,fi=make_features(a,d,plan,vocab)
                del vocab;N.release()
            for h in ('wide','semantic','dual','vocabulary'):
                if h not in pending:continue
                adapter=None
                try:
                    if h=='vocabulary':
                        import copy
                        va=copy.copy(a);va.device=a.vocab_device or a.device
                        if va.device=='cpu':va.threads=a.vocab_threads
                        loader=N.open_vocab(va)
                    else:loader=getattr(N,'open_'+h)(a,plan)
                    with loader as adapter:
                        if h=='vocabulary':
                            original=report.get('head_identities',{}).get(h) or (adapter.identity if va.device==a.device else plan['source_identities'].get(h))
                            A.need(original is not None,'AI16_ORIGINAL_VOCAB_IDENTITY_REQUIRED')
                            A.need(original['device']==a.device,'AI16_USE_ORIGINAL_DEVICE_FOR_CAMPAIGN')
                            runner=admit_vocab_backend(d,plan,adapter,original)
                            report.setdefault('vocabulary_execution_backends',[])
                            receipt={'identity':runner.execution_identity,'engine':ENGINE,'threads':runner.execution_threads,'mixed_backend':runner.execution_identity!=runner.identity}
                            if receipt not in report['vocabulary_execution_backends']:report['vocabulary_execution_backends'].append(receipt)
                            A.write(rp,report)
                            run_head(a,d,report,plan,runner,features,fi,legacy)
                            del runner
                        else:run_head(a,d,report,plan,adapter,features,fi,legacy)
                    # Preserve source-stability checks performed on context exit.
                except Exception as e:
                    for k in (('dual_direct','dual_complex') if h=='dual' else (h,)):
                        report['heads'][k]={'status':'BLOCKED','error':f'{type(e).__name__}: {e}'}
                    A.write(rp,report);log('BLOCKED',h,str(e))
                finally:
                    del adapter;N.release()
            report['status']='COMPLETE' if all(complete(h) for h in requested) else 'PARTIAL_BLOCKED';A.write(rp,report);log(report['status']);return 0 if report['status']=='COMPLETE' else 1
        except KeyboardInterrupt:report['status']='INTERRUPTED';A.write(rp,report);return 130
        except Exception as e:report.update(status='BLOCKED',error=f'{type(e).__name__}: {e}');A.write(rp,report);log('BLOCKED',report['error']);return 1

if __name__=='__main__':raise SystemExit(main())
