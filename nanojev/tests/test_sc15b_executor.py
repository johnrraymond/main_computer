import json, pytest
from tools.sc15a_bundles import supply_chain
from tools import sc15b_executor as E

@pytest.fixture
def fixture():
    s={'t':0,'acted':[],'systems':[{'id':i,'owner':0} for i in range(3)],'actors':[{'id':0,'p':0,'role':'commerce'},{'id':1,'p':1,'role':'commerce'}], 'routes':[], 'links':[{'a':0,'b':1,'capacity':8},{'a':1,'b':2,'capacity':8}], 'metrics':{'invalid':0}}
    return s,E.authorize(supply_chain(s,0,[0,1,2],'energy'),{'commerce'})

def transition(e,s):
    k=e.bundle.stages[e.cursor].key; v={'keys':['wait',k],'stateHash':'before'};t=E.propose(e,s,0,v)
    i,j,g=e.bundle.stages[e.cursor].parameters
    out=dict(s,acted=[0],routes=s['routes']+[{'actor':0,'i':i,'j':j,'g':g}]);receipt={'authority':'SC07AB','invariants':True,'actor':0,'key':k,'before':'before','after':'after'}
    return t,out,receipt

def test_authorized_only(fixture):
    s,e=fixture
    with pytest.raises(ValueError,match='MISSING_AUTHORIZATION'):E.authorize(e.bundle,{'ruler'})
    with pytest.raises(ValueError,match='NOT_CURRENT_ACTOR'): E.propose(e,s,1,{'keys':[]})
    assert E.propose(e,s,0,{'keys':[]})['status']=='reassess'

def test_no_progress_without_receipt(fixture):
    s,e=fixture;t,o,r=transition(e,s);assert e.cursor==0
    with pytest.raises(ValueError,match='ROUTE_NOT_INSTALLED'):E.accept(e,t,s,dict(o,routes=[]),r,'after')
    with pytest.raises(ValueError,match='RECEIPT_DRIFT'):E.accept(e,t,s,o,dict(r,key='wait'),'after')
    with pytest.raises(ValueError,match='RECEIPT_DRIFT'):E.accept(e,t,s,o,r,'other')
    n=E.accept(e,t,s,o,r,'after');assert n.cursor==1
    with pytest.raises(ValueError,match='STALE_TOKEN'):E.accept(n,t,s,o,r,'after')

def test_interrupt_resume_and_roundtrip(fixture):
    s,e=fixture;t,o,r=transition(e,s);n=E.accept(e,t,s,o,r,'after')
    n=E.command(n,'interrupt','threat');assert E.propose(n,o,1,{'keys':[]})['status']=='interrupted'
    n=E.Execution.restore(json.loads(json.dumps(n.snapshot())))
    assert n.cursor==1 and n.status=='interrupted' and n.transient()['reversalCost'] is None
    n=E.command(n,'resume','threat cleared');assert n.status=='active' and n.cursor==1
    assert E.command(n,'abandon','unfeasible').cursor==1
    with pytest.raises(ValueError):E.command(E.command(n,'abandon','stop'),'resume','restart')

def test_stale_offer_after_interrupt(fixture):
    s,e=fixture;t,o,r=transition(e,s);n=E.command(E.command(e,'interrupt','stop'),'resume','go')
    with pytest.raises(ValueError,match='STALE_TOKEN'):E.accept(n,t,s,o,r,'after')

def test_completion_not_merely_installation(fixture):
    s,e=fixture;t,o,r=transition(e,s);n=E.accept(e,t,s,o,r,'after');s=dict(o,t=2,acted=[]);t,o,r=transition(n,s);n=E.accept(n,t,s,o,r,'after')
    assert n.cursor==2 and n.status=='active'
    partial={'systems':[{'id':2,'g':'energy','d':3,'incoming':1,'balance':-2,'coverage':1/3}]}
    assert E.observe_supply(n,o,partial)==n
    full={'systems':[dict(partial['systems'][0],incoming=3,balance=0,coverage=1)]}
    assert E.observe_supply(n,dict(o,routes=[]),full)==n
    final=E.observe_supply(n,o,full);assert final.status=='completed' and final.cursor==3
    assert E.Execution.restore(json.loads(json.dumps(final.snapshot())))==final

def test_ownership_change(fixture):
    s,e=fixture;s=dict(s,systems=[{'id':i,'owner':1 if i==2 else 0} for i in range(3)])
    assert E.propose(e,s,0,{'keys':[]})['reason']=='ownership changed'

def test_restore_rejects_cursor_drift(fixture):
    _,e=fixture
    with pytest.raises(ValueError,match='CURSOR_DRIFT'):E.Execution.restore(dict(e.snapshot(),cursor=1))
