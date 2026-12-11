from types import SimpleNamespace
import pytest
from tools import nanojev_sc19e_campaign as S


def test_raw_odd_contrast():
    assert S.contrast(2,-2)>0
    assert S.contrast(-2,2)==-S.contrast(2,-2)
    assert S.contrast(4,4)==0
    with pytest.raises(ValueError):S.contrast(float('nan'),0)


def test_only_admitted_candidates_and_order_reversal():
    d={'scores':[1.,0.,.5,-1.], 'eligibleFinalists':[0,2]}
    orders=[{'k':x} for x in ('wait','attack','recruit','raid')];calls=[]
    def read(p):
        calls.append(p);return {'margin':4 if 'Option A: {"k":"recruit"}' in p else -4}
    winner,rows=S.selection(d,orders,'common','synthesis',read)
    assert winner==2 and len(calls)==2 and len(rows)==1
    assert 'Option A: {"k":"wait"}' in calls[1]
    assert all('attack' not in p and 'raid' not in p for p in calls)
    assert S.selection(d,orders,'common','math',read)==(0,[])
    assert len(calls)==2


def test_decomposed_and_indifference():
    d={'scores':[2.,1.], 'eligibleFinalists':[0,1]};calls=[]
    def read(p):calls.append(p);return {'margin':3}
    winner,rows=S.selection(d,[{'k':'wait'},{'k':'recruit'}],'common','decomposed',read)
    assert winner==0 and len(rows)==7 and len(calls)==14
    assert all(x['odd']==0 for x in rows)


def test_observation_boundary():
    g=S.Game()
    try:
        state=g.call('start',seed=62027160,scenario='directed')
        view=g.call('view',state=state,actor=0)
        msg=S.context(view)
        assert all(n['stock'] is None for n in view['systems'] if n['owner']!=0)
        assert 'null means unknown' in msg and '"ledger"' not in msg
        assert '"metrics"' not in msg and '"reports"' not in msg
        assert '"stateHash"' not in msg
        assert S.prompt(msg,{'k':'wait'},{'k':'research'},'minimal').endswith('Answer YES or NO.\nAnswer:')
    finally:g.close()


def test_no_neural_fallback(tmp_path):
    with pytest.raises(SystemExit):S.main(['--root',str(tmp_path/'x'),'--policies','math','minimal'])
    assert not (tmp_path/'x').exists()


def test_pairwise_campaign_accounting():
    d={k:4 for k in ('territory','population','fleet','effectiveCapacity','credits','inventory','legitimacy','unrest','incumbentChanges')}
    r={'scenario':'directed','seed':7,'turns':8,'width':4,'final':d,'continuousCapital':True,'capitalLossCheckpoints':0,'modelCalls':0,'overrides':0,'wallSeconds':1.}
    other=dict(r,policy='synthesis',final=dict(d,territory=5),modelCalls=10,overrides=2)
    x=S.comparisons([dict(r,policy='math'),other])[0]
    assert x['delta']['territory']==1 and x['modelCalls']==10
