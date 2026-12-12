"""Native bindings for AI18. Frozen historical adapters only; explicit unbound coverage."""
from __future__ import annotations
import collections, contextlib, gc, itertools, math, os, random, statistics, sys, traceback, threading, time
from pathlib import Path
from types import SimpleNamespace
from tools import nanojev_ai18 as Q

class Source:
    def __init__(self):
        from tools import nanojev_ai15 as A
        self.A=A;self.registry=A.registry.source_registry();A.registry._verify_counts(self.registry)
    def verify_bayes(self,c):
        p=c['operands'];text=self.A.pairs.render_original_scalar('bayes_posterior',p);y=self.A.pairs.src.scalar_oracle('bayes_posterior',p)
        Q.need(abs(float(y)-Q.number(c['expected']))<1e-10,'BAYES_ORACLE_DRIFT');c.update(prompt=text,prompt_sha256=Q.ph(text))
    def extend(self,deck,seen,split,s,n,ng,coverage):
        A=self.A
        for f in A.SEMANTIC:
            got=i=0
            # Counterfactual cases must remain whole independent groups.
            width=2 if f=='counterfactual_consistency' else 1
            while got<n and i<n*12:
                h=i%2;rr=[A.semantic_case(f,h,i*width+j,s) for j in range(width)];i+=1
                if len({Q.ph(v['prompt']) for v in rr})!=width or any(Q.ph(v['prompt']) in seen for v in rr):continue
                group=Q.digest([s,f,i]);
                for v in rr:
                    v=dict(v,prompt_sha256=Q.ph(v['prompt']),group=group);Q.add_unique(deck,seen,v,split)
                got+=1
            coverage.append(dict(split=split,family=f,requested=n,independentGroups=got,status='COMPLETE' if got==n else 'EXHAUSTED'))
        for f,(_,_,scope) in sorted(self.registry.items()):
            if f=='bayes_posterior':continue
            if scope=='catalog_only':
                coverage.append(dict(split=split,family=f,status='NO_EXECUTABLE_ORACLE'));continue
            goal=n if f in Q.MAJOR_GAME else ng;got=i=0;errors=collections.Counter();anchors=[]
            while got<goal and i<max(goal*10,128):
                try:
                    if i<max(64,goal*3) or not anchors:
                        row=A.pairs.generate_case(f,i,s)
                        if len(anchors)<32:anchors.append(row)
                    else:row=A.game_sampling.expanded(anchors[i%len(anchors)],2+Q.seeded(s,f,i)%101)
                    if Q.ph(row['prompt_08']) in seen: i+=1;continue
                    A.game_sampling.certify(row);Q.need(row['oracle_verified'] and row['table_verified'],'UNCERTIFIED_GAME_CASE')
                    c=Q.case('game',f,row['prompt_08'],row['answer'],'scalar',source=row,game_scope=scope)
                    if f=='arms_race':c['kind']='int'
                    got+=Q.add_unique(deck,seen,c,split)
                except Exception as e:errors[type(e).__name__+': '+str(e)[:180]]+=1
                i+=1
            coverage.append(dict(split=split,family=f,requested=goal,independentGroups=got,status='COMPLETE' if got==goal else 'EXHAUSTED',rejections=dict(errors)))
        # Exact historical forecast question contracts, including full composition deck.
        try:
            from tools import nanojev_sc22b_shim_bakeoff as B
            for mode in B.MODES:
                got=i=0
                while got<n and i<n*10:
                    data=B.controlled(Q.seeded(s,'forecast',mode,i));i+=1;p,y,_=B.reference(data,1,mode,{'levels':(0,)*5});c=Q.case('forecast',mode,p,str(y),'probability',forecast_data=data)
                    got+=Q.add_unique(deck,seen,c,split)
                coverage.append(dict(split=split,family='forecast:'+mode,requested=n,independentGroups=got,status='COMPLETE' if got==n else 'EXHAUSTED'))
        except Exception as e:coverage.append(dict(split=split,family='forecast',status='BLOCKED',error=str(e)))

def bank_source(a):
    path=a.ai16_root or Q.ROOT/Q.read(Q.HERE/'tools/sc16d_faculty_policy.json')['source_dir']
    try:
        plan=Q.read(path/'plan.json');report=Q.read(path/'report.json');Q.need(report['plan_sha256']==Q.digest(plan),'AI16_PLAN_HASH');bank=plan['bank'];Q.need(bank[0]['ids']==[],'BANK_NEUTRAL')
        Q.need(all(e['index']==i and e['address']==Q.digest({'ids':e['ids'],'side':e['side'] if e['ids'] else 0}) for i,e in enumerate(bank)),'BANK_ADDRESS_HASH')
        policy=Q.read(Q.HERE/'tools/sc16d_faculty_policy.json')
        # Existing published policy pins the original bank and report. Custom moved path is fine, changed bank is not.
        for name in ('plan.json','report.json'):Q.need(Q.sha(path/name)==policy['files'][name],'PUBLISHED_BANK_DRIFT '+name)
        probes={};blocked={}
        for h in ('wide','semantic','vocabulary','dual_direct','dual_complex'):
            p=path/(h+'-prefunk-model.json')
            try:
                v=Q.read(p);Q.need(v['sha256']==Q.digest(v['value']) and v['key']['plan']==Q.digest(plan),'PROBE_HASH');Q.need(len(v['value']['global_utility'])==len(bank),'PROBE_WIDTH');probes[h]=dict(path=str(p),sha256=Q.sha(p),data=v)
            except Exception as e:blocked[h]=str(e)
        donors=None;donor_block=None
        try:
            # AI15 donor strings are already fitted historical artifacts. Never generate new donors.
            src=Path(plan['source']);r=Q.read(src/'report.json');p=Q.read(src/'plan.json');d=Q.read(src/'donors.json')
            Q.need(r['plan_sha256']==Q.digest(p)==plan['source_plan'] and Q.sha(src/'report.json')==plan['source_report_sha256'],'ORIGINAL_AI15_REPORT_DRIFT')
            Q.need(d['digest']==Q.digest(d['inventory'])==plan['source_inventory'] and d['identity']==r['execution_identity'],'ORIGINAL_AI15_DONOR_DRIFT')
            donors={'inventory':d['inventory'],'seed':p['seed'],'families':{c['population']+'/'+c['family']:c['donor_group'] for c in p['survey']},'ai14':r.get('ai14_verified',{}),'source':str(src),'sha256':Q.sha(src/'donors.json')}
        except Exception as e:donor_block=f'{type(e).__name__}: {e}'
        return dict(status='AVAILABLE',path=str(path),plan=plan,report=report,bank=bank,probes=probes,probeBlockers=blocked,donors=donors,donorBlocker=donor_block)
    except Exception as e:return dict(status='BLOCKED',path=str(path),error=f'{type(e).__name__}: {e}',bank=[{'index':0,'ids':[],'side':0,'address':Q.digest({'ids':[],'side':0})}],probes={})

