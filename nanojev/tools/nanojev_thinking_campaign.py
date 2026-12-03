"""AI14 unified read-only thinking campaign. Run from repository root or nanojev.
M: replay/audit; R: paired randomization; C: atomic accumulation; D: pruning;
E: factorial final-answer numerical-head evaluation (explicit compatible weights).
No optimizer, downloads, or checkpoint writes. Results are screening evidence.
"""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import random
import re
import time
import uuid
from contextlib import contextmanager

if __package__:
    from . import nanojev_thinking_substrate_bakeoff as b
else:
    import nanojev_thinking_substrate_bakeoff as b
s=b.survey
ROOT=Path(__file__).resolve().parents[2]
STAGES=('M','R','C','D','E')
FAMILIES=tuple(b.FAMILIES)
SCHEMA='nanojev.thinking-campaign.v1'
SOURCE_RUN='801a0badacf1400497d2b8efec5b686c'
DEFAULT_SOURCE=ROOT/'runtime/reports/nanojev_thinking_substrate_bakeoff'/SOURCE_RUN/'report.json'
SOURCE_PLAN='e40b5ce5815cf8bbb288204115039c75186130e695236b18ceab115eb025101e'
MARKERS={'open':[151667],'close':[151668]}


def file_sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()


def atomic(path,data):
    path=Path(path);tmp=path.with_suffix(path.suffix+'.tmp')
    with tmp.open('w',encoding='utf-8') as f:
        json.dump(data,f,ensure_ascii=False,allow_nan=False,indent=2);f.flush()
        import os;os.fsync(f.fileno())
    tmp.replace(path)


def seed_for(*args):return int(s.digest(list(args))[:16],16)


def partial_shuffle(body,fraction,seed):
    out=list(body);r=random.Random(seed)
    if fraction==0:return out
    indices=r.sample(range(len(body)),min(len(body),max(2,round(len(body)*fraction))))
    vals=[body[i] for i in indices];r.shuffle(vals)
    for i,v in zip(indices,vals):out[i]=v
    assert Counter(out)==Counter(body)
    return out


def block_shuffle(body,seed,size=8):
    chunks=[body[i:i+size] for i in range(0,len(body),size)]
    random.Random(seed).shuffle(chunks)
    return [t for chunk in chunks for t in chunk]


def load_reference(path):
    r=json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if (r['schema']!=b.SCHEMA or r['status']!='SCREENING_COMPLETE' or r['run_id']!=SOURCE_RUN or
        r['plan_sha256']!=SOURCE_PLAN or s.digest(r['plan'])!=SOURCE_PLAN or
        r['model']!=s.MODEL or r['revision']!=s.REVISION or r['model_commit']!=s.REVISION or
        r['template_sha256']!=b.TEMPLATE_SHA or len(r['rows'])!=147):
        raise ValueError('AI14B_REFERENCE_IDENTITY_MISMATCH')
    inv={}
    for e in r['discovery']:
        body=e['body']['token_ids'];key=e['family']+'/'+e['name']
        if e['status']!='CAPTURED' or s.digest(body)!=e['body']['sha256'] or not body or set(body)&{151643,151644,151645,151667,151668}:raise ValueError('INVALID_REFERENCE_SHARD')
        inv[key]={'ids':body,'termination':e['termination'],'source':key,'family':e['family']}
    if set(inv)!={f+'/'+n for f in FAMILIES for n in ('a','b')}:raise ValueError('MISSING_REFERENCE_SHARD')
    for f in FAMILIES:
        source,mode=r['selected'][f]['lane'].split('_');key=f+'/'+source
        body=b.shuffled(inv[key]['ids'],seed_for(r['plan']['seed'],f,source))
        rows=[x for x in r['rows'] if x['family']==f and x['split']=='holdout' and x['lane']=='shuffled']
        if len(rows)!=4 or any(x['body_sha256']!=s.digest(body) or x['mode']!=mode for x in rows):raise ValueError('REFERENCE_SHUFFLE_DRIFT')
        inv[f+'/reference']={'ids':body,'termination':inv[key]['termination'],'source':key,'family':f,'historical_mode':mode}
    return r,inv


def new_decks(reference,seed,n,exclude=()):
    rng=random.Random(seed);seen={tuple(c['signature']) for c in reference['plan']['cases']}|set(exclude);out={}
    for split in ('R','C','D','final','head'):
        out[split]={}
        for family in FAMILIES:
            cases=[]
            for i in range(n if split not in ('final','head') else max(n,8)):
                while True:
                    c=b.make_case(family,rng);k=tuple(c['signature'])
                    if k not in seen:seen.add(k);break
                c['id']=f'{split}-{family}-{i:03d}';cases.append(c)
            out[split][family]=cases
    return out


