"""GS04B2A CPU tests: frozen policy, fresh-seed gate, real prefix and budget."""
import copy,json,subprocess
import numpy as np
import pytest
from tools import nanojev_sc08b_gs04b2a as M
from test_sc08b_gs04b import Capture


def records():
    return [dict(id=f'{s}-{r}',seed=s,split='exam',role=r,keys=['a','b','c'],AB=[.5,.5,.1],AB4=[.5,.5,.1],economic=[0,1,0],military=[1,0,0],forecastEconomic=[0,1,0],truth={'utility':[0,3,0],'economic':[0,3,0],'military':[1,0,0],'minCapitals':[1,1,1],'minTerritory':[4,4,4]}) for s in M.SEEDS for r in ('industry','military')]


def test_frozen_economic_policy_and_gate():
    a=M.assess(records());assert a['decisionResults'][M.PRIMARY]['meanRegret']==0;assert a['gate']['status']=='REPLICATED_CONDITIONALLY';assert a['gate']['improvedSeeds']==4;assert not a['gate']['liveAdmitted'] and not a['gate']['survivalQualified'];assert a['gate']['capitalLossOpportunities']==0


def test_hidden_truth_cannot_change_deployable_scores():
    z=records();a=M.assess(z)
    for r in z:
        r['truth']['utility']=[3,0,0];r['truth']['economic']=[3,0,0]
    b=M.assess(z);assert b['gate']['status']=='NOT_REPLICATED'
    for x,y in zip(a['decisions'],b['decisions']):
        for k in M.scores(z[0]):assert x['arms'][k]['scores']==y['arms'][k]['scores']
        assert [q['scores'] for q in x['shuffled']]==[q['scores'] for q in y['shuffled']]


def test_loss_regression_rejects_even_if_utility_improves():
    z=records();z[0]['truth']['minCapitals']=[1,0,1];a=M.assess(z);assert a['gate']['capitalLossOpportunities']==1;assert not a['gate']['checks']['noNewAvoidableLoss'];assert a['gate']['status']=='NOT_REPLICATED'


def test_seed_and_role_constraints():
    z=records();z[0]['seed']=M.SEEDS[1]
    with pytest.raises(ValueError,match='EXAM_ROLE_DRIFT'):M.assess(z)


def test_complete_legal_set_budget_and_no_history_parity():
    c={'id':'x','seed':M.SEEDS[0],'split':'exam','role':'industry','keys':list('abc'),'stateHash':'s','view':{'candidates':[{'key':k} for k in 'abc']},'anchor':1,'rows':[[i,'matched_scalar',f'a{i}'] for i in range(3)],'economicRows':[[i,'matched_scalar',f'e{i}'] for i in range(3)],'advisors':{'military':[[i,'matched_scalar',f'm{i}'] for i in range(3)]},'historyRows':[],'forecastEconomic':[1,2,3]};cap=Capture()
    with pytest.raises(ValueError,match='WHOLE_CASE_BUDGET'):M.capture(c,cap,8)
    assert cap.calls==0;z=M.capture(c,cap,9);assert z['modelCalls']==9 and np.allclose(z['AB'],z['AB4']);assert 'truth' not in z


def test_actual_prefix_frames_match_original_and_each_other():
    script='''const L=require('../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js');const B=require('./sc08b_gs04b.js'),Q=require('./sc08b_gs04b2a.js');let s=L.start(62027007);let p=Q.prefix(s,2);let a=B.dispatch({op:'prefix',state:s,actor:2});let s1=B.dispatch({op:'advance',state:s});let q=Q.prefix(s1,2);console.log(JSON.stringify({same:JSON.stringify(p.state)===JSON.stringify(a),chain:JSON.stringify(p.frames[0].after)===JSON.stringify(p.frames[1].before),last:JSON.stringify(p.frames[1].after)===JSON.stringify(p.state),actors:p.frames.map(x=>x.actor),next:q.frames.map(x=>x.actor),original:s.acted}));'''
    x=json.loads(subprocess.check_output(['node','-e',script],cwd=M.JS.parent,text=True));assert x=={'same':True,'chain':True,'last':True,'actors':[0,1],'next':[1],'original':[]}
