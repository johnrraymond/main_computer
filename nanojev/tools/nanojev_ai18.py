"""AI18: frozen inference inventory, independent screen/confirmation and conditioning audit.
No training, production mutation, downloads, or fallback. Run from nanojev.
"""
from __future__ import annotations
import argparse, collections, contextlib, hashlib, itertools, json, math, os, random, re, sqlite3, statistics, time, traceback
from fractions import Fraction
from pathlib import Path

HERE=Path(__file__).resolve().parents[1]; ROOT=HERE.parent; REPORTS=ROOT/'runtime/reports'
SCHEMA='nanojev.ai18.frozen-audit.v1'
FAMILIES=('literal_recognition','signed_arithmetic','place_value','arithmetic_operators','fractions_units','algebra','logic_graphs','coordinates_geometry','probability','symbolic_scale','statistical_mean','weighted_aggregation','relational_choice')
MAJOR_GAME={'bayes_posterior','arms_race','captain_resource_assignment','captain_mission_commitment','captain_tactical_time_step'}
MODES=('component_probability','win_probability','pairwise','trajectory')

def need(x,msg):
    if not x:raise ValueError('AI18_'+msg)
def canon(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
def digest(x):return hashlib.sha256(canon(x).encode()).hexdigest()
def ph(x):return hashlib.sha256(x.encode()).hexdigest()
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(4*1024*1024),b''):h.update(b)
    return h.hexdigest()