def internal_witness(tok,prompt,generated,expected):
    # Explicit equality or final-answer assertion in newly emitted thought only.
    # This is a diagnostic, not an oracle-verified final answer.
    full=prompt+generated;opens=[i for i,x in enumerate(full) if x==151667]
    if len(opens)!=1:return None
    start=max(len(prompt),opens[0]+1)
    ends=[i for i,x in enumerate(full) if x==151668 and i>opens[0]]
    end=ends[0] if ends else len(full)
    if end<=start:return None
    t=tok.decode(full[start:end],skip_special_tokens=False)
    pattern=r'(?:=|(?:answer|result|product)\s+is\s*|(?:answer|result|product)\s*:\s*)\s*'+re.escape(str(expected))+r'(?![\d.,])'
    m=re.search(pattern,t,re.I)
    return {'char_offset':m.start(),'matched':m.group(0)} if m else None


def measure(tok,generate,score,stops,case,body,mode,budget,*,force=False):
    p=b.construct(tok,case['question'],mode,body,mode if body is not None else None)
    start=time.perf_counter();g=generate(p,budget,None)
    elapsed=time.perf_counter()-start
    ap,text,status,info=b.answer_boundary(tok,p,g,stops,budget)
    value,form=b.numerical_answer(text,status)
    strict=status=='INTEGER' and value==case['expected']
    if status=='INTEGER':status='CORRECT' if strict else 'WRONG_INTEGER'
    row={'status':status,'numeric_correct':value==case['expected'],'strict':strict,'value':value,'answer_text':text,
         'prompt':p,'generated':g,'generated_text':tok.decode(g,skip_special_tokens=False),'seconds':elapsed,
         'tokens':len(p)+len(g),'generated_tokens':len(g),'boundary':info,'internal_witness':internal_witness(tok,p,g,case['expected'])}
    if ap is not None:row['answer_scores']=score(ap,[case['expected'],*case['decoys']])
    if force and status=='NO_SINGLE_COMPLETED_BLOCK' and info['opening_offsets'] and not info['closing_offsets'] and len(g)==budget:
        # Explicit experimental termination intervention, never counted as native success.
        fp=p+g+s.ids(tok,'</think>\n\n');fg=generate(fp,32,None)
        _,ft,fs,_=b.answer_boundary(tok,fp,fg,stops,32);fv,_=b.numerical_answer(ft,fs)
        row['forced_close']={'prompt':fp,'generated':fg,'answer':ft,'status':fs,'numeric_correct':fv==case['expected']}
    return row


def metrics(rows):
    return {'n':len(rows),'numeric':sum(x['numeric_correct'] for x in rows),'strict':sum(x['strict'] for x in rows),
            'internal_witness':sum(x.get('internal_witness') is not None for x in rows),
            'forced_close_attempts':sum('forced_close' in x for x in rows),
            'forced_close_correct':sum(x.get('forced_close',{}).get('numeric_correct',False) for x in rows),
            'mean_tokens':sum(x['tokens'] for x in rows)/max(1,len(rows)),
            'statuses':dict(Counter(x['status'] for x in rows))}


def improves(new,old):
    if len(new)!=len(old) or not new:raise ValueError('UNPAIRED_COMPARISON')
    wins=sum(a['numeric_correct'] and not z['numeric_correct'] for a,z in zip(new,old))
    losses=sum(z['numeric_correct'] and not a['numeric_correct'] for a,z in zip(new,old))
    return wins>0 and losses==0


def rank(rows):
    m=metrics(rows);return (m['numeric'],m['strict'],-m['mean_tokens'])


