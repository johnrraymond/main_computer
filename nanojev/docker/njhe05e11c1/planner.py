"""Finite stage-DAG search. Models observed nominal scale-56 operations only.
The live lowering must reproduce every selected stage transition before compile.
"""
from itertools import combinations
import hashlib,json
from global_algebra import GlobalAlgebra
from speed_math import policy

STAGES=('exp_mask','initial',*(f'square{i}' for i in range(6)))
POLICY=policy('coarse3')
class Value:
    def __init__(self,level): self.level=level

class Model(GlobalAlgebra):
    def __init__(self,node,choice): self.active=node; self.choice=choice; self.cache={}; self.boots=0
    def ready(self,x,need):
        if x.level>=need: return x
        if x.level<3: raise ValueError('INVALID_REFRESH_INPUT')
        if x not in self.cache:
            self.cache[x]=Value(17); self.boots+=1
        return self.cache[x]
    def scale(self,x,v): return Value(self.ready(x,4).level-1)
    def shift(self,x,v): return Value(x.level)
    def add(self,x,y): return Value(min(x.level,y.level))
    def mul(self,x,y): return Value(min(self.ready(x,6).level,self.ready(y,6).level)-3)
    def stride_sum(self,x,*args): return Value(self.ready(x,4).level-1)
    scaled_stride_sum=stride_sum
    lane_scale=scale

def simulate(node,level,choice):
    m=Model(node,choice); x=Value(level)
    if node=='exp_mask': x=m.lane_scale(m.estrin(x,POLICY['exp']),None)
    elif node=='initial': x=m.fast_normalize(x,POLICY['initial'],False)
    else:
        i=int(node[6:]); x=m.fast_normalize(x,POLICY['squares'][i],True)
        if i==5: x=m.ready(x,10)
    if x.level<3: raise ValueError('INVALID_STAGE_OUTPUT')
    return {'node':node,'input_level':level,'output_level':x.level,'bootstraps':m.boots,'choice':choice}

def choices(node):
    degree=POLICY['exp']['degree'] if node=='exp_mask' else POLICY['initial']['degree'] if node=='initial' else POLICY['squares'][int(node[6:])]['degree']
    sites=['entry','coordinate']+(['squared'] if node.startswith('square') else [])+[f'power{p}' for p in (2,4,8) if p<=degree]
    for fused in ([False] if node=='exp_mask' else [False,True]):
        for k in range(len(sites)+1):
            for c in combinations(sites,k): yield {'fused':fused,'sites':list(c)}

def path_key(p):
    # Minimize bootstrap count, then changed operations, then stable ordering.
    return (sum(x['bootstraps'] for x in p),sum(len(x['choice']['sites'])+int(x['choice']['fused']) for x in p),sum(int(x['choice']['fused']) for x in p),json.dumps(p,sort_keys=True))

def distinct(paths,limit):
    seen=set(); out=[]
    for p in sorted(paths,key=path_key):
        signature=tuple((x['output_level'],x['bootstraps']) for x in p)
        if signature in seen: continue
        seen.add(signature); out.append(p)
        if len(out)>=limit: break
    return out

def search(limit=4,allow_fused=True):
    # At stage boundaries the only live changing value is the packed probability
    # at fixed scale; the carried V and Q/K inputs are unchanged. The refresh
    # cache is reset per stage. Retain several distinct paths per output level.
    states={5:[[]]}; transitions=0
    for n in STAGES:
        next_states={}
        for l,paths in states.items():
            for c in choices(n):
                if c['fused'] and not allow_fused: continue
                row=simulate(n,l,c); transitions+=1
                for p in paths: next_states.setdefault(row['output_level'],[]).append(p+[row])
        states={l:distinct(ps,limit) for l,ps in next_states.items()}
    paths=sorted([p for l,ps in states.items() if l>=10 for p in ps],key=path_key)
    return distinct([p for p in paths if path_key(p)[0]<13],limit),transitions

def control_path():
    l=5; rows=[]
    for n in STAGES:
        r=simulate(n,l,{'fused':False,'sites':[]}); rows.append(r); l=r['output_level']
    return rows

def compare_trace(path,row):
    actual={n['node']:n for n in row['nodes']}
    if [x['node'] for x in path]!=list(STAGES) or actual['pack_scores']['output_levels']!=[path[0]['input_level']]: return False
    if any(a['output_level']!=b['input_level'] for a,b in zip(path,path[1:])): return False
    return all(actual[x['node']]['bootstrap_calls']==x['bootstraps'] and actual[x['node']]['output_levels']==[x['output_level']] for x in path) and sum(x['bootstraps'] for x in path)==row['bootstrap_calls'] and all(n['bootstrap_calls']==0 for n in row['nodes'] if n['node'] not in STAGES)

def schedule_id(path): return hashlib.sha256(json.dumps(path,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def build():
    # Keep both a pure-refresh option and the best mixed options; avoid all
    # raw-polynomial rewrites and unscaled-score packing changes.
    pure,a=search(3,False); mixed,b=search(4,True)
    unique={}
    for p in pure[:1]+mixed[:2]:
        unique.setdefault(schedule_id(p),p)
    return {'control':control_path(),'transitions':a+b,'candidates':{f'global_{i}':{'sha256':schedule_id(p),'predicted_bootstraps':path_key(p)[0],'stages':p} for i,p in enumerate(unique.values())}}
