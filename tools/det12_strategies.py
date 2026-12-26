"""Search policies use only committed claims and paid observations."""
import math
import random
import time


def split(lo, hi, parts):
    k = min(parts, hi - lo)
    return [(lo + (hi-lo)*i//k, lo + (hi-lo)*(i+1)//k) for i in range(k)]


class Trial:
    def __init__(self, claims, scorer, budget, calibration, seed, cap=64, tolerance=1e-5):
        self.claims = tuple(claims)
        self.n = len(claims)
        self.scorer, self.budget, self.cap = scorer, budget, cap
        self.cal = sorted(calibration)
        self.rng = random.Random(seed)
        self.tolerance = tolerance
        self.seconds = 0.
        self.observed = {}
        self.audited = set()
        self.events = []
        self.flag = None
        self.wall_start = None

    @property
    def active(self):
        return self.flag is None and (time.perf_counter()-self.wall_start if self.wall_start is not None else self.seconds) < self.budget

    def query(self, lo, hi, batch, audit=False):
        if not self.active:
            return False
        vals, seconds, prompt, replay = self.scorer(lo, hi, batch, audit)
        if len(vals) != hi-lo or seconds < 0 or not math.isfinite(seconds) or not all(map(math.isfinite, vals)):
            raise ValueError("invalid scorer result")
        self.seconds = (time.perf_counter()-self.wall_start if self.wall_start is not None else self.seconds+seconds)
        diffs = [self.claims[i] - value for i, value in zip(range(lo, hi), vals)]
        if audit:
            self.audited.update(range(lo, hi))
            self.flag = next((i for i,d in zip(range(lo,hi),diffs) if abs(d)>self.tolerance), None)
        else:
            self.observed.update(zip(range(lo,hi), diffs))
        self.events.append(dict(lo=lo, hi=hi, batch=batch, audit=audit,
            seconds=seconds, elapsed=self.seconds, prompt_tokens=prompt, replay_tokens=replay,
            scored_tokens=hi-lo, signed_sum_nats=math.fsum(diffs),
            abs_sum_nats=math.fsum(map(abs,diffs)), max_abs_nats=max(map(abs,diffs)),
            discrepancies_nats=diffs, flag=self.flag))
        return True

    def surprise(self, discrepancy):
        # Empirical tail rank, NOT an independent probability/evidence product.
        import bisect
        q = (1+len(self.cal)-bisect.bisect_left(self.cal,abs(discrepancy)))/(len(self.cal)+1)
        return -math.log2(q)

    def rank(self, region):
        lo, hi = region
        # Rank regions with both localized and accumulated anomaly. Do not
        # interpret the dependent sum as bits of verified information.
        vals = [self.surprise(self.observed[i]) for i in range(lo,hi) if i in self.observed]
        return (max(vals,default=0.), math.fsum(vals)/max(1,len(vals)))

    def audit_ranked(self, indices):
        for i in sorted(set(indices)-self.audited,
                        key=lambda i:(-self.surprise(self.observed.get(i,0.)),i)):
            if not self.query(i,i+1,1,True):
                break

    def result(self):
        if self.wall_start is not None: self.seconds=time.perf_counter()-self.wall_start
        return dict(seconds=self.seconds, flag=self.flag, audited=len(self.audited),
            screened=len(self.observed), target_evaluations=sum(e["scored_tokens"] for e in self.events),
            replay_tokens=sum(e["replay_tokens"] for e in self.events),
            prompt_tokens=sum(e["prompt_tokens"] for e in self.events), events=self.events)


def serial(t):
    # Full exact pass, stopping only at a discrepant token or budget.
    for i in range(t.n):
        if not t.query(i,i+1,1,True): break


def random_audit(t):
    order=list(range(t.n)); t.rng.shuffle(order)
    for i in order:
        if not t.query(i,i+1,1,True): break


def fixed(t):
    if t.query(0,t.n,t.cap):
        t.audit_ranked(range(t.n))


def exponential(t, adaptive=False):
    lo, size = 0, 1
    while lo<t.n and t.active:
        hi=min(t.n,lo+size)
        if not t.query(lo,hi,size): break
        if adaptive:
            # The accumulator is within the newly observed region; it is a
            # scheduling directive, not a statistical adjudication threshold.
            s=[t.surprise(t.observed[i]) for i in range(lo,hi)]
            if max(s)>=3 or math.fsum(s)>=8:
                t.audit_ranked(range(lo,hi))
                size=max(1,size//2)
            else:
                size=min(t.cap,size*2)
        else:
            size=min(t.cap,size*2)
        lo=hi
    t.audit_ranked(t.observed)


def binary(t, adaptive=False):
    if not t.query(0,t.n,t.cap): return
    queue=[(0,t.n)]
    while queue and t.active:
        # Both halves already have observations from the parent. Re-score
        # only the chosen half, with smaller chunks, to acquire fresh evidence.
        region=max(queue,key=t.rank)
        queue.remove(region)
        lo,hi=region
        if hi-lo==1:
            t.query(lo,hi,1,True); continue
        children=split(lo,hi,2)
        children.sort(key=t.rank,reverse=True)
        chosen=children[0]
        if adaptive:
            queue.extend(children[1:])
        else:
            # Depth-first first path; deferred siblings are still candidates.
            queue.extend(children[1:])
        a,b=chosen
        if b-a>1:
            t.query(a,b,max(1,min(t.cap//2,b-a)))
        if not adaptive:
            # Descend the most surprising path before reconsidering siblings.
            while b-a>1 and t.active:
                c=sorted(split(a,b,2),key=t.rank,reverse=True)
                queue.extend(c[1:]); a,b=c[0]
                if b-a>1: t.query(a,b,max(1,min(t.cap//2,b-a)))
            if t.active: t.query(a,b,1,True)
        else:
            queue.append(chosen)


def cantor(t, adaptive=False):
    queue=[(0,t.n)]
    deferred=[]
    while (queue or deferred) and t.active:
        if not queue:
            # Nothing silently disappears; revisit deferred work if budget permits.
            queue.append(deferred.pop(t.rng.randrange(len(deferred))))
        if adaptive:
            region=max(queue,key=t.rank); queue.remove(region)
        else:
            region=queue.pop(0)
        lo,hi=region
        if hi-lo==1:
            t.query(lo,hi,1,True); continue
        children=split(lo,hi,3)
        omitted=children.pop(t.rng.randrange(len(children)))
        deferred.append(omitted)
        for a,b in children:
            if not t.query(a,b,min(t.cap,b-a)): break
            queue.append((a,b))
        # Adaptive variant reopens a deferred interval occasionally, without
        # assuming an unobserved interval is safe.
        if adaptive and deferred and t.rng.random()<0.25:
            queue.append(deferred.pop(t.rng.randrange(len(deferred))))


POLICIES={
    "A0_serial":serial, "A1_fixed":fixed, "A2_random":random_audit,
    "B1_exponential":exponential, "B2_adaptive_exponential":lambda t:exponential(t,True),
    "C1_binary":binary, "C2_adaptive_binary":lambda t:binary(t,True),
    "D1_cantor":cantor, "D2_adaptive_cantor":lambda t:cantor(t,True),
}


def exponential_screen(t):
    """Screen forward, preserving state; no audit during this phase."""
    lo,size=0,1
    while lo<t.n and t.active:
        hi=min(t.n,lo+size)
        if not t.query(lo,hi,size): break
        lo=hi;size=min(t.cap,size*2)


def hybrid(t, kind):
    exponential_screen(t)
    if not t.active: return
    if kind=="binary":
        # Reuse existing full-screen observations without repeating the root.
        queue=[(0,t.n)]
        while queue and t.active:
            region=max(queue,key=t.rank);queue.remove(region)
            lo,hi=region
            if hi-lo==1:
                t.query(lo,hi,1,True);continue
            parts=sorted(split(lo,hi,2),key=t.rank,reverse=True)
            a,b=parts[0]
            if b-a>1: t.query(a,b,min(t.cap,b-a))
            queue.extend(parts)
    else:
        # Rank by the already observed parent evidence; preserve defer/reopen.
        cantor(t,adaptive=True)


def mixed_hybrid(t):
    # Spend a bounded initial phase on binary, reserve the remainder for
    # unpredictable spatial coverage; neither phase sees planted locations.
    original=t.budget
    t.budget=original*.5
    try: binary(t,adaptive=True)
    finally: t.budget=original
    if t.active: cantor(t,adaptive=True)


POLICIES.update({
    "E1_exponential_binary":lambda t:hybrid(t,"binary"),
    "E2_exponential_cantor":lambda t:hybrid(t,"cantor"),
    "E3_binary_cantor":mixed_hybrid,
})


def progressive(policy,t,search_fraction,serial_seconds):
    """Predetermined fallback deadline, independent of trial truth.
    First phase can overshoot by one noninterruptible query. Recheck the full
    serial sequence from its beginning if no adjudication. Charge repeats.
    """
    horizon=t.budget
    if policy=="A0_serial":
        serial(t);return
    t.budget=min(horizon,search_fraction*serial_seconds)
    try: POLICIES[policy](t)
    finally: t.budget=horizon
    if t.active and len(t.audited)<t.n:
        serial(t)