class Campaign:
    def __init__(self,report,tok,generate,score,stops,save):
        self.r=report;self.tok=tok;self.generate=generate;self.score=score;self.stops=stops;self.save=save
        self.inv=report['inventory'];self.decks=report['decks'];self.cfg=report['config'];self.rows=report['trials']
    def put(self,key,ids,**meta):
        if not ids or set(ids)&(set(self.stops)|set(self.tok.all_special_ids)|{151667,151668}):raise ValueError('INVALID_SHARD:'+key)
        value={'ids':list(ids),**meta}
        if key in self.inv and self.inv[key]!=value:raise ValueError('SHARD_DRIFT:'+key)
        self.inv[key]=value;self.save();return key
    def body(self,keys):
        if not keys:return None
        sep=s.ids(self.tok,'\n\n');body=[]
        for k in keys:
            if body:body+=sep
            body+=self.inv[k]['ids']
        if len(body)>self.cfg['max_context_body']:raise ValueError('SUBSTRATE_CONTEXT_LIMIT')
        return body
    def eval(self,stage,family,label,cases,keys=(),mode='open',budget=None,force=False,head=None):
        body=self.body(keys);budget=budget or self.cfg['budget'];out=[]
        for c in cases:
            ident=s.digest([stage,family,label,c['id'],keys,mode,budget,force,head is not None])
            if ident not in self.rows:
                if head is None:row=measure(self.tok,self.generate,self.score,self.stops,c,body,mode,budget,force=force)
                else:
                    # Exact prefix only. No labels/decoys passed to the head.
                    p=b.construct(self.tok,c['question'],mode,body,mode if body is not None else None)
                    raw=head(p);v=raw['direct_number'];finite=v is not None and math.isfinite(v)
                    row={'status':'HEAD_OUTPUT' if finite else 'HEAD_NONFINITE','numeric_correct':bool(finite and round(v)==c['expected']),
                         'strict':False,'tokens':len(p),'generated_tokens':0,'value':v,'head':raw,'prompt':p,
                         'absolute_error':abs(v-c['expected']) if finite else None,'internal_witness':None}
                row.update(stage=stage,family=family,lane=label,case_id=c['id'],expected=c['expected'],shards=list(keys),mode=mode,budget=budget)
                self.rows[ident]=row;self.save()
                print('AI14'+stage,family,label,c['id'],row['status'],'numeric='+str(row['numeric_correct']),flush=True)
            out.append(self.rows[ident])
        return out
    def finish(self,stage,result):
        self.r['stages'][stage]=result;self.save();print('AI14'+stage,result['status'],flush=True)
    def M(self,reference):
        cases=[c for c in reference['plan']['cases'] if c['family']=='multiply'];f='multiply';table={}
        for n in ('a','b'):
            key=f+'/'+n;self.put(key+'/shuffle',b.shuffled(self.inv[key]['ids'],seed_for(reference['plan']['seed'],f,n)),source=key,termination=self.inv[key]['termination'],family=f)
        lanes=[('empty',(), 'empty'),('fresh',(),'fresh'),('a_open',(f+'/a',),'open'),('a_shuffle',(f+'/a/shuffle',),'open'),('b_open',(f+'/b',),'open'),('b_shuffle',(f+'/b/shuffle',),'open'),('historical_closed',(f+'/reference',),'closed')]
        for label,keys,mode in lanes:table[label]=metrics(self.eval('M',f,label,cases,keys,mode,budget=384,force=True))
        historical={x['case_id']:x for x in reference.get('rows',[]) if x['family']=='multiply' and x['split']=='holdout' and x['lane']=='shuffled'}
        replay=[x for x in self.rows.values() if x['stage']=='M' and x['lane']=='historical_closed' and x['case_id'] in historical]
        agreement=[{'case_id':x['case_id'],'exact_prompt':x.get('prompt')==historical[x['case_id']]['prompt']['token_ids'],'exact_generation':x.get('generated')==historical[x['case_id']]['generated']['token_ids']} for x in replay]
        self.finish('M',{'status':'DIAGNOSTIC_COMPLETE','metrics':table,'historical_replay':agreement,'open_shuffle_recovered':any(table[k]['numeric']>0 for k in ('a_shuffle','b_shuffle')),'scope':'reused AI14B cases, not holdouts'})
    def R(self):
        table={};pool={}
        for f in FAMILIES:
            cases=self.decks['R'][f];ref=self.inv[f+'/reference'];key=ref['source'];body=self.inv[key]['ids'];lanes=[('empty',(),'empty'),('fresh',(),'fresh'),('ordered',(key,),'open'),('reference',(f+'/reference',),'open')]
            for pct in (10,25,50,75,100):
                for rep in range(2):
                    name=f'{key}/r{pct}-{rep}';new=partial_shuffle(body,pct/100,seed_for(self.cfg['seed'],name));self.put(name,new,source=key,family=f,termination=self.inv[key]['termination'],fraction=pct,changed=sum(a!=z for a,z in zip(body,new)))
                    lanes.append((name,(name,),'open'))
            name=key+'/block';self.put(name,block_shuffle(body,seed_for(self.cfg['seed'],name)),source=key,family=f,termination=self.inv[key]['termination']);lanes.append(('block',(name,),'open'))
            other=FAMILIES[(FAMILIES.index(f)+1)%len(FAMILIES)];o=self.inv[other+'/reference']['source'];lanes.extend([('other_ordered',(o,),'open'),('other_shuffled',(other+'/reference',),'open')])
            if f=='multiply':lanes.extend([('a_ordered',(f+'/a',),'open'),('a_shuffled',(f+'/a/shuffle',),'open')])
            results={label:self.eval('R',f,label,cases,keys,mode) for label,keys,mode in lanes}
            table[f]={k:metrics(v) for k,v in results.items()}
            ordered=results['ordered'];table[f]['paired_vs_ordered']={k:{'wins':sum(a['numeric_correct'] and not z['numeric_correct'] for a,z in zip(v,ordered)),'losses':sum(z['numeric_correct'] and not a['numeric_correct'] for a,z in zip(v,ordered))} for k,v in results.items()}
            eligible=[(label,keys) for label,keys,mode in lanes if keys and improves(results[label],results['fresh']) and improves(results[label],results['empty'])]
            pool[f]=list(max(eligible,key=lambda x:rank(results[x[0]]))[1]) if eligible else []
        self.finish('R',{'status':'SCREENING_COMPLETE','metrics':table,'pool':pool,'scope':'selection deck, paired open-block conditions; historical closed multiplication in M only'})
    def discover(self,f,i,conditioning):
        key=f+'/natural-'+str(i)+'-'+s.digest(conditioning)[:12]
        if key in self.r['discoveries']:return self.r['discoveries'][key].get('accepted')
        q=b.discovery_prompts(f)['a' if i%2==0 else 'b']+' Finish the reasoning and close the thinking block. No specific test problem or answer.'
        p=b.base_tokens(self.tok,q)[3];body=self.body(conditioning)
        if body:p+=body+s.ids(self.tok,'\n\n')
        g=self.generate(p,self.cfg['discovery_budget'],151668);e={'prompt':p,'generated':g,'text':self.tok.decode(g,skip_special_tokens=False),'conditioning':conditioning,'accepted':None}
        try:
            shard,termination=b.extract_candidate(self.tok,g,self.stops,self.cfg['discovery_budget'])
            if termination!='native_close':raise ValueError('INCOMPLETE_NEW_SHARD')
            self.put(key,shard,source='live_discovery',family=f,termination=termination);e['accepted']=key
        except ValueError as exc:e['rejection']=str(exc)
        self.r['discoveries'][key]=e;self.save();return e['accepted']
    def C(self):
        winners={};summary={}
        # Discover every initial natural shard before evaluating any of them.
        initial={f:[k for i in range(2) if (k:=self.discover(f,i,[]))] for f in FAMILIES}
        for f in FAMILIES:
            cases=self.decks['C'][f];fresh=self.eval('C',f,'fresh',cases,(),'fresh');empty=self.eval('C',f,'empty',cases,(),'empty')
            base=max([fresh,empty],key=rank);accepted=[];history=[];candidates=list(dict.fromkeys(self.r['stages']['R']['pool'][f]+[f+'/reference']+initial[f]+[k for o in FAMILIES if o!=f for k in initial[o]]))
            for round_id in range(self.cfg['rounds']):
                choices=[]
                for k in candidates:
                    if k in accepted:continue
                    try:self.body(accepted+[k])
                    except ValueError:continue
                    keys=accepted+[k];v=self.eval('C',f,'round'+str(round_id)+'/'+k,cases,keys,'open')
                    if improves(v,base):choices.append((k,v))
                if not choices:break
                k,base=max(choices,key=lambda item:rank(item[1]));accepted.append(k);history.append({'added':k,'metrics':metrics(base)})
                # Only new naturally closed model-generated blocks are admitted.
                new=self.discover(f,round_id+2,accepted)
                if new:candidates.append(new)
            winners[f]=accepted;summary[f]={'history':history,'metrics':metrics(base),'status':'COMPOSITE' if len(accepted)>1 else 'SINGLE_SHARD' if accepted else 'NO_GAIN'}
        self.finish('C',{'status':'SCREENING_COMPLETE','winners':winners,'summary':summary,'legacy_prefixes':'historical truncated shards retained atomically; new shards require natural close'})
    def D(self):
        selected={};detail={}
        for f,keys in self.r['stages']['C']['winners'].items():
            cases=self.decks['D'][f];selected[f]=keys[:];detail[f]={}
            if not keys:detail[f]['status']='NO_SUBSTRATE';continue
            incumbent=self.eval('D',f,'incumbent',cases,keys,'open')
            if len(keys)<2:detail[f]['status']='DECOMPOSITION_GATED_NO_COMPOSITE';continue
            trials=[keys[:i]+keys[i+1:] for i in range(len(keys))]+[list(reversed(keys))]
            # Decompose whole shards only after a useful composite exists.
            for k in keys:
                body=self.inv[k]['ids']
                for fraction in (0.5,0.75):
                    sub=k+'/prefix'+str(fraction);self.put(sub,body[:max(1,round(len(body)*fraction))],source=k,family=self.inv[k]['family'],termination='decomposed');trials.append([sub if x==k else x for x in keys])
            choices=[]
            for i,trial in enumerate(trials):
                v=self.eval('D',f,'variant'+str(i),cases,trial,'open')
                # Pareto criterion: no correctness regression; prefer higher accuracy or lower cost.
                if all(not z['numeric_correct'] or a['numeric_correct'] for a,z in zip(v,incumbent)) and rank(v)>rank(incumbent):choices.append((trial,v))
            if choices:selected[f],incumbent=max(choices,key=lambda x:rank(x[1]))
            detail[f]={'status':'OPTIMIZED' if selected[f]!=keys else 'UNCHANGED','metrics':metrics(incumbent)}
        # Final deck is never used to tune or retry. Both baseline comparisons must improve with no losses.
        verified={};final={}
        for f,keys in selected.items():
            if not keys:verified[f]=[];continue
            cases=self.decks['final'][f];v=self.eval('D-final',f,'candidate',cases,keys,'open');fresh=self.eval('D-final',f,'fresh',cases,(),'fresh');empty=self.eval('D-final',f,'empty',cases,(),'empty')
            ok=improves(v,fresh) and improves(v,empty);verified[f]=keys if ok else []
            final[f]={'candidate':metrics(v),'fresh':metrics(fresh),'empty':metrics(empty),'passed':ok}
        self.finish('D',{'status':'FINAL_SCREEN_COMPLETE','selected':selected,'verified':verified,'details':detail,'final':final,'scope':'new same-template questions; not statistical certification'})
    def E(self,head=None):
        verified=self.r['stages']['D']['verified']
        if not any(verified.values()):self.finish('E',{'status':'BLOCKED_NO_VERIFIED_SUBSTRATE'});return
        if head is None:self.finish('E',{'status':'BLOCKED_COMPATIBLE_NUMERICAL_HEAD_REQUIRED'});return
        result={}
        for f,keys in verified.items():
            if not keys:continue
            cases=self.decks['head'][f];arms={name:[] for name in ('baseline','conditioning','numerical','combined')}
            for c in cases:
                for conditioned in (False,True):
                    label='conditioning' if conditioned else 'baseline';hlabel='combined' if conditioned else 'numerical'
                    ident=s.digest(['E',f,c['id'],label,keys if conditioned else []])
                    if ident not in self.rows:
                        body=self.body(keys) if conditioned else None
                        prefix=b.construct(self.tok,c['question'],'open' if conditioned else 'fresh',body,'open' if conditioned else None)
                        g=self.generate(prefix,self.cfg['budget'],151668)
                        full=prefix+g;info=s.boundary(prefix,g,MARKERS)
                        closed=(len(info['opening_offsets'])==len(info['closing_offsets'])==1 and full[-1]==151668)
                        forced=False
                        if not closed and len(g)==self.cfg['budget'] and len(info['opening_offsets'])==1 and not info['closing_offsets']:
                            full=full+s.ids(self.tok,'</think>');closed=True;forced=True
                        row={'stage':'E','family':f,'case_id':c['id'],'lane':label,'expected':c['expected'],'prompt':prefix,'generated_thought':g,'forced_close':forced,'readout_prefix':None}
                        if closed:
                            p=full+s.ids(self.tok,'\n\n');row['readout_prefix']=p
                            emitted=self.generate(p,32,None);_,text,status,_=b.answer_boundary(self.tok,p,emitted,self.stops,32);v,_=b.numerical_answer(text,status)
                            raw=head(p);hv=raw['direct_number'];finite=hv is not None and math.isfinite(hv)
                            row['lm']={'status':status,'value':v,'numeric_correct':v==c['expected'],'strict':status=='INTEGER' and v==c['expected'],'tokens':len(p)+len(emitted),'generated':emitted,'answer_text':text}
                            row['head']={'status':'HEAD_OUTPUT' if finite else 'HEAD_NONFINITE','value':hv,'numeric_correct':bool(finite and round(hv)==c['expected']),'strict':False,'tokens':len(p),'raw':raw,'absolute_error':abs(hv-c['expected']) if finite else None}
                        else:
                            row['lm']=row['head']={'status':'NO_ADMISSIBLE_THOUGHT_BOUNDARY','value':None,'numeric_correct':False,'strict':False,'tokens':len(full)}
                        self.rows[ident]=row;self.save()
                        print('AI14E',f,c['id'],label,'lm',row['lm']['numeric_correct'],'head',row['head']['numeric_correct'],flush=True)
                    row=self.rows[ident];arms[label].append(row['lm']);arms[hlabel].append(row['head'])
            result[f]={k:metrics(v) for k,v in arms.items()}
            for k in ('numerical','combined'):
                errors=[x['absolute_error'] for x in arms[k] if x.get('absolute_error') is not None]
                result[f][k]['mean_absolute_error']=sum(errors)/len(errors) if errors else None
            result[f]['forced_boundaries']=sum(x.get('forced_close',False) for x in self.rows.values() if x.get('stage')=='E' and x.get('family')==f)
        self.finish('E',{'status':'HEAD_TRANSFER_SCREEN_COMPLETE','metrics':result,'scope':'paired fresh vs conditioned thought, shared exact answer-boundary prefix for vocabulary and numerical readouts; forced closures separately recorded; nearest integer direct readout, continuous error also reported'})


