import copy
import numpy as np
import pytest
from tools import nanojev_sc08b_gs04b3b as M
from test_sc08b_gs04b3a import real_round

class Capture:
    def __init__(self):self.calls=0
    def cost(self,rows):return len(rows)
    def score(self,v,policy,rows,anchor):
        self.calls+=len(rows);return None,{'wide':[float(i) for i,_,_ in rows]},None,['test']*len(rows)

def fixture(real_round):
    req,replay=real_round;p=next(z for z in replay['positions'] if z['role']=='commerce');d=req['actions'][5];keys=d['legalKeys'];d={**d,'scores':[1.]+[0.]*(len(keys)-1),'appliedPolicy':'AB'};q={'id':'test','spec':{'id':'test','seed':7}};view={'stateHash':'x','candidates':[{'key':k} for k in keys]};return q,p,d,view

def test_all_candidates_and_frozen_forecast_arithmetic(real_round):
    q,p,d,v=fixture(real_round);c=M.make_case(q,p,d,v);n=len(c['keys']);assert all([r[0] for r in c['rows'][m]]==list(range(n)) for m in M.MODES);assert all(c['forecast'][m][0]==.5 for m in ('probability','trajectory'))
    x=np.asarray(c['forecastValues']);assert np.allclose(x[:,:,1,0].mean(1),c['forecast']['scalar']);assert np.allclose(M.sign(x-x[0]).mean((1,2,3)),c['forecast']['trajectory'])

def test_truth_never_enters_prompt(real_round):
    q,p,d,v=fixture(real_round);c=M.make_case(q,p,d,v);z=copy.deepcopy(p)
    for k in z['candidates']:k['truth']={'secret':'987654321'};k['suffix']={'secret':'987654321'}
    assert M.make_case(q,z,d,v)==c

def test_budget_preserves_complete_mode(real_round):
    q,p,d,v=fixture(real_round);c=M.make_case(q,p,d,v);cap=Capture();n=len(c['keys'])
    with pytest.raises(ValueError,match='WHOLE_MODE_BUDGET'):M.capture(c,'scalar',cap,n-1)
    assert cap.calls==0;z=M.capture(c,'scalar',cap,n);assert z['modelCalls']==n and len(z['scores'])==n

def test_assessment_and_legal_shipment(real_round):
    q,p,d,v=fixture(real_round);c=M.make_case(q,p,d,v);g={m:c['forecast'][m] for m in M.MODES};a=M.assess([c],[p],[g]);assert not a['liveAdmitted'];assert a['decisionResults']['AB']['meanSuffixDeltaFromAB']['capitalPopulation']==0;assert len(a['decisions'][0]['shuffled']['Wide'])==32
    s=np.zeros(len(c['keys']));s[c['keys'].index('ship:2:5:food:')]=1;z=M.outcome(c,p,s);assert z['suffixDeltaFromAB']['capitalPopulation']==1
    for arm in a['decisionResults']:assert a['decisionResults'][arm]['suffixComparable']<=a['decisionResults'][arm]['positions']

def test_nonprivileged_scores_independent_of_replay(real_round):
    q,p,d,v=fixture(real_round);c=M.make_case(q,p,d,v);g={m:c['forecast'][m] for m in M.MODES};a=M.arm_scores(c,g);z=copy.deepcopy(p)
    for t in z['candidates']:t['truth']['checkpoints'][-1]['capitalPopulation']+=100
    b=M.arm_scores(M.make_case(q,z,d,v),g);assert all(np.array_equal(a[k],b[k]) for k in a)
