"""SC29 mathematical candidates. Pure decision kernels; never a game authority.
All utilities, probabilities, scenarios and constraints are supplied by callers.
Missing operands are errors, not permission to use hidden game truth.
"""
from __future__ import annotations
from itertools import product
from math import isfinite, log2, log


def require(ok, message):
    if not ok:
        raise ValueError(message)


def number(x):
    require(type(x) in (int, float) and isfinite(x), 'FINITE_NUMBER_REQUIRED')
    return float(x)


def vector(xs):
    xs = tuple(map(number, xs))
    require(bool(xs), 'EMPTY_VECTOR')
    return xs


def probabilities(xs):
    xs = vector(xs)
    require(all(0 <= x <= 1 for x in xs) and abs(sum(xs)-1) < 1e-9, 'PROBABILITY_SIMPLEX')
    return xs


def dot(xs, ys):
    xs, ys = vector(xs), vector(ys)
    require(len(xs) == len(ys), 'DIMENSION_MISMATCH')
    return sum(x*y for x,y in zip(xs,ys))


def posterior(prior, likelihood):
    p, l = probabilities(prior), vector(likelihood)
    require(len(p)==len(l) and all(0<=x<=1 for x in l), 'LIKELIHOOD_DOMAIN')
    z = dot(p,l)
    require(z>0, 'IMPOSSIBLE_EVIDENCE')
    return tuple(x*y/z for x,y in zip(p,l))


def entropy(p):
    return -sum(x*log2(x) for x in probabilities(p) if x)


def level_check(level):
    require(type(level) is int and level in (1,2,3), 'UNKNOWN_TECHNIQUE_LEVEL')


def belief(level, support, prior, likelihood=None, confirmed=None):
    """A: confirmed-only; bounded support; finite Bayesian posterior.
    A1 never converts a planning prior into a confirmed observation.
    A2 is a set-valued estimate; its midpoint is a declared estimator, not a posterior.
    """
    level_check(level)
    x, p = vector(support), probabilities(prior)
    require(len(x)==len(p) and len(set(x))==len(x), 'BELIEF_SUPPORT')
    if confirmed is not None:
        c=number(confirmed);require(c in x,'CONFIRMATION_OUTSIDE_SUPPORT')
        return dict(kind='confirmed', low=c, high=c, estimate=c, probabilities=[float(v==c) for v in x], support=x)
    l = vector(likelihood if likelihood is not None else [1]*len(x))
    require(len(l)==len(x) and all(0<=v<=1 for v in l), 'LIKELIHOOD_DOMAIN')
    possible=[v for v,q,e in zip(x,p,l) if q>0 and e>0]
    require(bool(possible),'IMPOSSIBLE_EVIDENCE')
    if level==1:
        return dict(kind='unknown', low=None,high=None,estimate=None,probabilities=None,support=x)
    if level==2:
        return dict(kind='interval',low=min(possible),high=max(possible),estimate=(min(possible)+max(possible))/2,probabilities=None,support=x)
    q=posterior(p,l)
    return dict(kind='posterior',low=min(possible),high=max(possible),estimate=dot(x,q),probabilities=q,support=x)


def signal_branches(prior, likelihoods):
    """Rows are signals; columns are hypotheses. Each column sums to one."""
    p=probabilities(prior); ls=[vector(l) for l in likelihoods]
    require(bool(ls) and all(len(l)==len(p) and all(0<=v<=1 for v in l) for l in ls),'SIGNAL_MATRIX')
    for column in zip(*ls): probabilities(column)
    return [(z,posterior(p,l)) for l in ls if (z:=dot(p,l))>0]


def expected_information(prior, likelihoods):
    return max(0.,entropy(prior)-sum(z*entropy(q) for z,q in signal_branches(prior,likelihoods)))


def best_value(prior, payoffs):
    require(bool(payoffs),'NO_TERMINAL_ACTIONS')
    return max(dot(prior,row) for row in payoffs)


def evsi(prior, likelihoods, payoffs):
    baseline=best_value(prior,payoffs)
    return max(0.,sum(z*best_value(q,payoffs) for z,q in signal_branches(prior,likelihoods))-baseline)


def discount(values, rate):
    rate=number(rate);require(rate>=0,'DISCOUNT_DOMAIN')
    return sum(v/(1+rate)**t for t,v in enumerate(vector(values)))


