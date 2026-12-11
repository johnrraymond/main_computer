import copy, json, os, zipfile
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pytest
from tools import nanojev_sc15k_hybrid as K
from tools import nanojev_sc08b_gs04b4 as B4

class SimulatedCapture:
    """Test double only: exercise original gate, prompt, offsets and receipt."""
    def __init__(self):
        self.calls=0;self.context=2048;self.h=SimpleNamespace(tok=None);self.N=SimpleNamespace(native_ids=lambda *a,**kw:None)
    def score(self,view,mode,rows,budget):
        assert len(view['candidates'])==len(rows)
        for _,_,prompt in rows:
            assert 'four successive ticks' in prompt and 'mean of the eight candidate scores' in prompt
            panel=json.loads(prompt.split('candidate ',1)[1].split('. What',1)[0]);assert np.asarray(panel).shape==(2,4)
        n=len(rows);self.calls+=n;return None,{'wide':[i*.0001 for i in range(n)]},None,['simulated-not-model']*n

def fixture():
    p=Path(os.environ.get('SC15K_SC15J_ARCHIVE',''))
    if not p.is_file():pytest.skip('set SC15K_SC15J_ARCHIVE to SC15J_extended_campaign_evidence.zip')
    with zipfile.ZipFile(p) as z:
        names={n.replace('\\','/'):n for n in z.namelist()};get=lambda k:json.loads(z.read(names[k]))['payload']
        return [(get(f'bundles/checkpoints/step-{i-1:08d}.json'),get(f'bundles/checkpoints/step-{i:08d}.json')) for i in (126,132,144,162)]

def spec(influence):return {'width':4,'mathOnly':not influence,'composition':'75-25','compositionControl':False,'neuralInfluence':float(influence),'neuralScoring':'wait-relative','shadowIntention':False}

def test_scoped_authorities():
    before=K.R.dominance_vector,K.Q.D.faculties,K.X.neural_receipt,K.H.bridge,K.H.verify_score
    with K.adapters():assert K.R.dominance_vector is K.dominance and K.X.neural_receipt is K.neural_receipt
    assert before==(K.R.dominance_vector,K.Q.D.faculties,K.X.neural_receipt,K.H.bridge,K.H.verify_score)

def test_horizon_shape_rejects_mixed():
    def row(n):return {'paths':[{'trace':[None]*(n+1),'vectors':[None]*n}]*2}
    with pytest.raises(ValueError,match='MIXED_HORIZON'):K.neural_view({'finalists':[row(4),row(8)]})
    with pytest.raises(ValueError,match='HORIZON_SHAPE'):K.ticks(row(6))

def test_sc15j_scores_and_neural_prefix_receipts():
    with K.adapters():
        for _,item in fixture():
            d=copy.deepcopy(item['decision']);x=d['strategic'];caps=x['capitalIDs'];assert K.A.C.compose(x,caps,False)==x['trialComposition'];v,h=K.neural_view(x);assert h==8
            cap=SimulatedCapture();x.update(K.neural_receipt(x,caps,(None,None,B4,cap),5.,'wait-relative'));x['scores']=K.X.final_scores(x,x['trialComposition'],spec(5));_,d['scores'],d['bundleChoice']=K.H.project(x,d['legalKeys']);d['modelCalls']=x['modelCalls'];d['hybridComparison']=K.comparison(d,spec(5));K.verify_score(d,d['legalKeys'],caps,spec(5));assert x['neuralWindow']['promptTicks']==4
            assert all(abs(a-b)<=.00625+1e-12 for a,b in zip(x['deepMathScores'],x['deepAdjustedScores']))
            if x['neuralStatus']=='APPLIED':
                x['neural']['faculties'][0][0][0][0]+=0.01
                with pytest.raises(ValueError,match='NEURAL_PREFIX_DRIFT'):K.verify_score(d,d['legalKeys'],caps,spec(5))

def test_native_matched_horizon_forecast_and_replay():
    prior,item=fixture()[0];d0=item['decision'];s=prior['state'];actor=d0['actor'];p=s['actors'][actor]['p'];caps={p:d0['strategic']['capitalIDs']};w=SimpleNamespace(state=s,actor=actor,initial_capitals=caps,memory=prior['memory'],variant='current',spec=spec(0))
    with K.adapters():
        v,d=K.infer(w,None);assert d['bundleReview']['horizonExperiment']['prefixChecks']==d0['bundleReview']['horizonExperiment']['prefixChecks'];assert d['strategic']['scores']==d0['strategic']['scores'];assert d['scores']==d0['scores'];key=K.winner(d['strategic']);assert key==d0['bundleReview']['horizonExperiment']['eightWinner']
        a=K.H.bridge('apply',s,actor=actor,key=d0['selected'],keys=v['keys'],scores=d['scores'],stateHash=v['stateHash']);assert K.digest(a['state'])==item['stateDigest'];dd=dict(d,actor=actor,selected=d0['selected'],legalKeys=v['keys'],receipt=a['receipt'],guardAfter=a['guardAfter']);m=K.H.action_memory(w.memory,s,a['state'],v,dd,a['receipt'],a['guardAfter']);r=K.H.bridge('replay-actions',s,decisions=[dd])['steps'][0];assert K.digest(r['state'])==item['stateDigest'];assert K.digest(K.H.action_memory(w.memory,s,r['state'],v,dd,a['receipt'],r['guardAfter']))==K.digest(m)
        # Same native root with simulated neural readouts: real forecasts and
        # receipt path, not a test of the trained model's actual judgment.
        w.spec=spec(5);cap=SimulatedCapture();v,d=K.infer(w,(None,None,B4,cap));assert d['strategic']['neuralWindow']['mathTicks']==8;assert cap.calls>0 and d['modelCalls']==cap.calls

def test_first_six_turns_keep_original_horizon(monkeypatch):
    result={'deterministic':False,'forecasts':[{'valid':True,'keys':['a','b']}]}
    monkeypatch.setattr(K,'OLD_BRIDGE',lambda *a,**kw:result)
    for t in range(6):assert K.extend_bridge('review',{'t':t}) is result