def load_head(args,torch,model,tok):
    """Only an explicitly identified final-answer head on this exact frozen backbone.
    Native NanoJev dual numerical projection architecture; no addition-transition
    checkpoint is silently repurposed as a final-answer readout.
    """
    if not args.head_checkpoint or not args.head_manifest:raise ValueError('HEAD_CHECKPOINT_AND_MANIFEST_REQUIRED')
    from importlib import import_module
    path=Path(args.head_checkpoint).resolve();manifest=json.loads(Path(args.head_manifest).read_text(encoding='utf-8-sig'))
    required={'schema':'nanojev.thinking-campaign.final-answer-head.v1','model':s.MODEL,'revision':s.REVISION,'template_sha256':b.TEMPLATE_SHA,'backbone':'frozen_unadapted','input_site':'last_decoder_hidden_at_answer_boundary','target':'root_integer','architecture':'nanojev.numeric-complex-contract.v1','checkpoint_sha256':file_sha(path)}
    if any(manifest.get(k)!=v for k,v in required.items()):raise ValueError('INCOMPATIBLE_FINAL_ANSWER_HEAD_MANIFEST')
    scale=float(manifest['scale'])
    if not math.isfinite(scale) or scale<=0:raise ValueError('INVALID_HEAD_SCALE')
    module=import_module((__package__+'.' if __package__ else '')+'nanojev_numeric_complex_contract')
    if module.SCHEMA!=required['architecture']:raise ValueError('HEAD_ARCHITECTURE_DRIFT')
    state=torch.load(path,weights_only=True,map_location='cpu')
    if not isinstance(state,dict) or 'numeric' not in state:raise ValueError('MISSING_NUMERICAL_STATE')
    if state.get('schema')=='nanojev.qwen.numeric-dual-cutover.v2' or 'lora' in state:raise ValueError('ADAPTED_OR_TRANSITION_HEAD_NOT_ADMITTED')
    head=module._numeric_head(int(model.config.hidden_size),args.device)
    head.load_state_dict(state['numeric'],strict=True);head.eval();head.requires_grad_(False)
    if any(not torch.isfinite(x).all() for x in head.state_dict().values()):raise ValueError('NONFINITE_HEAD_WEIGHT')
    def predict(prefix):
        x=torch.tensor([prefix],dtype=torch.long,device=args.device)
        with torch.inference_mode():
            decoder=model.get_decoder() if hasattr(model,'get_decoder') else model.model
            h=decoder(input_ids=x,attention_mask=torch.ones_like(x),use_cache=False,return_dict=True).last_hidden_state[:,-1,:]
            output=head(h,scale)
        values={k:float(output[k].reshape(-1)[0].item()) for k in ('direct_number','complex_number','direct_rho','complex_rho')}
        return {k:v if math.isfinite(v) else None for k,v in values.items()}
    return predict,required|{'scale':scale,'manifest_sha256':file_sha(args.head_manifest),'implementation_sha256':file_sha(module.__file__)}


