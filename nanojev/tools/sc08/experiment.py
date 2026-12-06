"""Shared deterministic oracle and independently replayed solver competition."""
import hashlib, json, random, time, heapq
from .vm import Program, Meter, Limit, GuestError, clone

REQUIRED={'initial':2,'actions':1,'step':2,'goal':1,'score':1}
def canonical(x): return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)
def digest(x): return hashlib.sha256(canonical(x).encode()).hexdigest()

class Component:
    def __init__(self, source, verifier):
        self.program=Program(source,REQUIRED)
        self.verifier=Program(verifier,{'verify':2});self.vm_steps=0
    def call(self,name,*args):
        m=Meter(100000,2)
        try:return self.program.call(name,list(args),m)
        finally:self.vm_steps+=m.spent
    def initial(self,seed,n):
        s=self.call('initial',seed,n); canonical(s);return s
    def legal(self,s):
        a=self.call('actions',s)
        if type(a)!=list or len(a)>64 or len({canonical(x) for x in a})!=len(a):raise GuestError('actions must be unique list of <=64 JSON values')
        return a
    def step(self,s,a):return self.call('step',s,a)
    def won(self,s):
        b=self.call('goal',s)
        if type(b)!=bool:raise GuestError('goal must return bool')
        return b
    def value(self,s):
        v=self.call('score',s)
        if type(v)!=int:raise GuestError('score must return integer')
        return v
    def verify(self,start,end):
        b=self.verifier.call('verify',[start,end],Meter(100000,2))
        if type(b)!=bool:raise GuestError('verify must return bool')
        return b
    def replay(self,start,plan,max_steps):
        if type(plan)!=list or len(plan)>max_steps:return False,'plan must be bounded list',None
        s=clone(start)
        for i,a in enumerate(plan):
            if self.won(s):return False,f'extra action after goal at {i}',s
            if canonical(a) not in {canonical(x) for x in self.legal(s)}:return False,f'illegal action at {i}: {canonical(a)}',s
            s=self.step(s,a)
        a,b=self.won(s),self.verify(start,s)
        if a!=b:raise GuestError(f'VERIFIER_DISAGREEMENT goal={a} independent={b}')
        return a, 'verified' if a else 'goal unmet',s
    def audit(self,seeds,sizes):
        probes=0; terminal=0
        for seed in seeds:
            for n in sizes:
                start=self.initial(seed,n);s=clone(start);rng=random.Random(seed+n)
                if canonical(start)!=canonical(self.initial(seed,n)):raise GuestError('nondeterministic initial')
                if self.won(start) or self.verify(start,start):raise GuestError('trivial initial goal')
                for _ in range(min(2*n,48)):
                    before=canonical(s);a=self.legal(s);v=self.value(s);g=self.won(s)
                    if g!=self.verify(start,s):raise GuestError('goal/independent verifier disagreement')
                    if a!=self.legal(s) or v!=self.value(s) or g!=self.won(s) or before!=canonical(s):raise GuestError('nondeterministic or mutating query')
                    probes+=1
                    if g or not a: terminal+=1;break
                    act=rng.choice(a);next_s=self.step(s,act)
                    if canonical(next_s)!=canonical(self.step(s,act)) or before!=canonical(s):raise GuestError('non-deterministic or mutating step')
                    s=next_s
                if self.won(s)!=self.verify(start,s):raise GuestError('terminal verifier disagreement')
        return {'probes':probes,'terminalTraces':terminal}

class Oracle:
    def __init__(self,c,budget,seconds):
        self.c=c;self.budget=budget;self.calls=0;self.counts={};self.deadline=time.monotonic()+seconds
    def invoke(self,name,*args):
        if self.calls>=self.budget:raise Limit('oracle budget exhausted')
        if time.monotonic()>self.deadline:raise Limit('wall budget exhausted')
        self.calls+=1;self.counts[name]=self.counts.get(name,0)+1
        result=getattr(self.c,name)(*args)
        if time.monotonic()>self.deadline:raise Limit('wall budget exhausted')
        return result
    def legal(self,s):return self.invoke('legal',s)
    def transition(self,s,a):
        # All methods pay for legality on transition. Never trust a solver-supplied action.
        if canonical(a) not in {canonical(x) for x in self.legal(s)}:raise GuestError('oracle illegal action')
        return self.invoke('step',s,a)
    def value(self,s):return self.invoke('value',s)
    def won(self,s):return self.invoke('won',s)
    def bindings(self):return {k:getattr(self,k) for k in ('legal','transition','value','won')}

