import pytest
from tools.sc08.vm import Program,Meter,GuestError,Limit
from tools.sc08.experiment import Component,Oracle,trial,canonical
from tools.sc08.fixture import COMPONENT,VERIFIER,SOLVER

@pytest.mark.parametrize('source',[
    'import os\ndef solve(s,limit):\n return []',
    'def solve(s,limit):\n return s.__class__',
    'def solve(s,limit):\n return open("x").read()',
    'def solve(s,limit):\n return [x for x in range(2)]',
    'def solve(s,limit):\n return __import__("os")',
    '@print\ndef solve(s,limit):\n return []',
])
def test_no_host_execution(source):
    with pytest.raises(GuestError):Program(source,{'solve':2})

@pytest.mark.parametrize('body',["while True:\n  pass",'return [0]*1000000000','return range(1000000000)','return 1<<1000000000'])
def test_bounded(body):
    p=Program('def solve(s,limit):\n '+body,{'solve':2})
    with pytest.raises(Limit):p.call('solve',[{},1],Meter(100,1))

def test_fixture_audit_and_replay():
    c=Component(COMPONENT,VERIFIER); assert c.audit([1,2],[6,12])['probes']>0
    s=c.initial(17,12);before=canonical(s);r=c.step(s,1);assert canonical(s)==before and r['bits']==[1]
    assert c.replay(s,[3],12)[0] is False
    out=trial(c,'synth',17,24,150,56,SOLVER);assert out['success'] and out['oracleCalls']==0 and out['vmInstructions']>0
    for k in ('beam','beam_wide','beam_expanded','random','best_first'):
        r=trial(c,k,17,24,600,56);assert not r['success'] and r['oracleCalls']<=600

def test_oracle_budget_and_legality():
    c=Component(COMPONENT,VERIFIER);s=c.initial(1,6);o=Oracle(c,2,1)
    assert o.legal(s)==[0,1];assert o.value(s)==0
    with pytest.raises(Limit):o.won(s)
    with pytest.raises(GuestError):Oracle(c,10,1).transition(s,3)

def test_independent_verifier_catches_false_goal():
    c=Component(COMPONENT, 'def verify(start,end):\n return False')
    out=trial(c,'synth',17,12,150,32,SOLVER)
    assert not out['success'] and 'VERIFIER_DISAGREEMENT' in out['error']

def test_guest_solver_can_use_mapped_oracle():
    c=Component(COMPONENT,VERIFIER)
    r=trial(c,'synth',1,6,10,20,'def solve(s,limit):\n a=legal(s)\n q=transition(s,a[0])\n return [a[0]]')
    assert r['oracleCalls']==3 and not r['success']
