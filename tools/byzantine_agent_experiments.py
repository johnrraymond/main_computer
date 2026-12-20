"""BA04A: bounded, offline experiment setup and WEC04B observation adapter.
No execution authority, real requests, credentials, network or settlement.
"""
from __future__ import annotations
import hashlib
import itertools
import json
import math
import os
import re
import threading
import time
import uuid
from dataclasses import replace
from pathlib import Path
from tools.stable_hub_lab import ring3_verification_adaptive as wec

ROOT = Path(__file__).resolve().parents[1]
REPORT_ROOT = ROOT / 'runtime/reports/byzantine-agent'
# Ordered input names shared with the compiled MCEL form; values are hypotheses.
INNER = dict(trustIncreaseLevels='0.5, 1, 2', trustReductionLevels='0.5, 1, 2',
             discrepancyPriorityLevels='1, 2, 4', auditPctLevels='1, 5, 15',
             ragThresholdLevels='75, 90, 99', checkerTrustLevels='70, 85, 95',
             retrospectivePctLevels='5, 20, 50', budgetPctLevels='5, 15, 30')
OUTER = dict(defectivePctLevels='5, 30, 70', correlationPctLevels='0, 50, 100',
             verifierLevels='weak, moderate, strong', evidenceCostLevels='1, 5, 20')
DEFAULTS = dict(environment='simulation', design='ba-taguchi', action='preview',
                seedLevels='62028421, 62028422, 62028423, 62028424, 62028425',
                rounds=1000, **INNER, **OUTER, policyLevels='adaptive, strict',
                modelLevels='qwen4:35b-a3b-q4_K_M, gemma4:26b-a4b-it-q4_K_M',
                criticalPct=20, evidenceAvailabilityPct=100, recordReplay=True)
MAX_RUNS, MAX_CASES = 512, 30000
UNIMPLEMENTED = tuple(k for k in INNER if k != 'auditPctLevels')

def encode(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))

def digest(obj):
    return hashlib.sha256(encode(obj).encode('utf-8')).hexdigest()

def parse_list(raw, convert, label):
    if not isinstance(raw,str) or len(raw)>2048:
        raise ValueError(f'{label}: expected bounded comma-separated text')
    parts=[x.strip() for x in raw.split(',')]
    if not parts or len(parts)>32 or any(not x for x in parts):
        raise ValueError(f'{label}: empty or excessive levels')
    try: values=[convert(x) for x in parts]
    except (ValueError,TypeError,OverflowError) as exc: raise ValueError(f'{label}: invalid level') from exc
    if len(set(values))!=len(values): raise ValueError(f'{label}: duplicate levels')
    return values

def number(s):
    x=float(s)
    if not math.isfinite(x): raise ValueError('nonfinite')
    return x

def bounded(x, lo, hi, name):
    if type(x) not in (int,float) or not math.isfinite(x) or not lo<=x<=hi: raise ValueError(f'{name}: expected {lo} to {hi}')
    return x

def oa(dim, columns):
    # Projective directions over GF(3). Distinct directions give pairwise balance.
    directions=[v for v in itertools.product(range(3),repeat=dim) if any(v) and next(x for x in v if x)==1]
    if columns>len(directions): raise ValueError('too many factors for array')
    return [tuple(sum(x*y for x,y in zip(row,d))%3 for d in directions[:columns]) for row in itertools.product(range(3),repeat=dim)]

def rows(levels, dim=None):
    keys=list(levels); varied=[k for k in keys if len(levels[k])>1]
    if dim is not None:
        if any(len(levels[k])!=3 for k in varied): raise ValueError('Taguchi requires exactly three levels for varied factors; fixed factors have one')
        indexes=oa(dim,len(varied)) if varied else [()]
        return [dict((k,levels[k][dict(zip(varied,ix)).get(k,0)]) for k in keys) for ix in indexes]
    count=math.prod(len(levels[k]) for k in keys)
    if count>100000: raise ValueError('factorial grid exceeds planning limit')
    return [dict(zip(keys,x)) for x in itertools.product(*(levels[k] for k in keys))]

