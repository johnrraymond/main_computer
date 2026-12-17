"""Native and fail-closed checks for the real-WebGL acceptance runner."""
from copy import deepcopy
from threading import RLock
import shutil
import pytest
from game_projects.space_captain.tools import mcel_space_captain_holodeck_acceptance as q

@pytest.mark.skipif(not shutil.which('node'), reason='Native Node authority required')
@pytest.mark.parametrize('context', q.CONTEXTS)
def test_acceptance_native_paths(tmp_path, context):
    n = q.Native(q.AUTHORITY) if context == 'alliance' else q.Native()
    try:
        surf=q.load_surface(); s=q.Session(n,tmp_path,62028417,'focal-ai',0,16,surf.project,surf.changed,q.atomic_json)
        if context=='ordinary-flight': q.act(s,'travel',11)
        if context=='alliance': q.act(s,'travel',s.views[0]['arrivalEncounter']['target'])
        host=q.Host.__new__(q.Host);host.session=s;host.lock=RLock()
        identity=q.state_identity(s); initial=deepcopy(s.state); plans=[]
        for end in ('complete','failed'):
            plan=host.holodeck_request({'op':'generate'})['plan']; scenario=plan['queue'][0]; plans.append(plan['id'])
            path=q.terminal_path(scenario,end)
            receipt=host.holodeck_request(dict(op='grade',plan=plan['id'],id=scenario['id'],actions=path,elapsedMs=0))
            assert receipt['result']==end
            if context=='alliance': assert receipt['finalDiplomacy']['alignment']==(0 if end=='complete' else 1)
            elif end=='complete':
                assert receipt['finalRescue']['powered'] and receipt['finalRescue']['bulkheadOpen'] and receipt['finalRescue']['recovered']==[1,2]
            else: assert receipt['finalRescue']['air']==0 and not receipt['finalRescue']['recovered']
            assert q.state_identity(s)==identity and s.state==initial
        assert len(set(plans))==2
        assert s.verify()==len(s.records)
    finally: n.close()

@pytest.mark.parametrize('stats', [dict(distinctColors=1, nonClear=100, samples=100),dict(distinctColors=5, nonClear=0,samples=100)])
def test_reject_blank_frame(stats):
    class Canvas:
        def evaluate(self, script):
            assert 'instanceof WebGLRenderingContext' in script and 'readPixels' in script
            return stats
    with pytest.raises(AssertionError,match='Blank or uniform'): q.framebuffer(Canvas())


def test_accept_nonblank_frame():
    class Canvas:
        def evaluate(self, script):return dict(distinctColors=12,nonClear=90,samples=100)
    assert q.framebuffer(Canvas())['distinctColors']==12


def test_compound_rescue_alternatives_and_layouts():
    from game_projects.space_captain.mcel_space_captain_preparation import generate_spatial_rescue, grade
    from game_projects.space_captain.tests.test_mcel_space_captain_holodeck_generation import observation
    layouts=set(); faults=set()
    for generation in range(1,13):
        plan=generate_spatial_rescue(observation(),generation); scenario=plan['queue'][0]
        nodes=scenario['nodes']; first=nodes[0]['rescue']
        layouts.add((scenario['compartment']['side'],scenario['compartment']['doorZ']))
        assert first['fault'] is None and not first['powered']
        assert not {'rescue-power','rescue-bypass','rescue-person-1'} & {c['action'] for c in nodes[0]['choices']}
        successes=[]
        for repair in ('main','bypass'):
            path=q.terminal_path(scenario,'complete',repair); at=0
            for i in path:
                at=nodes[at]['choices'][i]['next']
            final=nodes[at]['rescue']; successes.append(final)
            assert grade(plan,scenario['id'],path)['result']=='complete'
            assert final['stabilized'] and final['powerMode']==repair and final['recovered']==[1,2]
            faults.add(final['fault'])
        assert successes[0]['spareParts']==0 and successes[0]['battery']==1
        assert successes[1]['spareParts']==1 and successes[1]['battery']==0
        assert any(n.get('end')=='failed' and n['rescue']['health']==0 for n in nodes)
    assert len(layouts)==4 and len(faults)==2


@pytest.mark.skipif(not shutil.which('node'), reason='Native Node authority required')
def test_trade_then_treaty_changes_fuel_and_stock():
    n=q.Native(q.AUTHORITY)
    try:
        s=n.call('start',scenario='origins',originsVersion=2,seed=62028417)
        h=n.call('captain-legal',state=s,polity=0)['stateHash']
        p=n.call('encounter-rehearse',state=s,stateHash=h,polity=0,generation=3)
        sc=p['queue'][0]; nodes=sc['nodes']; path=q.terminal_path(sc,'complete','trade'); at=0
        for i in path: at=nodes[at]['choices'][i]['next']
        assert nodes[at]['diplomacy']['alignment']==0
        assert nodes[at]['fuel']==nodes[0]['fuel']+3
        assert nodes[at]['diplomacy']['stock']==nodes[0]['diplomacy']['stock']-3
    finally: n.close()
