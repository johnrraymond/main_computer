import json
from types import SimpleNamespace
import pytest
from tools import nanojev_sc28a_captain_smoke as C
from tools.sc28a_captain_surface import Surface, Fixture, Abstain, project


def args(turns=3):return SimpleNamespace(seed=62028417,scenario='directed',turns=turns,pairs=4,engine='script',hud=False)


def initial():
    g=C.J.Resident()
    try:return g.call('start',seed=62028417,scenario='directed')
    finally:g.close()


def test_native_astrometric_projection():
    s=initial();m=project(s);assert not m['physicalScaleQualified'] and not m['travelLawChanged']
    assert m['links']==s['links'] and len(m['systems'])==18
    assert [x['nativeXYZ'] for x in m['systems']]==[[n[k] for k in ('x','y','z')] for n in s['systems']]
    assert len(m['observations'])==3 and all(len(o['stars'])==17 for o in m['observations'])
    assert all(sum(x*x for x in n['anchor'])<1 for n in m['systems'])


def test_no_captain_hook_preserves_native_game(tmp_path):
    s=initial();a=args(1);base=C.J.run_world(tmp_path/'base','script',a,s,None,None,None,None)
    folder=tmp_path/'observed';surface=Surface(folder,project(s),provider=Abstain(),employ=False)
    result=C.J.run_world(folder,'script',a,s,None,None,None,None,surface=surface)
    assert base[1:]==result[1:] and len(surface.frames)==20
    assert result[0]['captainSurface']['vetoes']==0


def test_live_native_matched_fixture(tmp_path):
    root=tmp_path/'matched';assert C.run(args(),root)==0
    report=json.loads((root/'report.json').read_text());a,b=report['worlds'];assert a['captainSurface']['vetoes']==0 and b['captainSurface']['vetoes']==9
    assert a['replayTransitions']==b['replayTransitions']==57 and report['comparison']['actionDifferences']>0
    frames=[json.loads(line) for line in (root/'captain-fixture'/'surface.jsonl').read_text().splitlines()]
    assert len(frames)==58 and sum(f['kind']=='action' for f in frames)==54 and sum(f['kind']=='tick' for f in frames)==3
    vetoes=[v for f in frames for v in f.get('captainEvents',[]) if v['kind']=='captain-veto']
    assert len({(v['polity'],v['turn']) for v in vetoes})==9
    assert all(f['event']['order']['k'] for f in frames if f['kind']=='action')
    assert all(f['captains'][0]['activity']['status']=='completed' for f in frames if f['state']['t']>=2)
    assert not report['productionAdmitted'] and not report['realTimeCaptainAI']


def test_provider_cannot_escape_candidate_authority(tmp_path):
    class Bad:
        def review(self,context):
            assert 'state' not in context and 'scores' not in context
            context['allowedKeys'].append('forbidden');return 'forbidden'
    s=initial();surface=Surface(tmp_path,project(s),provider=Bad(),employ=True);surface.start(s)
    with pytest.raises(ValueError,match='ILLEGAL_SUBSTITUTION'):
        surface.review(s,0,{'keys':['wait','forbidden']},'wait',['wait'],lambda:{'visible':True})
    assert surface.captains[0]['lastVetoTurn'] is None


def test_hud_payload_cannot_close_script():
    html=C.render({'status':'</script><script>bad</script>'})
    assert '\\u003c/script>' in html and '<script>bad' not in html
