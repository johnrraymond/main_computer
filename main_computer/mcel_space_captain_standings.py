"""Read-only Spaceopedia projection and campaign evidence from native receipts.
No ranking is a victory condition or input to the game policy.
"""
from collections import Counter

DEPOT_ENERGY_MINIMUM = 8  # SC29I policy threshold, not a native legality rule.
OUTPUT = {'reactor':'energy','farm':'food','mine':'ore','fabricator':'parts','shipyard':'equipment'}
GOODS = ('ore', 'energy', 'food', 'parts', 'equipment')
# Core dimensions are deliberately equally weighted, not tuned to a winner.
CORE = ('population', 'colonies', 'capacity', 'fleet', 'technology', 'legitimacy', 'unrest')
LABELS = dict(territory='Owned systems', colonies='Populated colonies', population='Population',
              capacity='Infrastructure capacity', fleet='Fleet strength', technology='Technology',
              legitimacy='Legitimacy', unrest='Unrest (lower is better)', routes='Internal supply routes',
              fuel='Captain fuel', surveyed='Surveyed systems', reserve='Fuel margin to known depot',
              **{g:g.capitalize()+' stock' for g in GOODS})


def number(x):
    return x if type(x) is int else None


def total(rows, key):
    values = [number(r.get(key)) for r in rows]
    return sum(values) if None not in values else None


def ranks(values, lower=False):
    # No exact comparative rank if any competitor is unmeasured. Ties share rank.
    if any(v is None for v in values):
        return [None]*len(values)
    return [1+sum((x<v if lower else x>v) for x in values) for v in values]


def eligible_depots(own):
    return [n for n in own if (n.get('capacity') or 0)>0 and
            (n.get('kind')=='reactor' or (n.get('kind')=='capital' and
             (number((n.get('stock') or {}).get('energy')) or 0)>=DEPOT_ENERGY_MINIMUM))]


def reserve_margin(view, own):
    c=view['captain']; fuel=number(c.get('fuel')); here=c.get('systemId')
    if fuel is None or (c.get('activity') or {}).get('kind')=='travel' or not isinstance(view.get('navigation'),list):
        return None
    # Same depot eligibility and capital reserve as SC29I; not a guarantee of survival.
    costs={frozenset((e['a'],e['b'])):e['fuel'] for e in view['navigation']}
    depots=eligible_depots(own)
    margins=[]
    for n in depots:
        cost=0 if here==n['id'] else costs.get(frozenset((here,n['id'])))
        if type(cost) is int: margins.append(fuel-cost-(0 if n['kind']=='reactor' else 2))
    return max(margins) if margins else None


def strategic_details(row, own, baseline=None):
    """Measured stocks and policy diagnostics; no inferred gross flows or casualties."""
    v=row['values']; old=baseline['values'] if baseline else v
    delta={k:(value-old[k] if value is not None and old.get(k) is not None else None)
           for k,value in v.items()}
    capitals=[n for n in own if n.get('kind')=='capital']
    home_energy=total([n.get('stock') or {} for n in capitals],'energy') if capitals else None
    capacity={g:total([n for n in own if OUTPUT.get(n.get('kind'))==g],'capacity') for g in GOODS}
    # Unknown capacity/stock must not be reported as confirmed depot failure.
    possible=[n for n in own if n.get('kind') in ('capital','reactor')]
    uncertain=any(number(n.get('capacity')) is None or
                  (n.get('kind')=='capital' and (n.get('capacity') or 0)>0 and
                   number((n.get('stock') or {}).get('energy')) is None) for n in possible)
    depots=None if uncertain else len(eligible_depots(own))
    if row['captainActivity']=='travel': reserve_status='in-transit'
    elif depots==0: reserve_status='no-policy-depot'
    elif v['reserve'] is None: reserve_status='unmeasured'
    elif v['reserve']<0: reserve_status='negative'
    else: reserve_status='nonnegative'
    warnings=[]
    def warn(code,severity,message): warnings.append(dict(code=code,severity=severity,message=message))
    for g in ('energy','food'):
        if v[g]==0:warn(g+'-empty','critical',g.capitalize()+' stock is zero across owned systems.')
    if home_energy is not None and home_energy<DEPOT_ENERGY_MINIMUM:
        warn('capital-energy-low','warning',f'Capital energy total {home_energy}; SC29I requires {DEPOT_ENERGY_MINIMUM} at an individual capital for planned resupply.')
    if depots==0:warn('no-policy-depot','critical','No owned depot meets the SC29I resupply policy; legal travel may still exist.')
    if v['fleet']==0 and old.get('fleet',0):warn('fleet-zero','critical','Fleet strength is zero; the captain vessel is separate.')
    elif delta['fleet'] is not None and delta['fleet']<0:warn('fleet-decline','warning','Fleet strength is below its initial value; the cause is not established by this measure.')
    if delta['population'] is not None and delta['population']<0:warn('population-decline','warning','Population on owned systems is below its initial value; movement and losses are not separately attributed.')
    if reserve_status=='negative':warn('negative-reserve','critical','Measured fuel margin to an eligible depot is negative.')
    return dict(delta=delta, rankChange=(baseline['overallRank']-row['overallRank'] if baseline and baseline['overallRank'] is not None and row['overallRank'] is not None else (0 if not baseline and row['overallRank'] is not None else None)),
                capitalEnergy=home_energy, depotEnergyMinimum=DEPOT_ENERGY_MINIMUM, eligibleDepots=depots,
                specializedCapacity=capacity,reserveStatus=reserve_status,warnings=warnings,
                grossProduction=None,grossConsumption=None)


