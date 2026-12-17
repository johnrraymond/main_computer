"""Run matched native campaigns with the same SC29I stand-in for the human seat."""
import argparse
from copy import deepcopy
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import json
from game_projects.space_captain.captain_command import Captain, DEFAULT, POLICY, profiles
from game_projects.space_captain.mcel_space_captain_play import Native, ROOT, load_surface, atomic_json
from game_projects.space_captain.tools.mcel_space_captain_game_surface import Session, DEFAULT_MODE


def campaign(seed, clocks, focal, config, folder):
    folder.mkdir(parents=True)
    native=Native()
    try:
        surf=load_surface()
        # Avoid rewriting the full presentation archive at every simulated turn.
        s=Session(native,folder,seed,DEFAULT_MODE,focal,clocks,surf.project,surf.changed,
                  lambda *args:None,captain_config=config)
        while not s.finished:
            if s.current:
                if s.current['polity']!=focal:
                    raise AssertionError('AI-owned turn exposed to focal seat')
                value,evidence=s.evaluate_math(s.current)
                s.perform(s.current,value,'focal-stand-in',evidence)
                s.prepare()
            else:
                s.command(dict(action='advance',revision=s.revision))
        replay=s.verify()
        roles=Counter(); changed=Counter(); influence=Counter(); orders=Counter()
        log=[]
        for d in s.decisions:
            if d['polity']==focal:
                if d['authority']=='math-deterministic':
                    raise AssertionError('Human seat overwritten')
                continue
            if d['action'] is not None and d['action'] not in d['legal']:
                raise AssertionError('Unauthorized order')
            roles[(d['polity'],d['role'])]+=1
            a=d['action']
            kind=a['kind'] if isinstance(a,dict) else a.split(':')[0] if a else 'pass'
            orders[kind]+=1
            if config:
                ev=d['policyEvidence']
                if ev['policy']!=POLICY:
                    raise AssertionError('Uncontrolled AI slot')
                e=ev['decision']
                if e['selected']!=a:
                    raise AssertionError('Selection mismatch')
                if a!=e['baseline']:changed[d['role']]+=1
                for key,v in e['without'].items():
                    if v!=a:influence[key]+=1
            log.append(d)
        expected={(a['p'],a['role']) for a in s.initial['actors'] if a['p']!=focal}
        expected.update((p,'captain') for p in range(3) if p!=focal)
        if not expected<=roles.keys():raise AssertionError('Missing roles '+str(expected-roles.keys()))
        atomic_json(folder/'journal.json',s.records)
        atomic_json(folder/'decisions.json',log)
        atomic_json(folder/'final.json',s.state)
        return dict(seed=seed,finalHash=s.h,verified=replay,slots=len(log),orders=dict(orders),
                    roles={f'{p}/{k}':n for (p,k),n in roles.items()},
                    overrides=dict(changed),pivotal=dict(influence),metrics=s.state['metrics'],
                    polities=s.state['polities'])
    finally:
        native.close()


def partner_probe(config):
    """Controlled repeated offers with a partner reversal, separate from Origins."""
    results={}
    for arm in ('adaptive','frozen'):
        cfg=deepcopy(config)
        if arm=='frozen':
            cfg['captains'][1]['memory']=0
        captain=Captain(cfg,1)
        actions=[dict(kind='offer',value=str(j),order={'j':j}) for j in (0,2)]
        slot=dict(role='ruler',polity=1,actor=6,actions=actions,
                  view=dict(clock=0,polity=dict(id=1,unrest=0),navigation=[],systems=[],
                            actors=[dict(id=6,p=1,role='ruler')]))
        advice=dict(decision=dict(baseline={},conditionalOutcomes={}))
        trace=[]
        for t in range(16):
            peer=int(captain.decide(slot,'0',advice)[0])
            # Feedback is delivered after choice. The policy cannot see the switch.
            success=peer==(0 if t<8 else 2)
            trace.append(dict(round=t,peer=peer,accepted=success))
            captain.observe_partner(peer,success)
        results[arm]=dict(afterSwitch=sum(r['accepted'] for r in trace[8:]),trace=trace)
    return results


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profiles',type=Path,default=DEFAULT)
    parser.add_argument('--seeds',type=int,nargs='+',default=list(range(62028417,62028422)))
    parser.add_argument('--clocks',type=int,default=32)
    parser.add_argument('--polity',type=int,choices=range(3),default=0)
    a=parser.parse_args()
    if a.clocks<4 or len(set(a.seeds))!=len(a.seeds):parser.error('Use at least four clocks and unique seeds')
    cfg=profiles(a.profiles)
    folder=ROOT/'runtime/reports/space-captain/SC29J8A-command'/datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S-%fZ')
    folder.mkdir(parents=True)
    out=folder/'report.json'
    print('SC29J8A REPORT',out,flush=True)
    report=dict(status='RUNNING',syntheticPartnerProbe=partner_probe(cfg),profiles=cfg,clocks=a.clocks,focal=a.polity,pairs=[])
    try:
        for seed in a.seeds:
            pair={}
            for arm,config in [('SC29I',None),('captains',cfg)]:
                pair[arm]=campaign(seed,a.clocks,a.polity,config,folder/str(seed)/arm)
            report['pairs'].append(pair)
            print(seed,'overrides',pair['captains']['overrides'],'pivotal',pair['captains']['pivotal'],flush=True)
            atomic_json(out,report)
        report['totals']={}
        for arm in ('SC29I','captains'):
            rows=[pair[arm] for pair in report['pairs']]
            totals={key:dict(sum((Counter(row[key]) for row in rows), Counter()))
                    for key in ('metrics','overrides','pivotal','orders')}
            totals.update(slots=sum(row['slots'] for row in rows),verified=sum(row['verified'] for row in rows))
            report['totals'][arm]=totals
            print(arm,totals['slots'],'slots',totals['verified'],'replayed',totals['metrics'],flush=True)
        report['status']='PASS'
    except Exception as exc:
        report.update(status='FAIL',error=repr(exc))
        raise
    finally:
        atomic_json(out,report)
    print('SC29J8A PASS',len(a.seeds),'pairs')
if __name__=='__main__':main()