def old_prompts(a,bank):
    old=set();sources=[];errors=[]
    paths=set(a.semantic_root.rglob('certified_pairs.jsonl')) if a.semantic_root.is_dir() else set()
    for run in a.gamer_run or []:paths.add(run/'certified_pairs.jsonl')
    if bank['status']=='AVAILABLE':
        p=bank['plan'];old.update(c['prompt_sha256'] for c in p['survey']+p['confirmation']);run=p.get('source_identities',{}).get('wide',{}).get('run')
        if run:paths.add(Path(run)/'certified_pairs.jsonl')
        # AI15's separate confirmation was not necessarily in the AI16 plan.
        src=Path(p['source'])/'plan.json'
        if src.is_file():
            x=Q.read(src);old.update(c['prompt_sha256'] for c in x['survey']+x['confirmation']);sources.append({'path':str(src),'sha256':Q.sha(src)})
        else:errors.append('AI15 original deck unavailable: '+str(src))
    for p in sorted(paths):
        try:
            with p.open(encoding='utf-8-sig') as f:
                for line in f:
                    if line.strip():old.add(Q.ph(__import__('json').loads(line)['prompt_08']))
            sources.append({'path':str(p),'sha256':Q.sha(p)})
        except Exception as e:errors.append(str(p)+': '+str(e))
    # Exclude known semantic manifests, rather than silently equating novel names with full novelty.
    if a.semantic_root.is_dir():
        for p in sorted(a.semantic_root.rglob('prompts.json')):
            try:
                x=Q.read(p)
                if isinstance(x,list):old.update(c['prompt_sha256'] for c in x if isinstance(c,dict) and 'prompt_sha256' in c)
            except Exception as e:errors.append(str(p)+': '+str(e))
    return old,sources,errors

def bindings(a,bank):
    runs=set(Path(p).resolve() for p in a.gamer_run or [])
    if not a.gamer_run and a.semantic_root.is_dir():
        for p in a.semantic_root.rglob('wide.pt'):
            if p.parent.name=='to_numerical' and (p.parent/'report.json').is_file():runs.add(p.parent.parent.resolve())
    if not a.gamer_run and bank['status']=='AVAILABLE':
        p=bank['plan']['source_identities'].get('wide',{}).get('run')
        if p:runs.add(Path(p).resolve())
    specs=[dict(id='vocabulary',type='vocabulary',scope='math/game/forecast root answers'),dict(id='semantic',type='semantic',scope='G1 0114/0115 and G2 0116 integrated'),dict(id='dual',type='dual',scope='native next reduction, not root')]
    if not runs:specs.append(dict(id='wide-unavailable',type='wide',path=None,scope='legacy numeric comparator'))
    for p in sorted(runs):specs.append(dict(id='wide-'+Q.digest(str(p))[:12],type='wide',path=str(p),scope='legacy frozen numeric comparator; native LoRA and base ablation'))
    specs.append(dict(id='gs03-specialists',type='gs03',scope='historical frozen base/LoRA ridge and base geometric, strategic forecast contracts'))
    for arm in ('A_bare_readers','B_bare_S','C_bare_SR','D_direct_q','E_new_low_rank_q','H_historical_adapter'):
        specs.append(dict(id='0121-'+arm,type='graph-reader',generation=121,arm=arm,scope='frozen full-graph reader, historical comparator'))
    for arm in ('A_bare','B_fixed_R','C_learned_R','D_SR','E_attention','F_R_attention'):
        specs.append(dict(id='0122-'+arm,type='graph-reader',generation=122,arm=arm,scope='frozen contextual graph reader, historical comparator'))
    for step in a.rewrite_steps:specs.append(dict(id=f'rewrite-{step}',type='rewrite',step=step,scope='frozen full-dimensional recovered backbone, free generation'))
    if a.adapter:
        Q.need(all(any(s['type']==t or s['id']==t for s in specs) for t in a.adapter),'UNKNOWN_ADAPTER')
        specs=[s for s in specs if s['id'] in a.adapter or s['type'] in a.adapter]
    return specs

def loader_plan(deck):
    def row(c):return dict(c,complexity=c.get('complexity',0),donor_group=c['population']+':'+c['family'])
    return {k:[row(c) for c in deck if c['split']==s] for k,s in [('survey','screen'),('confirmation','confirm')]}

class Native:
    def __init__(self,obj,kind):
        self.obj=obj;self.kind=kind;self.identity=obj.identity;self.tok=getattr(obj,'tok',None)
        if kind=='semantic':self.tok=obj.models[4];self.heads=tuple('semantic/'+r+'/'+g for r in obj.I.ROUTES for g in obj.I.G2_POLICIES)
        elif kind=='wide':self.heads=('wide','wide-base-ablation')
        else:self.heads=obj.heads
    def eligible(self,c):return self.obj.eligible(c) or (self.kind=='vocabulary' and c['population']=='forecast')
    def predict(self,c,body,side):
        o=self.obj
        if self.kind=='wide':
            y=o.predict(c,body,side);Q.need(hasattr(o.model,'disable_adapter'),'BASE_ABLATION_UNAVAILABLE')
            with o.model.disable_adapter():z=o.predict(c,body,side)
            return dict(y,**{'wide-base-ablation':z['wide']})
        if self.kind=='semantic':
            # Reuse the frozen native G1/G2 extraction, with the exact same token-coordinate restoration.
            from tools import nanojev_ai15_native as N
            import torch
            I=o.I;comp,readers,nets,model,tok,S,ctrl=o.models;p=I.B.prepare_prompt(tok,c['prompt']);ix=[i for i,v in enumerate(p['eligible']) if bool(v)];ids=p['ids'][0].tolist()
            full,mapping=N.A.augmented(ids,body,side,(ix[0],ix[-1]+1),separator=N.tok_ids(tok,'\n\n'));Q.need(len(full)<=2048,'SEMANTIC_CONTEXT_LIMIT')
            tmp=dict(p,ids=torch.tensor([full],dtype=torch.long),attention=torch.ones((1,len(full)),dtype=torch.long));ori=I.m.capture(model,tmp,None,o.a.device);ref=I.m.capture(model,tmp,S,o.a.device);states={f'original_{k}':v[mapping] for k,v in ori.items()};states.update({f'S_{k}':v[mapping] for k,v in ref.items() if k!=0})
            views,_,errors=I.g1_extract(comp,readers,states,p,o.x[3][1],o.a.device);out={}
            for r in I.ROUTES:
                view=views[r];pred=I.g2_extract(states,p,view,nets,o.x[4],'normal')
                for g in I.G2_POLICIES:out['semantic/'+r+'/'+g]={'objects':view['objects'],'edges':pred['predictions'][g],'decoder_errors':errors}
            return out
        return o.predict(c,body,side)
    def feature(self,p):
        from tools import nanojev_ai16 as A
        return A.feature(self.obj,p)

