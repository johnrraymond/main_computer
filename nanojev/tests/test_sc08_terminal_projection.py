from tools import nanojev_sc08_terminal_projection as P
import pytest

def test_matched_differential_is_not_absolute_prediction():
    rows=[dict(task='t',trajectory=0,mutation={},cohort=0,cut=6,method='wait',seed=1,device='cpu',variant=variant,actual={'x':v},predicted={'x':v+10},prefixModelCalls=20,fullModelCalls=100,prefixEvaluationSeconds=2,fullEvaluationSeconds=10,elapsedSeconds=.1) for variant,v in [('base',2),('mutant',5)]]
    pairs,summary=P.aggregate(rows)
    assert pairs[0]['actualDelta']==pairs[0]['predictedDelta']=={'x':3}
    assert summary[0]['metrics']['x']['nonzeroSignCorrect']==1
    points=P.operating_points(rows,pairs)
    assert points[-1]['cut']=='focal-end'
    assert points[-1]['exactDifferentials']==1
    assert points[-1]['exactAbsoluteAndRelativeVectors']==0
    assert points[-1]['prefixModelCalls']==40
    assert points[-1]['fullModelCalls']==200
    with pytest.raises(ValueError,match='INCOMPLETE_PAIR'):P.aggregate(rows[:1])
    rows[1]['device']='cuda'
    with pytest.raises(ValueError,match='PAIR_DRIFT'):P.aggregate(rows)

def test_vector_relative_and_territorial():
    s={'winner':None,'leaders':[0,1],'totals':[{'id':0,'credits':5,'stocks':{'energy':8}},{'id':1,'credits':3,'stocks':{'energy':4}}]}
    assert P.vector(s,0)=={'territorialScore':.5,'absolute.credits':5,'absolute.stock.energy':8,'relative.credits':2,'relative.stock.energy':4}
