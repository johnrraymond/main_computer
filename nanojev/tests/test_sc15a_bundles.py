import pytest
from tools.sc15a_bundles import *

@pytest.fixture
def s():
    return {'t':0,'systems':[{'id':i,'owner':0 if i<4 else i-3} for i in range(6)],
            'links':[{'a':i,'b':j,'capacity':8} for i,j in [(0,1),(1,2),(1,3),(2,4),(3,5)]],
            'actors':[{'id':1,'p':0,'role':'industry'},{'id':5,'p':0,'role':'commerce'}], 'routes':[], 'pacts':{}}

def test_seven_weaknesses(s):
    bs=[supply_chain(s,0,[0,1,2],'energy'),supplied_expansion(s,0,[0,1,2]),parallel_coverage(s,0,[0,1,2],'energy',[0,1,3],'energy'),commercial_exchange(s,0,1,2,4,'food'),funded_expansion(s,0,2),fleet_readiness(s,0,[0,1,2],2,1),multipolar_recon(s,0,[4,5])]
    assert {b.kind for b in bs}==set(WEAKNESSES)
    assert all(len(b.stages)>=2 and b.transient()['reversalCost'] is None for b in bs)
    assert [x.key for x in bs[0].stages][:2]==['route:0:1:energy:','route:1:2:energy:']
    assert len([x for x in bs[2].stages if x.key])==3
    assert [x.key for x in bs[3].stages]==['offer:0:1::',None,'trade:2:4:food:',None]

def test_existing_route_not_repeated(s):
    s['routes']=[{'i':0,'j':1,'g':'energy','actor':5}]
    b=supply_chain(s,0,[0,1,2],'energy')
    assert b.stages[0].key=='route:1:2:energy:'

def test_invalid_path(s):
    for path in ([0,2],[0,1,0],[2,4]):
        with pytest.raises(ValueError): supply_chain(s,0,path,'energy')

def test_authority(s):
    b=supply_chain(s,0,[0,1,2],'energy'); a=s['actors'][1]; k=b.stages[0].key
    assert next_order(b,0,a,[k],{'commerce'})=={'status':'ready','key':k}
    assert next_order(b,0,a,[],{'commerce'})['status']=='reassess'
    assert next_order(b,0,a,[k],set())['status']=='await-authorization'
    assert next_order(b,0,dict(a,p=1),[k],{'commerce'})['status']=='await-actor'
    assert next_order(b,2,a,[k],{'commerce'})['status']=='await-evidence'

def test_no_forced_foreign_acceptance(s):
    b=commercial_exchange(s,0,1,2,4,'food')
    assert not any(x.key and x.key.startswith('accept') for x in b.stages)
    s['pacts']={'0:1':3}
    assert commercial_exchange(s,0,1,2,4,'food').stages[0].key=='trade:2:4:food:'

def test_transient(s):
    b=supply_chain(s,0,[0,1,2],'energy'); t=b.transient(1,'active')
    assert t['completedStages']==1 and t['remainingStages'][0]['key']=='route:1:2:energy:'
    with pytest.raises(ValueError): b.transient(1,'completed')