def plan(config):
    if not isinstance(config,dict) or set(config)!=set(DEFAULTS): raise ValueError('configuration fields do not match schema')
    if config['environment'] not in ('simulation','hub-mock','hub-real','mixed'): raise ValueError('unknown environment')
    design=config['design']; action=config['action']
    if design not in ('ba-taguchi','ba-factorial','wec-taguchi','wec-factorial','wec-single') or action not in ('preview','run'): raise ValueError('unknown design or action')
    if type(config['rounds']) is not int: raise ValueError('rounds must be an integer')
    bounded(config['rounds'],1,10000,'rounds')
    for k in ('criticalPct','evidenceAvailabilityPct'): bounded(config[k],0,100,k)
    if type(config['recordReplay']) is not bool: raise ValueError('recordReplay must be boolean')
    seeds=parse_list(config['seedLevels'],int,'seeds')
    for seed in seeds: bounded(seed,0,2**53-1,'seed')
    policies=parse_list(config['policyLevels'],str,'policies')
    if not set(policies)<= {'adaptive','strict'}: raise ValueError('only adaptive and strict WEC policies supported')
    models=parse_list(config['modelLevels'],str,'models')
    levels={}
    for k in (*INNER,*OUTER):
        values=parse_list(config[k],str if k=='verifierLevels' else number,k)
        if k=='verifierLevels':
            if not set(values)<= {'weak','moderate','strong'}: raise ValueError('unknown synthetic verifier profile')
        else:
            lo,hi=(0,100) if k.endswith('PctLevels') or k in ('ragThresholdLevels','checkerTrustLevels') else (0.01,100)
            for x in values: bounded(x,lo,hi,k)
        levels[k]=values
    full=design.startswith('ba-'); taguchi=design.endswith('taguchi')
    inner={k:levels[k] for k in INNER if full or k=='auditPctLevels'}
    outer={k:levels[k] for k in OUTER}
    if design=='wec-single':
        inner={k:v[:1] for k,v in inner.items()};outer={k:v[:1] for k,v in outer.items()}
    # Factorial preview can be large. Do not materialize it until a bounded run is admitted.
    if taguchi:
        ins=rows(inner,3 if full else 1); outs=rows(outer,2)
        ni,no=len(ins),len(outs)
    else:
        ni=math.prod(map(len,inner.values()));no=math.prod(map(len,outer.values()))
        ins=outs=None
    # Policies are explicit paired comparisons in WEC; BA screening excludes baseline arms.
    runs=ni*no*len(seeds)*(1 if full else len(policies)); cases=runs*config['rounds']
    blockers=[]
    if full: blockers.append('BA temporal trust/repair engine not implemented; full BA design is preview only')
    if config['environment']!='simulation': blockers.append('Hub/local inference adapters not qualified; offline simulation only')
    if runs>MAX_RUNS or cases>MAX_CASES: blockers.append(f'Execution cap: {MAX_RUNS} runs / {MAX_CASES} fixture cases; narrow levels or rounds')
    # WEC results can be inspected only if observation records are retained.
    if not config['recordReplay']: blockers.append('This release requires recorded replay for execution')
    return dict(schema='ba.experiment-plan.v1',design=design,innerCount=ni,outerCount=no,
                runs=runs,cases=cases,seeds=seeds,policies=policies,models=models,levels=levels,
                inactive=list(UNIMPLEMENTED) if not full else [],blockers=blockers,temperature=0,
                inner=inner,outer=outer,config=config)

def configurations(p):
    if p['blockers']: raise ValueError('; '.join(p['blockers']))
    taguchi=p['design'].endswith('taguchi')
    ins=rows(p['inner'],1 if taguchi else None);outs=rows(p['outer'],2 if taguchi else None)
    for i,j,seed,policy in itertools.product(range(len(ins)),range(len(outs)),p['seeds'],p['policies']):
        yield dict(inner=i,outer=j,seed=seed,policy=policy,**ins[i],**outs[j])

def profiles(level):
    # Hypothetical recall scales; do not imply measured real models.
    factor={'weak':.7,'moderate':1.,'strong':1.1}[level]
    return tuple(replace(p,recall=tuple(min(.999,x*factor) for x in p.recall)) for p in wec.DEFAULT_PROFILES)

TRUST_POLICY = 'fixture-trust-v1'
TRUST_THRESHOLD = 90


class FixtureTrust:
    """Uncalibrated fixture scores, not actual Worker trust or authority.

    Per-run account histories; no change to WEC routing. Fixed illustrative
    pseudo-count prior and checker penalty; no evaluator labels are consumed.
    """
    def __init__(self):
        self.accounts = {}

    def observe(self, event):
        account = event['completion']['account']
        good, bad = self.accounts.get(account, (4, 1))
        before = round(100 * good / (good + bad), 4)
        decision = event['decision']
        concern = any(not o['abstain'] and max(o['risk']) >= .5 for o in decision['observations'])
        screened = max(0., before - (5 if concern else 0))
        verdicts = {e['scope']: e['verdict'] for e in decision['evidence']}
        if 'invalid' in verdicts.values():
            bad += 1
            after = 0.
            reason = 'Synthetic scoped contradiction'
        elif all(verdicts.get(scope) == 'valid' for scope in ('semantic', 'execution')):
            good += 1
            after = 100.
            reason = 'Both synthetic scopes valid'
        else:
            after = screened
            reason = 'Checker concern; unresolved' if concern else 'No conclusive evidence; unresolved'
        self.accounts[account] = (good, bad)
        return dict(policy=TRUST_POLICY, initial=before, screened=screened, current=after,
                    workerBefore=before, workerAfter=round(100 * good / (good + bad), 4),
                    threshold=TRUST_THRESHOLD, reason=reason)


