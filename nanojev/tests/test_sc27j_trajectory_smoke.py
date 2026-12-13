import math
from types import SimpleNamespace
from tools import nanojev_sc27j_trajectory_smoke as J


def test_distance_and_separate_history():
    a={'systems':[{'fleet':10}],'ledger':[1]};b={'systems':[{'fleet':20}],'ledger':[2]}
    d=J.state_distance(a,b)
    assert math.isclose(d['distance'],1/3) and not d['identical']
    assert J.state_distance(b,a)['distance']==d['distance']
    assert J.state_distance(a,{'systems':a['systems'],'ledger':[2]})['distance']==0
    assert J.state_distance(a,a)['identical']


def test_script_control_real_native(tmp_path):
    args=SimpleNamespace(seed=62028415,scenario='directed',turns=1,pairs=1)
    g=J.Resident()
    try:initial=g.call('start',seed=args.seed,scenario=args.scenario)
    finally:g.close()
    a=J.run_world(tmp_path/'a','script',args,initial,None,None,None,None)
    b=J.run_world(tmp_path/'b','script',args,initial,None,None,None,None)
    r=J.compare_worlds(a,b,initial)
    assert r['firstStateDivergence'] is None and r['actionDifferences']==0
    assert a[0]['modelCalls']==0 and a[0]['replayTransitions']==19 and a[0]['planningSeconds']==0
    assert len(r['rows'])==19


def test_resident_native_dispatch_parity():
    g=J.Resident();old=J.G.Game()
    try:
        s=g.call('start',seed=62028415,scenario='directed');assert s==old.call('start',seed=62028415,scenario='directed')
        v=g.call('legal',state=s,actor=0);assert v==J.G.B.game('current','legal',state=s,actor=0)
        kw=dict(state=s,actor=0,key=v['keys'][0],keys=v['keys'],scores=[1.]+[0.]*(len(v['keys'])-1),stateHash=v['stateHash'])
        assert g.call('apply',**kw)==J.G.B.game('current','apply',**kw)
    finally:g.close();old.close()


def test_reduced_sampling_real_signal_mean():
    case=dict(mathProbabilityX=.57,xIndex=0,yIndex=1)
    row=dict(id=1,gain=20,beginning=1,short=1,long=1)
    ws=(120,100,80)
    channels={ch:{w:dict(neutral=.03*w/100,plus=.04*w/100,minus=-.02*w/100) for w in J.S.D.W} for ch in J.S.CHANNELS}
    full=J.S.evaluate(case,channels,row,'beginning')
    actual=J.evaluate(case,{ch:{w:channels[ch][w] for w in ws} for ch in J.S.CHANNELS},row,'beginning',ws)
    expected={a:J.S.D.bounded_signal(case['mathProbabilityX'],sum(v['amplified'][a]['signal'] for v in full['samples'] if v['W'] in ws)/3) for a in J.S.ARMS}
    for a in expected:assert math.isclose(actual['aggregate']['arms'][a]['probabilityY'],expected[a]['probabilityY'],abs_tol=1e-12)
    assert len(actual['samples'])==3
