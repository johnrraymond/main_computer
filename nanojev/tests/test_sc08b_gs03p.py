import copy
import numpy as np
import pytest
from tools import nanojev_sc08b_gs03p as P
from tools import nanojev_sc08b_gs03a as A
from test_sc08b_gs03 import state, D


def fixture():
    def b(v,cap,territory):return {'vector':v,'metrics':{'minCapitals':cap,'minTerritory':territory}}
    w={'key':'wait:0','forecasts':{'responsive':[b([10,20],1,4),b([10,20],1,4)]},'truth':{'private':999}}
    c={'key':'attack:1','forecasts':{'responsive':[b([20,20],1,4),b([0,0],0,3)]},'truth':{'private':888}}
    return {'weights':[1,3],'initial':{'capitals':1,'territory':4}},c,w

def test_exact_probability_and_relative():
    v,c,w=fixture();labels={m:P.formulation(v,c,w,m)[1] for m in P.MODES}
    assert labels['original']==pytest.approx(13)
    assert labels['matched_scalar']==pytest.approx(13)
    assert labels['relative']==pytest.approx(-4.5)
    assert labels['win_probability']==pytest.approx(.65)
    assert labels['component_probability']==pytest.approx(.65*(.25+.75*.5))
    assert labels['survival_probability']==pytest.approx(.65)
    assert P.formulation(v,w,w,'win_probability')[1]==.5
    assert P.formulation(v,w,w,'relative')[1]==0

def test_prompts_hide_authoritative_truth_and_share_evidence():
    v,c,w=fixture();original=[P.formulation(v,c,w,m) for m in P.MODES];c['truth']={'DO_NOT_EXPOSE':100000000};w['truth']={'DO_NOT_EXPOSE':-1};assert original==[P.formulation(v,c,w,m) for m in P.MODES]
    prefix='Each vector is ordered as the objective weights. Utility is the weighted mean of its entries. '
    assert len({p.split(prefix)[0] for p,y in original[1:]})==1
    assert all('DO_NOT_EXPOSE' not in p for p,y in original)

def test_real_game_counterfactual(tmp_path):
    v=D.rpc(state(tmp_path),0,4,tmp_path);cs=v['candidates'];w=next(c for c in cs if c['key'].startswith('wait:'))
    for c in cs:
        expected=D.expected(c,'responsive',v['weights']);p=P.formulation(v,c,w,'original');assert p[0]==D.prompt(v,c,'compact-responsive') and p[1]==pytest.approx(expected)
        assert P.formulation(v,c,w,'matched_scalar')[1]==pytest.approx(expected)
        assert P.formulation(v,c,w,'relative')[1]==pytest.approx(expected-D.expected(w,'responsive',v['weights']))
        for mode in P.PROB:assert 0<=P.formulation(v,c,w,mode)[1]<=1

def test_selection_whole_groups_and_label_blind():
    rows=[]
    def add(s,g,role,size,world):
        for i in range(size):rows.append({'split':s,'group':'strategic:'+g,'family':'strategic:'+role,'source':'authoritative_counterfactual','world':world,'target':i})
    for s in ('train','exam'):
        for j,role in enumerate(P.ROLES):add(s,s+str(j),role,5+j,s+str(j))
    for i,g in enumerate(P.REG):add('regression',g,'military' if i else 'ruler',5+i,'regression')
    chosen=P.select(rows);assert sum(len(j) for _,_,j in chosen)<=100
    assert all(j==A.groups(rows,s)[g] for s,g,j in chosen)
    assert P.select([dict(r,target=-r['target']) for r in rows])==chosen
    assert all(sum(s==a for s,g,j in chosen)>=2 for a in ('train','exam','regression'))

def test_ridge_train_only_and_blend():
    x=np.array([[0.,1.],[1.,0.],[2.,-1.],[3.,-2.],[4.,-3.],[5.,-4.]])
    y=np.array([0.,1.,2.,3.,4.,5.]);fit=[[0,1],[2,3]]
    p=P.fit_scalar(x,y,fit);y[4:]=-999;assert np.array_equal(p,P.fit_scalar(x,y,fit));assert p[-1]>p[0]
    deck=[]
    for mode in P.MODES:
        for s in ('train','exam','regression'):
            for i in range(3):deck.append({'mode':mode,'split':s,'group':s,'key':str(i),'target':i/2,'truth':i,'minCapitals':1 if i==2 else 0,'minTerritory':i})
    targets=np.array([r['target'] for r in deck]);b=P.combine(deck,{m:targets for m in ('relative','win_probability','component_probability')});r=P.score(deck,'original',b)
    assert all(v['meanRegret']==0 and v['capitalLosses']==0 for v in r.values())
    r=P.score(deck,'survival_probability',np.full(len(deck),2.));assert r['exam']['probabilityOutOfRange']==3


def test_full_readout_report(tmp_path):
    import torch
    torch.set_num_threads(1);deck=[]
    for mode in P.MODES:
        for split in ('train','exam','regression'):
            for group in range(2):
                for i in range(3):deck.append({'mode':mode,'split':split,'group':split+str(group),'key':str(i),'target':i/2,'truth':i,'minCapitals':int(i==2),'minTerritory':i})
    x=np.random.default_rng(3).normal(size=(len(deck),4,3)).astype(np.float32);f=A.feature(x,'layer9_final');y=np.array([r['target'] for r in deck]);train=np.array([i for i,r in enumerate(deck) if r['split']=='train']);_,coef=A.geometric(f,y,train)
    hashes={};reps={}
    for mode in ('base','lora'):
        name='layer9_final';p=tmp_path/'readouts'/f'{mode}-{name}-geometric.npz';A.atomic_npz(p,**coef);hashes[mode+'-geometric']=A.sha(p);reps[mode]={'selectedByDev':name}
    nn=torch.nn
    class Joint(nn.Module):
        def __init__(self):
            super().__init__();self.body=nn.Sequential(nn.LayerNorm(6),nn.Linear(6,512),nn.GELU(),nn.Linear(512,128),nn.GELU());self.value=nn.Linear(128,1);self.sign=nn.Linear(128,3);self.mag=nn.Linear(128,1)
    p=tmp_path/'training/lora-joint/best.pt';p.parent.mkdir(parents=True);torch.save({'net':Joint().state_dict(),'inputWidth':6,'kind':'joint'},p)
    sr={'representations':reps,'arms':{'lora-joint':{'sha256':A.sha(p),'representation':'layer9_final'}}};plan={'qualification':'test','readoutHashes':hashes}
    result=P.evaluate(plan,deck,{'base':x,'lora':x},y,tmp_path,sr,torch)
    assert result['status']=='COMPLETE' and len(result['arms'])==50 and len(result['controls'])==7
    assert result['controls']['relative']['exam']['meanRegret']==0
    assert result['arms']['lora-joint/original']['regression']['positions']==2