def search(mode,s,o,horizon,seed,width):
    rng=random.Random(seed);best=[];bestv=-float('inf')
    def remember(v,path):
        nonlocal best,bestv
        if v>bestv:best,bestv=path,v
    try:
        if mode=='random':
            while o.calls<o.budget:
                q=s;path=[]
                for _ in range(horizon):
                    a=o.legal(q)
                    if not a:break
                    a=rng.choice(a);q=o.transition(q,a);path=path+[a]
                    if o.won(q):return path,'found'
                    remember(o.value(q),path)
                if not path:break
        elif mode=='best_first':
            frontier=[(0,0,0,s,[])];serial=0;seen={canonical(s)}
            while frontier:
                _,_,_,q,path=heapq.heappop(frontier)
                if len(path)>=horizon:continue
                for a in o.legal(q):
                    r=o.transition(q,a);p=path+[a]
                    if o.won(r):return p,'found'
                    k=canonical(r)
                    if k in seen:continue
                    seen.add(k);v=o.value(r);remember(v,p);serial+=1
                    heapq.heappush(frontier,(-v,-len(p),serial,r,p))
                if len(frontier)>2048:frontier=heapq.nsmallest(2048,frontier);heapq.heapify(frontier)
        else:
            frontier=[(s,[])];seen=set()
            for _ in range(horizon):
                nxt=[]
                for q,path in frontier:
                    for a in o.legal(q):
                        r=o.transition(q,a);p=path+[a]
                        if o.won(r):return p,'found'
                        k=canonical(r)
                        if k in seen:continue
                        seen.add(k);v=o.value(r);remember(v,p);nxt.append((v,rng.random(),r,p))
                if not nxt:break
                nxt.sort(key=lambda x:(-x[0],x[1]));frontier=[(r,p) for _,_,r,p in nxt[:width]]
    except Limit as e:return best,str(e)
    return best,'search exhausted'

def trial(c,mode,seed,n,budget,horizon,source=None,seconds=15,solver_fuel=2500000):
    start=c.initial(seed,n);o=Oracle(c,budget,seconds);t=time.monotonic();fuel=0;plan=[];error=None;reason='';base_steps=c.vm_steps;oracle_steps=0;replay_seconds=0
    try:
        if source is not None:
            meter=Meter(solver_fuel,seconds)
            try:plan=Program(source,{'solve':2}).call('solve',[start,horizon],meter,o.bindings())
            finally:fuel=meter.spent
            reason='synthesized plan'
        elif mode in ('random','beam','beam_wide','beam_expanded','best_first','broad_small'):
            plan,reason=search(mode,start,o,horizon,seed,{'beam':8,'beam_wide':64,'beam_expanded':64,'broad_small':2048}.get(mode,8))
        else:raise GuestError('missing solver code')
        elapsed=time.monotonic()-t;oracle_steps=c.vm_steps-base_steps
        if elapsed>seconds:raise Limit('wall budget exhausted')
        replay_started=time.monotonic();ok,replay_reason,end=c.replay(start,plan,horizon);replay_seconds=time.monotonic()-replay_started
    except Exception as e:
        elapsed=time.monotonic()-t;oracle_steps=c.vm_steps-base_steps;ok=False;end=None;replay_reason='not verified';error=f'{type(e).__name__}: {e}'
    return {'method':mode,'seed':seed,'size':n,'budget':budget,'success':ok,'reason':reason,'replay':replay_reason,'error':error,'oracleCalls':o.calls,'oracleBreakdown':o.counts,'vmInstructions':fuel,'oracleVmInstructions':oracle_steps,'replaySeconds':round(replay_seconds,6),'seconds':round(elapsed,6),'plan':plan,'finalHash':digest(end) if end is not None else None}
