"""Reproduce one failed adviser decision from a replay-verified game prefix.
Never modify the original world, commit an order, or substitute a policy.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import time
import traceback
from pathlib import Path
from game_projects.space_captain.mcel_space_captain_play import AdviserWorker, Native, REPORT_ROOT


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False)+'\n', encoding='utf-8')


def replay_prefix(native, initial, records):
    state=initial; used=set()
    for r in records:
        if r['kind']=='action':
            view=native.call('legal',state=state,actor=r['actor'])
            if view['keys']!=r['keys']:raise RuntimeError('Probe legal set drift')
            result=native.call('apply',state=state,actor=r['actor'],key=r['key'],keys=r['keys'],scores=r['scores'],stateHash=view['stateHash'])
            if result['receipt']!=r['receipt']:raise RuntimeError('Probe receipt drift')
            review=r.get('captainReview')
            if review and review['chosenKey']!=review['proposedKey']:
                binding=(state['actors'][r['actor']]['p'],state['t'])
                if binding in used or (review['polity'],review['turn'])!=binding or review['actor']!=r['actor'] or review['stateHash']!=view['stateHash'] or review['chosenKey']!=r['key']:
                    raise RuntimeError('Probe captain veto drift')
                used.add(binding)
        elif r['kind']=='tick':
            result=native.call('tick',state=state)
            if result['summary']!=r['summary']:raise RuntimeError('Probe tick drift')
        else:raise RuntimeError('Unknown recorded transition')
        state=result['state']
        if state!=r['state']:raise RuntimeError('Probe state drift')
    return state,used


def run(args, folder):
    folder.mkdir(parents=True,exist_ok=False); out=folder/'report.json'
    report=dict(schema='mcel.space-captain.adviser-probe.v1',status='RUNNING',world=str(args.world.resolve()),productionAdmitted=False,committedOrders=0)
    save(out,report);print('MCEL ADVISER PROBE REPORT',out,flush=True)
    native=worker=None
    try:
        world=args.world.resolve(); old=read(world/'report.json'); identity=old['adviserIdentity']
        if old['status']!='FAILED' or old['engine'] not in ('fast-3','math'):raise ValueError('Probe requires a failed intelligent world')
        initial=read(world/'initial.json'); records=[json.loads(line) for line in (world/'trajectory.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
        if old['transitions']!=len(records):raise ValueError('Original report/trajectory count mismatch')
        turns=old.get('turnLimit',args.turns)
        if turns is None or (args.turns is not None and turns!=args.turns):raise ValueError('Supply the original turn horizon with --turns')
        native=Native()
        if native.call('start',seed=old['seed'],scenario='directed')!=initial:raise RuntimeError('Probe initial state drift')
        state,used=replay_prefix(native,initial,records)
        if state['t']>=turns or len(state['acted'])==len(state['actors']):raise ValueError('No next adviser decision at recorded prefix')
        actor=(len(state['acted'])+state['t'])%len(state['actors']);p=state['actors'][actor]['p'];role=state['actors'][actor]['role']
        view=native.call('legal',state=state,actor=actor)
        progress=(old.get('failure') or {}).get('progress') or {}
        if progress.get('actor') is not None and progress['actor']!=actor:raise RuntimeError('Failure actor differs from next uncommitted actor')
        if progress.get('stateHash') and progress['stateHash']!=view['stateHash']:raise RuntimeError('Failure state differs from replay prefix')
        reference=identity.get('reference')
        if reference and sha(Path(reference))!=identity['referenceSHA256']:raise RuntimeError('Original inference reference drift')
        config=dict(mode=old['engine'],polity=old['playerPolity'],turns=turns,seed=old['seed'],initial=initial,folder=str((folder/'adviser').resolve()),reference=reference,probeCaptainUsed=sorted(used))
        report.update(replayVerifiedTransitions=len(records),actor=actor,polity=p,polityName=state['polities'][p]['name'],role=role,turn=state['t'],stateHash=view['stateHash'],legalKeys=view['keys'],priorCaptainVetoes=sorted(used))
        save(out,report);save(folder/'state.json',state)
        print('MCEL ADVISER PROBE',report['polityName'],role,'after',len(records),'committed transitions',flush=True)
        worker=AdviserWorker(config,args.nanojev_python,args.timeout)
        if worker.identity!=identity:raise RuntimeError('Adviser identity drift; original game configuration not reproduced')
        result=worker.call('advise',state=state,actor=actor,expected={'keys':view['keys'],'stateHash':view['stateHash']})
        if result['stateHash']!=view['stateHash'] or result['keys']!=view['keys'] or result['proposed'] not in result['eligible'] or result['proposed'] not in view['keys']:raise RuntimeError('Probe adviser authority drift')
        report.update(status='DECISION_COMPLETE',proposed=result['proposed'],modelCalls=result['modelCalls'],planningSeconds=result['planningSeconds'],reasoningSeconds=result['reasoningSeconds'],captainReview=result.get('captainReview'))
        save(folder/'advice.json',result)
    except Exception as exc:
        report.update(status='FAILED',error=f'{type(exc).__name__}: {exc}',traceback=traceback.format_exc());print('MCEL ADVISER PROBE FAILED',report['error'],flush=True)
    finally:
        try:
            if worker:worker.close()
        finally:
            if native:native.close()
        save(out,report)
    print('MCEL ADVISER PROBE RESULT',report['status'],out,flush=True)
    return int(report['status']!='DECISION_COMPLETE')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--world',type=Path,required=True);p.add_argument('--turns',type=int,choices=range(1,31));p.add_argument('--nanojev-python',type=Path);p.add_argument('--timeout',type=int,default=300);a=p.parse_args(argv)
    if a.timeout<=0:p.error('Timeout must be positive')
    folder=REPORT_ROOT/'SC28I-probe'/f'run-{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{time.time_ns()%1000000000:09}'
    return run(a,folder)


if __name__=='__main__':raise SystemExit(main())