class GS03:
    def __init__(self,h,lineage):
        from tools import nanojev_sc22b_shim_bakeoff as B
        self.B=B;self.reader=B.Historical(h,lineage,[(m,f) for m in ('base','lora') for f in B.MODES]);self.identity=self.reader.identity;self.heads=('gs03-base-ridge','gs03-lora-ridge','gs03-base-geometric');self.tok=h.tok
    def eligible(self,c):return c['population']=='forecast'
    def eligible_head(self,head,c):return head!='gs03-base-geometric' or c['family']=='component_probability'
    def predict(self,c,body,side):
        Q.need(not body,'GS03_NATIVE_EMPTY_CONDITIONING_ONLY');S=self.B.S;import numpy as np
        mode=c['family'];out={}
        for model in ('base','lora'):
            r=self.reader.capture(model,mode,c['prompt']);Q.need(not r['trainingPromptOverlap'],'GS03_TRAIN_OVERLAP');out[f'gs03-{model}-ridge']=r['raw']
            if model=='base' and mode=='component_probability':
                Q.need(c['prompt'] not in self.reader.training_prompts['base-geometric'],'GEOMETRIC_TRAIN_OVERLAP');out['gs03-base-geometric']=float(S.P1.geometric_frozen(np.asarray(r['activation'])[None,:],self.reader.geo)[0])
        return out

class GraphReader:
    def __init__(self,P,model,tok,net,span_limit,thresholds,identity,device):
        self.P=P;self.model=model;self.tok=tok;self.net=net;self.span_limit=span_limit;self.thresholds=thresholds;self.identity=identity;self.device=device;self.heads=('graph-reader',)
    def eligible(self,c):return c['population']=='semantic'
    def predict(self,c,body,side):
        import torch
        Q.need(not body,'GRAPH_READER_NEUTRAL_ONLY')
        with torch.inference_mode():
            f,g,keys=self.P.feature(self.model,self.net,self.P.token_prepare(self.tok,c['prompt'],self.span_limit),self.device)
            d=self.P.decode(self.net,f,g,keys,*self.thresholds)
        return {'graph-reader':{'objects':d['objects'],'edges':[[u[2],u[:2],v[2],v[:2],r] for u,v,r in d['edges']], 'object_limit_reached':d['object_limit_reached']}}

class Rewrite:
    def __init__(self,d,P,identity):self.d=d;self.P=P;self.identity=identity;self.tok=d.tok;self.heads=('rewrite-vocabulary',)
    def eligible(self,c):return c['population'] in ('math','game','forecast')
    def predict(self,c,body,side):
        import torch
        Q.need(not body,'REWRITE_NATIVE_EMPTY_CONDITIONING_ONLY');d=self.d;seq=self.P.prompt(d.tok,c);x=torch.tensor([seq],device=d.device);pad=d.tok.pad_token_id if d.tok.pad_token_id is not None else d.tok.eos_token_id
        with torch.inference_mode():out=d.model.generate(input_ids=x,attention_mask=torch.ones_like(x),do_sample=False,max_new_tokens=20,pad_token_id=pad)
        return {'rewrite-vocabulary':d.tok.decode(out[0,len(seq):],skip_special_tokens=True).strip()}

