"""AI15: document-derived, frozen-head, paired Taguchi question-space survey.
Run from Main Computer/nanojev: python -m tools.nanojev_ai15 --plan-only
Then run --resume <report directory> (see NanoJev/AI15 protocol).
"""
from __future__ import annotations
import argparse, collections, csv, hashlib, itertools, json, math, os, random, re, sys, time, uuid
from pathlib import Path
from fractions import Fraction
from types import SimpleNamespace

RESEARCH_ROOT=Path(__file__).resolve().parents[1]
ROOT=RESEARCH_ROOT.parent
# The snapshots deliberately keep research tools and Main Computer tools separate.
# Resolve both repository-local packages without modifying installed files.
import tools
# Research tools take precedence; parent tools supply the game oracles.
research=str(RESEARCH_ROOT/'tools')
parent_tools=str(ROOT/'tools')
if research not in tools.__path__: tools.__path__.insert(0,research)
if parent_tools not in tools.__path__: tools.__path__.append(parent_tools)
if str(ROOT) not in sys.path: sys.path.append(str(ROOT))
from tools import nanojev_qwen_lm_frontier_tasks as frontier
from tools import nanojev_gamer_v1_prompt_db_smoke as registry
from tools import nanojev_gamer_v1_pairs as pairs
from tools import nanojev_thinking_campaign as ai14
from tools import nanojev_ai15_game_sampling as game_sampling

SCHEMA='nanojev.ai15.taguchi-question-survey.v1'
OUTPUT=ROOT/'runtime/reports/nanojev_ai15'
DEFAULT_AI14=ROOT/'runtime/reports/nanojev_thinking_campaign/5166b2adc0824c2b8610fdc3d405a4c5/report.json'
FACTORS=('length','shuffle','distance','placement')
L8=tuple(tuple(v) for v in ((0,0,0,0),(0,0,1,1),(0,1,0,1),(0,1,1,0),(1,0,0,1),(1,0,1,0),(1,1,0,0),(1,1,1,1)))
MATH=('literal_recognition',)+frontier.TASKS
SEMANTIC=('object_reconstruction','relational_binding','graph_reconstruction','counterfactual_consistency')
COUNTS={'math':8,'game':2,'semantic':8,'replicates':2}
DOCS=('NUMERICAL_COMPLETION_AND_MATH_FRONTIER_TRAINING_PLAN.md','GAMER_V1_CATALOG_58_BOUNDED_CROSSWALK.md','GAMER_V1_CURRENT_TRAINING_OPERATIONS_V13.md','GAMER_V1_FOURTH_STATE_TRANSITION_TABLE_V13.md','GAMER_V1_STAGE_CONTRACTS.md','G1_G2_0117_JOINT_SEMANTIC_RECONSTRUCTION.md','G1_G2_0118_SEMANTIC_CONTRAST_DISCRIMINATION.md','G1_G2_0119_SEMANTIC_ADDRESSABILITY.md')

def digest(v): return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def textsha(v):return hashlib.sha256(v.encode()).hexdigest()
def seed(*v):return int(digest(v)[:15],16)
def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,v):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);ai14.atomic(p,v)
def need(x,msg):
    if not x:raise ValueError(msg)
def log(*v):print('AI15',*v,flush=True)

def case(pop,family,complexity,prompt,expected,**meta):
    return dict(population=pop,family=family,complexity=complexity,prompt=prompt,expected=expected,**meta)