def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,x):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);q=p.with_suffix(p.suffix+'.tmp');q.write_text(json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8');os.replace(q,p)
def seal(p,x):
    if p.exists():need(digest(read(p))==digest(x),'SEAL_DRIFT '+str(p))
    else:write(p,x)
def log(*x):print('AI18',*x,flush=True)
def seeded(*x):return int(digest(x)[:16],16)

def inventory(root=HERE, reports=REPORTS):
    """Inventory source, docs and candidate assets; discovery never executes scripts."""
    docs=[];scripts=[];assets=[]
    doc_pat=re.compile(r'^(AI\d|G[12]_|GAMER_|INTELLIGENCE_|NUMERICAL_|ORACLE_FABRIC|SC\d)')
    for p in sorted(root.glob('*.md')):
        if doc_pat.match(p.name):docs.append({'path':p.name,'sha256':sha(p)})
    # Deliberately include all NanoJev python tools, not only the ones we recognize.
    for p in sorted((root/'tools').glob('*.py')):
        if p.name.startswith('nanojev_'):
            n=p.stem;family=('full_dimensional' if re.search(r'_01(2[4-9]|3\d|4\d)$',n) else 'semantic_relational' if 'gamer_v1_g1' in n or 'gamer_v1_g2' in n or 'semantic' in n else 'strategic' if '_sc' in n else 'conditioning' if any(x in n for x in ('thinking','prefunk','ai15','ai16','affix','shim')) else 'numerical' if any(x in n for x in ('numeric','qwen','geometric','gamer_v1')) else 'other_review_required')
            scripts.append({'path':'tools/'+p.name,'family':family,'sha256':sha(p)})
    roots=[reports/'gamer-v1',reports/'nanojev_ai15',reports/'nanojev_ai16',reports/'nanojev_thinking_campaign',reports/'space-captain-sc08b',reports/'space-captain',Path.home()/'NanoJev'/'runs']
    for r in roots:
        if not r.is_dir():continue
        for p in sorted(r.rglob('*')):
            if not p.is_file() or (p.suffix.lower() not in ('.pt','.safetensors','.npz') and p.name not in ('representation-shards.json','context-shards.json','wide-prefunk-model.json','semantic-prefunk-model.json','vocabulary-prefunk-model.json','dual_direct-prefunk-model.json','dual_complex-prefunk-model.json')):continue
            # Feature caches are evidence, not separately deployable techniques.
            if p.suffix=='.npz' and not any(x in p.parts for x in ('readouts','heads')):continue
            assets.append({'path':str(p.resolve()),'bytes':p.stat().st_size,'disposition':'DISCOVERED_NOT_QUALIFIED'})
    return {'documents':docs,'scripts':scripts,'assets':assets}

def case(pop,fam,prompt,target,kind='scalar',**meta):
    return dict(population=pop,family=fam,prompt=prompt,expected=target,kind=kind,prompt_sha256=ph(prompt),**meta)

def math_case(f,i,s):
    """Fresh root-answer tasks; separate native Dual next-reduction targets."""
    r=random.Random(seeded(s,f,i)); a=r.randint(101,999999);b=r.randint(1,99999);c=r.randint(2,97);d=r.randint(2,97);sign=-1 if i%2 else 1; a*=sign
    if f=='literal_recognition':
        n=a*10000+b;state=f'ANSWER: {n}';return case('math',f,f'Read the integer in this packet: {state}. Return the integer only.',str(n),'int',native_state=state,native_expected=n)
    if f=='signed_arithmetic':
        leaves=[a,-a+sign*b]+([c,-d] if i%3==0 else []);expr=str(leaves[0])+''.join('+'+(f'({x})' if x<0 else str(x)) for x in leaves[1:]);return case('math',f,f'Calculate the full value of {expr}. Return the integer only.',str(sum(leaves)),'int',native_state='PROBLEM: '+expr,native_expected=sum(leaves[:2]))
    if f=='place_value':p=f'{a}*10^{c%10+1}';y=a*10**(c%10+1);k='int'
    elif f=='arithmetic_operators':p=f'{a} + {b} * {c}';y=a+b*c;k='int'
    elif f=='fractions_units':p=f'Simplify the fraction {a*c}/{b*c}';y=str(Fraction(a,b));k='rational'
    elif f=='algebra':p=f'Solve for x: {c}*x + ({b}) = {c*a+b}';y=a;k='int'
    elif f=='logic_graphs':
        names=r.sample(range(1000,99999),5);u,v,w,x,z=[f'N{n}' for n in names];yes=i%2;p=f'In directed graph {u}>{v}, {v}>{w}, {w}>{x}, {z}>{x}, is {x if yes else z} reachable from {u}? Return 1 for yes, 0 for no';y=yes;k='int'
    elif f=='coordinates_geometry':p=f'What is the x displacement from ({a},{b}) to ({a+sign*c},{b+d})?';y=sign*c;k='int'
    elif f=='probability':p=f'A bag contains {abs(a)} red and {b} blue balls. What is the probability of drawing red?';y=str(Fraction(abs(a),abs(a)+b));k='probability'
    elif f=='symbolic_scale':p=f'Simplify 10^{abs(a)} * 10^{b}';y=f'10^{abs(a)+b}';k='symbolic'
    elif f=='statistical_mean':p=f'What is the arithmetic mean of {a}, {b}, {c}, {d}?';y=str(Fraction(a+b+c+d,4));k='rational'
    elif f=='weighted_aggregation':p=f'What is the weighted mean of {a}, {b} using weights {c}, {d} respectively?';y=str(Fraction(a*c+b*d,c+d));k='rational'
    elif f=='relational_choice':
        u,v,w=[f'item{n}' for n in r.sample(range(1000,99999),3)];p=f'{u} and {v} are in a register. The earlier assignment of {w} to {u if i%2 else v} was cancelled. It is now assigned to the {"latter" if i%2 else "former"}. Which item is {w} assigned to?';y=v if i%2 else u;k='text'
    else:raise ValueError(f)
    return case('math',f,p+' Return only the requested result.',str(y),k)

def bayes_case(i,s):
    r=random.Random(seeded(s,'bayes',i));den=1000; p=Fraction(r.randint(10,990),den);a=Fraction(r.randint(10,990),den);b=Fraction(r.randint(10,990),den)
    # Exact native SC16D wording, verified against the original renderer when available.
    fmt=lambda x:format(float(x),'.12g')
    q=f'A hidden condition is present with prior probability {fmt(p)}. A signal is observed with probability {fmt(a)} when that condition is present, and probability {fmt(b)} when it is absent. Given that the signal occurred, what is the posterior probability that the condition is present?'
    y=p*a/(p*a+(1-p)*b);return case('game','bayes_posterior',q,str(y),'probability',operands={'prior':float(p),'l_true':float(a),'l_false':float(b)},source='SC16D native Bayes template, independent Fraction oracle')

def binding_pair(i,s):
    # Same declared objects, same endpoint spans and opposite relationship clauses.
    r=random.Random(seeded(s,'binding',i));u,v,a,b=[f'{w}{n:05d}' for w,n in zip(('actor','agent','Amber','Cedar'),r.sample(range(100000),4))]
    group=digest([s,i,'binding']);out=[]
    for flip in (0,1):
        prompt='';nodes=[]
        def add(text,kind=None,key=None):
            nonlocal prompt
            if kind:nodes.append({'id':key,'kind':kind,'span':[len(prompt),len(prompt)+len(text)]})
            prompt+=text
        add(u,'actor','u');add(' and ');add(v,'actor','v');add(' have a menu: ');add(a,'action','a');add(' belongs to the '+('latter' if flip else 'former')+' actor; ');add(b,'action','b');add(' belongs to the '+('former' if flip else 'latter')+' actor.')
        # former/latter have the same length, preserving all object coordinates.
        gold={'nodes':nodes,'edges':[{'src':'v' if flip else 'u','dst':'a','type':'owns'},{'src':'u' if flip else 'v','dst':'b','type':'owns'}]}
        out.append(case('semantic','binding_reversal',prompt,gold,'graph',group=group,side=flip))
    return out

def add_unique(deck,seen,c,split):
    h=c['prompt_sha256'];need(h==ph(c['prompt']),'PROMPT_HASH');
    if h in seen:return False
    seen.add(h);deck.append(dict(c,id=h,split=split,group=c.get('group',h)));return True

def generate(a,old,source=None):
    """Native source extensions are explicit coverage, never invented fallback answers."""
    deck=[];seen=set(old);coverage=[]
    for split,n,ng in [('screen',a.screen,a.game_screen),('confirm',a.confirm,a.game_confirm)]:
        s=seeded(a.seed,split)
        for f in FAMILIES:
            count=0;i=0
            while count<n and i<n*100:
                count+=add_unique(deck,seen,math_case(f,i,s),split);i+=1
            need(count==n,'DECK_EXHAUSTED '+f)
        # Keep same-prompt Bayesian contract even when parent game catalog is missing.
        count=i=0
        while count<n and i<n*100:
            c=bayes_case(i,s);i+=1
            if source is not None:source.verify_bayes(c)
            count+=add_unique(deck,seen,c,split)
        need(count==n,'BAYES_DECK_EXHAUSTED')
        count=i=0
        while count<n and i<n*100:
            pair=binding_pair(i,s);i+=1
            if any(c['prompt_sha256'] in seen for c in pair):continue
            for c in pair:add_unique(deck,seen,c,split)
            count+=1
        need(count==n,'BINDING_DECK_EXHAUSTED')
        if source:
            source.extend(deck,seen,split,s,n,ng,coverage)
    return deck,coverage

def public(c):
    # Explicit allowlist. No gold, oracle, split, operand dict, difficulty, group or id in the model input.
    return {k:c[k] for k in ('population','family','prompt','native_state') if k in c}

def number(x):
    if isinstance(x,bool):raise ValueError('bool is not a number')
    if isinstance(x,str):return float(Fraction(x.strip()))
    return float(x)

def score(c,p,head):
    target=c.get('native_expected') if head.startswith('dual_') else c['expected'];k=c['kind']
    if k=='graph':
        try:
            nodes={x['id']:x for x in target['nodes'] if 'span' in x};o={(*v['span'],v['kind']) for v in nodes.values()};e={(nodes[x['src']]['kind'],tuple(nodes[x['src']]['span']),nodes[x['dst']]['kind'],tuple(nodes[x['dst']]['span']),x['type']) for x in target['edges'] if x['src'] in nodes and x['dst'] in nodes and x['type'] in ('owns','refers_to','applies_to','measures')}
            q={tuple(x) for x in p['objects']};z={(x[0],tuple(x[1]),x[2],tuple(x[3]),x[4]) for x in p['edges']}
            def f1(a,b):return 2*len(a&b)/(len(a)+len(b)) if a or b else 1.
            exact=o==q if c['family']=='object_reconstruction' else e==z if c['family'] in ('relational_binding','binding_reversal') else o==q and e==z
            return dict(valid=True,correct=exact,error=None,g1=f1(o,q),g2=f1(e,z))
        except (KeyError,TypeError,ValueError):return dict(valid=False,correct=False,error=None)
    if k in ('symbolic','text','unit','coordinate','reduction') and not head.startswith('dual_'):
        valid=isinstance(p,str) and bool(p.strip());norm=lambda x:re.sub(r'\s+','',str(x)).casefold()
        return dict(valid=valid,correct=valid and norm(p)==norm(target),error=None)
    try:
        y=number(p);t=number(target);valid=math.isfinite(y) and (k!='probability' or 0<=y<=1)
        if not valid:raise ValueError('range')
        err=abs(y-t);tol=.02 if k=='probability' else 1e-6 if k=='int' else .05*max(1.,abs(t))
        return dict(valid=True,correct=err<=tol,error=err,normalized=err/max(1.,abs(t)),exact=err<=1e-6,sign=(y>0)-(y<0)==(t>0)-(t<0),rounded=round(y)==round(t) if t.is_integer() else None)
    except (ValueError,TypeError,ZeroDivisionError,OverflowError):return dict(valid=False,correct=False,error=None)

def summarize(rows,head,baseline=None):
    ss=[score(c,p,head) for c,p in rows];n=len(ss);valid=sum(v['valid'] for v in ss);correct=sum(v['correct'] for v in ss);errors=[v['error'] for v in ss if v['error'] is not None];norm=[v['normalized'] for v in ss if 'normalized' in v];groups=collections.defaultdict(list)
    for (c,_),v in zip(rows,ss):groups[c['group']].append(v['correct'])
    paired=[v for v in groups.values() if len(v)>1];prob=bool(rows) and all(c['kind']=='probability' for c,_ in rows);graph=bool(rows) and all(c['kind']=='graph' for c,_ in rows)
    out=dict(n=n,independentGroups=len(groups),valid=valid,correct=correct,accuracy=correct/n if n else None,completePairAccuracy=sum(all(v) for v in paired)/len(paired) if paired else None,pairs=len(paired),mae=statistics.mean(errors) if errors else None,maxError=max(errors) if errors else None,normalizedMAE=statistics.mean(norm) if norm else None)
    for k in ('g1','g2','exact','sign','rounded'):
        v=[z[k] for z in ss if z.get(k) is not None]
        if v:out[k]=statistics.mean(v)
    # Conservative family-specific thresholds. No universal scalar ranking across faculties.
    gate=bool(n and valid==n and correct/n>=.95)
    if prob:gate=gate and out['mae'] is not None and out['mae']<=.02 and out['maxError']<=.05
    if graph:
        fam=rows[0][0]['family'];fields=('g1',) if fam=='object_reconstruction' else ('g2',) if fam in ('binding_reversal','relational_binding') else ('g1','g2')
        gate=gate and all(out.get(f,0)>=.99 for f in fields)
    if paired:gate=gate and out['completePairAccuracy']>=.95
    if baseline is not None:
        # Baseline is sealed from screen labels, NOT optimized on confirm labels.
        base=summarize([(c,baseline) for c,_ in rows],head);out['constantBaseline']={k:base[k] for k in ('accuracy','mae','normalizedMAE')}
        if out['normalizedMAE'] is not None:gate=gate and out['normalizedMAE']<base['normalizedMAE'] if base['normalizedMAE'] is not None else False
        else:gate=gate and correct/n>base['accuracy'] if n else False
    if prob:
        out['constantHalfMAE']=statistics.mean(abs(number(c['expected'])-.5) for c,_ in rows);gate=gate and out['mae'] is not None and out['mae']<out['constantHalfMAE']
    out['passGate']=bool(gate);return out

def baseline(rows,head):
    if not rows or rows[0]['kind']=='graph':return None
    gold=[r.get('native_expected') if head.startswith('dual_') else r['expected'] for r in rows]
    try:
        values=[number(v) for v in gold];return statistics.median(values)
    except (ValueError,TypeError,ZeroDivisionError):return collections.Counter(map(str,gold)).most_common(1)[0][0]

@contextlib.contextmanager
def exclusive(root):
    f=(root/'run.lock').open('a+b');f.seek(0);f.write(b'0');f.flush();f.seek(0)
    if os.name=='nt':
        import msvcrt;msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
    else:
        import fcntl;fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
    try:yield
    finally:f.close()

class BudgetStop(RuntimeError):
    """Resumable limit, not an adapter failure."""

class Cache:
    def __init__(self,p,limit=None):
        self.db=sqlite3.connect(p);self.db.execute('PRAGMA journal_mode=WAL');self.db.execute('PRAGMA synchronous=FULL');self.db.execute('CREATE TABLE IF NOT EXISTS cells (key TEXT PRIMARY KEY, body TEXT NOT NULL, sha TEXT NOT NULL)');self.calls=0;self.hits=0;self.attempts=0;self.limit=limit
    def get(self,key,fn):
        original=key;key=digest(key);old=self.db.execute('SELECT body,sha FROM cells WHERE key=?',(key,)).fetchone()
        if old:
            need(ph(old[0])==old[1],'CACHE_TAMPER '+key);row=json.loads(old[0]);need(digest(row['key'])==key,'CACHE_KEY_DRIFT');self.hits+=1;return row
        if self.limit is not None and self.attempts>=self.limit:raise BudgetStop("NEW_CELL_BUDGET_REACHED")
        self.attempts+=1
        t=time.perf_counter();v=fn();row={'key':original,'result':v,'seconds':time.perf_counter()-t};raw=canon(row)
        with self.db:self.db.execute('INSERT INTO cells VALUES (?,?,?)',(key,raw,ph(raw)))
        self.calls+=1;return row
    def close(self):self.db.close()

def select_finalists(metrics,limit):
    by=collections.defaultdict(list)
    for x in metrics:by[x['family']].append(x)
    selected=[]
    for family,rows in sorted(by.items()):
        # Rank only within same output contract. Do not promote an oracle or constant control.
        order=sorted(rows,key=lambda r:(not r['metrics']['passGate'],-(r['metrics']['accuracy'] or 0),r['metrics']['normalizedMAE'] if r['metrics']['normalizedMAE'] is not None else math.inf,r['method']))
        chosen=[r for r in order if r['metrics']['passGate']][:limit]
        # No expensive confirmation of a family with no passing candidate.
        # A failed neutral arm is useful only as a matched control for a passing conditioned arm.
        neutral=next((r for r in order if r['condition']=='neutral'),None)
        if chosen and neutral and neutral not in chosen:chosen.append(neutral)
        selected.extend({'family':family,'method':r['method'],'head':r['head'],'condition':r['condition'],'adapter':r['adapter'],'screenPass':r['metrics']['passGate'],'baseline':r['baseline'],'identitySHA256':r.get('identitySHA256')} for r in chosen)
    return selected

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--device',choices=('cuda','cpu'),default='cuda');p.add_argument('--threads',type=int,default=2);p.add_argument('--seed',type=int,default=1812026);p.add_argument('--screen',type=int);p.add_argument('--confirm',type=int);p.add_argument('--game-screen',type=int);p.add_argument('--game-confirm',type=int);p.add_argument('--finalists',type=int,default=2);p.add_argument('--shim-screen',type=int,default=32);p.add_argument('--shim-confirm',type=int,default=200);p.add_argument('--plan-only',action='store_true');p.add_argument('--run',action='store_true');p.add_argument('--ai16-root',type=Path);p.add_argument('--gamer-run',type=Path,action='append');p.add_argument('--semantic-root',type=Path,default=REPORTS/'gamer-v1');p.add_argument('--gs03-lineage',nargs=5,type=Path);p.add_argument('--rewrite-steps',nargs='+',type=int,default=[100,200,300,400]);p.add_argument('--adapter',action='append',help='Explicit audit subset; omitted means all registered bindings');p.add_argument('--neutral-pilot',action='store_true',help='Screen all selected adapters unconditioned; no features, confirmation or shim runs; not qualification');p.add_argument('--max-new-cells',type=int,default=1000,help='Resumable per-invocation cap on new cache-cell attempts, not transformer forwards');p.add_argument('--pilot-cases',type=int,default=4,help='Maximum scored questions per adapter in neutral pilot; whole groups only')
    for k in ('dual-checkpoint','stage1-checkpoint','text-checkpoint','baseline','backbone','activation','format'):p.add_argument('--'+k,type=Path)
    a=p.parse_args(argv)
    for key,small,full in [('screen',4,200),('confirm',4,1000),('game_screen',1,12),('game_confirm',1,48)]:
        if getattr(a,key) is None:setattr(a,key,small if a.neutral_pilot else full)
    need(a.run!=a.plan_only,'CHOOSE_RUN_OR_PLAN_ONLY');need(all(getattr(a,k)>0 for k in ('screen','confirm','game_screen','game_confirm','finalists','shim_screen','shim_confirm','threads','max_new_cells','pilot_cases')),'POSITIVE_BUDGET');a.root=a.root.resolve();a.root.mkdir(parents=True,exist_ok=True)
    need(a.root!=ROOT and ROOT not in a.root.parents or REPORTS.resolve() in a.root.parents,'OUTPUT_SCOPE_USE_RUNTIME_REPORTS')
    with exclusive(a.root):
        from tools import nanojev_ai18_native as N
        N.execute(a)
if __name__=='__main__':main()
