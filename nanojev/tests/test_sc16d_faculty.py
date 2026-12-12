from pathlib import Path
import json, os
from types import SimpleNamespace
import pytest
from tools import nanojev_sc16d_faculty as D
from tools import nanojev_space_captain as L

@pytest.mark.parametrize('family,method',[('bayes_posterior','baseline'),('arms_race','nearest'),('captain_resource_assignment','baseline'),('captain_mission_commitment','baseline'),('captain_tactical_time_step','baseline')])
def test_family_specific_route(family,method):
    assert D.route(family)['status']=='DETERMINISTIC_ONLY'
    assert D.route(family,shadow=True)['method']==method
    assert D.route(family,shadow=True)['status']=='SHADOW_ONLY'

@pytest.mark.parametrize('family',['hawk_dove','coordination','captain_ship_defense','unknown','captain_signed_offset'])
def test_abstention(family):assert D.route(family,shadow=True)['status']=='ABSTAIN'

def test_dispatch_exact_and_shadow():
    args=('captain_resource_assignment',{'remaining_resources':42,'assigned_resources':14},{'scope':'test'})
    r=D.dispatch(*args);assert r['deterministic_value']==28 and r['shadow_case'] is None
    s=D.dispatch(*args,shadow=True);assert s['deterministic_value']==28 and s['shadow_case']['prompt']=='A captain has 42 uncommitted resources and assigns 14 to a new task. How much remains uncommitted?'

def test_require_real_bayes_operands():
    with pytest.raises(ValueError,match='EXPLICIT_PROBABILITIES'):D.make_case('bayes_posterior',{'prior':0.5},{})
    with pytest.raises(ValueError,match='IMPOSSIBLE_SIGNAL'):D.make_case('bayes_posterior',{'prior':0.5,'l_true':0,'l_false':0},{})
    assert D.dispatch('bayes_posterior',{'prior':0.5,'l_true':0.8,'l_false':0.2},{})['deterministic_value']==pytest.approx(0.8)

def test_explicit_arms_race_payoff():
    p={'U':[[[2,0],[6,-3]],[[-1,4],[5,3]]],'row_actions':['Arm','Disarm'],'column_actions':['Arm','Disarm'],'rival_index':1}
    assert D.dispatch('arms_race',p,{})['deterministic_value']==0
    p['U'][1][1][0]=7
    assert D.dispatch('arms_race',p,{})['deterministic_value']==1

def test_launcher_guard(monkeypatch):
    called=[];monkeypatch.setattr(L,'import_module',lambda n:SimpleNamespace(main=lambda args:called.append((n,args))))
    with pytest.raises(SystemExit):L.main(['--root','r','--neural-influence','5'])
    assert not called
    L.main(['--root','r','--neural-influence','5','--legacy-wide']);assert called[-1][0]=='tools.nanojev_sc14b_experiment'
    L.main(['--root','r','--faculty-audit','a.zip']);assert called[-1]==('tools.nanojev_sc16d_faculty',['--root','r','--archive','a.zip'])
    with pytest.raises(SystemExit):L.main(['--root','r','--faculty-audit','a.zip','--bundles'])

def evidence():
    p=os.environ.get('SC16D_EVIDENCE_DIR')
    if not p:pytest.skip('optional original AI16 evidence directory')
    return D.Evidence(p)

def test_original_prompt_and_oracle_parity():
    e=evidence();held=D.prepare(e)['holdout'];assert len(held)==10
    for c in held:
        source=c['source']['source'];op={k:source[k] for k in ('U','row_actions','column_actions','rival_index')} if source['kind']=='matrix' else source['parameters']
        x=D.make_case(c['family'],op,{'scope':'native parity'},policy=e.policy)
        assert x['prompt']==c['prompt'];assert float(x['expected'])==pytest.approx(float(c['expected']),abs=1e-12)

def test_actual_campaign_dispatch():
    e=evidence();p=os.environ.get('SC16D_CAMPAIGN_ARCHIVE')
    if not p:pytest.skip('optional original campaign')
    d=D.prepare(e,p,True);assert d['audit']['institutional_decisions']==216
    assert d['audit']['observed_positive_debits']==149
    assert d['audit']['enemy_intent_abstain_no_calibrated_likelihoods']==36
    assert d['audit']['arms_race_abstain_no_explicit_payoffs_and_rival_action']==36
    assert len(d['transfer'])==12 and len(d['holdout'])==18
    assert d['max_requested_feature_reads']==2
    assert all(c['family']=='captain_resource_assignment' for c in d['transfer'])


def test_semantic_typed_shadow_only():
    p={'prompt':'A captain has 4 ships.','expected':{'nodes':[{'id':'n','kind':'quantity','span':[14,15]}],'edges':[]}}
    assert D.dispatch('object_reconstruction',p,{'scope':'annotated input'})['status']=='ABSTAIN'
    r=D.dispatch('object_reconstruction',p,{'scope':'annotated input'},shadow=True)
    assert r['shadow_case']['population']=='semantic' and r['deterministic_value'] is None
    assert D.dispatch('object_reconstruction',{'systems':[]},{},shadow=True)['status']=='ABSTAIN'


def test_native_address_dispatch_with_simulated_model_io(monkeypatch):
    from contextlib import contextmanager
    from tools import nanojev_ai15_native as N, nanojev_ai16 as F
    e=evidence();plan=D.prepare(e);arms=[c for c in plan['holdout'] if c['family']=='arms_race'];assert len(arms)==2
    selected={c['id']:e.nearest_holdout[c['id']] for c in arms};seen=[]
    @contextmanager
    def vocab(a):yield SimpleNamespace(identity=e.probe['key']['feature_identity']['model'])
    # Use a real __len__ method, not an instance attribute.
    class Tok:
        all_special_ids=[]
        def __len__(self):return 200000
    @contextmanager
    def wide(a,p):
        def predict(c,body,side):
            seen.append((c['id'],list(body),side));return {'wide':float(next(x['expected'] for x in plan['holdout'] if x['id']==c['id']))}
        yield SimpleNamespace(identity=e.report['head_identities']['wide'],tok=Tok(),predict=predict)
    monkeypatch.setattr(N,'open_vocab',vocab);monkeypatch.setattr(N,'open_wide',wide);monkeypatch.setattr(N,'release',lambda:None)
    monkeypatch.setattr(F,'feature',lambda v,p:[0.]*len(e.probe['value']['center']))
    monkeypatch.setattr(F,'resolve_features',lambda p,z:({'nearest':[selected[c['id']] for c in arms]},{}))
    r=D.capture(e,plan,SimpleNamespace());assert r['requested_predictions']==10 and r['feature_reads']==2
    for cid,body,side in seen:
        entry=e.bank[selected.get(cid,0)];assert (body,side)==(entry['ids'],entry['side'])
    assert all(x['authority']=='SHADOW_ONLY' for x in r['records'])