@contextmanager
def exclusive(path):
    # OS-released advisory lock: an interrupted process does not leave a stale lock.
    with Path(path).open('a+b') as f:
        f.seek(0);f.write(b'0');f.flush();f.seek(0)
        if __import__('os').name=='nt':
            import msvcrt;msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            try:yield
            finally:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
        else:
            import fcntl;fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            try:yield
            finally:fcntl.flock(f,fcntl.LOCK_UN)


def fork_report(old,reference,initial,stage):
    import copy
    cutoff=STAGES.index(stage);keep=set(STAGES[:cutoff]);r=copy.deepcopy(old)
    if not keep.issubset(old['stages']) or any(old['stages'][k]['status'].startswith('BLOCKED') for k in keep):raise ValueError('RERUN_UPSTREAM_INCOMPLETE')
    r['stages']={k:v for k,v in r['stages'].items() if k in keep}
    r['trials']={k:v for k,v in r['trials'].items() if v['stage'].split('-')[0] in keep}
    allowed=set(initial)
    for k in r['inventory']:
        if 'M' in keep and k.endswith('/shuffle'):allowed.add(k)
        if 'R' in keep and (re.search(r'/r\d+-\d+$',k) or k.endswith('/block')):allowed.add(k)
        if 'C' in keep and '/natural-' in k and '/prefix' not in k:allowed.add(k)
        if 'D' in keep and '/prefix' in k:allowed.add(k)
    r['inventory']={k:v for k,v in r['inventory'].items() if k in allowed}
    if 'C' not in keep:r['discoveries']={}
    previous={tuple(c['signature']) for d in old['decks'].values() for cases in d.values() for c in cases}|{tuple(x) for x in old.get('excluded_prior_signatures',[])}
    decks=new_decks(reference,old['config']['seed'],old['config']['cases_per_family'],previous)
    for split in old['decks']:
        if ('D' if split=='final' else 'E' if split=='head' else split) in keep:decks[split]=old['decks'][split]
    r['decks']=decks;r['excluded_prior_signatures']=[list(x) for x in sorted(previous)]
    r['status']='PLANNED';r.pop('head_identity',None);r.pop('error',None)
    return r


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source-report',type=Path,default=DEFAULT_SOURCE)
    p.add_argument('--resume',type=Path,help='campaign report.json or campaign directory')
    p.add_argument('--device',choices=('cpu','cuda'),default='cpu');p.add_argument('--threads',type=int,default=2)
    p.add_argument('--seed',type=int,default=20261203);p.add_argument('--cases-per-family',type=int,default=4)
    p.add_argument('--budget',type=int,default=384);p.add_argument('--discovery-budget',type=int,default=768)
    p.add_argument('--rounds',type=int,default=3);p.add_argument('--max-context-body',type=int,default=2048)
    p.add_argument('--through',choices=STAGES);p.add_argument('--rerun-stage',choices=STAGES,help='fork a prior campaign, keep upstream stages, use fresh downstream decks');p.add_argument('--plan-only',action='store_true')
    p.add_argument('--head-checkpoint',type=Path);p.add_argument('--head-manifest',type=Path)
    a=p.parse_args(argv)
    if a.rerun_stage and not a.resume:p.error('--rerun-stage requires --resume')
    a.through=a.through or a.rerun_stage or 'E'
    if a.rerun_stage and STAGES.index(a.through)<STAGES.index(a.rerun_stage):p.error('--through precedes rerun stage')
    if not(2<=a.cases_per_family<=30 and 64<=a.budget<=2048 and 64<=a.discovery_budget<=2048 and 1<=a.rounds<=8 and 128<=a.max_context_body<=8192 and 1<=a.threads<=32):p.error('invalid campaign limits')
    if bool(a.head_checkpoint)!=bool(a.head_manifest):p.error('both head checkpoint and manifest required')
    reference,inventory=load_reference(a.source_report)
    config={'seed':a.seed,'cases_per_family':a.cases_per_family,'budget':a.budget,'discovery_budget':a.discovery_budget,'rounds':a.rounds,'max_context_body':a.max_context_body,'device':a.device,'threads':a.threads}
    identity={'source_report_sha256':file_sha(a.source_report),'source_run':SOURCE_RUN,'model':s.MODEL,'revision':s.REVISION,'template_sha256':b.TEMPLATE_SHA,'dtype':'float32','code_sha256':{Path(x).name:file_sha(x) for x in (__file__,b.__file__,s.__file__)}}
    if a.resume:
        report_path=a.resume.resolve();report_path=report_path/'report.json' if report_path.is_dir() else report_path
        # Refuse writes anywhere outside this runner's own reports.
        parent=(ROOT/'runtime/reports/nanojev_thinking_campaign').resolve()
        if report_path.name!='report.json' or report_path.parent.parent!=parent:raise ValueError('RESUME_PATH_OUTSIDE_CAMPAIGN_REPORTS')
    else:
        out=ROOT/'runtime/reports/nanojev_thinking_campaign'/uuid.uuid4().hex;out.mkdir(parents=True,exist_ok=False);report_path=out/'report.json'
    forked=None
    if a.rerun_stage:
        old=json.loads(report_path.read_text(encoding='utf-8'))
        if old['schema']!=SCHEMA or old['identity']!=identity or old['config']!=config:raise ValueError('FORK_IDENTITY_OR_CONFIG_DRIFT')
        forked=fork_report(old,reference,inventory,a.rerun_stage);forked['forked_from']=str(report_path);forked['rerun_stage']=a.rerun_stage
        out=ROOT/'runtime/reports/nanojev_thinking_campaign'/uuid.uuid4().hex;out.mkdir(parents=True,exist_ok=False);report_path=out/'report.json'
    with exclusive(report_path.parent/'campaign.lock'):
        if forked is not None:r=forked
        elif a.resume:
            r=json.loads(report_path.read_text(encoding='utf-8'))
            if r['schema']!=SCHEMA or r['identity']!=identity or r['config']!=config:raise ValueError('RESUME_IDENTITY_OR_CONFIG_DRIFT')
        else:
            r={'schema':SCHEMA,'identity':identity,'config':config,'status':'PLANNED','inventory':inventory,'decks':new_decks(reference,a.seed,a.cases_per_family),'stages':{},'trials':{},'discoveries':{},'limitations':['AI14B prefixes were truncated; historical atomic units, not completed thoughts.','Same-template screening only; final and head decks disjoint from every selection deck and AI14B.','Strict no-loss paired promotion relative to baselines is a screening criterion, not significance.','Native numeric head requires independently established root-answer compatibility; no checkpoint selection guessed.','Internal equality witness is not final-answer correctness.','No active training or checkpoint writes.']}
        def save():atomic(report_path,r)
        save();print('AI14 PLAN',report_path,flush=True)
        if a.plan_only:return 0
        try:
            import torch,transformers
            from transformers import AutoTokenizer,AutoModelForCausalLM
            torch.set_num_threads(a.threads);opts={'local_files_only':True,'trust_remote_code':False,'revision':s.REVISION}
            tok=AutoTokenizer.from_pretrained(s.MODEL,**opts)
            if s.digest(tok.chat_template)!=b.TEMPLATE_SHA or {k:s.ids(tok,'<think>' if k=='open' else '</think>') for k in MARKERS}!=MARKERS:raise ValueError('TOKENIZER_DRIFT')
            model=AutoModelForCausalLM.from_pretrained(s.MODEL,dtype=torch.float32,**opts).to(a.device).eval();model.requires_grad_(False)
            if getattr(model.config,'_commit_hash',None)!=s.REVISION:raise ValueError('MODEL_REVISION_DRIFT')
            env={'torch':torch.__version__,'transformers':transformers.__version__,'cuda':torch.version.cuda}
            if 'environment' in r and r['environment']!=env:raise ValueError('RESUME_ENVIRONMENT_DRIFT')
            r['environment']=env;save();generate,score,stops=b.hf_callbacks(torch,model,tok,a.device)
            c=Campaign(r,tok,generate,score,stops,save)
            for stage in STAGES[:STAGES.index(a.through)+1]:
                old=r['stages'].get(stage)
                if old and not old['status'].startswith('BLOCKED'):continue
                if stage=='M':c.M(reference)
                elif stage=='E':
                    head=None
                    if a.head_checkpoint and any(r['stages']['D']['verified'].values()):
                        head,manifest=load_head(a,torch,model,tok)
                        if 'head_identity' in r and r['head_identity']!=manifest:raise ValueError('HEAD_RESUME_DRIFT')
                        r['head_identity']=manifest;save()
                    c.E(head)
                else:getattr(c,stage)()
            r['status']='COMPLETE' if a.through=='E' and not r['stages']['E']['status'].startswith('BLOCKED') else ('BLOCKED' if a.through=='E' else 'STAGE_COMPLETE')
            r.pop('error',None);save()
        except BaseException as exc:
            r['status']='INTERRUPTED' if isinstance(exc,KeyboardInterrupt) else 'BLOCKED';r['error']=f'{type(exc).__name__}: {exc}';save();print('AI14',r['error'],flush=True)
            if isinstance(exc,KeyboardInterrupt):return 130
            if not isinstance(exc,Exception):raise
        finally:print('AI14',r['status'],'report='+str(report_path),flush=True)
        return 0 if r['status'] in ('COMPLETE','STAGE_COMPLETE') else 1

if __name__=='__main__':raise SystemExit(main())
