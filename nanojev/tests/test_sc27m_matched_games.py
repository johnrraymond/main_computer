from tools import nanojev_sc27m_matched_games as M


def test_only_execution_and_scale_dimensions_change():
    a,b,c=M.configurations()
    assert [p.requests for p,_,_ in (a,b,c)]==[90,90,54]
    assert a[1].precision=='fp32' and a[1].engine=='legacy' and a[2]==1
    assert b[1]==c[1] and b[2]==c[2]==16
    assert all(s.form=='original' for _,s,_ in (a,b,c))
    assert all(p.reverse and p.directed and p.mode=='combined' and p.channels==tuple(M.S.CHANNELS) for p,_,_ in (a,b,c))
    assert c[0].scales==(120,100,80)
    assert M.configurations('bf16')[1][1].kernel=='EFFICIENT_ATTENTION'


def test_comparison_retains_native_distance_and_speed(monkeypatch):
    monkeypatch.setattr(M.J,'compare_worlds',lambda a,b,i:dict(finalDistance=.05,actionDifferences=2,rows=[]))
    a=({'level':'reference-5','modelCalls':90,'inferenceSeconds':10,'seconds':30,'continuousCapital':True},[],[])
    b=({'level':'fast-3','modelCalls':54,'inferenceSeconds':2,'seconds':22,'continuousCapital':True},[],[])
    r=M.compare(a,b,{})
    assert r['finalDistance']==.05 and r['actionDifferences']==2 and r['inferenceSpeedup']==5 and r['candidateCalls']==54
