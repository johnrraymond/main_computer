from tools.det10c_bayes import posterior,accounting
def test_oracle():
    p=posterior({"H":0.5,"C":0.5},{"H":0.2,"C":0.8})
    assert abs(p["H"]-0.2)<1e-12 and abs(p["C"]-0.8)<1e-12
    o,i,t=accounting({"H":0.5,"C":0.5},p,"C")
    assert abs(o-0.678071905112638)<1e-12 and abs(i-0.321928094887362)<1e-12 and t==1
    o,i,t=accounting({"H":0.5,"C":0.5},p,"H")
    assert abs(o+1.321928094887362)<1e-12 and abs(i-2.321928094887362)<1e-12
def test_uninformative_and_repeat():
    p=posterior({"H":0.5,"C":0.5},{"H":1,"C":1})
    o,i,t=accounting({"H":0.5,"C":0.5},p,"H"); assert o==0 and i==1
    o,i,t=accounting({"H":1.0},{"H":1.0},"H"); assert o==i==t==0