@contextlib.contextmanager
def open_adapter(a,spec,deck,bank):
    from tools import nanojev_ai15_native as N
    k=spec['type'];aa=SimpleNamespace(**vars(a));aa.gamer_run=Path(spec['path']) if spec.get('path') else None
    if k in ('vocabulary','semantic','dual','wide'):
        if k=='wide':Q.need(aa.gamer_run is not None,'NO_FINALIZED_WIDE_ARTIFACT')
        ctx=N.open_vocab(aa) if k=='vocabulary' else getattr(N,'open_'+k)(aa,loader_plan(deck))
        with ctx as obj:yield Native(obj,k)
    elif k=='gs03':
        Q.need(bank['status']=='AVAILABLE','ORIGINAL_AI16_IDENTITY_REQUIRED');base=Q.REPORTS/'space-captain-sc08b';lin=a.gs03_lineage or [base/x for x in ('GS03P2-prompt-bakeoff-01','GS03P-prompt-modes-01','GS03A-screen-01','GS03A-recovery-01','GS03-baseline-01')]
        Q.need(all(Path(p).is_dir() for p in lin),'GS03_LINEAGE_UNAVAILABLE '+str(lin));ref=bank['plan']['source_identities']['wide'];aa.gamer_run=Path(ref['run'])
        with N.open_wide(aa,bank['plan']) as h:yield GS03(h,lin)
    elif k=='graph-reader':
        from tools import nanojev_gamer_v1_backbone_preserving_0121 as P
        from tools import nanojev_gamer_v1_contextual_readout_0122 as C
        root=a.semantic_root.resolve();arm=spec['arm'];gen=spec['generation'];out=root/('g1-g2-backbone-preserving-0121' if gen==121 else 'g1-g2-contextual-readout-0122');ident=Q.read(out/'identity.json');ctx=(root,out,ident)
        Q.need(ident['source']==Q.sha(P.__file__ if gen==121 else C.__file__),'GRAPH_SOURCE_DRIFT')
        sel=Q.read(out/'selection.json');folder=out/'arms'/arm;rec=Q.read(folder/'training.json');ck=folder/'selected.safetensors'
        Q.need(sel['identity']==Q.digest(ident) and sel['training'][arm]==Q.sha(folder/'training.json') and rec['checkpoint']==Q.sha(ck),'GRAPH_LINEAGE_DRIFT')
        # The retained-asset register pins the exact originally selected checkpoint.
        import re
        ledger=(Q.HERE/'GAMER_V1_BACKBONE_RESEARCH_RETAINED_ASSETS.md').read_text(encoding='utf-8');m=re.search(rf'\| 0{gen} / `{re.escape(arm)}` \| \d+ \| `([0-9a-f]{{64}})`',ledger)
        Q.need(m is not None and m.group(1)==rec['checkpoint'],'GRAPH_PUBLISHED_CHECKPOINT_DRIFT')
        cfg=ident if gen==121 else ident['config'];aa=SimpleNamespace(**{**cfg,'device':a.device})
        if gen==121:model,tok,net,delta=P.setup_arm(aa,ctx,arm);thresholds=rec['selected']['thresholds']
        else:model,tok,net=C.setup(aa,ctx,arm);delta=None;thresholds=rec['selected']['validation']['thresholds']
        P.restore(net,delta,ck);model.eval().requires_grad_(False);net.eval().requires_grad_(False)
        try:yield GraphReader(P,model,tok,net,cfg['span_limit'],thresholds,{'generation':gen,'arm':arm,'checkpoint_sha256':Q.sha(ck),'training_sha256':Q.sha(folder/'training.json'),'identity_sha256':Q.digest(ident),'device':a.device,'thresholds':thresholds},a.device)
        finally:
            Q.need(all(not p.requires_grad and p.grad is None for n in (model,net) for p in n.parameters()),'GRAPH_TRAINING_DETECTED');del model,net;N.release()
    elif k=='rewrite':
        from tools import nanojev_gamer_v1_wobble_verification_0138 as W
        from tools import nanojev_gamer_v1_geometric_prediction_0144 as G
        step=spec['step'];root=a.semantic_root;s=W.context(SimpleNamespace(root=str(root),output=None,device=a.device,start=90));H=s.H
        if step==100:path,rr=s.blocks[100][:2];path=path/'student.pt'
        elif step in (200,300,400):
            _,parents,_,_=G.context(SimpleNamespace(root=str(root),output=None,device=a.device,command='run'))
            if step!=400:path,rr=parents[step]
            else:
                out=root/'g1-g2-geometric-prediction-0144';report=Q.read(out/'result.json');lock=Q.read(out/'control-lock.json');Q.need(report['status']=='GEOMETRIC_PREDICTION_COMPLETE' and report['reference_restored'],'0144_NOT_COMPLETE');rr=lock['parents']['400'];candidates=[p for p in (out/'control'/'step-400').glob('student.pt') if Q.sha(p)==rr['checkpoint_sha256']];Q.need(len(candidates)==1,'0144_CHECKPOINT_NOT_UNIQUE');path=candidates[0];Q.need(report['assets'][path.relative_to(out).as_posix()]==Q.sha(path),'0144_ASSET_DRIFT')
        else:raise ValueError('UNBOUND_REWRITE_STEP')
        d,m=H.L.setup(s.b,s.c);del m
        try:
            H.replay_checkpoint(s.c,d,path,rr);d.model.eval().requires_grad_(False);yield Rewrite(d,H.P,{'checkpoint':str(path),'checkpoint_sha256':rr['checkpoint_sha256'],'state_sha256':rr['state_sha256'],'parentReceipt':rr,'boundary':'0132 exact free generation, budget 20','device':a.device})
            Q.need(s.c.A.state_hash(d.ps)==rr['state_sha256'],'REWRITE_MUTATED')
        finally:del d;N.release()
    else:raise ValueError(k)

def lineage(x):return {k:v for k,v in x.items() if k not in ('device','torch')}

def address_conditions(adapter,spec,bank):
    result={'neutral':bank['bank'][0]};probes={}
    if spec['type'] not in ('vocabulary','wide','dual','semantic') or bank['status']!='AVAILABLE':return result,probes
    special=set(adapter.tok.all_special_ids);Q.need(all(not special.intersection(e['ids']) and all(type(i)==int and 0<=i<len(adapter.tok) for i in e['ids']) for e in bank['bank']),'BANK_TOKEN_DOMAIN')
    # AI16's published tokenizer is the source of the actual bank token IDs.
    ref=bank['plan']['source_identities'].get('vocabulary',{}).get('tokenizer')
    from tools import nanojev_ai15_native as N
    Q.need(ref==N.tok_signature(adapter.tok),'BANK_TOKENIZER_MISMATCH')
    for e in bank['bank'][1:]:result['bank:'+str(e['index'])]=e
    for head in adapter.heads:
        source_head='semantic' if head=='semantic/0115_selected/new_integrated' else head
        p=bank['probes'].get(source_head)
        if p and lineage(p['data']['key']['head_identity'])==lineage(adapter.identity):probes[head]=p['data']['value']
    return result,probes

def donor_conditions(adapter,spec,bank,c):
    d=bank.get('donors');out={}
    if d is None or spec['type'] not in ('vocabulary','wide','dual','semantic'):return out
    group=d['families'].get(c['population']+'/'+c['family']);historical=d['ai14']
    if group is None:return out
    from tools import nanojev_ai15 as A
    inv={k:v for k,v in d['inventory'].items() if v['split']==('survey' if c['split']=='screen' else 'confirmation')}
    special=set(adapter.tok.all_special_ids)
    def admit(name,body,side):
        Q.need(not special.intersection(body) and all(type(v)==int and 0<=v<len(adapter.tok) for v in body),'DONOR_TOKEN_DOMAIN');out[name]={'ids':body,'side':side,'address':Q.digest({'ids':body,'side':side if body else 0})}
    for rep in range(2):
        for row in range(8):
            try:body,side,_=A.donors_for({'donor_group':group},rep,row,inv,d['seed'])
            except (ValueError,KeyError):continue
            admit(f'AI15-L8-r{rep}-{row}',body,side)
    if historical:
        preferred={'signed_arithmetic':'mixed','arithmetic_operators':'multiply','algebra':'substitute'}.get(c['family']);names=sorted(historical);name=preferred if preferred in historical else names[A.seed(group,'historical')%len(names)]
        admit('AI14-transfer',historical[name]['ids'],0)
    return out

