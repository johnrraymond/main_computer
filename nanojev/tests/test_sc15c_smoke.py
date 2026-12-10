import json, os
from pathlib import Path
import numpy as np
import pytest
from tools import nanojev_sc15c_smoke as S
from tools.nanojev_sc14c_action_diagnostic import readzip

@pytest.fixture
def arms():
    p=Path(os.environ.get('SC15C_SC14C_ARCHIVE',''))
    if not p.is_file():pytest.skip('set SC15C_SC14C_ARCHIVE to the SC14C result')
    return readzip(p)['math-0090-probe.json']['arms']

def rows(arms):
    out=[]
    for name in ('WW','AW','AB'):
        f=arms[name]['forecast'];paths=[h['trace'] for h in f];v=[x['score'] for x in paths]
        out.append(dict(name=name,valid=True,paths=paths,score=.5*sum(v)/2+.5*min(v)))
    return out

def test_transient_preserves_scalar_prompt():
    base=[[0,'matched_scalar','original Numerical answer:'],[1,'matched_scalar','other Numerical answer:']]
    t={'status':'active','remainingCost':None,'reversalCost':None,'completedStages':1}
    r=S.with_transient(base,t);assert all(x[:2]==y[:2] and x[2].endswith(y[2]) for x,y in zip(r,base));assert all('"reversalCost":null' in x[2] for x in r);assert base[0][2]=='original Numerical answer:'

def test_recorded_bundle_value(arms):
    r=rows(arms);v=S.all_values(r,[17]);assert v==pytest.approx({'WW':.6525876263888579,'AW':.6685769835484998,'AB':.6545817389404274},abs=1e-12)
    d=S.scores([x['name'] for x in r],[S.candidate(i,x) for i,x in enumerate(r)],[17],None,0.)
    assert d['winner']=='AW' and d['modelCalls']==0 and d['neural']['status']=='MATH_ONLY'

def test_transient_model_receipt(arms,monkeypatch):
    from tools import nanojev_sc08b_gs04b4 as B4
    from types import SimpleNamespace
    # Test wiring only; not a real neural model or evidence of understanding.
    class Cap:
        calls=0;context=4096;h=SimpleNamespace(tok=None);N=SimpleNamespace(native_ids=lambda *a,**k:None)
        def score(self,view,policy,rows,anchor):
            self.calls+=len(rows);return None,{'wide':[0.,.0005,.001][:len(rows)]},len(rows),['fixture']*len(rows)
    cap=Cap();r=rows(arms);f=[S.candidate(i,x) for i,x in enumerate(r)];keys=[x['name'] for x in r]
    # Explicitly inactive gate: experimental readout must not change decision.
    def inactive(d,*a):return dict(deepAdjustedScores=d['deepMathScores'],modelCalls=0,neuralStatus='NONDISCRIMINATING',neural={'status':'NONDISCRIMINATING'})
    monkeypatch.setattr(S.X,'neural_receipt',inactive)
    d=S.scores(keys,f,[17],(None,None,B4,cap),5.,{'status':'active','completedStages':1});ex=d['transientExperiment'];assert not ex['gateActive'] and ex['scores']==d['normal'];assert d['modelCalls']==cap.calls==3
    assert all('Active undertaking transient' in x[2] for x in ex['prompts']);assert ex['scoring']['offsets'][0]==0

def test_chain_detects_control_state_mutation(tmp_path):
    # Use the existing SC15B snapshot constructor; corrupted but rehashed state
    # must not be accepted as a non-execution command.
    from tools.sc15a_bundles import supply_chain
    s={'t':0,'acted':[],'systems':[{'id':i,'owner':0} for i in range(3)],'actors':[{'id':0,'p':0,'role':'commerce'}], 'routes':[], 'links':[{'a':0,'b':1,'capacity':8},{'a':1,'b':2,'capacity':8}], 'metrics':{'invalid':0}}
    e=S.E.authorize(supply_chain(s,0,[0,1,2],'energy'),{'commerce'});h,e=S.B.seal(tmp_path,0,s,e,{'type':'authorization'},None);e=S.E.command(e,'interrupt','test');S.B.seal(tmp_path,1,dict(s,t=1),e,{'type':'interrupt'},h)
    with pytest.raises(ValueError,match='CONTROL_MUTATED_GAME'):S.verify_chain(tmp_path)