def math_case(family,high,index,s):
    rng=random.Random(seed('math',s,family,high,index));level=3 if high else 0
    if family=='literal_recognition':
        n=rng.randint(10**8,10**11) if high else rng.randint(0,99)
        n*=rng.choice((-1,1));state=f'ANSWER: {n}'
        return case('math',family,high,f'Read the integer in this packet: {state}. Return the integer only.',str(n),kind='int',native_state=state,native_expected=n,source='literal numerical completion')
    if family=='signed_arithmetic':
        from tools import nanojev_qwen_problem_answer_stage1 as st
        bound=8192 if high else 64;n=rng.randint(-bound,bound);leaves=[n,-n+rng.randint(-bound//8,bound//8)]
        if high:leaves += [rng.randint(-bound,bound) for _ in range(3)]
        expression=st._expr(leaves);state='PROBLEM: '+expression
        return case('math',family,high,f'Calculate the full value of {expression}. Return the integer only.',str(sum(leaves)),kind='int',native_state=state,native_expected=sum(leaves[:2]),source='stage1 left-deep signed reduction; root and transition labels separated')
    if family=='logic_graphs' and high:
        names=rng.sample(list('ABCDEFGHIJKLMNOPQRSTUVWXYZ'),7);flip=index%2
        edges=list(zip(names[:4],names[1:5]));edges.append((names[5],names[6]))
        end=names[4] if flip else names[6]
        return case('math',family,high,f'In the directed graph {", ".join(a+">"+b for a,b in edges)}, is {end} reachable from {names[0]}? Return 1 for yes, 0 for no.',str(flip),kind='int',source='frontier directed-reachability extension, constructive path/disjoint component')
    if family=='logic_graphs':
        names=rng.sample(list('ABCDEFGHIJKLMNOPQRSTUVWXYZ'),3);a,b,c=names;flip=index%2
        return case('math',family,high,f'In the directed graph {a}>{b}, {b if flip else c}>{c if flip else b}, is {c} reachable from {a}? Return 1 for yes, 0 for no.',str(flip),kind='int',source='frontier directed-reachability extension')
    raw=frontier.make_case(family,level,index,seed=s,operand_boundary=32 if not high else 1024)
    return case('math',family,high,raw['source'][9:]+'\nReturn only the exact result (include the unit or coordinate if applicable).',raw['target'][9:],kind=raw['terminal_kind'],source=raw)

def semantic_case(family,high,index,s):
    # Source-native author annotated allocation/encounter graph constructors;
    # never use model output or a historical held-out answer as gold.
    from tools import nanojev_gamer_v1_graph_corpus as corpus
    rng=random.Random(seed('semantic',s,family,index//2 if family=='counterfactual_consistency' else index,high));names=rng.sample(list(corpus.CHALLENGE_WORDS),7)
    # Unique fictional action identifiers, outside the historical lexical pool.
    names=[n+' '+str(rng.randint(1000,9999)) for n in names]
    ordinal=seed(s,family,high,index//2 if family=='counterfactual_consistency' else index)%100000000
    if family=='object_reconstruction':
        row=corpus.allocation(rng,'challenge',ordinal,names_override=names[:4 if high else 2])
    else:
        n=3 if high else 2
        row=corpus.encounter(rng,'challenge',ordinal,player_override=names[:n],opponent_override=names[3:3+n])
    # Counterfactual cases are independently authored altered quantitative states;
    # not scored as paired invariance unless a counterfactual pair exists.
    # Create a companion state using the same seed, changing one annotated amount
    # without changing the graph's bindings; shift the character spans exactly.
    if family=='counterfactual_consistency' and index%2:
        import copy
        row=copy.deepcopy(row); nodes=[n for n in row['graph']['nodes'] if n.get('kind')=='quantity' and 'span' in n]
        n=nodes[0];a,b=n['span'];old=row['prompt'][a:b];new=str(int(old)+ (11 if high else 1));shift=len(new)-len(old)
        row['prompt']=row['prompt'][:a]+new+row['prompt'][b:]
        for v in row['graph']['nodes']:
            if 'span' not in v:continue
            x,y=v['span']
            if v is n:v['span']=[a,a+len(new)];v['value']=new
            elif x>=b:v['span']=[x+shift,y+shift]
            else:need(y<=a,'SEMANTIC_EDIT_OVERLAP')
        # Only binding graph is scored; latent arithmetic/objective annotations
        # are deliberately not treated as gold numerical outputs after the edit.
    return case('semantic',family,high,row['prompt'],row['graph'],kind='graph',source='native graph_corpus allocation/encounter author; binding-only',semantic_id=row.get('id',str(ordinal)),counterfactual_pair=str(ordinal) if family=='counterfactual_consistency' else None,counterfactual_side=index%2 if family=='counterfactual_consistency' else None)

def game_candidates(g,s,excluded):
    seen=set();out=[];anchors=[];rejected=0;native_collisions=0
    def admit(r):
        nonlocal native_collisions
        p=r['prompt_08']
        if p in seen or textsha(p) in excluded:return False
        seen.add(p);out.append(r);return True
    for i in range(24):
        r=pairs.generate_case(g,i,s);anchors.append(r)
        if not admit(r):native_collisions+=1
    # Finite native generators can be exhausted by historical training corpora.
    # First try independent native draws, then use the separately certified
    # AI15 numerical extension. Never relax the historical exclusions.
    if len(out)<2:
        for i in range(24,48):
            r=pairs.generate_case(g,i,s);anchors.append(r)
            if not admit(r):native_collisions+=1
            if len(out)>=8:break
    if len(out)<2:
        log('PLAN_GAME_EXPANSION',g,'native_distinct',len(out),'native_collisions',native_collisions)
        # Different mathematical operands, same question family and original
        # objective. Deterministic scales cover low and high magnitude. A
        # rejected domain or historical collision never enters the deck.
        for j in range(192):
            anchor=anchors[j%len(anchors)];scale=2+j//len(anchors)+8*(j%4)
            # Split-dependent variation avoids reusing survey expansions in the
            # confirmation deck; both still undergo the same disjointness test.
            scale+=seed(s,g,j,'expansion')%7
            try:r=game_sampling.expanded(anchor,scale)
            except (ValueError,ZeroDivisionError,OverflowError):rejected+=1;continue
            admit(r)
            if len(out)>=8:break
    need(len(out)>=2,f'GAME_NO_DISTINCT_SAMPLES:{g}:native_collisions={native_collisions}:expanded_domain_rejections={rejected}:admitted={len(out)}')
    def complexity(r):
        nums=[abs(float(t)) for t in re.findall(r'(?<![A-Za-z])[-+]?\d+(?:\.\d+)?',r['prompt_08'])]
        return (len(r['prompt_08'].split()),sum(math.log1p(x) for x in nums),len(r['factor_steps']))
    out.sort(key=lambda r:(complexity(r),r['case_sha256']))
    lo,hi=out[0],out[-1]
    for r in (lo,hi):
        game_sampling.certify(r);need(r['oracle_verified'] and r['table_verified'],'GAME_ORACLE_NOT_CERTIFIED')
    return [(0,lo,complexity(lo)),(1,hi,complexity(hi))]

def make_deck(s,excluded=()):
    seen=set(excluded);out=[];reg=registry.source_registry();registry._verify_counts(reg)
    def add(c):
        h=textsha(c['prompt']);need(h not in seen,'DUPLICATE_PROMPT:'+c['family']);seen.add(h)
        c.update(id=f'{c["population"]}:{c["family"]}:{c["complexity"]}:{len(out):04d}',prompt_sha256=h);out.append(c)
    for f in MATH:
        for high in (0,1):
            n=i=0
            while n<4:
                c=math_case(f,high,i,s);i+=1;need(i<1000,'MATH_UNIQUE_CASE_EXHAUSTED:'+f)
                if textsha(c['prompt']) in seen:continue
                add(c);n+=1
    for g,(title,fam,scope) in reg.items():
        if scope=='catalog_only':continue
        for high,r,proxy in game_candidates(g,s,seen):
            add(case('game',g,high,r['prompt_08'],r['answer'],kind='scalar',source=r,game_scope=scope,donor_group='game:'+fam,complexity_proxy=list(proxy)))
    for f in SEMANTIC:
        for high in (0,1):
            for i in range(4):add(semantic_case(f,high,i,s))
    need(collections.Counter(c['population'] for c in out)=={'math':80,'game':292,'semantic':32},'APPROVED_DECK_COUNT_DRIFT')
    for c in out:c.setdefault('donor_group',c['population']+':'+c['family'])
    return out

def public(c):return {k:c[k] for k in ('id','population','family','complexity','prompt','prompt_sha256','donor_group','native_state') if k in c}
def source_receipts():
    import inspect
    from tools import nanojev_gamer_v1_graph_corpus as graph
    mods=[frontier,registry,pairs,graph,ai14,game_sampling]
    from tools import nanojev_ai15_native as native
    mods.append(native)
    return {'documents':{n:ai14.file_sha(ROOT/'nanojev'/n) for n in DOCS},'code':{Path(m.__file__).name:ai14.file_sha(m.__file__) for m in mods}|{Path(__file__).name:ai14.file_sha(__file__)}}

def plan(s,exclude=()):
    reg=registry.source_registry();r=make_deck(s,exclude)
    h=make_deck(seed(s,'confirmation'),set(exclude)|{c['prompt_sha256'] for c in r})
    return {'seed':s,'counts':COUNTS,'L8':[list(v) for v in L8],'factor_levels':dict(zip(FACTORS,([32,128],['ordered','shuffled'],['same_group','other_group'],['before_question','after_question']))),'survey':r,'confirmation':h,'catalog_only':[{'game':k,'title':v[0],'family':v[1],'status':'NO_EXECUTABLE_ORACLE'} for k,v in reg.items() if v[2]=='catalog_only'],'sources':source_receipts()}

def normalize(s):return re.sub(r'\s+','',str(s).strip().strip('`').removeprefix('PROBLEM:').removeprefix('ANSWER:'))
def score(c,pred,head):
    if head=='semantic':
        def f1(x,y):return 2*len(x&y)/max(1,len(x)+len(y)) if x or y else 1.
        nodes={n['id']:n for n in c['expected']['nodes'] if 'span' in n};o={(*n['span'],n['kind']) for n in nodes.values()}
        edges=set()
        from tools.nanojev_gamer_v1_graph_contract import BINDINGS
        for e in c['expected']['edges']:
            if e['type'] in BINDINGS and e['src'] in nodes and e['dst'] in nodes:
                a,b=nodes[e['src']],nodes[e['dst']];edges.add((a['kind'],tuple(a['span']),b['kind'],tuple(b['span']),e['type']))
        p={tuple(x) for x in pred['objects']};q={(x[0],tuple(x[1]),x[2],tuple(x[3]),x[4]) for x in pred['edges']}
        return {'correct':(o==p if c['family']=='object_reconstruction' else edges==q if c['family']=='relational_binding' else o==p and edges==q),'g1_f1':f1(o,p),'g2_f1':f1(edges,q),'normalized_error':None}
    target=c['native_expected'] if head.startswith('dual_') else c['expected']
    if head=='vocabulary' and c['kind'] not in ('int','scalar','rational'):
        return {'correct':normalize(pred)==normalize(target),'normalized_error':None}
    try:
        if head=='vocabulary':
            y=Fraction(normalize(pred));t=Fraction(str(target));err=float(abs(y-t));correct=y==t if c['kind']!='scalar' else err<=1e-6
        else:
            y=float(pred);t=float(target);need(math.isfinite(y),'NONFINITE_PREDICTION');err=abs(y-t);correct=err<=1e-6
        return {'correct':bool(correct),'absolute_error':err,'normalized_error':err/max(1.,abs(float(t))),'sign_correct':(y>0)-(y<0)==(t>0)-(t<0),'rounded_correct':bool(round(y)==round(t)) if float(t).is_integer() else None,'within_5pct':err<=.05*max(1.,abs(float(t)))}
    except (ValueError,TypeError,OverflowError,ZeroDivisionError):return {'correct':False,'normalized_error':None,'format_or_nonfinite':True}

def augmented(ids,body,side,bounds=None,separator=()):
    ids=list(ids);body=list(body)
    if not body:return ids,list(range(len(ids)))
    left,right=bounds or (0,len(ids));pos=(left,right)[side];extra=list(separator)+body+list(separator)
    return ids[:pos]+extra+ids[pos:],[i if i<pos else i+len(extra) for i in range(len(ids))]

def donors_for(c,rep,row,inventory,s):
    a,b,d,p=L8[row];group=c['donor_group'];pool=sorted(k for k,v in inventory.items() if v['group']==group and v['rep']==rep) if not d else sorted(k for k,v in inventory.items() if v['group']!=group and v['rep']==rep)
    need(bool(pool),'DONOR_GROUP_UNAVAILABLE:'+group);key=pool[seed(s,group,rep,d)%len(pool)];need('ids' in inventory[key],'DONOR_CAPTURE_BLOCKED:'+key);raw=inventory[key]['ids'];length=(32,128)[a];need(len(raw)>=length,'DONOR_TOO_SHORT')
    # Use a nested prefix, so the length contrast never changes donor identity.
    body=raw[:length]
    if b:body=ai14.b.shuffled(body,seed(s,group,rep,d,length,'shuffle'));need(body!=raw[:length],'DONOR_SHUFFLE_NO_CHANGE')
    return body,p,key

def summary(rows,deck,*,select=True):
    lookup={c['id']:c for c in deck};base={(r['case'],r['head']):r for r in rows if r['condition']=='baseline' and r['status']=='OK'}
    agg=collections.defaultdict(list)
    for r in rows:
        if r['condition']!='taguchi' or r['status']!='OK':continue
        k=(r['case'],r['head']);z=base.get(k)
        if z is None:continue
        c=lookup[r['case']];win=int(r['score']['correct'])-int(z['score']['correct'])
        for group in ((c['population'],c['family'],r['head'],str(c['complexity'])),(c['population'],c['family'],r['head'],'all'),(c['population'],'ALL',r['head'],'all')):
            agg[group].append((r,z,win))
    def stats(q):
        n=len(q);wins=sum(w>0 for _,_,w in q);losses=sum(w<0 for _,_,w in q)
        # Repeated observations of one question are not independent sample units.
        qs=collections.defaultdict(list)
        for r,_,w in q:qs[r['case']].append(w)
        per=[sum(v)/len(v) for v in qs.values()]
        e=[(r['score']['normalized_error'],z['score']['normalized_error']) for r,z,_ in q if r['score'].get('normalized_error') is not None and z['score'].get('normalized_error') is not None]
        extras={}
        for metric in ('sign_correct','rounded_correct','within_5pct','g1_f1','g2_f1'):
            v=[(r['score'][metric],z['score'][metric]) for r,z,_ in q if r['score'].get(metric) is not None and z['score'].get(metric) is not None]
            if v:extras[metric+'_delta']=sum(float(x)-float(y) for x,y in v)/len(v)
        displacement=[r['activation_relative_l2'] for r,_,_ in q if r.get('activation_relative_l2') is not None]
        if displacement:extras['activation_relative_l2_mean']=sum(displacement)/len(displacement)
        return {**extras,'observations':n,'unique_questions':len(qs),'wins':wins,'losses':losses,'correction_rate':wins/max(1,sum(not z['score']['correct'] for _,z,_ in q)),'regression_rate':losses/max(1,sum(z['score']['correct'] for _,z,_ in q)),'net_accuracy':sum(per)/len(per) if per else None,'baseline_accuracy':sum(z['score']['correct'] for _,z,_ in q)/n if n else None,'accuracy':sum(r['score']['correct'] for r,_,_ in q)/n if n else None,'normalized_mae_delta':sum(x-y for x,y in e)/len(e) if e else None,'error_pairs':len(e),'smaller_is_better_sn':-10*math.log10(sum(x*x for x,_ in e)/len(e)) if e and any(x for x,_ in e) else None}
    atlas={};selected={}
    for key,q in sorted(agg.items()):
        name='|'.join(key);by={str(i):stats([v for v in q if v[0]['row']==i]) for i in range(8)}
        effects={}
        # Only complete within-question/replicate squares contribute main effects.
        blocks=collections.defaultdict(dict)
        for r,z,w in q:blocks[(r['case'],r['rep'])][r['row']]=w
        complete=[v for v in blocks.values() if len(v)==8]
        for j,f in enumerate(FACTORS):
            per=[sum(v[i]*(1 if L8[i][j] else -1) for i in range(8))/4 for v in complete]
            effects[f]=sum(per)/len(per) if per else None
        atlas[name]={'overall':stats(q),'rows':by,'main_effects':effects,'complete_squares':len(complete),'incomplete_squares':len(blocks)-len(complete)}
        if select and key[-1]=='all' and key[1]!='ALL' and len(complete)==2*sum(c['population']==key[0] and c['family']==key[1] for c in deck) and len(complete)==len(blocks) and blocks:
            eligible=[i for i in range(8) if by[str(i)]['wins']>0 and by[str(i)]['net_accuracy']>0]
            if eligible:selected['|'.join(key[:3])]=max(eligible,key=lambda i:(by[str(i)]['net_accuracy'],-by[str(i)]['losses'],-i))
    # Historical AI14 transfer is deliberately outside L8 effect estimation.
    historical=collections.defaultdict(list)
    for r in rows:
        z=base.get((r['case'],r['head']))
        if r['condition']=='ai14_transfer' and r['status']=='OK' and z:
            c=lookup[r['case']];historical['|'.join((c['population'],c['family'],r['head']))].append((r,z,int(r['score']['correct'])-int(z['score']['correct'])))
    for k,v in historical.items():atlas.setdefault(k+'|all',{})['ai14_transfer']=stats(v)
    return atlas,selected

# One file per head/case/condition, atomic durable evidence; JSON report is a
# summary, not a repeatedly rewritten multi-megabyte prediction journal.
def execute(a,d,r,planned):
    from tools import nanojev_ai15_native as native
    invpath=d/'donors.json';source=Path(a.ai14_report)
    identity={'plan_sha256':r['plan_sha256'],'device':a.device,'ai14_sha256':ai14.file_sha(source) if source.is_file() else None,'threads':a.threads}
    if 'execution_identity' in r:need(r['execution_identity']==identity,'RESUME_EXECUTION_IDENTITY_DRIFT')
    r['execution_identity']=identity;write(d/'report.json',r)
    survey=planned['survey'];confirmation=planned['confirmation'];groups=sorted({c['donor_group'] for c in survey})
    if invpath.exists():
        payload=read(invpath);need(payload['identity']==identity and payload['digest']==digest(payload['inventory']),'DONOR_INVENTORY_DRIFT');inventory=payload['inventory']
    else:inventory={}
    with native.open_vocab(a) as vocab:
        # Generate donors from abstract procedures; they never receive any
        # survey or confirmation problem, operands, annotations, or answers.
        for rep,split in itertools.product(range(2),('survey','confirmation')):
            for group in groups:
                key=f'{split}/{rep}/{group}'
                if key in inventory and 'ids' in inventory[key]:continue
                try:ids,meta=vocab.donor(group,seed(planned['seed'],split,rep,group),{digest(v['ids']) for v in inventory.values() if 'ids' in v});inventory[key]={'group':group,'rep':rep,'split':split,'ids':ids,'provenance':meta}
                except Exception as e:inventory[key]={'group':group,'rep':rep,'split':split,'error':f'{type(e).__name__}: {e}'}
                write(invpath,{'identity':identity,'inventory':inventory,'digest':digest(inventory)});log('DONOR',key,'OK' if 'ids' in inventory[key] else 'BLOCKED')
        # Include prior verified AI14 substrates as a separate auditable control
        # for supported arithmetic families, never choose them by AI15 outcomes.
        if source.is_file():
            historical=read(source);need(historical['schema']==ai14.SCHEMA and historical['identity']['model']==ai14.s.MODEL and historical['identity']['revision']==ai14.s.REVISION and historical['identity']['template_sha256']==ai14.b.TEMPLATE_SHA,'AI14_IDENTITY_MISMATCH')
            r['ai14_verified']={f:{'keys':ks,'ids':list(itertools.chain.from_iterable((native.tok_ids(vocab.tok,'\n\n') if i else [])+historical['inventory'][k]['ids'] for i,k in enumerate(ks)))} for f,ks in historical['stages']['D']['verified'].items() if ks}
        else:r['ai14_verified']={};r['ai14_control_status']='SOURCE_REPORT_MISSING'
        write(d/'report.json',r)
    del vocab
    native.release()
    for head,loader in [('dual',native.open_dual),('wide',native.open_wide),('semantic',native.open_semantic)]:
        try:
            with loader(a,planned) as adapter:run_head(a,d,r,planned,head,adapter,inventory)
            del adapter;native.release()
        except Exception as e:
            r.setdefault('head_admission',{})[head]={'status':'BLOCKED','error':f'{type(e).__name__}: {e}'};write(d/'report.json',r);log('HEAD',head,'BLOCKED',str(e))
    try:
        with native.open_vocab(a) as vocab:run_head(a,d,r,planned,'vocabulary',vocab,inventory)
        del vocab;native.release()
    except Exception as e:
        r.setdefault('head_admission',{})['vocabulary']={'status':'BLOCKED','error':f'{type(e).__name__}: {e}'};write(d/'report.json',r)
    r['status']='COMPLETE' if all(r.get('head_admission',{}).get(k,{}).get('status')=='COMPLETE' for k in ('vocabulary','dual','wide','semantic')) else 'PARTIAL_BLOCKED';write(d/'report.json',r)

def run_head(a,d,r,planned,head,adapter,inventory):
    ident=adapter.identity;old=r.setdefault('head_identities',{}).get(head);need(old is None or old==ident,'HEAD_IDENTITY_DRIFT:'+head);r['head_identities'][head]=ident;write(d/'report.json',r)
    allrows=[];blocked=[]
    for split in ('survey','confirmation'):
        deck=planned[split];rows=[];activations={};inv={k:v for k,v in inventory.items() if v['split']==split}
        for c in deck:
            if not adapter.eligible(c):continue
            cfgs=[('baseline',-1,-1)]
            if split=='survey':
                cfgs += [('taguchi',rep,j) for rep in range(2) for j in range(8)]
                if r.get('ai14_verified'):cfgs.append(('ai14_transfer',-1,-1))
            else:
                for subhead in adapter.heads:
                    k='|'.join((c['population'],c['family'],subhead));choice=r.get('selected',{}).get(k)
                    if choice is not None:cfgs.extend(('taguchi',rep,choice) for rep in range(2))
                cfgs=list(dict.fromkeys(cfgs))
            random.Random(seed(planned['seed'],split,c['id'],head)).shuffle(cfgs)
            for condition,rep,j in cfgs:
                path=d/'predictions'/head/split/(digest([c['id'],condition,rep,j])+'.json');key={'head_identity':digest(ident),'plan':r['plan_sha256'],'case':c['id'],'condition':condition,'rep':rep,'row':j}
                saved=None
                if path.exists():
                    saved=read(path);need(saved['key']==key and saved['sha256']==digest(saved['rows']),'PREDICTION_SHARD_DRIFT')
                if saved and all(v['status']=='OK' for v in saved['rows']):batch=saved['rows'];activation=saved.get('activation');need(saved.get('activation_sha256')==digest(activation),'ACTIVATION_SHARD_DRIFT')
                else:
                    t=time.perf_counter();body=[];side=0;donor=None;activation=None
                    try:
                        if condition=='taguchi':body,side,donor=donors_for(c,rep,j,inv,planned['seed'])
                        elif condition=='ai14_transfer':
                            historical=r['ai14_verified'];preferred={'signed_arithmetic':'mixed','arithmetic_operators':'multiply','algebra':'substitute'}.get(c['family']);names=sorted(historical);name=preferred if preferred in historical else names[seed(c['donor_group'],'historical')%len(names)];body=historical[name]['ids'];donor='AI14:'+name;side=0
                        # Only immutable public text enters the predictor.
                        pred=adapter.predict(public(c),body,side)
                        activation=getattr(adapter,'last_activation',None)
                        need(set(pred)==set(adapter.heads),'NATIVE_HEAD_RESULT_SCHEMA')
                        batch=[{'case':c['id'],'head':h,'condition':condition,'rep':rep,'row':j,'status':'OK','prediction':v,'donor':donor,'body_sha256':digest(body),'body_tokens':len(body),'seconds':time.perf_counter()-t} for h,v in pred.items()]
                    except Exception as e:
                        batch=[{'case':c['id'],'head':h,'condition':condition,'rep':rep,'row':j,'status':'BLOCKED','error':f'{type(e).__name__}: {e}'} for h in adapter.heads]
                    # Freeze the prediction before any gold comparison. Never
                    # pass labels or numerical decoys into any native predictor.
                    write(path,{'key':key,'rows':batch,'sha256':digest(batch),'activation':activation,'activation_sha256':digest(activation)})
                if activation is not None:activations[(c['id'],condition,rep,j)]=activation
                for entry in batch:
                    v=dict(entry)
                    if v['status']=='OK':v['score']=score(c,v['prediction'],v['head'])
                    elif v['condition']!='ai14_transfer':blocked.append(v)
                    rows.append(v)
                log(head,split,c['id'],condition,rep,j,','.join(str(x.get('score',{}).get('correct',x['status'])) for x in rows[-len(batch):]))
        for v in rows:
            x=activations.get((v['case'],v['condition'],v['rep'],v['row']));z=activations.get((v['case'],'baseline',-1,-1))
            if x is not None and z is not None and len(x)==len(z):v['activation_relative_l2']=math.sqrt(sum((i-j)**2 for i,j in zip(x,z)))/max(1e-12,math.sqrt(sum(i*i for i in z)))
        # Counterfactual pair success requires both independently decoded graphs
        # to be correct; never infer invariance from one altered question alone.
        lookup={c['id']:c for c in deck};cf=collections.defaultdict(list)
        for v in rows:
            pair=lookup[v['case']].get('counterfactual_pair')
            if pair is not None:cf[(pair,v['head'],v['condition'],v['rep'],v['row'])].append(v)
        for group in cf.values():
            if len(group)==2 and all(v['status']=='OK' for v in group):
                for v in group:v['counterfactual_pair_correct']=all(z['score']['correct'] for z in group)
        write(d/f'{head}-{split}-scores.json',rows);allrows.extend(rows)
        atlas,selected=summary(rows,deck,select=split=='survey');write(d/f'{head}-{split}-atlas.json',atlas)
        if split=='survey':r.setdefault('selected',{}).update(selected);write(d/'report.json',r)
    r.setdefault('head_admission',{})[head]={'status':'COMPLETE' if not blocked and allrows else 'PARTIAL_BLOCKED','observations':len(allrows),'blocked_observations':len(blocked),'eligible_survey_cases':sum(adapter.eligible(c) for c in planned['survey']),'unsupported_survey_cases':sum(not adapter.eligible(c) for c in planned['survey']),'eligibility':{f:{'eligible':sum(adapter.eligible(c) for c in planned['survey'] if c['family']==f),'total':sum(c['family']==f for c in planned['survey'])} for f in sorted({c['family'] for c in planned['survey']})}};write(d/'report.json',r)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--plan-only',action='store_true');p.add_argument('--resume',type=Path);p.add_argument('--seed',type=int,default=1515026);p.add_argument('--device',choices=('cpu','cuda'),default='cpu');p.add_argument('--threads',type=int,default=2);p.add_argument('--ai14-report',type=Path,default=DEFAULT_AI14);p.add_argument('--gamer-run',type=Path);p.add_argument('--semantic-root',type=Path,default=ROOT/'runtime/reports/gamer-v1')
    for k in ('dual-checkpoint','stage1-checkpoint','text-checkpoint','baseline','backbone','activation','format'):p.add_argument('--'+k,type=Path)
    a=p.parse_args(argv);need(1<=a.threads<=16,'INVALID_THREADS');os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
    if a.resume:
        d=a.resume.resolve();d=d.parent if d.name=='report.json' else d;need(d.parent==OUTPUT.resolve(),'RESUME_OUTSIDE_AI15')
    else:d=OUTPUT/uuid.uuid4().hex;d.mkdir(parents=True,exist_ok=False)
    with ai14.exclusive(d/'campaign.lock'):
        rp=d/'report.json'
        if a.resume:
            r=read(rp);planned=read(d/'plan.json');need(r['schema']==SCHEMA and r['plan_sha256']==digest(planned) and planned['sources']==source_receipts(),'RESUME_PLAN_OR_CODE_DRIFT')
        else:
            r={'schema':SCHEMA,'status':'PLANNING','approved_counts':COUNTS,'head_admission':{}}
            write(rp,r);log('PLAN_BEGIN',rp)
            try:
                excluded=set()
                paths=list((ROOT/'runtime/reports/gamer-v1').rglob('certified_pairs.jsonl'))
                if a.gamer_run:paths.append(a.gamer_run/'certified_pairs.jsonl')
                for path in sorted({p.resolve() for p in paths}):
                    with path.open(encoding='utf-8-sig') as f:
                        for line in f:
                            if line.strip():excluded.add(textsha(json.loads(line)['prompt_08']))
                r['historical_game_prompt_exclusions']=len(excluded);write(rp,r)
                log('PLAN_HISTORICAL_EXCLUSIONS',len(excluded),'datasets',len(set(paths)))
                planned=plan(a.seed,excluded);write(d/'plan.json',planned)
                r.update(status='PLANNED',plan_sha256=digest(planned),survey_cases=len(planned['survey']),survey_question_conditions=len(planned['survey'])*17,confirmation_cases=len(planned['confirmation']),expanded_game_cases={split:sum(c['population']=='game' and c['source']['generator_schema']==game_sampling.SCHEMA for c in planned[split]) for split in ('survey','confirmation')})
                write(rp,r)
            except KeyboardInterrupt:
                r['status']='PLANNING_INTERRUPTED';write(rp,r);return 130
            except Exception as e:
                r.update(status='PLANNING_BLOCKED',error=f'{type(e).__name__}: {e}');write(rp,r);log('PLAN_BLOCKED',r['error'],rp);return 1
        log('PLAN',rp,'questions',r['survey_cases'],'conditions',r['survey_question_conditions'])
        if a.plan_only:return 0
        try:execute(a,d,r,planned)
        except KeyboardInterrupt:r['status']='INTERRUPTED';write(rp,r);return 130
        except Exception as e:r['status']='BLOCKED';r['error']=f'{type(e).__name__}: {e}';write(rp,r);log(r['error']);return 1
        log(r['status'],rp);return 0 if r['status']=='COMPLETE' else 1
if __name__=='__main__':raise SystemExit(main())
