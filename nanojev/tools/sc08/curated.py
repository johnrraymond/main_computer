"""Ten authored, executable semantic challenges. Witnesses are calibration only.
Each challenge supplies public laws, a distinct independent terminal verifier,
and a constructive solver. The solver prompt never includes the latter two.
"""
from dataclasses import dataclass

@dataclass(frozen=True)
class Challenge:
    id: str
    bucket: tuple
    title: str
    prompt: str
    source: str
    verifier: str
    witness: str

RNG='''def nextseed(x):
    return (x*1664525+1013904223)%4294967296
'''
# Fixed-length action programs. All legal values are public. Score is derived
# from actual partial consequences, not a planted answer or withheld feedback.
def sequential(initial, values, progress, goal):
    return RNG+initial+f'''\ndef actions(s):
    if len(s["p"])>=s["n"]:
        return []
    return {values}
def step(s,a):
    s["p"]=s["p"]+[a]
    return s
'''+progress+goal

# 01: reverse-dependent linear network, solved via modular elimination.
linear_init='''def initial(seed,n):
    rows=[]
    rhs=[]
    for i in range(n):
        r=[]
        for j in range(n):
            seed=nextseed(seed)
            r=r+[0 if j<i else (1 if j==i else (seed>>24)%3)]
        rows=rows+[r]
        seed=nextseed(seed)
        rhs=rhs+[(seed>>24)%3]
    return {"n":n,"rows":rows,"rhs":rhs,"p":[]}
'''
linear_score='''def score(s):
    p=s["p"]
    k=len(p)
    good=0
    bad=0
    for i in range(s["n"]):
        v=0
        pending=False
        for j in range(s["n"]):
            a=s["rows"][i][j]
            if j<k:
                v=v+a*p[j]
            elif a!=0:
                pending=True
        if not pending:
            if v%3==s["rhs"][i]:
                good=good+1
            else:
                bad=bad+1
    return good-bad*3
'''
linear_goal='''def goal(s):
    return len(s["p"])==s["n"] and score(s)==s["n"]
'''
linear_v='''def verify(start,end):
    p=end["p"]
    if len(p)!=start["n"]:
        return False
    for i in range(start["n"]):
        v=0
        for j in range(len(p)):
            v=v+start["rows"][i][j]*p[j]
        if (v-start["rhs"][i])%3!=0:
            return False
    return True
'''
linear_w='''def solve(s,limit):
    n=s["n"]
    p=[0]*n
    for i in range(n-1,-1,-1):
        v=s["rhs"][i]
        for j in range(i+1,n):
            v=v-s["rows"][i][j]*p[j]
        p[i]=v%3
    return p
'''
# 02: material balancing on a line, direct cumulative calculation.
flow_i='''def initial(seed,n):
    b=[]
    prev=0
    for i in range(n):
        seed=nextseed(seed)
        x=(seed>>24)%7
        b=b+[x-prev]
        prev=x
    return {"n":n,"balance":b,"outlet":prev,"p":[]}
'''
flow_s='''def score(s):
    prev=0
    error=0
    for i in range(len(s["p"])):
        x=s["p"][i]
        error=error+abs(x-prev-s["balance"][i])
        prev=x
    return len(s["p"])-error*4
'''
flow_g='''def goal(s):
    return len(s["p"])==s["n"] and score(s)==s["n"] and s["p"][-1]==s["outlet"]
'''
flow_v='''def verify(start,end):
    p=end["p"]
    if len(p)!=start["n"] or p[-1]!=start["outlet"]:
        return False
    v=0
    for i in range(len(p)):
        v=v+start["balance"][i]
        if v!=p[i]:
            return False
    return True
'''
flow_w='''def solve(s,limit):
    p=[]
    v=0
    for b in s["balance"]:
        v=v+b
        p=p+[v]
    return p
'''
# 03: compatible assignments (nested sets in random order).
match_i='''def initial(seed,n):
    order=range(n)
    for i in range(n-1,0,-1):
        seed=nextseed(seed)
        j=(seed>>8)%(i+1)
        x=order[i]
        order[i]=order[j]
        order[j]=x
    jobs=[]
    for i in range(n):
        jobs=jobs+[order[:i+1]]
    for i in range(n-1,0,-1):
        seed=nextseed(seed)
        j=(seed>>8)%(i+1)
        x=jobs[i]
        jobs[i]=jobs[j]
        jobs[j]=x
    return {"n":n,"compat":jobs,"p":[]}
'''
match_s='''def actions(s):
    k=len(s["p"])
    if k>=s["n"]:
        return []
    r=[]
    for a in s["compat"][k]:
        if a not in s["p"]:
            r=r+[a]
    return r
def step(s,a):
    s["p"]=s["p"]+[a]
    return s
def score(s):
    k=len(s["p"])
    dead=0
    for i in range(k,s["n"]):
        free=0
        for a in s["compat"][i]:
            if a not in s["p"]:
                free=free+1
        if free==0:
            dead=dead+1
    return k-dead*4
def goal(s):
    return len(s["p"])==s["n"]
'''
match_v='''def verify(start,end):
    p=end["p"]
    if len(p)!=start["n"]:
        return False
    for i in range(len(p)):
        if p[i] not in start["compat"][i] or p[i] in p[:i]:
            return False
    return True
'''
match_w='''def solve(s,limit):
    n=s["n"]
    p=[-1]*n
    used=[]
    for k in range(1,n+1):
        for i in range(n):
            if len(s["compat"][i])==k:
                for a in s["compat"][i]:
                    if a not in used:
                        p[i]=a
                        used=used+[a]
                        break
    return p
'''
# 04: 2-color resource compatibility, connected graph with known planted partition.
color_i='''def initial(seed,n):
    order=range(n)
    for i in range(n-1,0,-1):
        seed=nextseed(seed)
        j=(seed>>8)%(i+1)
        v=order[i]
        order[i]=order[j]
        order[j]=v
    edges=[]
    for i in range(n-1):
        edges=edges+[[order[i],order[i+1]]]
    for i in range(n//2):
        seed=nextseed(seed)
        j=((seed>>8)%(n//2))*2+1
        edges=edges+[[order[2*i],order[j]]]
    return {"n":n,"edges":edges,"p":[]}
'''
color_s='''def score(s):
    p=s["p"]
    good=0
    bad=0
    for e in s["edges"]:
        if max(e)<len(p):
            if p[e[0]]!=p[e[1]]:
                good=good+1
            else:
                bad=bad+1
    return good-bad*4
'''
color_g='''def goal(s):
    return len(s["p"])==s["n"] and score(s)==len(s["edges"])
'''
color_v='''def verify(start,end):
    p=end["p"]
    if len(p)!=start["n"]:
        return False
    for e in start["edges"]:
        if p[e[0]]+p[e[1]]!=1:
            return False
    return True
'''
color_w='''def solve(s,limit):
    p=[-1]*s["n"]
    p[0]=0
    for k in range(s["n"]):
        for e in s["edges"]:
            a=e[0]
            b=e[1]
            if p[a]!=-1:
                p[b]=1-p[a]
            elif p[b]!=-1:
                p[a]=1-p[b]
    return p
'''
# 05: subset-sum reserve packaging with bounded integer weights.
subset_i='''def initial(seed,n):
    w=[]
    target=0
    for i in range(n):
        seed=nextseed(seed)
        a=1+(seed>>24)%13
        w=w+[a]
        seed=nextseed(seed)
        if (seed>>24)%2==1 or i==0:
            target=target+a
    return {"n":n,"weights":w,"target":target,"p":[]}
'''
subset_s='''def score(s):
    v=0
    for i in range(len(s["p"])):
        v=v+s["weights"][i]*s["p"][i]
    return -abs(s["target"]-v)
'''
subset_g='''def goal(s):
    return len(s["p"])==s["n"] and score(s)==0
'''
subset_v='''def verify(start,end):
    p=end["p"]
    if len(p)!=start["n"]:
        return False
    a=[]
    for i in range(len(p)):
        if p[i]==1:
            a=a+[start["weights"][i]]
    return sum(a)==start["target"]
'''
subset_w='''def solve(s,limit):
    t=s["target"]
    n=s["n"]
    reach=[-1]*(t+1)
    reach[0]=-2
    for i in range(n):
        w=s["weights"][i]
        for j in range(t,w-1,-1):
            if reach[j]==-1 and reach[j-w]!=-1:
                reach[j]=i
    p=[0]*n
    while t>0:
        i=reach[t]
        if i<0:
            return []
        p[i]=1
        t=t-s["weights"][i]
    return p
'''
# 06: precedence scheduling, public dependency graph and variable job lengths.
order_i='''def initial(seed,n):
    perm=range(n)
    for i in range(n-1,0,-1):
        seed=nextseed(seed)
        j=(seed>>8)%(i+1)
        v=perm[i]
        perm[i]=perm[j]
        perm[j]=v
    edges=[]
    for i in range(1,n):
        seed=nextseed(seed)
        edges=edges+[[perm[(seed>>8)%i],perm[i]]]
        if i>2:
            edges=edges+[[perm[i-2],perm[i]]]
    return {"n":n,"edges":edges,"p":[]}
'''
order_s='''def actions(s):
    r=[]
    for a in range(s["n"]):
        if a not in s["p"]:
            r=r+[a]
    return r
def step(s,a):
    s["p"]=s["p"]+[a]
    return s
def score(s):
    p=s["p"]
    bad=0
    for i in range(len(p)):
        for e in s["edges"]:
            if e[1]==p[i] and e[0] not in p[:i]:
                bad=bad+1
    return len(p)-bad*4
def goal(s):
    return len(s["p"])==s["n"] and score(s)==s["n"]
'''
order_v='''def verify(start,end):
    p=end["p"]
    if sorted(p)!=range(start["n"]):
        return False
    pos=[0]*len(p)
    for i in range(len(p)):
        pos[p[i]]=i
    for e in start["edges"]:
        if pos[e[0]]>=pos[e[1]]:
            return False
    return True
'''
order_w='''def solve(s,limit):
    p=[]
    for k in range(s["n"]):
        for a in range(s["n"]):
            if a not in p:
                ok=True
                for e in s["edges"]:
                    if e[1]==a and e[0] not in p:
                        ok=False
                if ok:
                    p=p+[a]
                    break
    return p
'''
# 07: minimum interval coverage. Threshold is a known feasible interval packing size.
interval_i='''def initial(seed,n):
    intervals=[]
    groups=(n+2)//3
    for i in range(groups):
        x=i*4
        intervals=intervals+[[x,x+1],[x+1,x+3]]
        seed=nextseed(seed)
        intervals=intervals+[[x+(seed>>24)%2,x+2]]
    return {"n":n,"intervals":intervals,"cap":groups,"p":[]}
'''
interval_s='''def actions(s):
    if len(s["p"])>=s["cap"]:
        return []
    r=[]
    for a in range(s["cap"]*4):
        if a not in s["p"]:
            r=r+[a]
    return r
def step(s,a):
    s["p"]=s["p"]+[a]
    return s
def score(s):
    count=0
    for e in s["intervals"]:
        for a in s["p"]:
            if e[0]<=a<=e[1]:
                count=count+1
                break
    return count
def goal(s):
    return len(s["p"])<=s["cap"] and score(s)==len(s["intervals"])
'''
interval_v='''def verify(start,end):
    if len(end["p"])>start["cap"]:
        return False
    for e in start["intervals"]:
        ok=False
        for a in end["p"]:
            if a>=e[0] and a<=e[1]:
                ok=True
        if not ok:
            return False
    return True
'''
interval_w='''def solve(s,limit):
    intervals=[]
    for e in s["intervals"]:
        intervals=intervals+[[e[1],e[0]]]
    p=[]
    last=-1
    for e in sorted(intervals):
        if last<e[1]:
            last=e[0]
            p=p+[last]
    return p
'''
# 08: route budget on a layered weighted directed acyclic graph.
route_i='''def initial(seed,n):
    edges=[]
    for i in range(n-1):
        seed=nextseed(seed)
        edges=edges+[[i,i+1,1+(seed>>24)%5]]
        if i+2<n:
            seed=nextseed(seed)
            edges=edges+[[i,i+2,1+(seed>>24)%9]]
    d=[999]*n
    d[0]=0
    for e in edges:
        d[e[1]]=min(d[e[1]],d[e[0]]+e[2])
    return {"n":n,"edges":edges,"cap":d[n-1],"p":[],"at":0,"cost":0}
'''
route_s='''def actions(s):
    r=[]
    for i in range(len(s["edges"])):
        if s["edges"][i][0]==s["at"]:
            r=r+[i]
    return r
def step(s,a):
    e=s["edges"][a]
    s["p"]=s["p"]+[a]
    s["at"]=e[1]
    s["cost"]=s["cost"]+e[2]
    return s
def score(s):
    return s["at"]*3-s["cost"]*2
def goal(s):
    return s["at"]==s["n"]-1 and s["cost"]<=s["cap"]
'''
route_v='''def verify(start,end):
    at=0
    cost=0
    for a in end["p"]:
        e=start["edges"][a]
        if e[0]!=at:
            return False
        at=e[1]
        cost=cost+e[2]
    return at==start["n"]-1 and cost<=start["cap"]
'''
route_w='''def solve(s,limit):
    d=[999]*s["n"]
    prev=[-1]*s["n"]
    d[0]=0
    for i in range(len(s["edges"])):
        e=s["edges"][i]
        v=d[e[0]]+e[2]
        if v<d[e[1]]:
            d[e[1]]=v
            prev[e[1]]=i
    at=s["n"]-1
    p=[]
    while at>0:
        a=prev[at]
        p=[a]+p
        at=s["edges"][a][0]
    return p
'''
# 09: spanning network with tight construction budget, permuted cheap path.
span_i='''def initial(seed,n):
    order=range(n)
    for i in range(n-1,0,-1):
        seed=nextseed(seed)
        j=(seed>>8)%(i+1)
        v=order[i]
        order[i]=order[j]
        order[j]=v
    edges=[]
    cap=0
    for i in range(n-1):
        seed=nextseed(seed)
        c=1+(seed>>24)%3
        cap=cap+c
        edges=edges+[[order[i],order[i+1],c]]
        if i+2<n:
            seed=nextseed(seed)
            edges=edges+[[order[i],order[i+2],5+(seed>>24)%5]]
    for i in range(len(edges)-1,0,-1):
        seed=nextseed(seed)
        j=(seed>>8)%(i+1)
        v=edges[i]
        edges[i]=edges[j]
        edges[j]=v
    return {"n":n,"edges":edges,"cap":cap,"p":[],"groups":range(n),"cost":0}
'''
span_s='''def actions(s):
    r=[]
    if len(s["p"])>=s["n"]-1:
        return r
    for i in range(len(s["edges"])):
        e=s["edges"][i]
        if s["groups"][e[0]]!=s["groups"][e[1]]:
            r=r+[i]
    return r
def step(s,a):
    e=s["edges"][a]
    x=s["groups"][e[0]]
    y=s["groups"][e[1]]
    for i in range(s["n"]):
        if s["groups"][i]==y:
            s["groups"][i]=x
    s["cost"]=s["cost"]+e[2]
    s["p"]=s["p"]+[a]
    return s
def score(s):
    return len(s["p"])*5-s["cost"]
def goal(s):
    return len(s["p"])==s["n"]-1 and s["cost"]<=s["cap"]
'''
span_v='''def verify(start,end):
    p=end["p"]
    if len(p)!=start["n"]-1:
        return False
    cost=0
    for a in p:
        cost=cost+start["edges"][a][2]
    seen=[0]
    for k in range(start["n"]):
        for a in p:
            e=start["edges"][a]
            if e[0] in seen and e[1] not in seen:
                seen=seen+[e[1]]
            if e[1] in seen and e[0] not in seen:
                seen=seen+[e[0]]
    return len(seen)==start["n"] and cost<=start["cap"]
'''
span_w='''def solve(s,limit):
    ranked=[]
    for i in range(len(s["edges"])):
        ranked=ranked+[[s["edges"][i][2],i]]
    group=range(s["n"])
    p=[]
    for r in sorted(ranked):
        i=r[1]
        e=s["edges"][i]
        x=group[e[0]]
        y=group[e[1]]
        if x!=y:
            p=p+[i]
            for j in range(len(group)):
                if group[j]==y:
                    group[j]=x
    return p
'''
# 10: reversible nonlinear register chain over a prime field. Distinct from linear
# network: reverse invertible transformations with nonlinearity in next value.
register_i='''def initial(seed,n):
    offset=[]
    for i in range(n):
        seed=nextseed(seed)
        offset=offset+[(seed>>24)%7]
    seed=nextseed(seed)
    terminal=(seed>>24)%7
    return {"n":n,"offset":offset,"terminal":terminal,"p":[]}
'''
register_s='''def score(s):
    p=s["p"]
    good=0
    bad=0
    for i in range(len(p)-1):
        if (p[i]+p[i+1]*p[i+1])%7==s["offset"][i]:
            good=good+1
        else:
            bad=bad+1
    if len(p)==s["n"]:
        if (p[-1]+s["terminal"]*s["terminal"])%7==s["offset"][-1]:
            good=good+1
        else:
            bad=bad+1
    return good-bad*4
'''
register_g='''def goal(s):
    return len(s["p"])==s["n"] and score(s)==s["n"]
'''
register_v='''def verify(start,end):
    p=end["p"]
    if len(p)!=start["n"]:
        return False
    x=start["terminal"]
    for i in range(len(p)-1,-1,-1):
        if (start["offset"][i]-x*x)%7!=p[i]:
            return False
        x=p[i]
    return True
'''
register_w='''def solve(s,limit):
    p=[0]*s["n"]
    x=s["terminal"]
    for i in range(s["n"]-1,-1,-1):
        x=(s["offset"][i]-x*x)%7
        p[i]=x
    return p
'''