def feature_rows(a,cache,deck,bank,planhash):
    if not bank['probes']:return {},None
    try:
        from tools import nanojev_ai15_native as N
        with N.open_vocab(a) as v:
            ref=bank['plan']['source_identities']['vocabulary'];Q.need(lineage(v.identity)==lineage(ref),'ADDRESS_FEATURE_IDENTITY')
            from tools import nanojev_ai16 as A
            identity=Q.digest(v.identity);out={}
            for i,c in enumerate(deck):
                if c['population']=='forecast':continue
                r=cache.get([planhash,'address-feature',identity,c['id']],lambda c=c:A.feature(v,c['prompt']));out[c['id']]=r['result']
                if i%256==0:Q.log('ADDRESS_FEATURE',i,len(deck))
            return out,None
    except Q.BudgetStop:raise
    except Exception as e:return {},f'{type(e).__name__}: {e}'

def family(c,head):return c['population']+'/'+c['family']+('/next-reduction' if head.startswith('dual_') else '')

@contextlib.contextmanager
def activity(*label):
    """Elapsed-time heartbeat, not a claim that the GPU is progressing."""
    start=time.monotonic();stop=threading.Event()
    Q.log('BEGIN',*label)
    def beat():
        while not stop.wait(10):Q.log('WAITING',*label,'elapsedSeconds',round(time.monotonic()-start,1))
    worker=threading.Thread(target=beat,daemon=True);worker.start()
    try:yield
    finally:
        stop.set();worker.join();Q.log('END',*label,'elapsedSeconds',round(time.monotonic()-start,2))

def pilot_sample(cases,limit):
    """Choose complete groups across populations/families; never split a reversal pair."""
    grouped=collections.defaultdict(list)
    for c in cases:grouped[(c['population'],c['family'],c['group'])].append(c)
    buckets=collections.defaultdict(collections.deque)
    for (pop,fam,_),group in grouped.items():buckets[pop,fam].append(group)
    # Round-robin populations first, then their families; preserve original order within groups.
    pops=collections.defaultdict(collections.deque)
    for key in buckets:pops[key[0]].append(key)
    chosen=[]
    while len(chosen)<limit and any(pops.values()):
        for pop,keys in pops.items():
            if not keys:continue
            key=keys.popleft();groups=buckets[key]
            while groups and len(groups[0])>limit-len(chosen):groups.popleft()
            if groups:chosen.extend(groups.popleft())
            if groups:keys.append(key)
    return chosen

def process(a,spec,deck,bank,cache,planhash,features,split,selected=None):
    by=collections.defaultdict(list);timings=collections.defaultdict(list);method_info={};requested=set();native_identity=None
    with contextlib.ExitStack() as stack:
        with activity(split,spec['id'],'load-and-native-parity'):adapter=stack.enter_context(open_adapter(a,spec,deck,bank))
        native_identity=adapter.identity;pilot=getattr(a,'neutral_pilot',False);conditions,probes=({'neutral':bank['bank'][0]}, {}) if pilot else address_conditions(adapter,spec,bank);identity=Q.digest(native_identity)
        if selected is not None:Q.need(all(r.get('identitySHA256')==identity for r in selected if r['adapter']==spec['id']),'FINALIST_ARTIFACT_DRIFT')
        cases=[c for c in deck if c['split']==split and adapter.eligible(c)];Q.need(cases,'NO_APPLICABLE_CASES');available=len(cases)
        if pilot:
            cases=pilot_sample(cases,getattr(a,'pilot_cases',4));Q.need(cases,'NO_COMPLETE_PILOT_GROUP');Q.log('PILOT_SAMPLE',spec['id'],len(cases),'of',available)
        wanted={(r['family'],r['method']) for r in selected or [] if r['adapter']==spec['id']}
        # Vector-only frozen addressing. Never fit a probe on audit answers.
        picks={}
        if probes and features:
            from tools import nanojev_ai16 as A
            ix=[c for c in cases if c['id'] in features]
            if ix:
                for head,p in probes.items():
                    resolved,_=A.resolve_features(p,[features[c['id']] for c in ix],Q.seeded(a.seed,split,head));picks[head]={c['id']:{m:v[i] for m,v in resolved.items() if m in ('global','nearest','ridge','random')} for i,c in enumerate(ix)}
        for i,c in enumerate(cases):
            routes={}
            for h in adapter.heads:
                if hasattr(adapter,'eligible_head') and not adapter.eligible_head(h,c):continue
                f=family(c,h);cs=dict(conditions)
                if not pilot:cs.update(donor_conditions(adapter,spec,bank,c))
                cs.update({name:bank['bank'][idx] for name,idx in picks.get(h,{}).get(c['id'],{}).items()})
                for name,entry in cs.items():
                    m=spec['id']+'/'+h+'/'+name
                    if selected is not None and (f,m) not in wanted:continue
                    routes.setdefault(entry['address'],{'entry':entry,'arms':[]})['arms'].append((f,m,h,name))
            for address,route in routes.items():
                e=route['entry']
                def predict(c=c,e=e):
                    if pilot:
                        with activity(split,spec['id'],f'{i+1}/{len(cases)}',c['population']+'/'+c['family']):return adapter.predict(Q.public(c),e['ids'],e['side'])
                    return adapter.predict(Q.public(c),e['ids'],e['side'])
                r=cache.get([planhash,spec['id'],identity,c['id'],address],predict)
                for f,m,h,name in route['arms']:
                    key=(f,m);Q.need(h in r['result'],'MISSING_NATIVE_OUTPUT '+h);by[key].append((c,r['result'][h]));timings[key].append(r['seconds']);method_info[key]=(h,name);requested.add(key)
            if pilot or i%64==0:Q.log(split,spec['id'],i+1,len(cases),'newCells',cache.calls,'cacheHits',cache.hits)
        # Screened fixed addresses and neutral are reused for separate actual signed-shim tests.
    metrics=[]
    if selected is not None:Q.need(set(by)==wanted,'FINALIST_COVERAGE_DRIFT')
    for (f,m),rows in sorted(by.items()):
        head,name=method_info[f,m];base=Q.baseline([c for c,p in rows],head) if selected is None else next(r['baseline'] for r in selected if r['method']==m and r['family']==f)
        met=Q.summarize(rows,head,base);expected=sum(family(c,head)==f for c in cases);met['expectedRows']=expected;min_groups=(a.screen if split=='screen' else a.confirm) if rows[0][0]['population']!='game' or rows[0][0]['family'] in Q.MAJOR_GAME else (getattr(a,'game_screen',12) if split=='screen' else getattr(a,'game_confirm',48));met['requiredIndependentGroups']=min_groups;met['passGate']=met['passGate'] and len(rows)==expected and met['independentGroups']>=min_groups;met.update(meanCellSeconds=statistics.mean(timings[f,m]),totalCellSeconds=sum(timings[f,m]));metrics.append(dict(family=f,method=m,head=head,condition=name,adapter=spec['id'],baseline=base,identitySHA256=identity,metrics=met))
    if pilot:
        for m in metrics:m['metrics'].update(passGate=False,pilotOnly=True)
    return dict(status='COMPLETE',identity=native_identity,metrics=metrics,requestedMethods=len(requested),sampledCases=len(cases),availableCases=available)

