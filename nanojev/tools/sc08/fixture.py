"""Hand-authored calibration only; never included in live invention prompts."""
COMPONENT = '''def initial(seed,n):
    matrix=[]
    target=[]
    for i in range(n):
        row=[]
        for j in range(n):
            seed=(seed*1664525+1013904223)%4294967296
            row=row+[0 if j<i else (1 if j==i else (seed>>30)&1)]
        matrix=matrix+[row]
        seed=(seed*1664525+1013904223)%4294967296
        target=target+[(seed>>30)&1]
    return {"matrix":matrix,"target":target,"bits":[]}
def actions(s):
    if len(s["bits"])==len(s["target"]):
        return []
    return [0,1]
def step(s,a):
    s["bits"]=s["bits"]+[a]
    return s
def goal(s):
    n=len(s["target"])
    if len(s["bits"])!=n:
        return False
    for i in range(n):
        v=0
        for j in range(n):
            v=v^(s["matrix"][i][j]&s["bits"][j])
        if v!=s["target"][i]:
            return False
    return True
def score(s):
    return 0
'''
VERIFIER = '''def verify(start,end):
    n=len(start["target"])
    b=end["bits"]
    if len(b)!=n:
        return False
    for i in range(n):
        v=0
        for j in range(n):
            v=v+start["matrix"][i][j]*b[j]
        if v%2!=start["target"][i]:
            return False
    return True
'''
SOLVER = '''def solve(s,limit):
    n=len(s["target"])
    b=[0]*n
    for i in range(n-1,-1,-1):
        v=s["target"][i]
        for j in range(i+1,n):
            v=v^(s["matrix"][i][j]&b[j])
        b[i]=v
    return b
'''
