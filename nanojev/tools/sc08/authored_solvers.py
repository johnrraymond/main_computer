"""Offline solver programs supplied with the ten prompts, not live model output.

These implement standard structural algorithms from public problem laws. They
are frozen before holdout evaluation and distinct from calibration witnesses.
No reference programs, seeds or hidden verification functions are consulted.
"""
SOLVERS = {
'01-resonance': ('Modular reverse substitution', '''def solve(s,limit):
    x=[]
    for i in reversed(range(s["n"])):
        total=0
        for j in range(len(x)):
            total=total+s["rows"][i][i+1+j]*x[j]
        x=[(s["rhs"][i]-total)%3]+x
    return x
'''),
'02-osmosis': ('Prefix conservation', '''def solve(s,limit):
    p=[]
    for i in range(s["n"]):
        x=sum(s["balance"][:i+1])
        if x<0 or x>6:
            return []
        p=p+[x]
    return p
'''),
'03-symbiosis': ('Augmenting paths in a bipartite matching', '''def solve(s,limit):
    n=s["n"]
    p=[-1]*n
    owner=[-1]*n
    for root in range(n):
        queue=[root]
        parent=[-1]*n
        visited=[root]
        found=-1
        while len(queue)>0 and found<0:
            u=queue[0]
            queue=queue[1:]
            for a in s["compat"][u]:
                if parent[a]<0:
                    parent[a]=u
                    v=owner[a]
                    if v<0:
                        found=a
                        break
                    if v not in visited:
                        visited=visited+[v]
                        queue=queue+[v]
        if found<0:
            return []
        while found>=0:
            u=parent[found]
            old=p[u]
            p[u]=found
            owner[found]=u
            found=old
    return p
'''),
'04-polarity': ('Breadth-first bipartite coloring', '''def solve(s,limit):
    p=[-1]*s["n"]
    for root in range(len(p)):
        if p[root]<0:
            p[root]=0
            q=[root]
            while len(q)>0:
                u=q[0]
                q=q[1:]
                for e in s["edges"]:
                    v=-1
                    if e[0]==u:
                        v=e[1]
                    elif e[1]==u:
                        v=e[0]
                    if v>=0:
                        if p[v]<0:
                            p[v]=1-p[u]
                            q=q+[v]
                        elif p[v]==p[u]:
                            return []
    return p
'''),
'05-reserve': ('Dynamic programming over reachable totals with bit-mask provenance', '''def solve(s,limit):
    t=s["target"]
    masks=[-1]*(t+1)
    masks[0]=0
    for i in range(s["n"]):
        w=s["weights"][i]
        for j in reversed(range(t-w+1)):
            if masks[j]>=0 and masks[j+w]<0:
                masks[j+w]=masks[j]|(1<<i)
    if masks[t]<0:
        return []
    p=[]
    for i in range(s["n"]):
        p=p+[(masks[t]>>i)&1]
    return p
'''),
'06-succession': ('Topological sort using incoming dependency counts', '''def solve(s,limit):
    n=s["n"]
    degree=[0]*n
    for e in s["edges"]:
        degree[e[1]]=degree[e[1]]+1
    q=[]
    for i in range(n):
        if degree[i]==0:
            q=q+[i]
    p=[]
    while len(q)>0:
        u=q[0]
        q=q[1:]
        p=p+[u]
        for e in s["edges"]:
            if e[0]==u:
                v=e[1]
                degree[v]=degree[v]-1
                if degree[v]==0:
                    q=q+[v]
    return p
'''),
'07-umbrella': ('Earliest finishing interval hitting set', '''def solve(s,limit):
    remaining=s["intervals"]
    p=[]
    while len(remaining)>0:
        x=remaining[0][1]
        for e in remaining:
            x=min(x,e[1])
        p=p+[x]
        keep=[]
        for e in remaining:
            if not (e[0]<=x and x<=e[1]):
                keep=keep+[e]
        remaining=keep
    return p
'''),
'08-transit': ('Bellman-Ford distance relaxation with edge reconstruction', '''def solve(s,limit):
    n=s["n"]
    d=[1000000]*n
    prev=[-1]*n
    d[0]=0
    for k in range(n-1):
        changed=False
        for i in range(len(s["edges"])):
            e=s["edges"][i]
            if d[e[0]]+e[2]<d[e[1]]:
                d[e[1]]=d[e[0]]+e[2]
                prev[e[1]]=i
                changed=True
        if not changed:
            break
    p=[]
    u=n-1
    while u!=0:
        a=prev[u]
        if a<0:
            return []
        p=[a]+p
        u=s["edges"][a][0]
    return p
'''),
'09-mycelium': ('Prim minimum spanning tree', '''def solve(s,limit):
    seen=[0]
    p=[]
    while len(seen)<s["n"]:
        best=-1
        cost=1000000
        v=-1
        for i in range(len(s["edges"])):
            e=s["edges"][i]
            a=e[0] in seen
            b=e[1] in seen
            if a!=b and e[2]<cost:
                best=i
                cost=e[2]
                v=e[1] if a else e[0]
        if best<0:
            return []
        p=p+[best]
        seen=seen+[v]
    return p
'''),
'10-hysteresis': ('Solve each local inverse constraint from the terminal boundary', '''def solve(s,limit):
    p=[]
    nextval=s["terminal"]
    for i in reversed(range(s["n"])):
        found=-1
        for x in range(7):
            if (x+nextval*nextval)%7==s["offset"][i]:
                found=x
                break
        if found<0:
            return []
        p=[found]+p
        nextval=found
    return p
'''),
}
