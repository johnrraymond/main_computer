"""Focused relevance tests; substitute GPU scores, real game observation/forecast law."""
import copy,json,subprocess
import numpy as np
import pytest
from tools import nanojev_sc08b_gs04b2b as M
from test_sc08b_gs04b import Capture


def rec(s,role):
    e={'military':[1,3,0],'economic':[0,1,3]}
    return {'id':f'{s}-{role}','seed':s,'role':role,'keys':['a','b','c'],'stateHash':'x','AB':[.8,.4,.8],'AB4':[.8,.4,.8],'military':e['military'],'economic':e['economic'],'forecastEconomic':e['economic'],'evidence':{'neural':e,'forecast':e},'gpu':{k:[0,1,2] if k in ('neural-advice','forecast-advice') else [2,1,0] for k in M.VARIANTS},'truth':{'utility':[0,1,3],'military':[1,3,0],'economic':[0,1,3],'minCapitals':[1,1,1],'minTerritory':[4,4,4]}}

def groups():return [[rec(s,r) for s in seeds for r in ('industry','military')] for seeds in (M.B.SEEDS,M.P.SEEDS)]

def test_frozen_gpu_advice_and_negative_controls():
    train,exam=groups();q=M.assess(train,exam);a=q['decisionResults'];assert a['AB']['meanRegret']==3;assert a['Wide-neural-advice']['meanRegret']==0;assert a['AB+Wide-neural-advice']['meanRegret']==0;assert a['AB+Wide-shuffled-neural']['meanRegret']==3;assert not q['liveAdmitted']
    assert all(q['relevanceChecks']['AB+Wide-neural-advice'][k] for k in ('beatsAB','beatsNoAdvice','beatsShuffled'))

def test_exam_truth_does_not_affect_nonprivileged_decisions():
    train,exam=groups();a=M.assess(train,exam)
    for r in exam:
        for k in ('military','economic','utility'):r['truth'][k]=list(reversed(r['truth'][k]))
    b=M.assess(train,exam);assert a['coordinatorCoefficients']==b['coordinatorCoefficients']
    for x,y in zip(a['decisions'],b['decisions']):
        for k in x['arms']:
            if 'exact' not in k:assert x['arms'][k]['scores']==y['arms'][k]['scores']

def test_split_rejects_leakage():
    train,exam=groups();exam[0]['seed']=M.B.SEEDS[0]
    with pytest.raises(ValueError,match='SPLIT_DRIFT'):M.assess(train,exam)

def test_complete_matched_prompts_and_permutation():
    r=rec(M.P.SEEDS[0],'industry');c={'id':r['id'],'keys':r['keys'],'stateHash':'x','view':{}};q=M.build_rows(c,r,r['evidence'],{'actor':{'role':'industry'},'visible':7});assert q['anchor']==0
    assert all([i for i,_,_ in q['rows'][k]]==[0,1,2] for k in M.VARIANTS);assert 'militaryRank' not in q['rows']['no-advice'][0][2];assert 'militaryRank' in q['rows']['neural-advice'][0][2]
    assert 'visible' in q['rows']['forecast-advice'][0][2] and q['rows']['neural-advice']!=q['rows']['shuffled-neural']
    p=M.permute(r,r['evidence']['neural']);assert sorted(zip(*p.values()))==sorted(zip(*r['evidence']['neural'].values()));assert p==M.permute(r,r['evidence']['neural'])
    cap=Capture();n=len(M.prompt_set([q]));with_budget=n-1
    with pytest.raises(ValueError,match='WHOLE_CASE_BUDGET'):M.capture(c,q,cap,with_budget)
    assert cap.calls==0;z=M.capture(c,q,cap,n);assert z['modelCalls']==n and set(z['scores'])==set(M.VARIANTS)

def test_real_observation_hidden_information_boundary():
    script='''const L=require('../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js');const B=require('./sc08b_gs04b.js');let s=B.dispatch({op:'prefix',state:L.start(62027007),actor:1});let z=L.copy(s);z.systems[7].stock.energy+=10000;z.systems[7].fleet+=99;z.ledger.source.energy+=10000;console.log(JSON.stringify([B.describe(s,1),B.describe(z,1)]));'''
    a,b=json.loads(subprocess.check_output(['node','-e',script],cwd=M.B.JS.parent,text=True));assert a==b
    n=len(a['keys']);r={'id':'real','seed':M.P.SEEDS[0],'keys':a['keys'],'AB':list(range(n))};e={k:{d:list(range(n)) for d in M.DOMAINS} for k in ('neural','forecast')};assert M.build_rows(r,r,e,a['context'])==M.build_rows(r,r,e,b['context'])