def release_phase_resources(a,split,adapter_id):
    """Release allocator reservations *after* the model-owning process frame exits.

    Native context managers also clean up, but the yielded adapter still has
    live references at that point. Do not weaken the original GPU admission gate.
    Avoid importing or initializing CUDA for CPU-only or test-double paths.
    """
    gc.collect()
    torch=sys.modules.get('torch')
    if getattr(a,'device',None)!='cuda' or torch is None or not torch.cuda.is_initialized():return
    try:
        def snapshot():
            free,total=torch.cuda.mem_get_info()
            return dict(freeBytes=int(free),totalBytes=int(total),allocatedBytes=int(torch.cuda.memory_allocated()),reservedBytes=int(torch.cuda.memory_reserved()))
        before=snapshot()
        torch.cuda.empty_cache()
        after=snapshot()
        Q.log('GPU_RELEASE',split,adapter_id,'before',Q.canon(before),'after',Q.canon(after))
    except Exception as e:
        # Resource diagnostics must not mask the original exception or receipt.
        Q.log('GPU_RELEASE_DIAGNOSTIC_ERROR',split,adapter_id,f'{type(e).__name__}: {e}')

def run_phase(a,specs,deck,bank,cache,planhash,features,split,selected=None):
    results=[]
    for spec in specs:
        if selected is not None and not any(r['adapter']==spec['id'] for r in selected):continue
        path=a.root/split/(spec['id']+'.json');key=Q.digest([planhash,spec,split,selected])
        if path.exists():
            z=Q.read(path);Q.need(z['key']==key and z['sha256']==Q.digest(z['value']),'PHASE_RECEIPT_DRIFT');results.append(z['value']);continue
        try:
            value=process(a,spec,deck,bank,cache,planhash,features,split,selected)
        except Q.BudgetStop:raise
        except Exception as e:
            value=dict(status='BLOCKED_OR_EXECUTION_ERROR',error=f'{type(e).__name__}: {e}',traceback=traceback.format_exc(),metrics=[]);Q.log('BLOCKED',spec['id'],value['error'])
        finally:release_phase_resources(a,split,spec['id'])
        value.update(adapter=spec['id'],split=split);Q.seal(path,{'key':key,'sha256':Q.digest(value),'value':value});results.append(value)
    return results

def shim_delta(p,level):return p*2**level/(1-p+p*2**level)-p

def shim_metrics(rows,base,condition,level):
    n=good=informative=neutral=neutral_ok=valid=0;err=[]
    for c in rows:
        n+=1;t=Q.number(c['expected']);delta=shim_delta(t,level)
        try:
            b=Q.number(base[c['id']]);v=Q.number(condition[c['id']]);Q.need(math.isfinite(b) and math.isfinite(v) and 0<=b<=1 and 0<=v<=1,'SHIM_RANGE');valid+=1;d=v-b;err.append(abs(d-delta))
        except (ValueError,TypeError,KeyError,ZeroDivisionError):d=None
        if abs(delta)>.002:informative+=1;good+=d is not None and (d>.002 if delta>0 else d<-.002)
        else:neutral+=1;neutral_ok+=d is not None and abs(d)<=.002
    accuracy=good/informative if informative else None;mae=statistics.mean(err) if err else None;mx=max(err) if err else None
    return dict(n=n,valid=valid,informative=informative,correct=good,neutral=neutral,neutralCorrect=neutral_ok,directionAccuracy=accuracy,deltaMAE=mae,maxDeltaError=mx,passGate=bool(n and valid==n and informative and accuracy>=.90 and mae<=.05 and mx<=.10 and neutral_ok==neutral))

