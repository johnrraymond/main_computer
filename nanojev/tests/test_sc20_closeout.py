import pytest
from tools import nanojev_sc20_closeout as C

def test_empty_and_short_evidence_never_admit():
    assert all(x['status']=='WITHHELD' for x in C.gate([])['arms'].values())
    final=dict(population=80,effectiveCapacity=6,legitimacy=60,credits=100,inventory=100,territory=6,fleet=10)
    base=dict(scenario='directed',seed=7,turns=1,width=4,final=final,continuousCapital=True,capitalLossCheckpoints=0,replayTransitions=19,policy='math')
    candidate=dict(base,policy='relative',final=dict(final,territory=7))
    assert C.gate([base,candidate])['arms']['relative']['status']=='WITHHELD'

def test_gate_retains_adverse_results():
    final=dict(population=80,effectiveCapacity=6,legitimacy=60,credits=100,inventory=100,territory=6,fleet=10)
    base=dict(scenario='directed',seed=7,turns=8,width=4,final=final,continuousCapital=True,capitalLossCheckpoints=0,replayTransitions=152,policy='math')
    candidate=dict(base,policy='relative',final=dict(final,territory=7,population=79),continuousCapital=False)
    reasons={x['reason'] for x in C.gate([base,candidate])['arms']['relative']['failures']}
    assert {'SECURITY_OR_REPLAY_REGRESSION','FOUNDATION_REGRESSION'}<=reasons

def test_invalid_archive_args(tmp_path):
    with pytest.raises(SystemExit):C.main(['--root',str(tmp_path/'x'),'--audit-only'])
    assert not (tmp_path/'x').exists()

def test_archived_first_divergence_actual_native_forecasts():
    import json
    from pathlib import Path
    from tools.nanojev_sc19e_bias_smoke import digest
    f=json.loads((Path(__file__).resolve().parents[1]/'fixtures/sc20/first_divergence.json').read_text())
    state=f['state'];assert digest(state)==f['stateDigest']
    p=C.P.forecast(state,f['actor'],f['initialCapitals'],4)
    g=C.C.Game()
    try:j=g.call('plan',state=state,actor=f['actor'],mode='synthesis',bound=12)
    finally:g.close()
    keys=p['keys'];spec=C.P.plan_for(state['seed'],8,C.B.S.BASE,4)['spec']
    for arm,expected in f['expected'].items():
        d=C.ablate(p,j,keys,f['initialCapitals'],spec,arm)
        win=max(range(len(keys)),key=d['scores'].__getitem__)
        assert keys[win]==expected and win in d['eligibleFinalists'] and win in d['securityEligible']
