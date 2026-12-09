"""GS04B local acceptance: actual JS law, substitute numeric capture, no GPU."""
import copy,json,subprocess
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pytest
from tools import nanojev_sc08b_gs04b as B


def node(script):
    return json.loads(subprocess.check_output(['node','-e',script],cwd=B.JS.parent,text=True))

def test_real_law_and_observation_boundary():
    r=node('''const L=require('../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js'); const B=require('./sc08b_gs04b.js');
    const s=L.start(62027003),p=B.dispatch({op:'prefix',state:s,actor:1}),d=B.describe(p,1),z=L.copy(p);
    z.systems[7].stock.energy+=10000;z.systems[7].fleet+=99;z.ledger.source.energy+=10000;
    const t=B.replay(p,1,4);const n=B.dispatch({op:'advance',state:s});const m=B.dispatch({op:'prefix',state:n,actor:2});
    console.log(JSON.stringify({d,same:JSON.stringify(d)===JSON.stringify(B.describe(z,1)),original:p.acted,keys:t.map(a=>a.key),truth:t,deterministic:JSON.stringify(t)===JSON.stringify(B.replay(p,1,4)),military:B.replay(m,2,4),turn:m.t,prefix:m.acted}));''')
    assert r['same'] and r['deterministic'] and r['original']==[0] and r['turn']==1 and r['prefix']==[1]
    assert r['keys']==r['d']['keys'] and len(r['military'])>1
    assert len({x['economic'] for x in r['truth']})>1
    assert len({x['military'] for x in r['military']})>1
    assert all(x['terminal'][1]==x['military'] and x['terminal'][3]==x['economic'] for x in r['truth'])
    assert '10000' not in str(B.advisor_rows(r['d'],'military'))


def record(seed,split,role,flip=False):
    # Distinct component signals; all labels are synthetic here.
    a=np.array([0.,1.,2.,3.]);b=np.array([3.,0.,2.,1.]);u=a+2*b
    return {'id':f'{seed}-{role}','seed':seed,'split':split,'role':role,'keys':list('abcd'),'AB':[.4,.8,.6,.2],'advisors':{'military':a.tolist(),'economic':b.tolist()},'truth':{'military':a.tolist(),'economic':b.tolist(),'utility':u.tolist(),'minCapitals':[1]*4,'minTerritory':[4,3,4,4]}}

def records():return [record(s,'fit' if s in (1,2) else 'exam',r) for s in (1,2,3,4) for r in ('military','industry')]

def test_specialists_crossfit_and_control():
    r=B.assess(records());assert r['fitSeeds']==[1,2] and r['examSeeds']==[3,4]
    assert r['crossFitAudit']['1']['fitSeeds']==[2] and r['crossFitAudit']['2']['fitSeeds']==[1]
    assert r['specialistResults']['military']['advisor']['meanPairAccuracy']==1
    assert r['specialistResults']['economic']['advisor']['meanPairAccuracy']==1
    assert r['decisionResults']['AB+both']['positions']==4
    assert r['decisionResults']['AB+both']['meanRegret']<r['decisionResults']['AB']['meanRegret']
    assert set(r['byExamSeed'])=={'3','4'}

def test_exam_truth_does_not_change_deployable_scores():
    z=records();r=B.assess(z)
    for x in z:
        if x['split']=='exam':
            for k in ('military','economic','utility'):x['truth'][k]=list(reversed(x['truth'][k]))
    q=B.assess(z);assert r['specialistCoefficients']==q['specialistCoefficients'] and r['coordinatorCoefficients']==q['coordinatorCoefficients']
    for a,b in zip(r['decisions'],q['decisions']):
        assert a['predictedDomainRanks']==b['predictedDomainRanks']
        for k in a['arms']:
            if k!='privileged-domain-control':assert a['arms'][k]['scores']==b['arms'][k]['scores']

def test_flat_domain_not_reported_as_competence():
    x=record(1,'fit','military');x['truth']['military']=[1]*4;r=B.advisor_metrics(x,np.zeros(4),'military');assert r['informativePairs']==0 and r['pairAccuracy'] is None

def test_domain_calibration_is_separate():
    z=records()[:4];a=B.fit_specialists(z);z[0]['truth']['utility']=[100,0,0,0];assert a==B.fit_specialists(z)

class Capture:
    def __init__(self,calls=0):self.calls=calls;self.cache=set()
    def cost(self,rows):return len({x[2] for x in rows}-self.cache)
    def score(self,v,policy,rows,anchor):
        calls=self.cost(rows);self.calls+=calls;self.cache.update(x[2] for x in rows);w=[.1,.2,.3];b=[.3,.2,.1];return B.R.blend(w,b) if policy=='AB' else B.R.stable(w),{'wide':w,'B':b},calls,['hash']*len(rows)

def test_capture_complete_sets_and_cap():
    c={'view':{'candidates':[{'key':k} for k in 'abc']},'keys':list('abc'),'id':'x','role':'military','seed':1,'split':'fit','stateHash':'s','anchor':'a','rows':[[i,'matched_scalar',f'a{i}'] for i in range(3)],'advisors':{k:[[i,'matched_scalar',f'{k}{i}'] for i in range(3)] for k in B.DOMAINS}}
    cap=Capture(B.CAP-8)
    with pytest.raises(ValueError,match='WHOLE_CASE_BUDGET'):B.capture_case(None,c,cap)
    assert cap.calls==B.CAP-8
    cap=Capture();r=B.capture_case(None,c,cap);assert r['modelCalls']==9 and r['keys']==list('abc')
    assert set(r['advisors'])==set(B.DOMAINS) and 'truth' not in r

def test_reject_seed_leakage():
    z=records();z[-1]['seed']=1
    with pytest.raises(ValueError,match='SEED_SPLIT_DRIFT'):B.assess(z)

def test_no_domain_prompt_pruning():
    d={'orders':[{'k':'wait'},{'k':'expand','i':0}],'context':{'own':1}};m=B.advisor_rows(d,'military');e=B.advisor_rows(d,'economic');assert [x[0] for x in m]==[0,1] and [x[0] for x in e]==[0,1] and all(x[1]=='matched_scalar' for x in m+e);assert m!=e


def test_budgeted_plan_keeps_roles_and_seeds(monkeypatch,tmp_path):
    from types import SimpleNamespace
    G=SimpleNamespace(G=SimpleNamespace(rpc=lambda req,root:{'state':{'seed':req['seed'],'t':0}}))
    def js(op,state,actor=None):return dict(state,t=1) if op=='advance' else dict(state)
    monkeypatch.setattr(B,'js',js)
    def case(G,state,actor,seed,split,root):
        n=20 if actor==0 else (12 if actor==2 and state['t']==1 else 6)
        tag=f'{seed}-{state["t"]}-{actor}';rows=[[i,'matched_scalar',f'{tag}-AB-{i}'] for i in range(n)]
        return {'id':tag,'seed':seed,'split':split,'actor':actor,'keys':list(range(n)),'rows':rows,'advisors':{k:[[i,'matched_scalar',f'{tag}-{k}-{i}'] for i in range(n)] for k in B.DOMAINS}}
    monkeypatch.setattr(B,'make_case',case);monkeypatch.setattr(B,'CAP',180)
    cases,skips=B.prepare(G,tmp_path);assert len(cases)==8 and len(B.prompt_strings(cases))==144
    assert all({c['actor'] for c in cases if c['seed']==s}=={1,2} for s in B.SEEDS)
    assert len([r for r in skips if 'replacement' in r])==4
    assert any(x.get('role')=='ruler' for x in skips)