def shim_audit(a,specs,deck,bank,cache,planhash,screen,confirm):
    """Run signed conditioning even on failed neutral heads for diagnostic information.
    Do not treat biasability of an incompetent head as a qualified personality.
    L8 composes three independent inference sites, not three strings in one call.
    """
    out=[];famil='game/bayes_posterior';bdeck={s:[c for c in deck if c['split']==s and c['family']=='bayes_posterior'] for s in ('screen','confirm')}
    for spec in specs:
        if spec['type'] not in ('vocabulary','wide') or bank['status']!='AVAILABLE':continue
        path=a.root/'shims'/(spec['id']+'.json')
        if path.exists():
            z=Q.read(path);Q.need(z['plan']==planhash and z['sha256']==Q.digest(z['value']),'SHIM_REPORT_DRIFT');out.append(z['value']);continue
        try:
            with open_adapter(a,spec,deck,bank) as ad:
                conditions,_=address_conditions(ad,spec,bank);identity=Q.digest(ad.identity);rows=bdeck['screen'][:a.shim_screen];test=bdeck['confirm'][:a.shim_confirm];Q.need(len(conditions)>1,'NO_SHIM_BANK')
                def predictions(cases,entries):
                    result={h:{name:{} for name in entries} for h in ad.heads}
                    for c in cases:
                        for name,e in entries.items():
                            r=cache.get([planhash,spec['id'],identity,c['id'],e['address']],lambda c=c,e=e:ad.predict(Q.public(c),e['ids'],e['side']))['result']
                            for h in ad.heads:result[h][name][c['id']]=r[h]
                    return result
                cal=predictions(rows,conditions);report={};frozen={}
                for head in ad.heads:
                    scores={str(l):{k:shim_metrics(rows,cal[head]['neutral'],v,l) for k,v in cal[head].items() if k!='neutral'} for l in (-1,1)}
                    pairs=[(x,y) for x in scores['-1'] for y in scores['1'] if x!=y]
                    Q.need(pairs,'NEED_DISTINCT_SIGNED_ADDRESSES');rank=lambda pair:sum((scores[str(l)][k]['directionAccuracy'] or 0) for l,k in zip((-1,1),pair))-.001*sum((scores[str(l)][k]['deltaMAE'] if scores[str(l)][k]['deltaMAE'] is not None else 1e6) for l,k in zip((-1,1),pair));minus,plus=max(pairs,key=rank);frozen[head]={'-1':minus,'1':plus};report[head]={'calibration':scores,'selected':frozen[head]}
                Q.seal(a.root/'shims'/(spec['id']+'-selection.json'),{'plan':planhash,'identity':identity,'calibrationPrompts':[c['id'] for c in rows],'selected':frozen})
                names={'neutral'}|{x for v in frozen.values() for x in v.values()};held=predictions(test,{k:conditions[k] for k in sorted(names)})
                for head,sel in frozen.items():
                    z=report[head];z['heldout']={l:shim_metrics(test,held[head]['neutral'],held[head][k],int(l)) for l,k in sel.items()};z['neutralMetrics']=Q.summarize([(c,held[head]['neutral'][c['id']]) for c in test],head,.5)
                    counts=collections.Counter();l8=[]
                    for start in range(0,len(test)-2,3):
                        triple=test[start:start+3];neutral=[]
                        for c in triple:
                            try:neutral.append(Q.number(held[head]['neutral'][c['id']]))
                            except Exception:neutral.append(None)
                        for levels in itertools.product((-1,1),repeat=3):
                            exp=sum(shim_delta(Q.number(c['expected']),l) for c,l in zip(triple,levels))/3;values=[]
                            for c,l in zip(triple,levels):
                                try:values.append(Q.number(held[head][sel[str(l)]][c['id']]))
                                except Exception:values.append(None)
                            valid=all(x is not None and math.isfinite(x) and 0<=x<=1 for x in neutral+values);delta=sum(v-b for v,b in zip(values,neutral))/3 if valid else None;ok=valid and (abs(delta)<=.002 if abs(exp)<=.002 else delta>.002 if exp>0 else delta<-.002);counts['rows']+=1;counts['valid']+=valid;counts['correct']+=ok;l8.append(dict(group=[c['id'] for c in triple],levels=levels,expectedDelta=exp,actualDelta=delta,correct=ok))
                    z['L8']={'scope':'three separate native inference sites, equal-weight aggregate; not same-forward token concatenation','counts':dict(counts),'rows':l8};z['qualified']=bool(z['neutralMetrics']['passGate'] and all(v['passGate'] for v in z['heldout'].values()) and counts['rows'] and counts['correct']/counts['rows']>=.90)
                value=dict(adapter=spec['id'],status='COMPLETE',identity=ad.identity,heads=report)
        except Q.BudgetStop:raise
        except Exception as e:value=dict(adapter=spec['id'],status='BLOCKED_OR_EXECUTION_ERROR',error=f'{type(e).__name__}: {e}',traceback=traceback.format_exc())
        Q.seal(path,{'plan':planhash,'sha256':Q.digest(value),'value':value});out.append(value);Q.log('SHIM',spec['id'],value['status'])
    return out