def evaluate(config, cell, event_sink=None):
    estimator = FixtureTrust()
    def record(event):
        event_sink(dict(event, trustEstimate=estimator.observe(event)))
    scale=cell['evidenceCostLevels']
    return wec.run(cell['seed'],config['rounds'],cell['defectivePctLevels'],config['criticalPct'],
                   cell['correlationPctLevels']/100,config['evidenceAvailabilityPct']/100,
                   wec.AdaptivePolicy(name=cell['policy'],audit_pct=cell['auditPctLevels'],strict=cell['policy']=='strict'),
                   profiles(cell['verifierLevels']),tuple(max(1,round(x*scale)) for x in (80,20)),event_sink=record if event_sink is not None else None)

def write_json(path,value):
    # Windows: concurrent readers can briefly deny atomic replace (WinError 5).
    # Unique tmp per writer + bounded retry; never leave partial manifest.
    tmp=path.with_suffix(path.suffix+f'.{os.getpid()}.{threading.get_ident()}.tmp')
    tmp.write_text(encode(value)+'\n',encoding='utf-8')
    for attempt in range(100):
        try:
            tmp.replace(path); return
        except PermissionError:
            if attempt == 99: raise
            time.sleep(0.01)

def execute(config, root=REPORT_ROOT):
    p=plan(config)
    if config['action']!='run': raise ValueError('explicit run selection required')
    cells=list(configurations(p)); campaign='ba-'+uuid.uuid4().hex
    folder=root/campaign;folder.mkdir(parents=True,exist_ok=False)
    manifest=dict(schema='ba.campaign.v1',campaign=campaign,plan=p,configurationDigest=digest(config),
                  status='RUNNING',results=[],trustPolicy=TRUST_POLICY,evidenceClass='SYNTHETIC_WEC04B',engineDigest=hashlib.sha256(Path(wec.__file__).read_bytes()).hexdigest())
    write_json(folder/'manifest.json',manifest)
    try:
        for index,cell in enumerate(cells):
            events=[];result=evaluate(config,cell,events.append);rid=f'r{index:05d}'
            record=dict(schema='ba.fixture-observations.v1',run=rid,cell=cell,result=result,events=events)
            write_json(folder/(rid+'.json'),record)
            manifest['results'].append(dict(run=rid,cell=cell,totals=result['totals'],checks=result['checks'],ok=result['ok'],recordDigest=digest(record)))
            write_json(folder/'manifest.json',manifest)
        manifest['status']='COMPLETE'
    except BaseException:
        manifest['status']='INCOMPLETE';raise
    finally: write_json(folder/'manifest.json',manifest)
    return manifest

def load_campaign(root,campaign):
    if not isinstance(campaign,str) or not re.fullmatch(r'ba-[0-9a-f]{32}',campaign): raise ValueError('invalid campaign id')
    for attempt in range(100):
        try:
            m=json.loads((root/campaign/'manifest.json').read_text(encoding='utf-8')); break
        except (PermissionError, json.JSONDecodeError):
            if attempt == 99: raise
            time.sleep(0.01)
    if m['campaign']!=campaign or digest(m['plan']['config'])!=m['configurationDigest']: raise ValueError('campaign manifest mismatch')
    return m

def load_run(root,campaign,run):
    m=load_campaign(root,campaign)
    if not isinstance(run,str) or not re.fullmatch(r'r[0-9]{5}',run): raise ValueError('invalid run id')
    meta=next((x for x in m['results'] if x['run']==run),None)
    if meta is None: raise ValueError('run not committed')
    record=json.loads((root/campaign/(run+'.json')).read_text(encoding='utf-8'))
    if digest(record)!=meta['recordDigest']: raise ValueError('record digest mismatch')
    return m,record

def replay(root,campaign,run,step):
    _,r=load_run(root,campaign,run)
    if type(step) is not int or not 0<=step<len(r['events']): raise ValueError('event index outside recorded trajectory')
    return r['events'][step],len(r['events'])

def verify_record(root,campaign,run):
    m,r=load_run(root,campaign,run)
    events=[];result=evaluate(m['plan']['config'],r['cell'],events.append)
    # Pre-BA05D records retain their original observations, without scores.
    if 'trustPolicy' not in m:
        events = [{k:v for k,v in event.items() if k != 'trustEstimate'} for event in events]
    elif m['trustPolicy'] != TRUST_POLICY:
        return False
    return digest(dict(r,result=result,events=events))==digest(r)