def ranking(rows, score):
    """Rank the complete legal set with stable ID ties; retain ineligible rows."""
    ids=[r['id'] for r in rows]
    require(all(isinstance(i,str) and i for i in ids) and len(set(ids))==len(ids),'CANDIDATE_IDENTITY')
    results=[]
    for r in rows:
        require(type(r['feasible']) is bool,'FEASIBILITY_REQUIRED')
        value=score(r) if r['feasible'] else None
        results.append(dict(id=r['id'],score=None if value is None else number(value),feasible=r['feasible']))
    ranked=sorted((r for r in results if r['score'] is not None),key=lambda r:(-r['score'],r['id']))
    return dict(selected=ranked[0]['id'] if ranked else None, rows=results, ranking=[r['id'] for r in ranked],status='SELECTED' if ranked else 'ABSTAIN')


def destination(level, rows):
    """B: nearest; net estimated value; decision-theoretic EVSI less cost.
    Values and costs must be in common declared utility units (B2/B3)."""
    level_check(level)
    def score(r):
        if level==1:return -number(r['ticks'])
        if level==2:return number(r['value'])-number(r['cost']) if r['value'] is not None else None
        if r['prior'] is None:return None
        return evsi(r['prior'],r['likelihoods'],r['payoffs'])-number(r['cost'])
    return ranking(rows,score)


def survey(level, rows, prior, payoffs, budget):
    """C: standard priority; task-directed EVSI; two-stage adaptive EVSI.
    Independent signals conditional on the hypothesis; each survey usable once.
    A second survey is selected only after the first outcome is known.
    """
    level_check(level);p=probabilities(prior);budget=number(budget);require(budget>=0,'BUDGET_DOMAIN')
    for r in rows:require(number(r['ticks'])>0 and number(r['cost'])>=0,'SURVEY_COST_DOMAIN')
    eligible=[dict(r,feasible=r['feasible'] and r['ticks']<=budget) for r in rows]
    base=best_value(p,payoffs)
    def score(r):
        if level==1:return -number(r['priority'])
        if level==2:return evsi(p,r['likelihoods'],payoffs)-r['cost']
        v=0.
        for z,q in signal_branches(p,r['likelihoods']):
            options=[0.]+[evsi(q,s['likelihoods'],payoffs)-s['cost'] for s in eligible if s['feasible'] and s['id']!=r['id'] and r['ticks']+s['ticks']<=budget]
            v+=z*(best_value(q,payoffs)+max(options))
        return v-base-r['cost']
    # Explicit defer is available to the mathematical problem only; a live adapter must bind it.
    result=ranking(eligible,score)
    if level>1 and result['selected'] is not None and max(r['score'] for r in result['rows'] if r['score'] is not None)<=0:
        result.update(selected=None,status='DEFER_NONPOSITIVE_VALUE')
    return result


def navigation(level, edges, start, goal, fuel_budget, time_budget, reserve=0):
    """D: shortest time; least fuel; least cumulative independent edge hazard.
    All paths must satisfy both budgets and reserve; finite simple paths only.
    """
    level_check(level);fuel_budget=number(fuel_budget);time_budget=number(time_budget);reserve=number(reserve)
    require(min(fuel_budget,time_budget,reserve)>=0,'ROUTE_BUDGET_DOMAIN')
    graph={};pairs=set()
    for e in edges:
        a,b=e['a'],e['b'];key=frozenset((a,b));require(a!=b and key not in pairs,'ROUTE_EDGE_IDENTITY');pairs.add(key)
        t,f=number(e['ticks']),number(e['fuel']);require(t>0 and f>=0,'ROUTE_COST_DOMAIN')
        if level==3:
            risk=number(e['risk']);require(0<=risk<1,'ROUTE_RISK_DOMAIN');hazard=-log(1-risk)
        else:hazard=0.
        for x,y in ((a,b),(b,a)):graph.setdefault(x,[]).append((y,t,f,hazard))
    routes=[]
    def walk(path,t,f,h):
        if t>time_budget or f+reserve>fuel_budget:return
        if path[-1]==goal:
            routes.append(dict(path=path,ticks=t,fuel=f,hazard=h));return
        for n,dt,df,dh in graph.get(path[-1],[]):
            if n not in path:walk(path+[n],t+dt,f+df,h+dh)
    walk([start],0.,0.,0.)
    # Exact for the declared bounded graph; no heuristic pruning by score.
    key=lambda r:((r['ticks'],r['fuel'],r['hazard']) if level==1 else (r['fuel'],r['ticks'],r['hazard']) if level==2 else (r['hazard'],r['ticks'],r['fuel']),tuple(map(str,r['path'])))
    routes.sort(key=key)
    return dict(selected=routes[0] if routes else None,routes=routes,status='SELECTED' if routes else 'ABSTAIN')