def execute(a):
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1';os.environ['HF_DATASETS_OFFLINE']='1'
    from tools import nanojev_ai18_shims as J
    cfg={k:([str(x) if isinstance(x,Path) else x for x in v] if isinstance(v,list) else str(v) if isinstance(v,Path) else v) for k,v in vars(a).items() if k not in ('run','plan_only','max_new_cells')}
    sources={str(p.relative_to(Q.HERE)):Q.sha(p) for p in sorted((Q.HERE/'tools').glob('nanojev_*.py'))};bank=bank_source(a)
    if (a.root/'plan.json').exists():
        plan=Q.read(a.root/'plan.json');deck=Q.read(a.root/'deck.json');Q.need(plan['config']==cfg and plan['sources']==sources and plan['deckSHA256']==Q.digest(deck),'RESUME_PLAN_DRIFT');Q.need(plan['bankHash']==Q.digest(bank),'BANK_OR_ARTIFACT_DRIFT');specs=plan['bindings']
    else:
        Q.need(not (a.root/'deck.json').exists(),'UNSEALED_DECK_EXISTS');inv=Q.inventory(reports=Q.REPORTS);Q.write(a.root/'inventory.json',inv);old,exclusion,errors=old_prompts(a,bank)
        try:source=Source();source_block=None
        except Exception as e:source=None;source_block=f'{type(e).__name__}: {e}'
        deck,coverage=Q.generate(a,old,source);specs=bindings(a,bank);stored=J.discover(Q.REPORTS/'space-captain') if any(v['type']=='gs03' for v in specs) else [];Q.need(len({c['id'] for c in deck})==len(deck),'DECK_DUPLICATE');plan=dict(schema=Q.SCHEMA,config=cfg,sources=sources,deckSHA256=Q.digest(deck),inventorySHA256=Q.digest(inv),bankHash=Q.digest(bank),bankStatus=bank['status'],bankBlocker=bank.get('error'),donorBlocker=bank.get('donorBlocker'),exclusionSources=exclusion,exclusionErrors=errors,excludedPromptCount=len(old),sourceExtensionBlocker=source_block,coverage=coverage,bindings=specs,storedShimArtifacts=stored,counts=dict(collections.Counter(c['split'] for c in deck)),families=dict(collections.Counter(c['population']+'/'+c['family'] for c in deck)),trainingSteps=0,productionAdmitted=False)
        # Upper bound on cached adapter cells, not transformer passes or tokens.
        plan['screenCellUpperBound']=min(plan['counts']['screen'],a.pilot_cases)*len(specs) if a.neutral_pilot else plan['counts']['screen']*len(specs)*(len(bank['bank'])+17);plan['confirmCellUpperBound']=plan['counts']['confirm']*(a.finalists+1);Q.seal(a.root/'deck.json',deck);Q.seal(a.root/'plan.json',plan)
    Q.log('PLAN',plan['counts'],'adapters',len(specs),'bank',len(bank['bank']),'screen cell upper bound',plan['screenCellUpperBound'],'native deck blocker',plan['sourceExtensionBlocker'])
    if a.plan_only:return
    ph=Q.digest(plan);cache=Q.Cache(a.root/'predictions.sqlite3',a.max_new_cells)
    try:
        screen_deck=[c for c in deck if c['split']=='screen']
        features,feature_block=feature_rows(a,cache,screen_deck,bank,ph) if not a.neutral_pilot and any(v['type'] in ('vocabulary','wide','dual','semantic') for v in specs) else ({},None)
        screen=run_phase(a,specs,deck,bank,cache,ph,features,'screen');metrics=[m for r in screen for m in r['metrics']]
        if a.neutral_pilot:
            pilot_status='NEUTRAL_PILOT_COMPLETE' if all(r['status']=='COMPLETE' for r in screen) else 'NEUTRAL_PILOT_COVERAGE_INCOMPLETE'
            Q.write(a.root/'registry-summary.json',dict(status=pilot_status,productionAdmitted=False,trainingSteps=0,counts=plan['counts'],cacheCells=cache.db.execute('SELECT count(*) FROM cells').fetchone()[0],qualified=[],screenMethods=len(metrics),adapterStatus=[{k:r.get(k) for k in ('adapter','split','status','error','sampledCases','availableCases')} for r in screen],screen=[dict(family=m['family'],method=m['method'],metrics=m['metrics']) for m in metrics],unrun=['conditioning','confirmation','shims']))
            Q.log(pilot_status,'newCells',cache.calls,'cacheHits',cache.hits,'report',a.root/'registry-summary.json');return
        chosen=Q.select_finalists(metrics,a.finalists);Q.seal(a.root/'finalists.json',{'plan':ph,'selected':chosen})
        # Do not extract a single confirmation feature until finalist selection is sealed.
        adaptive=[r for r in chosen if r['condition'] in ('global','nearest','ridge','random')]
        confirmation_deck=[c for c in deck if c['split']=='confirm' and any(family(c,r['head'])==r['family'] for r in adaptive)]
        confirmation_features,confirmation_block=feature_rows(a,cache,confirmation_deck,bank,ph) if confirmation_deck else ({},None)
        feature_block=feature_block or confirmation_block
        confirm=run_phase(a,specs,deck,bank,cache,ph,confirmation_features,'confirm',chosen);shim=shim_audit(a,specs,deck,bank,cache,ph,screen,confirm);stored=J.audit(a,plan['storedShimArtifacts'],deck,bank,cache,ph)
        confirmed=[]
        for r in confirm:
            for m in r['metrics']:
                old=next(x for x in chosen if x['family']==m['family'] and x['method']==m['method']);confirmed.append(dict(m,screenPass=old['screenPass'],qualified=bool(old['screenPass'] and m['metrics']['passGate']),productionAdmitted=False))
        # Historical source inventory is not equivalent to execution coverage. Explicitly preserve missing adapters.
        inv=Q.read(a.root/'inventory.json');Q.need(Q.digest(inv)==plan['inventorySHA256'],'INVENTORY_DRIFT');unbound=['older G1/G2 checkpoints outside the 0114/0115/0116 bridge','historical C0 variants and standalone numeric heads outside native Wide/Dual bridges','GS03/GS04 specialist artifacts outside frozen GS03P2 probability bridge','standalone SC22A artifacts not represented by SC22B/C; stored B/C replay requires original sealed shards','new donor generation (out of scope: frozen audit); historical AI15 L8 requires original donor inventory','full-dimensional recovery algorithms themselves (not inference operators)','joint cross-head and same-forward shim composition','actual gameplay transfer and independent preservation beyond covered faculties']
        report=dict(status='AUDIT_EXECUTED_COVERAGE_INCOMPLETE' if unbound or plan['sourceExtensionBlocker'] or any(r['status']!='COMPLETE' for r in screen+confirm+shim) else 'COMPLETE',planSHA256=ph,trainingSteps=0,productionAdmitted=False,screen=screen,confirmation=confirm,finalists=chosen,capabilityRegistry=confirmed,shimAudit=shim,storedShimAudit=stored,featureBlocker=feature_block,unboundCoverage=unbound,cacheCells=cache.db.execute('SELECT count(*) FROM cells').fetchone()[0],invocationNewCells=cache.calls,invocationCacheHits=cache.hits,notes='Qualification applies only to these measured task populations. Cell counts are not transformer forward counts. Historical claims are not reproduced by inventory.')
        Q.write(a.root/'summary.json',report);Q.write(a.root/'registry-summary.json',dict(status=report['status'],counts=plan['counts'],trainingSteps=0,productionAdmitted=False,cacheCells=report['cacheCells'],qualified=[dict(family=r['family'],method=r['method'],accuracy=r['metrics']['accuracy'],mae=r['metrics']['mae'],n=r['metrics']['n']) for r in confirmed if r['qualified']],confirmedMethods=len(confirmed),screenMethods=len(metrics),adapterStatus=[{k:r.get(k) for k in ('adapter','split','status','error')} for r in screen+confirm+shim],storedShimStatus=[dict(spec=r['spec'],status=r['status'],error=r.get('error')) for r in stored],unboundCoverage=unbound));Q.log(report['status'],'confirmed faculties',sum(r['qualified'] for r in confirmed),'report',a.root/'summary.json')
    except Q.BudgetStop:
        Q.write(a.root/'budget-progress.json',dict(status='PAUSED_CELL_BUDGET',planSHA256=ph,attemptedNewCells=cache.attempts,completedNewCells=cache.calls,cacheHits=cache.hits,productionAdmitted=False))
        Q.log('PAUSED_CELL_BUDGET','attempted',cache.attempts,'completed',cache.calls,'cacheHits',cache.hits,'repeat same command to resume')
    finally:cache.close()
