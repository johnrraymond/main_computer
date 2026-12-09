"""GS04B3A: replay and counterfactual diagnostics with actual exported laboratory law."""
import copy,json,subprocess
import numpy as np
import pytest
from tools import nanojev_sc08b_gs04b3a as A
from tools import nanojev_sc08b_gs04b3 as X

@pytest.fixture(scope='module')
def real_round():
    # A controlled test fixture, not a research campaign: capital has food scarcity.
    script=r'''const L=require('../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js');let s=L.start(62027011);s.systems.length=18;s.actors.length=18;s.polities.length=3;s.links=s.links.filter(l=>l.a<18&&l.b<18);s.systems[5].stock.food=0;L.seal(s);L.invariants(s);let start=L.copy(s),actions=[];for(let actor=0;actor<18;actor++){let keys=L.actions(s,actor).map(L.key),selected=keys[0];L.execute(s,actor,L.actions(s,actor)[0]);L.invariants(s);actions.push({actor,selected,legalKeys:keys,after:L.copy(s)});}L.tick(s);L.invariants(s);console.log(JSON.stringify({state:start,actions,afterTick:s,capitalIDs:[5]}));'''
    req=json.loads(subprocess.check_output(['node','-e',script],cwd=A.JS.parent,text=True));return req,A.invoke(req)

def test_actual_replay_and_all_legal_actions(real_round):
    req,r=real_round;assert r['turn']==1 and len(r['positions'])==6 and len(r['actualActions'])==18
    for p in r['positions']:
        d=req['actions'][p['actor']];assert [x['key'] for x in p['candidates']]==d['legalKeys'];assert p['candidates'][0]['suffix']['status']=='OK'
        assert p['candidates'][0]['suffix']['afterTick']['capitalPopulation']==29
    c=next(p for p in r['positions'] if p['role']=='commerce');ship=next(z for z in c['candidates'] if z['key']=='ship:2:5:food:')
    assert ship['suffix']['status']=='OK' and ship['suffix']['capitalTickPopulationLoss']==0 and ship['suffix']['afterTick']['capitalPopulation']==30

def test_actual_state_corruption_rejected(real_round):
    req,_=real_round;q=copy.deepcopy(req);q['actions'][0]['after']['systems'][0]['stock']['food']+=1
    with pytest.raises(ValueError,match='RECORDED_ACTION_STATE_DRIFT'):A.invoke(q)

def test_existing_forecast_and_coordinator_parity(real_round):
    req,r=real_round
    p=next(z for z in r['positions'] if z['role']=='military');i=p['actor'];state=req['actions'][i-1]['after'];keys=req['actions'][i]['legalKeys'];ab=list(np.linspace(0,1,len(keys)))
    scores,e=X.forecast_scores(state,i,keys,ab,'military',X.EXPECTED);d={'actor':i,'legalKeys':keys,'selected':keys[int(np.argmax(scores))],'scores':scores,'components':{'AB':ab},'appliedPolicy':'learned-forecast','forecastAdvice':e}
    p=copy.deepcopy(p);p['selected']=d['selected'];assert A.analyze_position(p,d,1)['advisorParity']
    d['forecastAdvice']['hypotheses'][0][0][0][0]+=1
    with pytest.raises(ValueError,match='APPLIED_FORECAST_PARITY_DRIFT'):A.analyze_position(p,d,1)

def test_population_and_reserve_diagnostics(real_round):
    req,r=real_round;d=[{**x,'scores':[1.]+[0.]*(len(x['legalKeys'])-1),'appliedPolicy':'AB'} for x in req['actions']]
    q={'id':'test-t01','spec':{'id':'test'},'turn':1,'decisions':d,'request':req};row=A.summarize_round(q,r);agg=A.aggregate([row]);assert agg['overall']['positions']==6 and agg['overall']['populationOpportunityPositions']>=1
    assert row['actual']['capitalTickPopulationLoss']==1 and row['actual']['postTick']['foodElsewhere']>0
    c=next(p for p in row['positions'] if p['role']=='commerce');assert any(x['key']=='ship:2:5:food:' and x['actualSuffixPopulationImprovement'] for x in c['matchedSuffixOpportunities'])
    assert all(x['selectedScoreDelta']<=0 for x in c['matchedSuffixOpportunities'])

def test_incomparable_and_reserve_tradeoff():
    a=dict(capitalHeld=1,territory=4,capitalFood=2,capitalEnergy=3,capitalPopulation=30,fleet=4,utility=1);b=dict(a,capitalFood=0,capitalEnergy=2,capitalPopulation=29)
    d=A.contrast(a,b,1);assert A.improves_population(d) and A.improves_reserve(d)
    assert A.contrast(dict(a,capitalHeld=0),b,1) is None
    assert not A.improves_reserve(A.contrast(dict(a,capitalEnergy=0),b,1))

def test_suffix_does_not_substitute_illegal_orders():
    script=r'''const L=require('../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js'),A=require('./sc08b_gs04b3a.js');let s=L.start(7);let r=A.suffix(s,0,'wait:-1:-1::',[{actor:1,selected:'not-a-legal-order'}],[5]);console.log(JSON.stringify(r));'''
    r=json.loads(subprocess.check_output(['node','-e',script],cwd=A.JS.parent,text=True));assert r=={'status':'SUFFIX_ILLEGAL','blockedActor':1,'blockedKey':'not-a-legal-order'}
