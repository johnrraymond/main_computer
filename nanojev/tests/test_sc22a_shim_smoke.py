from copy import deepcopy
from itertools import product
import numpy as np
import pytest
from tools import nanojev_sc22a_shim_smoke as Q
from tools import nanojev_sc22_probability as S


def deck():
    def c(v):return {'forecasts':{'one':[{'vector':x} for x in v], 'responsive':[{'vector':x,'metrics':{'minCapitals':1,'minTerritory':6}} for x in v]}}
    return {'view':{'weights':[1,1,1,1,1],'horizon':4,'initial':{'capitals':1,'territory':6}},'candidates':{'0':c([[50]*5]*2),'1':c([[80,20,50,50,50],[80,20,50,50,50]])}}

@pytest.mark.parametrize('half,n',[(False,33),(True,43)])
def test_foldover_design(half,n):
    d=Q.design(half);assert len(d)==n
    x=np.array([r['levels'] for r in d if r['group']=='oa']);assert x.shape==(16,5)
    assert np.array_equal(x.T@x,16*np.eye(5));assert not x.sum(axis=0).any()
    assert all(not (x[:,i]*x[:,j]*x[:,k]).sum() for i,j,k in product(range(5),repeat=3))
    assert not set(map(tuple,x))&{r['levels'] for r in d if r['group']=='holdout'}

@pytest.mark.parametrize('mode',Q.HEADS)
def test_neutral_scaling_and_direction(mode):
    data=deck();old=deepcopy(data);rows={r['id']:r for r in Q.design(True)}
    vals={k:Q.formulate(data,1,mode,r)[1] for k,r in rows.items()}
    assert vals['neutral']==vals['repeat']==vals['scale']==.5
    assert vals['single-0-+1']>.5>vals['single-0--1']
    assert vals['single-1--1']>.5>vals['single-1-+1']
    assert vals['single-0-+1']>=vals['half-0-+1']>.5
    assert data==old
    assert Q.formulate(data,1,mode,rows['neutral'])[0]==S.formulation(data,1,mode)[0]
    for r in rows.values():assert Q.formulate(data,0,mode,r)[1]==.5

@pytest.mark.parametrize('mode',Q.HEADS)
def test_exact_reference_and_negative_controls(mode):
    rows=[]
    for r in Q.design(True):
        _,y,_=Q.formulate(deck(),1,mode,r);rows.append(dict(r,exact=y,raw=y))
    t=Q.summarize(rows,1e-9)
    for g in ('single','oa','holdout','mainEffectSigns','singleReversal'):
        assert t[g]['correct']==t[g]['informative']
    assert t['constantHalf']['informative']>0 and t['constantHalf']['correct']==0
    assert t['reversedControl']['correct']==0
    for r in rows:r['raw']=.5
    t=Q.summarize(rows,1e-9);assert t['single']['correct']==0 and t['single']['abstain']==t['single']['informative']
    rows[0]['raw']=2
    t=Q.summarize(rows,1e-9);assert t['single']['invalid']==t['single']['informative'] and t['outOfRange']==1


def test_balanced_direction_and_neutral_not_counted_as_success():
    t=Q.evaluate_pairs([(1,1,True),(-1,1,True),(0,0,True),(0,2,True),(1,0,False)],.002)
    assert t['informative']==3 and t['correct']==1 and t['invalid']==1
    assert t['positive']==2 and t['negative']==1 and t['balancedDirectionAccuracy']==.25
    assert t['neutral']==2 and t['neutralCorrect']==1


def test_additive_shards_fit_only_on_calibration_and_no_labels():
    # Frozen test-double readout; central feature difference recovers axis directions.
    class Reader:params={'base-ridge':(np.zeros(5),np.ones(5),np.array([.03,-.02,0.,0.,0.]),.5,1.)}
    rs=[]
    for block in ('cal1','cal2','hold'):
        for r in Q.design():
            x=np.array(r['levels'],float);raw=float(S.predict(x[None,:],Reader.params['base-ridge'])[0])
            rs.append(dict(r,block=block,mode='component_probability',activation=x.tolist(),raw=raw,exact=0. if block=='hold' else 1.))
    a=Q.representation_shims(rs,Reader(),['cal1','cal2'])
    assert a['component_probability']['vectors']==np.eye(5).tolist()
    assert all('latent' not in r for r in rs if r['block']!='hold')
    assert all(r['latent']==pytest.approx(r['raw']) for r in rs if r['block']=='hold')


def test_live_requires_lineage(tmp_path):
    with pytest.raises(SystemExit):Q.main(['--root',str(tmp_path/'out'),'--campaign-root',str(tmp_path)])
    assert not (tmp_path/'out').exists()