def standings(state, views, frame, initial=None):
    rows=[]; by_id={v['polity']['id']:v for v in views}
    for p in state['polities']:
        pid=p['id']; own=[n for n in state['systems'] if n.get('owner')==pid]; v=by_id[pid]; c=v['captain']
        others=[n for n in own if n.get('kind')!='capital']; ids={n['id'] for n in own}
        values=dict(territory=len(own),colonies=sum(n['population']>0 for n in others) if all(type(n.get('population')) is int for n in others) else None,
                    population=total(own,'population'),capacity=total(own,'capacity'),fleet=total(own,'fleet'),
                    technology=number(p.get('technology')),legitimacy=number(p.get('legitimacy')),unrest=number(p.get('unrest')),
                    routes=sum(r.get('i') in ids and r.get('j') in ids for r in state['routes']) if isinstance(state.get('routes'),list) else None,
                    fuel=number(c.get('fuel')),surveyed=sum(n.get('level')=='surveyed' for n in v['systems']),reserve=reserve_margin(v, own))
        values.update({g:total([n.get('stock') or {} for n in own],g) for g in GOODS})
        rows.append(dict(id=pid,name=p['name'],values=values,ranks={},captainActivity=(c.get('activity') or {}).get('kind'),captainSystem=c.get('systemId'),
                         knownLegalTravel=sum(a.get('kind')=='travel' for a in v.get('legal',[]))))
    for key in LABELS:
        for row,rank in zip(rows,ranks([r['values'][key] for r in rows],key=='unrest')):row['ranks'][key]=rank
    eligible=[k for k in CORE if all(r['ranks'][k] is not None for r in rows)]
    # Require the full defined core, so the overall score never changes meaning.
    scores=[sum(r['ranks'][k] for k in CORE) if len(eligible)==len(CORE) else None for r in rows]
    for row,score,rank in zip(rows,scores,ranks(scores,lower=True)):
        row['overallRank']=rank;row['coreRankSum']=score
    baseline={r['id']:r for r in initial['civilizations']} if initial else {}
    for row in rows:
        own=[n for n in state['systems'] if n.get('owner')==row['id']]
        row['strategic']=strategic_details(row,own,baseline.get(row['id']))
    return dict(schema='sc29j5.civopedia.v1',frame=frame,clock=state['origins']['clock'],round=state['t'],
                labels=LABELS,core=list(CORE),civilizations=rows,worldMetrics=state.get('metrics',{}))


def campaign_audit(frames, decisions, player, steps=()):
    timeline=[f['standings'] for f in frames]
    by_clock={s['clock']:s for s in timeline}
    risks=[]; counts=Counter(); focal_reasons=Counter()
    human_by_hash={d['stateHash']:d for d in decisions if d['polity']==player and d['authority']=='human' and d['role']=='captain'}
    for d in decisions:
        counts[(d['polity'],d['role'],(d['action'] or {}).get('kind','pass') if isinstance(d['action'],dict) or d['action'] is None else d['action'].split(':')[0])]+=1
    for s in steps:
        if s['reason']=='explicit-time-boundary':continue
        focal_reasons[s['reason']]+=1
        if s['reason'] in ('conditional-reactor-bootstrap-or-emergency-search','no-safe-mission-or-resupply'):
            risks.append(dict(revision=s['revision'],clock=s['clock'],reason=s['reason'],action=s['value'],beforeHash=s['beforeHash'],legalAlternatives=human_by_hash.get(s['beforeHash'],{}).get('legal',[])))
    deficits=[]
    for s in timeline:
        row=next(r for r in s['civilizations'] if r['id']==player)
        if row['values']['reserve'] is not None and row['values']['reserve']<0:
            deficits.append(dict(frame=s['frame'],clock=s['clock'],fuel=row['values']['fuel'],margin=row['values']['reserve']))
    # First occurrence of each warning, per civilization, rather than counting
    # repeated receipt observations as independent crises.
    first_warnings={}
    for snap in timeline:
        for row in snap['civilizations']:
            for warning in row.get('strategic',{}).get('warnings',[]):
                first_warnings.setdefault((row['id'],warning['code']),dict(polity=row['id'],frame=snap['frame'],clock=snap['clock'],**warning))
    return dict(schema='sc29j5.campaign-audit.v1',strategicComparison=[dict(polity=r['id'],name=r['name'],overallRank=r['overallRank'],**r.get('strategic',{})) for r in timeline[-1]['civilizations']],firstStrategicWarnings=list(first_warnings.values()),playerPolity=player,initial=timeline[0],final=timeline[-1],
                clockCheckpoints=list(by_clock.values()),receiptTimeline=timeline,
                actionCounts=[dict(polity=p,role=role,kind=k,count=n) for (p,role,k),n in sorted(counts.items())],
                focalPolicyReasons=dict(focal_reasons),riskDecisions=risks,firstNegativeMeasuredReserve=deficits[0] if deficits else None,
                firstRiskDecision=risks[0] if risks else None,
                firstNoSafeMission=next((r for r in risks if r['reason']=='no-safe-mission-or-resupply'),None),
                qualification='Descriptive native evidence only; counterfactual preventability not established. World production and losses are global native metrics, not attributed to civilizations.')
