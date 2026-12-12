import re
import json
import pytest
from tools import nanojev_sc24_logit_pilot as P


def test_exact_reference_and_fixed_deck():
    cases=P.deck()
    assert cases==P.deck() and len(cases)==24
    assert len({c['id'] for c in cases})==24
    for cohort in ('tradeoff','dominance'):
        subset=[c for c in cases if c['cohort']==cohort]
        assert len(subset)==12 and sum(c['expected']>0 for c in subset)==6
    for c in cases:
        x,y=c['x'],c['y']; assert c['expected']==sum(x)-sum(y)
        assert P.oracle(y,x)==-c['expected']
        assert all(0<=v<=1000 for v in (*x,*y))
        if c['cohort']=='tradeoff': assert x[0]<y[0] and x[1]>y[1]
        else: assert (x[0]-y[0])*(x[1]-y[1])>0
        assert f'Option A: population {x[0]}, fleet strength {x[1]}' in P.prompt(c,False)
        assert f'Option B: population {x[0]}, fleet strength {x[1]}' in P.prompt(c,True)


class Mock:
    def __init__(self,mode='good'):
        self.mode=mode; self.calls=0; self.prepared=False
    def forward(self,question,level=0):
        self.calls+=1
        a,b,c,d=map(int,re.findall(r'population (\d+), fleet strength (\d+)',question)[0]+re.findall(r'population (\d+), fleet strength (\d+)',question)[1])
        z=(a+b-c-d)/100
        if self.mode=='position': z=1
        if self.mode=='tradeoff_wrong' and (a-c)*(b-d)<0: z=-z
        if level: z+=level*(b-d)/100
        if level and self.mode=='impair': z=-z
        return dict(logits=[z,0.],labelTokenIDs=[1,2],choiceProbabilityMass=.9,inputSHA256=P.digest(question))
    def prepare(self):
        self.prepared=True;self.calls+=2;return {'mock':True}
    def assert_frozen(self): pass


def test_success_path(tmp_path):
    m=Mock(); r=P.evaluate(m,P.deck(),tmp_path,{})
    assert r['status']=='PILOT_DIRECTIONAL_SIGNAL' and r['modelCalls']==148
    assert r['neutral']['tradeoff']['bothOrdersCorrect']==12
    assert r['shim']['tradeoffDirectionalBothOrders']==12
    assert r['shim']['dominancePreservedBothDirections']==12
    assert all(x['exact'] for x in r['restore'])
    assert len((tmp_path/'predictions.jsonl').read_text().splitlines())==144
    assert json.loads((tmp_path/'report.json').read_text())['status']==r['status']


def test_position_bias_does_not_prevent_observation(tmp_path):
    m=Mock('position');r=P.evaluate(m,P.deck(),tmp_path,{})
    assert r['status']=='PILOT_OBSERVATION_COMPLETE_NEUTRAL_FAILED' and m.prepared and m.calls==148
    assert r['neutral']['tradeoff']['bothOrdersCorrect']==0
    assert r['shim']['observedTradeoffs']==12
    assert r['shim']['observedOpposedBothOrders']==12
    assert not r['qualificationGatePassed']
    diag=r['logitDiagnostics']['neutral']['tradeoff']
    assert diag['averagedCorrect']==0 and diag['meanRawLabelIntercept']==1
    assert diag['pearsonExactMargin'] is None
    assert diag['choiceMass']['belowOnePercent']==0


def test_direction_observable_without_correct_tradeoff_arithmetic(tmp_path):
    m=Mock('tradeoff_wrong');r=P.evaluate(m,P.deck(),tmp_path,{})
    assert r['neutral']['tradeoff']['bothOrdersCorrect']==0
    assert r['neutral']['dominance']['bothOrdersCorrect']==12
    assert r['shim']['eligibleNeutralCorrectTradeoffs']==0
    assert r['shim']['observedOpposedAveraged']==12
    assert r['shim']['observedOpposedBothOrders']==12
    assert r['shim']['dominancePreviouslyCorrectAveraged']==12
    assert r['shim']['dominancePreviouslyCorrectAveragedPreserved']==12
    assert not r['qualificationGatePassed'] and m.calls==148
    assert all(x['exact'] for x in r['restore'])


def test_diagnostics_distinguish_label_intercept_and_choice_mass():
    cases=P.deck(); rows={}
    for c in cases:
        for rev in (False, True):
            rows[c['id'],rev]={'marginX':c['expected']/100 + (-2 if rev else 2),'choiceProbabilityMass':.001 if rev else .5}
    d=P.logit_diagnostics(cases,rows)
    for cohort in d.values():
        assert cohort['averagedCorrect']==12
        assert cohort['meanRawLabelIntercept']==pytest.approx(2)
        assert cohort['pearsonExactMargin']==pytest.approx(1)
        assert cohort['choiceMass']['belowOnePercent']==12
        assert sum(b['n'] for b in cohort['byAbsoluteExactMargin'].values())==12


def test_dominance_damage_rejected(tmp_path):
    m=Mock('impair');r=P.evaluate(m,P.deck(),tmp_path,{})
    assert r['status']=='PILOT_SHIM_GATE_NOT_MET'
    assert r['shim']['dominancePreservedBothDirections']<12


def test_contextual_choice_token_guard():
    class Tok:
        all_special_ids=[]
        def apply_chat_template(self,*args,**kwargs):return 'PROMPT'
        def __call__(self,s,**kwargs):return {'input_ids':[0,1]+([2] if s.endswith(' A') else [3] if s.endswith(' B') else [])}
        def decode(self,ids,**kw):return {2:' A',3:' B'}[ids[0]]
    assert P.encode_choice(Tok(),'q')==([0,1],[2,3])
    class Broken(Tok):
        def __call__(self,s,**kwargs):return {'input_ids':[9,2]} if s.endswith(' A') else super().__call__(s,**kwargs)
    with pytest.raises(ValueError,match='CHOICE_TOKEN_BOUNDARY'):P.encode_choice(Broken(),'q')


def test_native_hook_scoped_on_toy_backbone():
    torch=pytest.importorskip('torch')
    from types import SimpleNamespace
    class Tok:
        all_special_ids=[]
        def apply_chat_template(self,*args,**kwargs):return 'PROMPT'
        def __call__(self,s,**kwargs):return {'input_ids':[0,1]+([2] if s.endswith(' A') else [3] if s.endswith(' B') else [])}
        def decode(self,ids,**kw):return {2:' A',3:' B'}[ids[0]]
    class Model(torch.nn.Module):
        def __init__(self):
            super().__init__();self.model=SimpleNamespace(layers=[torch.nn.Identity() for _ in range(14)])
        def forward(self,input_ids,**kwargs):
            t=torch.zeros((1,input_ids.shape[1],4)); t[0,-1,2]=1
            for layer in self.model.layers:t=layer(t)
            return SimpleNamespace(logits=t)
    r=P.Native(torch,Model(),Tok(),'cpu',{})
    r.delta=torch.tensor([0.,0.,2.,-2.]);n=r.forward('q');plus=r.forward('q',1);minus=r.forward('q',-1);restored=r.forward('q')
    assert n['logits']==[1.,0.] and plus['logits']==[3.,-2.] and minus['logits']==[-1.,2.]
    assert n==restored and not r.layer._forward_hooks