def colonization(level, rows, rate):
    """E: initial viability margin; NPV; worst conditional relative-power trajectory.
    Security/feasibility is supplied as a hard gate for all three, not a utility tradeoff.
    """
    level_check(level)
    def score(r):
        if level==1:return min(vector(r['viabilityMargins']))
        if level==2:return discount(r['netFlows'],rate)
        return min(discount(path,rate) for path in r['relativePowerPaths'])
    return ranking([dict(r,feasible=r['feasible'] and r['securityEligible']) for r in rows],score)


def coordination(level, proposals, budget, weights, synergies=()):
    """F: ordered requests; independent ranked proposals; exact joint portfolio.
    One proposal per institution, shared resource budget, explicit pair effects.
    """
    level_check(level);budget=number(budget);require(budget>=0,'BUDGET_DOMAIN');weights=vector(weights)
    ids=[p['id'] for p in proposals];require(len(set(ids))==len(ids),'PROPOSAL_IDENTITY')
    for p in proposals:require(number(p['cost'])>=0,'PROPOSAL_COST_DOMAIN')
    live=[p for p in proposals if p['feasible']];groups=sorted(set(p['institution'] for p in live))
    values={p['id']:dot(weights,p['benefits']) for p in live}
    if level<3:
        ordered=sorted(live,key=lambda p:(p['priority'],p['id']) if level==1 else (-values[p['id']],p['id']))
        chosen=[];spent=0.;used=set()
        for p in ordered:
            if p['institution'] not in used and spent+p['cost']<=budget and (level==1 or values[p['id']]>0):
                chosen.append(p);spent+=p['cost'];used.add(p['institution'])
        return dict(selected=[p['id'] for p in chosen],cost=spent,value=sum(values[p['id']] for p in chosen))
    pairs={}
    for a,b,value in synergies:
        k=frozenset((a,b));require(a!=b and a in ids and b in ids and k not in pairs,'SYNERGY_IDENTITY');pairs[k]=number(value)
    portfolios=[]
    for group in product(*[[None]+[p for p in live if p['institution']==g] for g in groups]):
        chosen=[p for p in group if p is not None];cost=sum(p['cost'] for p in chosen)
        if cost>budget:continue
        keys=sorted(p['id'] for p in chosen);value=sum(values[k] for k in keys)+sum(v for k,v in pairs.items() if k<=set(keys))
        portfolios.append(dict(selected=keys,cost=cost,value=value))
    return min(portfolios,key=lambda r:(-r['value'],r['cost'],r['selected']))


def first_contact(level, rows, prior=None, likelihood=None):
    """G: conservative exposure; posterior expected utility; conditional minimax.
    Priors/likelihoods and response payoffs are explicit, not learned from no data.
    """
    level_check(level);q=posterior(prior,likelihood) if level==2 else None
    def score(r):
        if level==1:return -number(r['exposure'])
        if level==2:return dot(q,r['payoffs'])
        return min(vector(r['payoffs']))
    return ranking([dict(r,feasible=r['feasible'] and r['securityEligible']) for r in rows],score)


def captain(level, rows, weights, rate, urgency=1.):
    """H: immediate preference; discounted persistent mission; time-dependent objectives.
    Adaptive weighting uses declared nonnegative deficits along each hypothesized path.
    A deficit amplifies the corresponding persistent preference; no outcome truth is supplied.
    """
    level_check(level);weights=vector(weights);urgency=number(urgency)
    require(urgency>=0 and all(w>=0 for w in weights),'CAPTAIN_WEIGHT_DOMAIN')
    def score(r):
        path=r['objectivePath'];require(bool(path),'EMPTY_MISSION_PATH')
        if level==1:return dot(weights,path[0])
        if level==2:return discount([dot(weights,x) for x in path],rate)
        deficits=r['deficitPath'];require(len(deficits)==len(path),'OBJECTIVE_SCHEDULE_REQUIRED')
        values=[]
        for deficit,x in zip(deficits,path):
            d=vector(deficit);require(len(d)==len(weights) and all(0<=v<=1 for v in d),'DEFICIT_DOMAIN')
            values.append(dot([w*(1+urgency*v) for w,v in zip(weights,d)],x))
        return discount(values,rate)
    return ranking(rows,score)


FACULTIES=dict(A=belief,B=destination,C=survey,D=navigation,E=colonization,F=coordination,G=first_contact,H=captain)


def evaluate(factor,level,**operands):
    require(factor in FACULTIES,'UNKNOWN_FACULTY');level_check(level)
    return FACULTIES[factor](level,**operands)