CHALLENGES=(
Challenge('01-resonance',('resonance','inheritance','lattice','treaty'),'Resonance lattice','Configure an alien power lattice. Each setting is 0, 1 or 2. Every row constrains a modular sum of settings. All equations must hold simultaneously. A working lattice qualifies an industrial expansion.',sequential(linear_init,'[0,1,2]',linear_score,linear_goal),linear_v,linear_w),
Challenge('02-osmosis',('osmosis','debt','canal','equilibrium'),'Closed resource cascade','Allocate integer flow along a line of industrial nodes, respecting each local surplus or deficit and the required terminal outflow. No flow may exceed 6 units.',sequential(flow_i,'range(7)',flow_s,flow_g),flow_v,flow_w),
Challenge('03-symbiosis',('symbiosis','guild','key','migration'),'Specialist exchange','Assign one distinct specialist to each installation from its public compatibility list. All installations must be staffed. A locally attractive assignment can block another installation.',RNG+match_i+match_s,match_v,match_w),
Challenge('04-polarity',('polarity','membrane','rivalry','bridge'),'Antiphase infrastructure','Assign one of two operating phases to every site. Each linked pair must have opposite phases; the network must operate without interference.',sequential(color_i,'[0,1]',color_s,color_g),color_v,color_w),
Challenge('05-reserve',('reserve','granularity','famine','cargo'),'Exact reserve manifest','Select whole cargo lots, each available once, whose combined mass equals the exact required reserve. Partial lots are not permitted.',sequential(subset_i,'[0,1]',subset_s,subset_g),subset_v,subset_w),
Challenge('06-succession',('succession','ritual','chronology','embargo'),'Commissioning order','Commission every installation once, in an order satisfying all public prerequisites. A premature commissioning invalidates the program.',RNG+order_i+order_s,order_v,order_w),
Challenge('07-umbrella',('umbrella','spectrum','overlap','sanctuary'),'Relay coverage','Place at most the available number of relays at integer sites so that every service interval contains a relay. A relay can cover several intervals.',RNG+interval_i+interval_s,interval_v,interval_w),
Challenge('08-transit',('transit','latency','toll','estuary'),'Energy-constrained corridor','Select directed transport edges from the initial node to the destination without exceeding the public energy reserve. Each edge has its own cost.',RNG+route_i+route_s,route_v,route_w),
Challenge('09-mycelium',('mycelium','frugality','conduit','federation'),'Federated supply network','Construct a connected acyclic supply network linking every installation within the available construction budget. Edge construction prices are public.',RNG+span_i+span_s,span_v,span_w),
Challenge('10-hysteresis',('hysteresis','memory','curvature','succession'),'Nonlinear memory cascade','Set a chain of nonlinear control registers. Every register must satisfy its local quadratic relationship to the following register, including the fixed terminal condition.',sequential(register_i,'range(7)',register_s,register_g),register_v,register_w),
)
