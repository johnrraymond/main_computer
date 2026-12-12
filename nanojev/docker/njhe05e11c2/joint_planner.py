"""Finite stage-boundary DP; exact within the enumerated choices only."""
import json
from itertools import combinations
from functools import lru_cache
from joint_algebra import JointAlgebra
from planner import Model as LegacyModel,STAGES,schedule_id,compare_trace,build as old_build

class Model(JointAlgebra,LegacyModel):
    def __init__(self,node,choice):
        super().__init__(node,choice); self.ops=0
    def mul(self,x,y): self.ops+=1; return super().mul(x,y)
    def scale(self,x,v): self.ops+=1; return super().scale(x,v)

from planner import Value
from joint_math import joint_policy

def simulate(node,level,choice,reduced=True):
    POLICY=joint_policy(reduced)
    m=Model(node,choice); x=Value(level)
    if node=='exp_mask': x=m.lane_scale(m.estrin(x,POLICY['exp']),None)
    elif node=='initial': x=m.fast_normalize(x,POLICY['initial'],False)
    else:
        i=int(node[6:]); x=m.fast_normalize(x,POLICY['squares'][i],True)
        if i==5: x=m.ready(x,10)
    if x.level<3: raise ValueError('INVALID_STAGE_OUTPUT')
    return dict(node=node,input_level=level,output_level=x.level,bootstraps=m.boots,choice=choice,arithmetic_ops=m.ops)

def choices(node,reduced=True):
    POLICY=joint_policy(reduced)
    spec=POLICY['exp'] if node=='exp_mask' else POLICY['initial'] if node=='initial' else POLICY['squares'][int(node[6:])]
    d=spec['degree']; exp=node=='exp_mask'
    for basis in (('normalized',) if exp else ('normalized','fused')):
        for ev in ('estrin','powers','parity'):
            sites=['entry','coordinate']
            if not exp:
                if node.startswith('square'): sites+=['squared']
                if basis!='fused': sites+=['denominator']
                sites+=['numerator','inverse']
            # Only normalized powers have the established small-domain bound.
            sites += [f'power{p}' for p in (2,4,8) if p<=d]
            # Limit explicit refreshes to at most three sites per stage.
            for k in range(min(3,len(sites))+1):
                for c in combinations(sites,k): yield dict(basis=basis,eval=ev,sites=list(c))

def key(p):
    return (sum(r['bootstraps'] for r in p),sum(r['arithmetic_ops'] for r in p),sum(len(r['choice']['sites']) for r in p),json.dumps(p,sort_keys=True))

def search(reduced):
    states={5:[[]]}; transitions=0
    # Keep up to three genuinely different candidates at each level. The best
    # cost at each level is exact under the additive lexicographic objective.
    for n in STAGES:
        nxt={}
        for l,paths in states.items():
            for c in choices(n,reduced):
                try: row=simulate(n,l,c,reduced)
                except ValueError: continue
                transitions+=1
                for p in paths: nxt.setdefault(row['output_level'],[]).append(p+[row])
        states={}
        for l,ps in nxt.items():
            seen=set(); out=[]
            for p in sorted(ps,key=key):
                # Different arithmetic or stage trajectory, not merely redundant ready calls.
                sig=tuple((r['bootstraps'],r['output_level'],r['choice']['basis'],r['choice']['eval']) for r in p)
                if sig in seen: continue
                seen.add(sig); out.append(p)
                if len(out)==3: break
            states[l]=out
    paths=sorted([p for l,ps in states.items() if l>=10 for p in ps],key=key)
    if not paths: raise ValueError('NO_VALID_SCHEDULE')
    return paths,transitions

@lru_cache(maxsize=1)
def build():
    original,a=search(False); reduced,b=search(True)
    selected=[]; signatures=set()
    for path in reduced:
        if key(path)[0]>=10: break
        signature=tuple((r['bootstraps'],r['output_level'],r['choice']['basis'],r['choice']['eval']) for r in path)
        if signature in signatures: continue
        signatures.add(signature); selected.append(path)
        if len(selected)==3: break
    return dict(transitions=a+b,original_transitions=a,reduced_transitions=b,original_minimum_bootstraps=key(original[0])[0],minimum_bootstraps=key(reduced[0])[0],baseline_bootstraps=10,candidates={f'global_joint_{i}':dict(sha256=schedule_id(p),predicted_bootstraps=key(p)[0],stages=p) for i,p in enumerate(selected)})
